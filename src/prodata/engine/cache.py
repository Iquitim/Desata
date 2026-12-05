"""Cache de resultados por porta: memória quente + Apache Arrow IPC em disco."""

from __future__ import annotations

import ctypes
import io
import json
import logging
import os
import shutil
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

from prodata.engine import cache_index, profiling
from prodata.engine.table_parts import Parts
from prodata.errors import InvalidInputError
from prodata.ingestion import arrow_parts
from prodata.nodes.atomic import atomic_path

log = logging.getLogger(__name__)
FALLBACK_MEMORY = 8 * 1024**3


def total_memory() -> int:
    """Memória do computador, sem depender de biblioteca extra."""
    try:
        if os.name == "nt":

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong)
                    for name in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")
                ]

            status = Status()
            status.length = ctypes.sizeof(Status)
            windll = getattr(ctypes, "windll")  # noqa: B009 (só existe no Windows, e o mypy do CI roda no Linux)
            if windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.total)
            return FALLBACK_MEMORY
        sysconf = getattr(os, "sysconf")  # noqa: B009 (não existe no Windows, e o mypy roda nele)
        return int(sysconf("SC_PAGE_SIZE")) * int(sysconf("SC_PHYS_PAGES"))
    except AttributeError, OSError, ValueError:
        return FALLBACK_MEMORY


class StoredTables(Mapping[str, pl.DataFrame]):
    """Tabelas de uma caixa (spec 033): na memória enquanto couberem; depois só no disco, e voltam quando pedidas."""

    def __init__(
        self,
        loaded: Mapping[str, pl.DataFrame],
        reload: Callable[[str], pl.DataFrame],
        touched: Callable[[], None],
        *,
        ports: list[str] | None = None,
    ) -> None:
        self._ports = list(ports) if ports is not None else list(loaded)
        self._loaded = dict(loaded)
        self._reload = reload
        self._touched = touched

    @classmethod
    def lazy(
        cls,
        ports: list[str],
        reload: Callable[[str], pl.DataFrame],
        touched: Callable[[], None],
    ) -> StoredTables:
        """Restaurado do disco (RF-5241): só lê cada porta quando alguém precisar dela."""
        return cls({}, reload, touched, ports=ports)

    def __getitem__(self, port: str) -> pl.DataFrame:
        if port not in self._ports:
            raise KeyError(port)
        df = self._loaded.get(port)
        if df is None:
            df = self._reload(port)
            self._loaded[port] = df
            self._touched()
        return df

    def __contains__(self, port: object) -> bool:
        return port in self._ports  # o padrão do Mapping traria a tabela do disco só para responder

    def __iter__(self) -> Iterator[str]:
        return iter(self._ports)

    def __len__(self) -> int:
        return len(self._ports)

    def is_loaded(self, port: str) -> bool:
        return port in self._loaded

    def in_memory(self) -> int:
        return sum(int(df.estimated_size()) for df in self._loaded.values())

    def release(self) -> None:
        self._loaded.clear()


def _safe(part: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in part)


@dataclass
class NodeEntry:
    fingerprint: str
    tables: Mapping[str, pl.DataFrame] = field(default_factory=dict)
    models: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    elapsed_ms: float = 0.0
    # Linhas, colunas e preenchimento por porta, calculados uma vez: ler o resumo não traz a tabela do disco.
    summary: Any = None
    # Tamanho de cada tabela na memória, medido ao guardar (spec 051): continua certo depois de ir para o disco.
    port_bytes: dict[str, int] = field(default_factory=dict)
    # Quando foi gravado no disco e se veio restaurado do índice em disco (spec 052, RF-5241).
    saved_at: str = ""
    from_disk: bool = False


@dataclass
class FrozenEntry:
    """Resultado congelado de um ponto de cache (spec 012)."""

    signature: str
    entry: NodeEntry
    frozen_at: str


