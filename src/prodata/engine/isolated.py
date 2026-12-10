"""Caixa isolada (spec 052, RF-5211..5215, RF-5221): uma caixa pesada roda num processo separado.

Por quê: dentro do processo do programa, uma caixa não pode ser interrompida no meio nem limitada na memória, e o pico
dela se mistura com o resto. Num processo separado, Parar encerra o processo na hora, o teto de memória é do sistema
(Job Object no Windows, ``RLIMIT_AS`` fora dele) e o pico medido é só dela.

As entradas vão por arquivos Arrow numa pasta temporária do cache e o resultado volta do mesmo jeito. O processo fica
pronto depois da primeira caixa (aquecido), para as seguintes não pagarem a abertura. O filho só recebe a ferramenta,
a configuração já resolvida e as tabelas: nada de cofre de segredos, conexões ou APIs (RF-5212).
"""

from __future__ import annotations

import io
import multiprocessing as mp
import os
import shutil
import sys
import threading
import time
import uuid
from collections.abc import Callable
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

import polars as pl

from prodata import errors
from prodata.engine import limits

# Pesadas (RF-5211): as que podem demorar muito e usar várias vezes a memória das entradas.
HEAVY = frozenset({
    "transform.join", "transform.summarize", "prep.sort", "transform.sql_query", "prep.unique",
    "transform.fuzzy_match", "prep.multirow", "transform.transpose",
})  # fmt: skip
SLOW_MS = 10_000  # pesada que levou mais de 10 s na execução anterior: poder parar no meio vale a pena
HEAVY_FACTOR, OTHER_FACTOR = 3, 2  # memória estimada: 3× as entradas nas pesadas, 2× nas demais
FREE_SHARE = 0.5  # isola quando a estimativa passa da metade da memória livre do computador


# Ferramentas que guardam estado no programa, controlam o fluxo ou acessam lojas/cofre: nunca isolam (RF-5211).
NON_ISOLATABLE = frozenset(
    {
        "control.compare_runs",
        "flow.loop_start",
        "flow.loop_end",
        "flow.subflow",
        "flow.input",
        "flow.output",
        "io.api_loop",
    }
)


def can_isolate(spec: Any) -> bool:
    """Diz se o tipo de caixa pode rodar num processo separado (RF-5211).

    Ficam sempre no processo principal: caixas sem entrada de dados, com efeito colateral (Output Data),
    só sob pedido, que recebem ou produzem modelos de ML, ou que mantêm estado/controle no programa
    (Compare Runs, laços, subfluxos, API em laço).
    """
    return not (
        spec.type in NON_ISOLATABLE
        or spec.side_effect
        or spec.only_on_request
        or not any(p.kind == "data" for p in spec.inputs)
        or any(p.kind == "model" for p in (*spec.inputs, *spec.outputs))
    )


