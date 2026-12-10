"""Rodar a caixa Python num processo novo (spec 065, RF-6521..6523).

Um processo por execução: o estado de um script não passa para o outro, e o ambiente é limpo antes do código. O
processo é o mesmo executável do programa (``multiprocessing`` com ``spawn``), com o teto de memória do sistema (Job
Object no Windows) e o prazo vigiado pelo programa. O Parar encerra o processo na hora.
"""

from __future__ import annotations

import contextlib
import io
import json
import multiprocessing as mp
import shutil
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl

from prodata import errors
from prodata.engine import limits

DEFAULT_TIME_S = 600  # 10 minutos, quando nem a caixa nem o fluxo dizem (RF-6522)
START_TIMEOUT_S = 120.0


class PythonBoxError(errors.ProdataError):
    """Erro do código da caixa, com a linha e o rastro para a tela."""

    code = "python_error"

    def __init__(self, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.detail = detail or {}

    def extra_dict(self) -> dict[str, Any]:
        """A linha para marcar no editor e o rastro completo para "Detalhes" (RF-6506)."""
        out: dict[str, Any] = {}
        if self.detail.get("linha"):
            out["python_linha"] = int(self.detail["linha"])
        if self.detail.get("detalhes"):
            out["error_detail"] = str(self.detail["detalhes"])
        return out


class PythonStopped(errors.ProdataError):
    code = "python_stopped"


@dataclass
class Request:
    code: str
    inputs: list[pl.DataFrame] = field(default_factory=list)
    input_names: list[str] = field(default_factory=list)
    outputs: int = 1
    output_names: list[str] = field(default_factory=list)
    pandas: bool = False
    constants: dict[str, Any] = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict)
    per_file: bool = False
    libraries_dir: str = ""


@dataclass
class Answer:
    tables: dict[int, pl.DataFrame]
    notes: list[str]
    messages: list[dict[str, Any]]
    peak_bytes: int = 0


# Erros comuns em português (RF-6506). A mensagem original fica nos detalhes.
_FRIENDLY: dict[str, str] = {
    "ColumnNotFoundError": "Coluna que não existe na tabela",
    "SchemaError": "Tipo de coluna diferente do esperado",
    "InvalidOperationError": "Operação que não vale para o tipo da coluna",
    "ComputeError": "Não deu para calcular",
    "ZeroDivisionError": "Divisão por zero",
    "NameError": "Nome que o código não conhece",
    "AttributeError": "Função ou propriedade que não existe",
    "TypeError": "Tipo errado",
    "ValueError": "Valor que não serve",
    "IndexError": "Posição que não existe na lista",
    "UnicodeDecodeError": "Codificação do texto que não deu para ler",
    "FileNotFoundError": "Arquivo que não existe",
}


def friendly(err: dict[str, Any]) -> str:
    """A frase do erro para a caixa: o que houve, a linha e a mensagem do Python."""
    kind, message, line = err.get("tipo", ""), str(err.get("mensagem", "")), err.get("linha")
    where = f" (linha {line})" if line else ""
    if kind == "SyntaxError":
        return f"Erro de escrita no código{where}: {message}."
    if kind == "ModuleNotFoundError":
        name = err.get("modulo") or message
        return (
            f"A biblioteca {name} não está disponível neste computador{where}. Instale em Arquivo › Python…"
        )
    if kind == "KeyError" and message.startswith(("'", '"')):
        return f"Coluna ou chave que não existe{where}: {message}."
    title = _FRIENDLY.get(kind)
    return f"{title}{where}: {message}" if title else f"{kind}{where}: {message}"


def _messages(folder: Path) -> list[dict[str, Any]]:
    path = folder / "mensagens.txt"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _write_request(folder: Path, req: Request) -> None:
    for i, frame in enumerate(req.inputs, start=1):
        frame.write_ipc(folder / f"in_{i}.arrow")
    body = {
        "codigo": req.code,
        "entradas": len(req.inputs),
        "nomes_entradas": req.input_names,
        "saidas": req.outputs,
        "nomes": req.output_names,
        "formato": "pandas" if req.pandas else "polars",
        "constantes": req.constants,
        "arquivos": req.files,
        "por_arquivo": req.per_file,
        "bibliotecas_pasta": req.libraries_dir,
    }
    (folder / "pedido.json").write_text(json.dumps(body, ensure_ascii=False, default=str), encoding="utf-8")


