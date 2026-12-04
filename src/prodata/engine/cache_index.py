"""Índice do cache em disco (spec 052, RF-5241, RF-5243, RF-5244).

Cada fluxo guarda ``<cache>/<fluxo>/indice.json`` (gravação atômica) com a impressão digital, as portas, o tamanho e
a hora de cada caixa gravada em Arrow. Ao reabrir o programa, ``ResultCache.restore`` lê só o índice e recarrega cada
tabela Arrow sob demanda. Se algum arquivo estiver estragado, é descartado com aviso no Log e a caixa roda de novo.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from prodata.nodes.atomic import REPLACE_WAITS, atomic_path

log = logging.getLogger(__name__)

INDEX_FILE = "indice.json"
# Ler, mudar e gravar o índice de uma vez só: com caixas ao mesmo tempo (spec 054), duas gravações juntas perdiam uma
# das caixas, e uma leitura no meio da troca do arquivo dava "em uso por outro processo" no Windows.
_LOCK = threading.RLock()
INDEX_VERSION = 1
DEFAULT_DISK_BYTES = 4 * 2**30  # 4 GB de limite padrão para o cache em disco


def format_disk_note(saved_at: str) -> str:
    """RF-5241: 'do disco, da execução de 14:32' (na hora local do computador)."""
    if not saved_at:
        return "do disco"
    try:
        moment = datetime.fromisoformat(saved_at).astimezone()
        return f"do disco, da execução de {moment.strftime('%H:%M')}"
    except ValueError:
        return "do disco"


class IndexBusyError(Exception):
    """O índice continua em uso por outro processo depois das esperas: não é estrago, não se apaga nem se regrava."""


def _read_text(path: Path) -> str:
    """No Windows, a leitura é negada enquanto outro processo troca o arquivo: tenta de novo, como a gravação."""
    for wait in REPLACE_WAITS:
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(wait)
    try:
        return path.read_text(encoding="utf-8")
    except PermissionError as exc:
        raise IndexBusyError(str(exc)) from exc


def _load(folder: Path) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Como ``load_index``, mas deixa sair ``IndexBusyError``: quem vai regravar o índice não pode partir de um vazio."""
    path = folder / INDEX_FILE
    if not path.is_file():
        return {}, None
    try:
        raw = json.loads(_read_text(path))
        if (
            not isinstance(raw, dict)
            or raw.get("version") != INDEX_VERSION
            or not isinstance(raw.get("nodes"), dict)
        ):
            raise ValueError("formato do índice inválido")
        nodes = {str(k): v for k, v in raw["nodes"].items() if isinstance(v, dict)}
        return nodes, None
    except (OSError, ValueError, TypeError) as exc:
        log.warning("Índice de cache estragado em %s: %s", path, exc)
        try:
            path.unlink(missing_ok=True)
        except OSError as gone:  # em uso: fica para a próxima; a execução segue sem ele
            log.warning("Não foi possível apagar o índice estragado %s: %s", path, gone)
        return (
            {},
            "O índice do cache em disco estava estragado e foi descartado; as caixas serão executadas de novo.",
        )