def _in_duckdb(runner: Any, workflow: Any, node: Any, spec: Any, cfg: Any, ctx: Any) -> Any:
    """Join, Summarize, Sort e Unique grandes no DuckDB, com transbordo (spec 054, RF-5421); ``None``: no Polars."""
    from prodata.engine import duck
    from prodata.nodes import memory_guard

    budget = memory_guard.budget(runner.cache)
    if not duck.wanted(node.type, ctx.inputs, workflow.execution.profile, budget):
        return None
    limit_mb, _ = limits.node_memory_limit(workflow, cfg)
    temp = Path(runner.storage_dir or runner.cache.cache_dir.parent) / "duckdb_tmp"
    return duck.run(node.type, ctx, cfg, spec.run, temp, limit_mb or budget // 2**20)


def free_memory() -> int:
    """Memória ainda livre no computador (total menos o que o programa ocupa), em bytes."""
    from prodata.engine.cache import total_memory
    from prodata.engine.metrics import process_memory

    return max(0, total_memory() - process_memory())


def should_isolate(
    node_type: str,
    spec: Any,
    inputs: dict[str, pl.DataFrame],
    has_models: bool,
    force: bool = False,
    last_ms: float = 0.0,
    free_bytes: int | None = None,
    *,
    has_node_limit: bool = False,
) -> bool:
    """RF-5211: isola só quando há ganho — marcada, limite próprio na caixa, pesada e demorada, ou memória arriscada.
    Caixa que guarda estado no programa, mexe fora dele ou não tem entrada fica sempre no processo principal."""
    if has_models or not inputs or not can_isolate(spec):
        return False
    if force or has_node_limit or (node_type in HEAVY and last_ms > SLOW_MS):
        return True
    size = sum(int(df.estimated_size()) for df in inputs.values())
    need = size * (HEAVY_FACTOR if node_type in HEAVY else OTHER_FACTOR)
    free = free_memory() if free_bytes is None else free_bytes
    return need > FREE_SHARE * free


class IsolatedError(errors.ProdataError):
    """Falha que não é da caixa: o processo caiu, passou da memória ou foi parado."""


# As bibliotecas de álgebra linear reservam memória para cada núcleo ao carregar (no computador de referência, 565 MB
# comprometidos contra 84 MB com uma thread). As caixas que isolam usam Polars e DuckDB, que não dependem delas.
_ONE_THREAD = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def _resident(pid: int) -> int:
    """Fora do Windows: memória residente (``VmRSS``) de outro processo, em bytes; 0 se o sistema não disser.

    Os limites do próprio sistema (``RLIMIT_AS``, ``RLIMIT_DATA``) contam memória reservada e não usada: cada
    biblioteca carregada e a pilha e as áreas de cada thread do Polars. Com 16 núcleos, uma caixa de 2 linhas já
    passaria de 100 MB. Por isso o programa vigia o que o processo usa de fato e o encerra ao passar do teto.
    """
    try:
        for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except OSError, ValueError, IndexError:
        pass
    return 0


def _warm_up() -> None:
    """Carrega antes do "pronto" o que a primeira caixa carregaria: o DuckDB lendo uma tabela do Polars puxa as
    bibliotecas do Arrow. Assim elas entram na base do processo, não na conta da caixa (e a 1ª caixa fica mais rápida).
    """
    from prodata.engine import sandbox

    with sandbox.sandboxed_connection() as con:  # o mesmo caminho do SQL (DuckDB) e das caixas que o usam
        con.register("input_1", pl.DataFrame({"a": [1, 2]}))
        con.sql("SELECT a, SUM(a) OVER () AS s FROM input_1 ORDER BY a").pl()


def _serve(conn: Connection, data_root: str, exports: str) -> None:
    """Laço do processo filho: avisa "pronto" depois de carregar tudo; então (tipo, configuração, entradas, pasta,
    ids) → ("ok", saídas, extra, pico, subida) ou ("erro", …). O teto de memória é aplicado de fora, pelo programa."""
    for var in _ONE_THREAD:
        os.environ.setdefault(var, "1")
    from prodata.engine.metrics import MemorySampler
    from prodata.ingestion import DatasetStore
    from prodata.nodes import REGISTRY
    from prodata.nodes.base import NodeContext

    datasets = DatasetStore(Path(data_root), max_bytes=0)
    sampler = MemorySampler()
    _warm_up()
    # O programa mede a memória do processo depois daqui: é a base do teto de cada caixa.
    conn.send(("pronto",))
    while True:
        try:
            node_type, config, inputs, folder, ids = conn.recv()
        except EOFError, OSError:
            return
        try:
            spec = REGISTRY[node_type]
            cfg = spec.config.model_validate(config)
            tables = {port: pl.read_ipc(io.BytesIO(Path(path).read_bytes())) for port, path in inputs.items()}
            labels = ids[2] if len(ids) > 2 else {}  # nome das caixas ligadas (spec 060)
            ctx = NodeContext(
                tables, {}, datasets, Path(exports), workflow_id=ids[0], node_id=ids[1], input_labels=labels
            )
            sampler.start()
            output = spec.run(ctx, cfg)
            reading = sampler.stop()
            out = {}
            for port, df in output.tables.items():
                path = Path(folder) / f"out_{port}.arrow"
                df.write_ipc(path)
                out[port] = str(path)
            conn.send(("ok", out, output.extra, reading.peak_bytes, reading.peak_delta))
        except MemoryError:
            reading = sampler.stop()
            conn.send(("erro", "MemoryLimit", str(reading.peak_delta)))
        except (
            Exception
        ) as exc:  # o tipo e a mensagem voltam para o programa traduzir como faria no processo principal
            reading = sampler.stop()
            low = str(exc).lower()
            if "out of memory" in low or "memory" in type(exc).__name__.lower():
                conn.send(("erro", "MemoryLimit", str(reading.peak_delta)))
            else:
                conn.send(("erro", type(exc).__name__, str(exc)))


def _rebuild(kind: str, message: str) -> BaseException:
    """A exceção do filho, recriada no programa para o erro sair em português igual (constituição V)."""
    for module in (errors, pl.exceptions):
        cls = getattr(module, kind, None)
        if isinstance(cls, type) and issubclass(cls, Exception):
            try:
                return cls(message)
            except TypeError:
                break
    if kind in ("ValueError", "KeyError"):
        return {"ValueError": ValueError, "KeyError": KeyError}[kind](message)
    if kind == "MemoryError":
        return IsolatedError(f"A caixa passou do limite de memória do processo separado: {message}.")
    return RuntimeError(message)


START_TIMEOUT_S = 120.0  # abrir o processo (Python, Polars, DuckDB): segundos num computador carregado


def _box_peak(used: int, limit_mb: int) -> int:
    """Pico da caixa para a mensagem de limite: só quando chegou ao limite (uma reserva grande recusada antes disso
    não diz quanto a caixa precisaria; a mensagem fica só com o limite, sem um pico menor que ele)."""
    return used if used >= limit_mb * 2**20 else 0


class IsolatedWorker:
    """O processo das caixas isoladas. Um pedido por vez; Parar (``abort``) encerra o processo na hora."""

    def __init__(self, cache_dir: Path, data_root: Path, exports: Path, memory_mb: int = 0) -> None:
        from prodata.engine.cache import total_memory

        self.cache_dir, self.data_root, self.exports = cache_dir, data_root, exports
        self.memory_mb = memory_mb or total_memory() // 2 // 2**20  # 1/2 da RAM (RF-5213, RF-5233)
        self._lock = threading.Lock()
        self._proc: Any = None
        self._conn: Any = None
        self._job: int | None = None
        self._aborted = False
        self._busy = False  # uma caixa isolada em curso (desde antes de o processo abrir)
        self._workflow_id: str | None = None

    def _start(self) -> None:
        """Abre o processo e espera ele carregar tudo. Enquanto abre, o teto é o padrão (1/2 da RAM); o de cada caixa
        é ajustado em ``_limit_for_box``, já com o processo carregado."""
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(
            target=_serve,
            args=(child, str(self.data_root), str(self.exports)),
            daemon=True,
            name="caixa-isolada",
        )
        proc.start()
        child.close()
        self._proc, self._conn = proc, parent
        if sys.platform == "win32":
            from prodata.documents.worker import _job_with_memory_limit

            try:
                self._job = _job_with_memory_limit(int(proc.pid or 0), self.memory_mb)
            except OSError:
                self._stop()
                if self._aborted:  # o Parar encerrou o processo antes de ele entrar no limite de memória
                    raise IsolatedError("Execução interrompida: a caixa foi parada no meio.") from None
                raise IsolatedError("Não foi possível limitar a memória do processo separado.") from None
        started = time.perf_counter()
        hello: Any = None
        while not parent.poll(0.05):  # "pronto": com o computador carregado, abrir pode levar alguns segundos
            if self._aborted or not proc.is_alive() or time.perf_counter() - started > START_TIMEOUT_S:
                break
        else:
            try:
                hello = parent.recv()
            except EOFError, OSError:
                hello = None  # o processo terminou enquanto abria (o Parar encerra assim)
        if hello != ("pronto",):
            self._check_aborted()  # o Parar chegou enquanto o processo abria: é parada, não falha
            self._stop()
            raise IsolatedError("O processo separado da caixa não conseguiu abrir.")

    def _limit_for_box(self, limit_mb: int) -> int:
        """RF-5213: o limite vale para o que a caixa usar. O teto do processo passa a ser o que ele já ocupa (Python e
        bibliotecas carregados, sobras da caixa anterior) mais o limite. Devolve essa base, em bytes."""
        if self._proc is None:
            return 0
        if (
            sys.platform != "win32"
        ):  # o teto é vigiado pelo programa enquanto a caixa roda (a cada 0,05 s, em ``run``)
            return _resident(int(self._proc.pid or 0))
        if self._job is None:
            return 0
        from prodata.documents.worker import _process_commit, _set_job_memory_limit

        base = _process_commit(int(self._proc.pid or 0))
        _set_job_memory_limit(self._job, base + limit_mb * 2**20)
        return base

    def _stop(self) -> None:
        if self._conn is not None:
            self._conn.close()
        if self._proc is not None and self._proc.is_alive():
            self._proc.terminate()
            self._proc.join(timeout=0.5)
            if self._proc.is_alive():
                self._proc.kill()
                self._proc.join(timeout=1)
        if self._job is not None:
            from prodata.documents.worker import _close_job

            _close_job(self._job)
        self._proc, self._conn, self._job = None, None, None

    def abort(self, workflow_id: str | None = None) -> bool:
        """Parar (RF-5221): encerra o processo da caixa em curso. Vale também enquanto o processo ainda abre: a caixa
        não começa depois de um Parar. Devolve se havia uma caixa isolada em curso."""
        if not self._busy:
            return False
        if workflow_id is not None and self._workflow_id != workflow_id:
            return False
        self._aborted = True
        proc = self._proc
        if proc is not None and proc.is_alive():
            proc.terminate()
        return True

    def _check_aborted(self) -> None:
        if self._aborted:
            self._stop()
            raise IsolatedError("Execução interrompida: a caixa foi parada no meio.")

    def _job_peak(self) -> int:
        if self._job is None:
            return 0
        from prodata.documents.worker import _job_peak_memory

        return _job_peak_memory(self._job)

    def run(
        self,
        node_type: str,
        config: dict[str, Any],
        inputs: dict[str, pl.DataFrame],
        ids: tuple[Any, ...],
        memory_mb: int = 0,
        ready: dict[str, Path] | None = None,
        cancelled: Callable[[], bool] | None = None,
        *,
        memory_scope: limits.LimitScope = "workflow",
        timeout_s: float = 0.0,
        time_limit_s: int = 0,
        time_scope: limits.LimitScope = "node",
    ) -> tuple[dict[str, pl.DataFrame], dict[str, Any], int, int]:
        """Roda a caixa no processo separado. Devolve (saídas, extra, pico absoluto, subida do pico)."""
        limit = memory_mb or self.memory_mb
        deadline = (time.perf_counter() + timeout_s) if timeout_s > 0 else None
        folder = self.cache_dir / "_isolada" / uuid.uuid4().hex
        folder.mkdir(parents=True, exist_ok=True)
        self._workflow_id = ids[0]
        self._aborted = False  # antes de "ocupado": um Parar que chegue logo depois não é apagado
        self._busy = True
        try:
            if cancelled and cancelled():
                self._aborted = True
                self._check_aborted()
            paths = {}
            for port, df in inputs.items():
                self._check_aborted()
                if ready and port in ready and ready[port].is_file():
                    paths[port] = str(ready[port])  # já está no disco, gravado pelo cache: não grava de novo
                    continue
                path = folder / f"in_{port}.arrow"
                df.write_ipc(path)
                paths[port] = str(path)
            with self._lock:
                self._check_aborted()
                if self._proc is None or not self._proc.is_alive():
                    self._stop()
                    self._start()
                self._check_aborted()  # Parar chegou enquanto o processo abria
                assert self._conn is not None
                base = self._limit_for_box(limit)
                peak_before = self._job_peak()
                watch = sys.platform != "win32" and base > 0  # fora do Windows, o programa vigia a memória
                try:
                    self._conn.send((node_type, config, paths, str(folder), ids))
                    # Pergunta a cada 0,05 s em vez de esperar sem prazo: no Windows, a espera não percebe que o
                    # processo foi encerrado pelo Parar e ficaria parada para sempre.
                    while not self._conn.poll(0.05):
                        if cancelled and cancelled():
                            self._aborted = True
                        if self._aborted or self._proc is None or not self._proc.is_alive():
                            raise EOFError
                        used = _resident(int(self._proc.pid or 0)) - base if watch else 0
                        if used > limit * 2**20:
                            self._stop()
                            raise limits.memory_error(limit, peak_bytes=used, scope=memory_scope)
                        if deadline is not None and time.perf_counter() >= deadline:
                            self._stop()
                            raise limits.time_error(
                                time_limit_s or max(1, round(timeout_s)), scope=time_scope
                            )
                    answer = self._conn.recv()
                    if self._aborted or (cancelled and cancelled()):
                        self._aborted = True
                        self._check_aborted()
                except EOFError, BrokenPipeError, ConnectionResetError, OSError:
                    peak_after = self._job_peak()
                    aborted = self._aborted
                    self._stop()
                    if aborted:
                        raise IsolatedError("Execução interrompida: a caixa foi parada no meio.") from None
                    # O pico do processo só conta se subiu nesta caixa; o que mostra é o consumo dela.
                    used = peak_after - base if base and peak_after > peak_before else 0
                    raise limits.memory_error(
                        limit, peak_bytes=_box_peak(used, limit), scope=memory_scope
                    ) from None
            if answer[0] != "ok":
                if answer[1] == "MemoryLimit":
                    used = int(answer[2] or 0)
                    raise limits.memory_error(limit, peak_bytes=_box_peak(used, limit), scope=memory_scope)
                raise _rebuild(answer[1], answer[2])
            # Sem mapear o arquivo: no Windows, um arquivo mapeado não deixaria apagar a pasta temporária.
            tables = {
                port: pl.read_ipc(io.BytesIO(Path(path).read_bytes())) for port, path in answer[1].items()
            }
            return tables, dict(answer[2] or {}), int(answer[3]), int(answer[4])
        finally:
            self._busy = False
            self._workflow_id = None
            shutil.rmtree(folder, ignore_errors=True)

    def close(self) -> None:
        """Fecha o processo. Nunca espera para sempre: se a caixa não solta a vez em 5 s, o processo é encerrado."""
        got = self._lock.acquire(timeout=5)
        try:
            if not got:
                self._aborted = True
                proc = self._proc
                if proc is not None and proc.is_alive():
                    proc.terminate()
                return
            self._stop()
        finally:
            if got:
                self._lock.release()


def worker_of(runner: Any) -> IsolatedWorker:
    """O processo das caixas isoladas deste executor (criado na primeira caixa que isola)."""
    if getattr(runner, "_isolated", None) is None:
        runner._isolated = IsolatedWorker(runner.cache.cache_dir, runner.datasets.root, runner.exports_dir)
    worker: IsolatedWorker = runner._isolated
    return worker


def abort(runner: Any, workflow_id: str | None = None) -> bool:
    """Parar: encerra a caixa isolada em curso, se houver (e se pertencer ao fluxo pedido)."""
    worker = getattr(runner, "_isolated", None)
    return bool(worker and worker.abort(workflow_id))


def _cached_inputs(runner: Any, workflow: Any, node: Any) -> dict[str, Path]:
    """Porta de entrada → o Arrow que o cache gravou para a saída ligada nela (RF-5212)."""
    from prodata.engine.cache import _safe

    folder = runner.cache.cache_dir / _safe(workflow.id)
    return {
        e.target_handle: folder / f"{_safe(e.source)}__{_safe(e.source_handle)}.arrow"
        for e in workflow.edges
        if e.target == node.id
    }


def run_node(
    runner: Any,
    workflow: Any,
    node: Any,
    spec: Any,
    cfg: Any,
    ctx: Any,
    progress: dict[str, Any] | None = None,
    *,
    flow_started: float = 0.0,
    default_time_limit_s: int = 0,
) -> Any:
    """Roda a caixa no processo principal ou, quando há ganho (RF-5211), no processo separado."""
    from prodata.nodes.base import NodeOutput

    if node.type == "code.python":  # sempre num processo novo, nunca no do programa (spec 065, RF-6521)
        from prodata.nodes import python_box

        return python_box.run_in_process(
            runner, workflow, node, cfg, ctx, progress, flow_started, default_time_limit_s
        )
    before = runner.cache.get(workflow.id, node.id)  # o tempo da execução anterior desta caixa
    force = bool(getattr(cfg, "isolate", False))
    has_node_limit = bool(getattr(cfg, "limit_seconds", 0) or getattr(cfg, "limit_memory_mb", 0))
    last = before.elapsed_ms if before else 0.0
    if not should_isolate(
        node.type, spec, ctx.inputs, bool(ctx.models), force, last, has_node_limit=has_node_limit
    ):
        return _in_duckdb(runner, workflow, node, spec, cfg, ctx) or spec.run(ctx, cfg)
    if progress is not None:
        progress["interruptible"] = True
    ready = None if ctx.injected else _cached_inputs(runner, workflow, node)
    cancelled = (lambda: bool(progress.get("cancel"))) if progress is not None else None
    mem_mb, mem_scope = limits.node_memory_limit(workflow, cfg)
    timeout_s, time_limit_s, time_scope = limits.node_time_limit(
        workflow, cfg, flow_started or time.perf_counter(), default_time_limit_s
    )
    tables, extra, peak, delta = worker_of(runner).run(
        node.type,
        dict(node.config),
        ctx.inputs,
        (ctx.workflow_id, node.id, dict(ctx.input_labels)),
        memory_mb=mem_mb,
        ready=ready,
        cancelled=cancelled,
        memory_scope=mem_scope,
        timeout_s=timeout_s,
        time_limit_s=time_limit_s,
        time_scope=time_scope,
    )
    return NodeOutput(tables=tables, extra={**extra, "isolada": {"pico": peak, "subida": delta}})