class _Process:
    """O processo de uma execução: abre, limita a memória, espera o fim, o prazo ou o Parar."""

    def __init__(self, folder: Path, memory_mb: int) -> None:
        from prodata.engine import python_child

        ctx = mp.get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(
            target=python_child.serve, args=(child, str(folder)), daemon=True, name="caixa-python"
        )
        self.proc.start()
        child.close()
        self.job: int | None = None
        self.memory_mb = memory_mb

    def wait_ready(self, cancelled: Callable[[], bool]) -> None:
        started = time.perf_counter()
        while not self.conn.poll(0.05):
            if cancelled():
                raise PythonStopped("Execução interrompida: a caixa foi parada no meio.")
            if not self.proc.is_alive() or time.perf_counter() - started > START_TIMEOUT_S:
                raise PythonBoxError("O processo da caixa Python não conseguiu abrir.")
        if self.conn.recv() != ("pronto",):
            raise PythonBoxError("O processo da caixa Python não conseguiu abrir.")
        if sys.platform == "win32":
            from prodata.documents.worker import (
                _job_with_memory_limit,
                _process_commit,
                _set_job_memory_limit,
            )

            pid = int(self.proc.pid or 0)
            self.job = _job_with_memory_limit(pid, self.memory_mb + 4096)
            _set_job_memory_limit(self.job, _process_commit(pid) + self.memory_mb * 2**20)

    def peak(self) -> int:
        if self.job is None:
            return 0
        from prodata.documents.worker import _job_peak_memory

        return _job_peak_memory(self.job)

    def stop(self) -> None:
        with contextlib.suppress(OSError):
            self.conn.close()
        if self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(timeout=0.5)
            if self.proc.is_alive():
                self.proc.kill()
                self.proc.join(timeout=1)
        if self.job is not None:
            from prodata.documents.worker import _close_job

            _close_job(self.job)
            self.job = None


def _died(proc: _Process, memory_scope: limits.LimitScope) -> errors.ProdataError:
    """O processo acabou sem responder: passou da memória (o pico chegou ao teto) ou quebrou por outro motivo."""
    peak = proc.peak()
    if proc.job is None or peak >= proc.memory_mb * 2**20 * 0.95:
        return limits.memory_error(proc.memory_mb, peak_bytes=peak, scope=memory_scope)
    code = proc.proc.exitcode
    return PythonBoxError(
        f"O processo da caixa Python terminou sem responder (código {code}). Uma biblioteca pode ter quebrado: "
        "veja as Mensagens do script."
    )


def _wait(
    proc: _Process,
    cancelled: Callable[[], bool],
    deadline: float | None,
    time_limit_s: int,
    time_scope: limits.LimitScope,
    memory_scope: limits.LimitScope,
) -> Any:
    from prodata.engine.isolated import _resident

    watch = sys.platform != "win32"
    base = _resident(int(proc.proc.pid or 0)) if watch else 0
    while not proc.conn.poll(0.05):
        if cancelled():
            raise PythonStopped("Execução interrompida: a caixa foi parada no meio.")
        if not proc.proc.is_alive():
            raise _died(proc, memory_scope)
        if watch and _resident(int(proc.proc.pid or 0)) - base > proc.memory_mb * 2**20:
            raise limits.memory_error(proc.memory_mb, scope=memory_scope)
        if deadline is not None and time.perf_counter() >= deadline:
            raise limits.time_error(time_limit_s, scope=time_scope)
    try:
        return proc.conn.recv()
    except EOFError, OSError:
        raise _died(proc, memory_scope) from None


def run(
    req: Request,
    work_dir: Path,
    *,
    memory_mb: int = 0,
    time_limit_s: int = DEFAULT_TIME_S,
    timeout_s: float = 0.0,
    cancelled: Callable[[], bool] | None = None,
    memory_scope: limits.LimitScope = "node",
    time_scope: limits.LimitScope = "node",
) -> Answer:
    """Roda o código e devolve as saídas, as notas e as mensagens. Erro do código → ``PythonBoxError``."""
    from prodata.engine.cache import total_memory

    memory_mb = memory_mb or total_memory() // 2 // 2**20
    cancelled = cancelled or (lambda: False)
    folder = work_dir / "_python" / uuid.uuid4().hex
    folder.mkdir(parents=True, exist_ok=True)
    proc: _Process | None = None
    try:
        _write_request(folder, req)
        proc = _Process(folder, memory_mb)
        proc.wait_ready(cancelled)
        wait_s = timeout_s if timeout_s > 0 else float(time_limit_s)
        deadline = time.perf_counter() + wait_s if wait_s > 0 else None
        proc.conn.send("vai")
        _, answer = _wait(proc, cancelled, deadline, time_limit_s or round(wait_s), time_scope, memory_scope)
        peak = proc.peak()
        messages = _messages(folder)
        if not answer.get("ok"):
            err = dict(answer.get("erro") or {})
            err["mensagens"] = messages
            if (
                err.get("tipo") == "MemoryError"
            ):  # o teto do processo recusou memória: é o limite, não o código
                raise limits.memory_error(memory_mb, peak_bytes=peak, scope=memory_scope)
            raise PythonBoxError(friendly(err), err)
        tables = {
            int(slot): pl.read_ipc(io.BytesIO(Path(path).read_bytes()))
            for slot, path in answer["saidas"].items()
        }
        return Answer(tables, list(answer.get("notas") or []), messages, peak)
    finally:
        if proc is not None:
            proc.stop()
        shutil.rmtree(folder, ignore_errors=True)