class ResultCache:
    """Guarda as saídas de cada nó, indexadas por workflow e nó.

    As tabelas também são persistidas em ``<cache_dir>/<workflow>/<nó>__<porta>.arrow``
    para inspeção externa (DuckDB, Polars, pandas). Modelos de ML ficam só em memória.
    """

    def __init__(self, cache_dir: Path, memory_bytes: int = 0, disk_bytes: int = 0) -> None:
        self.cache_dir = cache_dir
        # Um quarto da memória do computador, ou o que PRODATA_CACHE_MEMORY_MB mandar.
        self.memory_limit = memory_bytes or total_memory() // 4
        # Limite em disco para resultados e índice (spec 033 / RF-5244); -1 desliga.
        self.disk_limit = cache_index.DEFAULT_DISK_BYTES if disk_bytes == 0 else disk_bytes
        self._order: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._entries: dict[tuple[str, str], NodeEntry] = {}
        self._profiles: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._frozen: dict[tuple[str, str], FrozenEntry] = {}
        # Memória em uso, mantida a cada entrada (spec 041): somar tudo a cada gravação ficava quadrático com as
        # centenas de entradas de um laço.
        self._sizes: dict[tuple[str, str], int] = {}
        self._used = 0
        self._lock = threading.RLock()
        self._spilled: set[tuple[str, str]] = (
            set()
        )  # saíram da memória (ficaram só no disco), para os avisos (spec 051)
        self._restored: set[str] = set()  # fluxos cujo indice.json já foi lido nesta sessão (RF-5241)
        self._corrupt: dict[str, list[str]] = {}  # avisos de cache estragado para o Log (RF-5243)
        # Fluxos em execução protegidos do descarte em disco (RF-5244 e base para a spec 053).
        self._active_runs: dict[str, int] = {}
        self._disk_overflow: dict[str, int] = {}
        self._last_written: dict[str, str] = {}

    def begin_run(self, workflow_id: str) -> None:
        """Protege as caixas em disco deste fluxo enquanto ele executa (RF-5244 / spec 053)."""
        with self._lock:
            self._active_runs[workflow_id] = self._active_runs.get(workflow_id, 0) + 1
            if self._active_runs[workflow_id] == 1:
                self._disk_overflow.pop(workflow_id, None)

    def end_run(self, workflow_id: str) -> str | None:
        """Libera a proteção do fluxo e limpa excesso temporário em disco, devolvendo aviso para o Log."""
        with self._lock:
            count = self._active_runs.get(workflow_id, 0) - 1
            if count > 0:
                self._active_runs[workflow_id] = count
                return None
            self._active_runs.pop(workflow_id, None)
            peak = self._disk_overflow.pop(workflow_id, 0)
            last_node = self._last_written.pop(workflow_id, "")
        if peak <= 0 or self.disk_limit <= 0:
            return None
        self._enforce_disk(workflow_id, last_node)
        return (
            f"O cache em disco passou temporariamente do limite de {_fmt_bytes(self.disk_limit)} "
            f"durante a execução (pico {_fmt_bytes(peak)}) e foi limpo ao terminar."
        )

    def get(self, workflow_id: str, node_id: str) -> NodeEntry | None:
        with self._lock:
            entry = self._entries.get((workflow_id, node_id))
            if entry is not None:
                self._order.move_to_end((workflow_id, node_id))
            return entry

    def put(self, workflow_id: str, node_id: str, entry: NodeEntry, *, persist: bool = True) -> None:
        key = (workflow_id, node_id)
        if not entry.port_bytes and not isinstance(entry.tables, StoredTables):
            entry.port_bytes = {p: int(df.estimated_size()) for p, df in entry.tables.items()}
        # Só o que foi gravado em disco pode sair da memória: dali ele volta.
        if (
            persist
            and self._persist(workflow_id, node_id, entry)
            and not isinstance(entry.tables, StoredTables)
        ):
            entry.tables = StoredTables(
                entry.tables,
                reload=lambda port: self._read(workflow_id, node_id, port),
                touched=lambda: self._touched(key),
            )
        with self._lock:
            self._entries[key] = entry
            self._order[key] = None
            self._order.move_to_end(key)
            self._resize(key)
            for stale in [k for k in self._profiles if k[:2] == key]:
                del self._profiles[stale]
        self._shrink(keep=key)

    # ------------------------------------------------------------------ memória (spec 033, RF-3391)

    @staticmethod
    def _size_of(entry: NodeEntry) -> int:
        if isinstance(entry.tables, StoredTables):
            return entry.tables.in_memory()
        return sum(int(df.estimated_size()) for df in entry.tables.values())

    def _resize(self, key: tuple[str, str]) -> None:
        """Atualiza o total com o tamanho atual de uma entrada (ou zero, se ela saiu)."""
        entry = self._entries.get(key)
        size = self._size_of(entry) if entry is not None else 0
        self._used += size - self._sizes.pop(key, 0)
        if entry is not None:
            self._sizes[key] = size

    def _touched(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._resize(key)  # a tabela voltou do disco
        self._shrink(keep=key)

    def memory_used(self) -> int:
        with self._lock:
            return self._used

    def ram_by_node(self) -> dict[tuple[str, str], int]:
        """A RAM de cada resultado guardado (spec 061): a mesma conta de ``memory_used``, caixa por caixa."""
        with self._lock:
            return dict(self._sizes)

    def frozen_ram_by_node(self) -> dict[tuple[str, str], int]:
        """Os pontos de cache na memória (spec 012), à parte: ficam guardados de propósito."""
        with self._lock:
            items = list(self._frozen.items())
        return {key: self._size_of(f.entry) for key, f in items}

    def running(self) -> bool:
        """Algum fluxo está executando agora (spec 061: Limpar espera terminar)."""
        with self._lock:
            return bool(self._active_runs)

    def clear_results(self, keep_frozen: bool = True) -> None:
        """Apaga os resultados guardados de todos os fluxos, na memória e no disco (spec 061, RF-6131). Com
        ``keep_frozen``, os pontos de cache ficam (memória e pasta ``frozen`` de cada fluxo)."""
        with self._lock:
            self._entries.clear()
            self._order.clear()
            self._profiles.clear()
            self._sizes.clear()
            self._spilled.clear()
            self._used = 0
            self._restored.clear()
            self._corrupt.clear()
            if not keep_frozen:
                self._frozen.clear()
        if not self.cache_dir.is_dir():
            return
        for child in self.cache_dir.iterdir():
            if child.name in ("_isolada", "agendado"):  # agendado: o cache das execuções agendadas (cli.py)
                continue
            if not child.is_dir():
                child.unlink(missing_ok=True)
                continue
            for item in child.iterdir():
                if item.is_dir():
                    if not (keep_frozen and item.name == "frozen"):
                        shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            if not any(child.iterdir()):
                child.rmdir()

    def _shrink(self, keep: tuple[str, str]) -> None:
        """Acima do limite, as tabelas usadas há mais tempo ficam só no disco."""
        with self._lock:
            used = self.memory_used()
            if used <= self.memory_limit:
                return
            for key in list(self._order):
                tables = self._entries[key].tables if key in self._entries else None
                if key == keep or not isinstance(tables, StoredTables):
                    continue
                size = tables.in_memory()
                if not size:
                    continue
                tables.release()
                self._spilled.add(key)
                self._resize(key)
                used -= size
                if used <= self.memory_limit:
                    return

    # ------------------------------------------------------------------ transbordo (spec 053, RF-5321..5323)

    def _candidates(
        self, keep: set[tuple[str, str]], workflow_id: str, later: set[str]
    ) -> list[tuple[str, str]]:
        """A ordem de saída: primeiro o que nenhuma caixa ainda por executar vai ler, depois o usado há mais tempo."""
        order = [k for k in self._order if k not in keep]
        unused = [k for k in order if k[0] == workflow_id and k[1] not in later]
        return unused + [k for k in order if k not in unused]

    def _release_until(
        self, enough: Callable[[int], bool], keep: set[tuple[str, str]], workflow_id: str, later: set[str]
    ) -> list[tuple[str, str, int]]:
        freed: list[tuple[str, str, int]] = []
        with self._lock:
            for key in self._candidates(keep, workflow_id, later):
                if enough(self._used):
                    break
                tables = self._entries[key].tables if key in self._entries else None
                if not isinstance(tables, StoredTables):
                    continue  # só sai o que está gravado no disco
                size = tables.in_memory()
                if not size:
                    continue
                tables.release()
                self._spilled.add(key)
                self._resize(key)
                freed.append((key[0], key[1], size))
        return freed

    def make_room(
        self, need: int, *, keep: set[tuple[str, str]], workflow_id: str, later: set[str]
    ) -> list[tuple[str, str, int]]:
        """Antes de uma caixa criar uma tabela de ``need`` bytes (RF-5321): solta até caber. Devolve o que saiu."""
        return self._release_until(lambda used: used + need <= self.memory_limit, keep, workflow_id, later)

    def release_to(
        self, target: int, *, keep: set[tuple[str, str]], workflow_id: str, later: set[str]
    ) -> list[tuple[str, str, int]]:
        """Entre caixas, com a memória do programa alta (RF-5322): solta até o cache usar ``target`` bytes."""
        return self._release_until(lambda used: used <= target, keep, workflow_id, later)

    def set_limit(self, memory_bytes: int) -> int:
        """Muda a memória para os resultados na hora (spec 054, RF-5435) e solta o que passar. Devolve os bytes soltos."""
        with self._lock:
            self.memory_limit = memory_bytes
        freed = self._release_until(lambda used: used <= memory_bytes, set(), "", set())
        return sum(b for _, _, b in freed)

    def release_nodes(self, workflow_id: str, node_ids: list[str]) -> int:
        """No fim da execução (RF-5323): estas caixas saem da memória e continuam no disco. Devolve os bytes soltos."""
        freed = 0
        with self._lock:
            for node_id in node_ids:
                key = (workflow_id, node_id)
                tables = self._entries[key].tables if key in self._entries else None
                if isinstance(tables, StoredTables) and (size := tables.in_memory()):
                    tables.release()
                    self._resize(key)
                    freed += size
        return freed

    def placement(self, workflow_id: str, node_id: str) -> dict[str, dict[str, Any]]:
        """Por porta: o tamanho na memória (medido ao guardar) e se está na memória e no disco agora (spec 051)."""
        with self._lock:
            entry = self._entries.get((workflow_id, node_id))
        if entry is None:
            return {}
        folder = self.cache_dir / _safe(workflow_id)
        loaded = entry.tables._loaded if isinstance(entry.tables, StoredTables) else dict(entry.tables)
        return {
            port: {
                "bytes": entry.port_bytes.get(port, 0),
                "in_memory": port in loaded,
                "on_disk": (folder / f"{_safe(node_id)}__{_safe(port)}.arrow").is_file(),
            }
            for port in entry.tables
        }

    def take_spilled(self, workflow_id: str) -> set[str]:
        """Caixas do fluxo cujo resultado saiu da memória desde a última pergunta (e esquece)."""
        with self._lock:
            mine = {k for k in self._spilled if k[0] == workflow_id}
            self._spilled -= mine
        return {k[1] for k in mine}

    def restore(self, workflow_id: str) -> int:
        """Lê ``indice.json`` do disco e registra as caixas para recarga sob demanda (RF-5241, RF-5243)."""
        if "~" in workflow_id:
            return 0
        with self._lock:
            if workflow_id in self._restored:
                return 0
            self._restored.add(workflow_id)
        folder = self.cache_dir / _safe(workflow_id)
        nodes, warning = cache_index.load_index(folder)
        if warning:
            with self._lock:
                self._corrupt.setdefault(workflow_id, []).append(warning)
        if not nodes:
            return 0
        loaded = 0
        missing_nodes: list[str] = []
        for node_id, rec in nodes.items():
            key = (workflow_id, node_id)
            if rec.get("has_models"):
                continue
            ports = [str(p) for p in (rec.get("ports") or [])]
            if not all((folder / f"{_safe(node_id)}__{_safe(p)}.arrow").is_file() for p in ports):
                missing_nodes.append(node_id)
                continue
            with self._lock:
                if key in self._entries:
                    continue
                lazy_tables = self._make_lazy_tables(workflow_id, node_id, ports, key)
                self._entries[key] = NodeEntry(
                    fingerprint=str(rec.get("fingerprint") or ""),
                    tables=lazy_tables,
                    extra=dict(rec.get("extra") or {}),
                    elapsed_ms=float(rec.get("elapsed_ms") or 0.0),
                    port_bytes={str(k): int(v) for k, v in (rec.get("port_bytes") or {}).items()},
                    saved_at=str(rec.get("saved_at") or ""),
                    from_disk=True,
                )
                self._order[key] = None
                self._resize(key)
                loaded += 1
        if missing_nodes:
            for nid in missing_nodes:
                nodes.pop(nid, None)
            cache_index.save_index(folder, nodes)
        return loaded

    def _make_lazy_tables(
        self,
        workflow_id: str,
        node_id: str,
        ports: list[str],
        key: tuple[str, str],
    ) -> StoredTables:
        def _reload(port: str) -> pl.DataFrame:
            return self._read(workflow_id, node_id, port)

        def _touch() -> None:
            self._touched(key)

        return StoredTables.lazy(ports, reload=_reload, touched=_touch)

    def take_corrupt_warnings(self, workflow_id: str) -> list[str]:
        with self._lock:
            return self._corrupt.pop(workflow_id, [])

    def discard_corrupt(self, workflow_id: str, node_id: str) -> None:
        """RF-5243: descarta arquivo de resultado estragado da memória, do disco e do índice."""
        self.drop(workflow_id, node_id)
        folder = self.cache_dir / _safe(workflow_id)
        for arrow in folder.glob(f"{_safe(node_id)}__*.arrow") if folder.is_dir() else []:
            arrow.unlink(missing_ok=True)
        cache_index.remove_node(folder, node_id)

    def _read(self, workflow_id: str, node_id: str, anchor: str) -> pl.DataFrame:
        path = self.cache_dir / _safe(workflow_id) / f"{_safe(node_id)}__{_safe(anchor)}.arrow"
        try:
            # Lê para a memória: um arquivo mapeado ficaria travado no Windows ao atualizar o cache.
            return pl.read_ipc(io.BytesIO(path.read_bytes()))
        except (OSError, pl.exceptions.PolarsError) as exc:
            self.discard_corrupt(workflow_id, node_id)
            raise InvalidInputError(
                "O resultado guardado desta caixa não está mais no disco ou estava estragado: execute o fluxo de novo."
            ) from exc

    # ------------------------------------------------------------------ pontos de cache (spec 012)

    def _frozen_dir(self, workflow_id: str) -> Path:
        return self.cache_dir / _safe(workflow_id) / "frozen"

    def freeze(self, workflow_id: str, node_id: str, entry: NodeEntry, signature: str) -> FrozenEntry:
        """Congela o resultado: memória + disco (tabelas em Arrow, metadados em JSON)."""
        frozen = FrozenEntry(signature, entry, datetime.now(UTC).isoformat(timespec="seconds"))
        with self._lock:
            self._frozen[(workflow_id, node_id)] = frozen
        folder = self._frozen_dir(workflow_id)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            for anchor, df in entry.tables.items():
                with atomic_path(folder / f"{_safe(node_id)}__{_safe(anchor)}.arrow") as tmp:
                    df.write_ipc(tmp, compression="zstd")
            meta = {
                "signature": signature,
                "frozen_at": frozen.frozen_at,
                "ports": list(entry.tables),
                "has_models": bool(entry.models),
                "elapsed_ms": entry.elapsed_ms,
                "extra": entry.extra,
            }
            with atomic_path(folder / f"{_safe(node_id)}.json") as tmp:
                tmp.write_text(json.dumps(meta, default=str), encoding="utf-8")
        except (OSError, TypeError, pl.exceptions.PolarsError) as exc:
            log.warning("Ponto de cache %s/%s ficou só em memória: %s", workflow_id, node_id, exc)
        return frozen

    def frozen(self, workflow_id: str, node_id: str) -> FrozenEntry | None:
        """Instantâneo do ponto de cache: da memória ou, depois de reiniciar, do disco."""
        with self._lock:
            cached = self._frozen.get((workflow_id, node_id))
        if cached is not None:
            return cached
        folder = self._frozen_dir(workflow_id)
        meta_path = folder / f"{_safe(node_id)}.json"
        if not meta_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("has_models"):
                return None  # modelos de ML não vão para o disco: precisa treinar de novo
            tables = {
                # Lê para a memória: um arquivo mapeado ficaria travado no Windows ao atualizar o cache.
                port: pl.read_ipc(
                    io.BytesIO((folder / f"{_safe(node_id)}__{_safe(port)}.arrow").read_bytes())
                )
                for port in meta["ports"]
            }
        except (OSError, ValueError, KeyError, pl.exceptions.PolarsError) as exc:
            log.warning("Ponto de cache ilegível %s/%s: %s", workflow_id, node_id, exc)
            return None
        entry = NodeEntry(
            fingerprint=f"frozen:{meta['signature']}",
            tables=tables,
            extra=meta.get("extra") or {},
            elapsed_ms=meta.get("elapsed_ms", 0.0),
        )
        loaded = FrozenEntry(meta["signature"], entry, meta.get("frozen_at", ""))
        with self._lock:
            self._frozen[(workflow_id, node_id)] = loaded
        return loaded

    def unfreeze(self, workflow_id: str, node_id: str) -> None:
        with self._lock:
            self._frozen.pop((workflow_id, node_id), None)
        folder = self._frozen_dir(workflow_id)
        for path in folder.glob(f"{_safe(node_id)}__*.arrow") if folder.is_dir() else []:
            path.unlink(missing_ok=True)
        (folder / f"{_safe(node_id)}.json").unlink(missing_ok=True)

    def prune_frozen(self, workflow_id: str, keep: set[str]) -> None:
        """Descarta instantâneos de caixas que deixaram de ser ponto de cache."""
        with self._lock:
            known = {k[1] for k in self._frozen if k[0] == workflow_id}
        folder = self._frozen_dir(workflow_id)
        if folder.is_dir():
            known |= {p.stem for p in folder.glob("*.json")}
        for node_id in known - {_safe(k) for k in keep} - keep:
            self.unfreeze(workflow_id, node_id)

    def drop(self, workflow_id: str, node_id: str) -> None:
        with self._lock:
            self._entries.pop((workflow_id, node_id), None)
            self._order.pop((workflow_id, node_id), None)
            self._resize((workflow_id, node_id))
        if "~" not in workflow_id:
            cache_index.remove_node(self.cache_dir / _safe(workflow_id), node_id)

    def prune(self, workflow_id: str, keep: set[str]) -> None:
        """Remove entradas de nós que não existem mais no workflow."""
        with self._lock:
            for key in [k for k in self._entries if k[0] == workflow_id and k[1] not in keep]:
                del self._entries[key]
                self._order.pop(key, None)
                self._resize(key)
        if "~" not in workflow_id:
            cache_index.prune_nodes(self.cache_dir / _safe(workflow_id), keep, _safe)

    def clear_workflow(self, workflow_id: str) -> None:
        with self._lock:
            for key in [k for k in self._entries if k[0] == workflow_id]:
                del self._entries[key]
                self._order.pop(key, None)
                self._resize(key)
            for key in [k for k in self._frozen if k[0] == workflow_id]:
                del self._frozen[key]
            for pk in [k for k in self._profiles if k[0] == workflow_id]:
                del self._profiles[pk]
            self._restored.discard(workflow_id)
            self._corrupt.pop(workflow_id, None)
        shutil.rmtree(self.cache_dir / _safe(workflow_id), ignore_errors=True)

    def clear_all(self) -> None:
        """RF-5244: Limpar o cache inteiro (memória, arquivos Arrow e todos os indice.json)."""
        with self._lock:
            self._entries.clear()
            self._order.clear()
            self._profiles.clear()
            self._frozen.clear()
            self._sizes.clear()
            self._spilled.clear()
            self._used = 0
            self._restored.clear()
            self._corrupt.clear()
        if self.cache_dir.is_dir():
            for child in self.cache_dir.iterdir():
                if child.name == "_isolada":
                    continue
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)

    def table(self, workflow_id: str, node_id: str, anchor: str) -> pl.DataFrame | None:
        entry = self.get(workflow_id, node_id)
        return entry.tables.get(anchor) if entry else None

    def frame(self, workflow_id: str, node_id: str, anchor: str) -> pl.LazyFrame | None:
        """A saída como plano, para a tela (spec 053, RF-5316): a tabela que está na memória, ou o Arrow do disco
        lido lote a lote (``arrow_parts``), sem trazer a tabela para a memória nem para o cache."""
        entry = self.get(workflow_id, node_id)
        if entry is None or anchor not in entry.tables:
            return None
        tables = entry.tables
        if isinstance(tables, StoredTables) and not tables.is_loaded(anchor):
            path = self.table_path(workflow_id, node_id, anchor)
            if path.is_file():
                return arrow_parts.scan(path)
        return tables[anchor].lazy()

    def parts(self, workflow_id: str, node_id: str, anchor: str) -> Parts | None:
        """A saída lida lote a lote, para a tela (spec 053, RF-5316): a tabela que está na memória, em fatias, ou o
        Arrow do disco, um lote por vez, sem trazer a tabela para a memória nem para o cache."""
        entry = self.get(workflow_id, node_id)
        if entry is None or anchor not in entry.tables:
            return None
        tables = entry.tables
        if isinstance(tables, StoredTables) and not tables.is_loaded(anchor):
            path = self.table_path(workflow_id, node_id, anchor)
            if path.is_file():
                return Parts.on_disk(path)
        return Parts.of(tables[anchor])

    def unreadable(self, workflow_id: str, node_id: str, anchor: str) -> bool:
        """O Arrow do disco que a tela lia está estragado ou sumiu (RF-5243): descarta, como na leitura inteira."""
        entry = self.get(workflow_id, node_id)
        tables = entry.tables if entry is not None else None
        if tables is not None and (not isinstance(tables, StoredTables) or tables.is_loaded(anchor)):
            return False  # a tabela está na memória: o erro é outro
        path = self.table_path(workflow_id, node_id, anchor)
        try:
            for _ in Parts.on_disk(path).batches():  # lê todos os lotes
                pass
        except OSError, ValueError, pl.exceptions.PolarsError:  # o pyarrow dá ArrowInvalid (um ValueError)
            self.discard_corrupt(workflow_id, node_id)
            return True
        return False

    def profile(self, workflow_id: str, node_id: str, anchor: str) -> dict[str, Any] | None:
        key = (workflow_id, node_id, anchor)
        with self._lock:
            if key in self._profiles:
                return self._profiles[key]
        parts = self.parts(workflow_id, node_id, anchor)
        if parts is None:
            return None
        result = profiling.profile(parts)  # lote a lote, também quando a saída está no disco
        with self._lock:
            self._profiles[key] = result
        return result

    def table_path(self, workflow_id: str, node_id: str, port: str) -> Path:
        """O Arrow de uma saída no disco (o mesmo nome que ``_persist`` grava)."""
        return self.cache_dir / _safe(workflow_id) / f"{_safe(node_id)}__{_safe(port)}.arrow"

    def put_written(
        self,
        workflow_id: str,
        node_id: str,
        ports: list[str],
        *,
        fingerprint: str,
        extra: dict[str, Any],
        elapsed_ms: float,
        port_bytes: dict[str, int],
        summary: Any,
    ) -> NodeEntry:
        """Registra um resultado que já está no disco (grande volume, spec 053): nada é lido para a memória; cada
        tabela é lida sob demanda, como depois de reabrir o programa (RF-5241). O índice é atualizado igual."""
        key = (workflow_id, node_id)
        entry = NodeEntry(
            fingerprint=fingerprint,
            tables=self._make_lazy_tables(workflow_id, node_id, ports, key),
            extra=extra,
            elapsed_ms=elapsed_ms,
            port_bytes=port_bytes,
            saved_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        entry.summary = summary
        folder = self.cache_dir / _safe(workflow_id)
        if "~" not in workflow_id:
            record = {
                "fingerprint": fingerprint,
                "ports": ports,
                "port_bytes": port_bytes,
                "elapsed_ms": elapsed_ms,
                "extra": extra,
                "saved_at": entry.saved_at,
                "has_models": False,
            }
            cache_index.upsert_node(folder, node_id, record)
            with self._lock:
                self._last_written[workflow_id] = node_id
            self._enforce_disk(workflow_id, node_id)
        with self._lock:
            self._entries[key] = entry
            self._order[key] = None
            self._order.move_to_end(key)
            self._resize(key)
            for stale in [k for k in self._profiles if k[:2] == key]:
                del self._profiles[stale]
        return entry

    def _persist(self, workflow_id: str, node_id: str, entry: NodeEntry) -> bool:
        """Grava as tabelas em Arrow de forma atômica (RF-5243) e atualiza ``indice.json`` (RF-5241, RF-5244)."""
        folder = self.cache_dir / _safe(workflow_id)
        saved = True
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("Não foi possível criar %s: %s", folder, exc)
            return False
        for anchor, df in entry.tables.items():
            path = folder / f"{_safe(node_id)}__{_safe(anchor)}.arrow"
            try:
                with atomic_path(path) as tmp:
                    df.write_ipc(tmp, compression="zstd")
            except (OSError, pl.exceptions.PolarsError) as exc:
                log.warning("Não foi possível persistir %s: %s", path, exc)
                saved = False
        if saved and "~" not in workflow_id and not entry.models:
            entry.saved_at = entry.saved_at or datetime.now(UTC).isoformat(timespec="seconds")
            record = {
                "fingerprint": entry.fingerprint,
                "ports": list(entry.tables),
                "port_bytes": entry.port_bytes,
                "elapsed_ms": entry.elapsed_ms,
                "extra": {
                    k: v for k, v in entry.extra.items() if k not in ("from_disk", "disk_at", "disk_note")
                },
                "saved_at": entry.saved_at,
                "has_models": False,
            }
            cache_index.upsert_node(folder, node_id, record)
            with self._lock:
                self._last_written[workflow_id] = node_id
            self._enforce_disk(workflow_id, node_id)
        return saved

    def _enforce_disk(self, workflow_id: str, node_id: str) -> None:
        with self._lock:
            protected = {_safe(wf) for wf in self._active_runs}
            active = workflow_id in self._active_runs
        evicted, remaining = cache_index.enforce_disk_limit(
            self.cache_dir,
            self.disk_limit,
            protect_wf=_safe(workflow_id),
            protect_node=_safe(node_id),
            protected_wfs=protected,
        )
        if active and self.disk_limit > 0 and remaining > self.disk_limit:
            with self._lock:
                self._disk_overflow[workflow_id] = max(self._disk_overflow.get(workflow_id, 0), remaining)
        if evicted:
            evicted_set = set(evicted)
            with self._lock:
                for key in [k for k in self._entries if (_safe(k[0]), _safe(k[1])) in evicted_set]:
                    tables = self._entries[key].tables
                    if isinstance(tables, StoredTables) and tables.in_memory() == 0:
                        del self._entries[key]
                        self._order.pop(key, None)
                        self._resize(key)


def _fmt_bytes(size: int) -> str:
    if size >= 2**30:
        return f"{size / 2**30:.1f} GB".replace(".", ",")
    return f"{max(1, round(size / 2**20))} MB"