def load_index(folder: Path) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Lê ``indice.json`` de um fluxo. Se estiver estragado, apaga e devolve o aviso para o Log (RF-5243). Em uso por
    outro processo depois das esperas: vazio, sem apagar (as caixas rodam de novo; o índice continua lá)."""
    try:
        return _load(folder)
    except IndexBusyError as exc:
        log.warning("Índice de cache em uso em %s; segue sem ele: %s", folder / INDEX_FILE, exc)
        return {}, None


def save_index(folder: Path, nodes: dict[str, dict[str, Any]]) -> None:
    """Grava ``indice.json`` de forma atômica (RF-5243). Vazio apaga o arquivo."""
    path = folder / INDEX_FILE
    if not nodes:
        path.unlink(missing_ok=True)
        return
    try:
        payload = json.dumps({"version": INDEX_VERSION, "nodes": nodes}, ensure_ascii=False, default=str)
        with atomic_path(path) as tmp:
            tmp.write_text(payload, encoding="utf-8")
    except (OSError, TypeError) as exc:
        log.warning("Não foi possível gravar o índice de cache %s: %s", path, exc)


def _for_update(folder: Path) -> dict[str, dict[str, Any]] | None:
    """O índice para mudar e regravar; None se continua em uso (a mudança é pulada, nunca grava por cima um vazio)."""
    try:
        return _load(folder)[0]
    except IndexBusyError as exc:
        log.warning(
            "Índice de cache em uso em %s; esta atualização fica de fora: %s", folder / INDEX_FILE, exc
        )
        return None


def upsert_node(folder: Path, node_id: str, record: dict[str, Any]) -> None:
    with _LOCK:
        nodes = _for_update(folder)
        if nodes is None:
            return
        nodes[node_id] = record
        save_index(folder, nodes)


def remove_node(folder: Path, node_id: str) -> None:
    with _LOCK:
        path = folder / INDEX_FILE
        if not path.is_file():
            return
        nodes = _for_update(folder)
        if nodes is not None and node_id in nodes:
            del nodes[node_id]
            save_index(folder, nodes)


def prune_nodes(folder: Path, keep: set[str], safe_fn: Any) -> None:
    """Remove do índice e do disco caixas que não existem mais no fluxo."""
    with _LOCK:
        nodes = _for_update(folder)
        removed = [nid for nid in nodes or {} if nid not in keep]
        if nodes is None or not removed:
            return
        for nid in removed:
            del nodes[nid]
            for arrow in folder.glob(f"{safe_fn(nid)}__*.arrow") if folder.is_dir() else []:
                arrow.unlink(missing_ok=True)
        save_index(folder, nodes)


def _collect_disk_groups(
    cache_dir: Path,
) -> tuple[int, dict[tuple[str, str], tuple[float, int, list[Path]]]]:
    """Agrupa os .arrow por (pasta_do_fluxo, prefixo_seguro_do_no) para nunca remover só uma porta."""
    groups: dict[tuple[str, str], tuple[float, int, list[Path]]] = {}
    total = 0
    for wf_dir in cache_dir.iterdir():
        if not wf_dir.is_dir() or wf_dir.name == "_isolada":
            continue
        for arrow in wf_dir.glob("*.arrow"):
            if "__" not in arrow.stem:
                continue
            try:
                st = arrow.stat()
            except OSError:
                continue
            total += st.st_size
            key = (wf_dir.name, arrow.stem.split("__", 1)[0])
            prev_mtime, prev_size, files = groups.get(key, (st.st_mtime, 0, []))
            groups[key] = (min(prev_mtime, st.st_mtime), prev_size + st.st_size, [*files, arrow])
    return total, groups


def _drop_evicted_from_indices(cache_dir: Path, evicted: list[tuple[str, str]]) -> None:
    by_wf: dict[str, set[str]] = {}
    for wf_name, node_safe in evicted:
        by_wf.setdefault(wf_name, set()).add(node_safe)
    for wf_name, dropped_safe in by_wf.items():
        wf_dir = cache_dir / wf_name
        with _LOCK:
            nodes = _for_update(wf_dir)
            if nodes is None:
                continue
            changed = False
            for nid in list(nodes):
                safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in nid)
                if safe_id in dropped_safe:
                    del nodes[nid]
                    changed = True
            if changed:
                save_index(wf_dir, nodes)


def enforce_disk_limit(
    cache_dir: Path,
    disk_limit: int,
    *,
    protect_wf: str = "",
    protect_node: str = "",
    protected_wfs: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[tuple[str, str]], int]:
    """RF-5244: mantém o cache em disco dentro de ``disk_limit``, descartando primeiro outros fluxos e
    execuções anteriores. Nunca apaga caixas de fluxos em ``protected_wfs`` (em execução); devolve
    ``(descartadas, total_restante_bytes)`` para avisar e limpar ao fim da execução."""
    if disk_limit <= 0 or not cache_dir.is_dir():
        return [], 0
    total, groups = _collect_disk_groups(cache_dir)
    if total <= disk_limit:
        return [], total
    evicted: list[tuple[str, str]] = []
    # Outros fluxos primeiro (0) e mais antigos primeiro; caixas do próprio fluxo só depois (1).
    ordered = sorted(groups.items(), key=lambda kv: (1 if kv[0][0] == protect_wf else 0, kv[1][0]))
    for (wf_name, node_safe), (_mtime, size, files) in ordered:
        if total <= disk_limit:
            break
        if wf_name in protected_wfs or (wf_name == protect_wf and node_safe == protect_node):
            continue
        for arrow in files:
            arrow.unlink(missing_ok=True)
        total -= size
        evicted.append((wf_name, node_safe))
    if evicted:
        _drop_evicted_from_indices(cache_dir, evicted)
    return evicted, total
