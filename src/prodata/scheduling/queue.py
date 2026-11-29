"""Fila de agendamentos e coordenação tela × agendado (spec 052, RF-5251 e RF-5253).

Dois mecanismos simples, baseados em arquivos locais na pasta de dados:

1. ``ScheduleQueue`` (``<dados>/agendamentos.fila/``): cada execução agendada grava um bilhete com
   carimbo monotônico de chegada e PID; no máximo ``max_concurrent`` (padrão 1, ajustável de 1 a 4)
   rodam ao mesmo tempo, em ordem de chegada. Bilhetes de processos mortos são limpos sozinhos.
2. ``FlowRunLock`` (``<dados>/rodando/<fluxo>.marca``): impede que o mesmo fluxo rode ao mesmo tempo
   na tela e no agendador; quem chega depois espera e recebe o aviso de quem está rodando.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from prodata.nodes.atomic import atomic_path

QUEUE_DIR = "agendamentos.fila"
CONFIG_FILE = "agendamentos_config.json"
RUNNING_DIR = "rodando"
MIN_CONCURRENT = 1
MAX_CONCURRENT = 4
DEFAULT_CONCURRENT = 1

_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]+")


def _safe(value: str) -> str:
    return _SAFE_ID.sub("_", value or "fluxo")[:80] or "fluxo"


def pid_alive(pid: int) -> bool:
    """Confere se o processo ``pid`` ainda está vivo neste computador."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            # ERROR_ACCESS_DENIED (5) significa que o processo existe, só não temos permissão.
            return int(kernel32.GetLastError()) == 5
        try:
            code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


@contextmanager
def _file_lock(lock_path: Path, timeout_s: float = 10.0) -> Iterator[None]:
    """Trava exclusiva breve entre processos (``msvcrt.locking`` no Windows, ``fcntl.flock`` fora)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+b")
    try:
        if fh.tell() == 0:
            fh.write(b"\0")
            fh.flush()
        deadline = time.monotonic() + timeout_s
        locked = False
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)
        try:
            yield
        finally:
            if locked:
                try:
                    if sys.platform == "win32":
                        import msvcrt

                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
    finally:
        fh.close()


def _write_json(path: Path, data: dict[str, Any]) -> None:
    with atomic_path(path) as tmp:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except OSError, ValueError:
        return None


# ------------------------------------------------------------------ concorrência (RF-5251)


def read_max_concurrent(storage_dir: Path) -> int:
    """Máximo de agendamentos ao mesmo tempo neste computador (padrão 1, faixa 1..4)."""
    data = _read_json(storage_dir / CONFIG_FILE)
    if not data:
        return DEFAULT_CONCURRENT
    try:
        val = int(data.get("max_concurrent", DEFAULT_CONCURRENT))
    except TypeError, ValueError:
        return DEFAULT_CONCURRENT
    return max(MIN_CONCURRENT, min(MAX_CONCURRENT, val))


def write_max_concurrent(storage_dir: Path, value: int) -> int:
    clamped = max(MIN_CONCURRENT, min(MAX_CONCURRENT, int(value)))
    _write_json(storage_dir / CONFIG_FILE, {"max_concurrent": clamped})
    return clamped


def format_wait(seconds: float) -> str:
    """Texto de espera na fila para o histórico (RF-5251): 'esperou 12 min na fila'."""
    total = round(max(0.0, seconds))
    if total < 1:
        return ""
    if total < 60:
        return f"esperou {total} s na fila"
    mins, secs = divmod(total, 60)
    if mins < 60:
        return (
            f"esperou {mins} min na fila"
            if secs == 0 or mins >= 5
            else f"esperou {mins} min {secs} s na fila"
        )
    hours, rem = divmod(mins, 60)
    return f"esperou {hours} h na fila" if rem == 0 else f"esperou {hours} h {rem} min na fila"


# ------------------------------------------------------------------ fila de agendamentos (RF-5251)


@dataclass
class QueueTicket:
    path: Path
    lock_path: Path
    wait_seconds: float
    released: bool = False

    def release(self) -> None:
        if self.released:
            return
        self.released = True
        try:
            with _file_lock(self.lock_path, timeout_s=3.0):
                self.path.unlink(missing_ok=True)
        except OSError:
            self.path.unlink(missing_ok=True)


class ScheduleQueue:
    """Fila em disco para execuções agendadas (RF-5251)."""

    def __init__(self, storage_dir: Path) -> None:
        self.storage_dir = storage_dir
        self.folder = storage_dir / QUEUE_DIR
        self.lock_path = self.folder / "coord.lock"

    def _live_tickets(self) -> list[tuple[Path, dict[str, Any]]]:
        if not self.folder.is_dir():
            return []
        live: list[tuple[Path, dict[str, Any]]] = []
        for path in sorted(self.folder.glob("*.ticket.json")):
            data = _read_json(path)
            if not data or not pid_alive(int(data.get("pid") or 0)):
                path.unlink(missing_ok=True)
                continue
            live.append((path, data))
        return live

    def acquire(
        self,
        schedule_id: str,
        workflow_name: str,
        *,
        poll_s: float = 0.15,
        on_wait: Callable[[int], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> QueueTicket | None:
        """Entra na fila por ordem de chegada e espera vaga (``1..4``). Devolve ``None`` se cancelado."""
        self.folder.mkdir(parents=True, exist_ok=True)
        pid = os.getpid()
        token = uuid.uuid4().hex[:8]
        queued_t0 = time.perf_counter()
        queued_at = datetime.now().isoformat(timespec="seconds")
        ticket_name = f"{time.time_ns():020d}_{pid}_{_safe(schedule_id)}_{token}.ticket.json"
        ticket_path = self.folder / ticket_name
        ticket_data: dict[str, Any] = {
            "schedule_id": schedule_id,
            "workflow": workflow_name,
            "pid": pid,
            "token": token,
            "queued_at": queued_at,
            "status": "queued",
        }
        with _file_lock(self.lock_path):
            _write_json(ticket_path, ticket_data)

        notified = False
        try:
            while True:
                if cancel_check is not None and cancel_check():
                    ticket_path.unlink(missing_ok=True)
                    return None
                with _file_lock(self.lock_path):
                    limit = read_max_concurrent(self.storage_dir)
                    live = self._live_tickets()
                    running = [p for p, d in live if d.get("status") == "running"]
                    queued = [p for p, d in live if d.get("status") != "running"]
                    slots = max(0, limit - len(running))
                    if ticket_path in queued[:slots]:
                        ticket_data["status"] = "running"
                        ticket_data["started_at"] = datetime.now().isoformat(timespec="seconds")
                        _write_json(ticket_path, ticket_data)
                        return QueueTicket(ticket_path, self.lock_path, time.perf_counter() - queued_t0)
                    pos = (queued.index(ticket_path) + 1) if ticket_path in queued else len(queued) + 1
                if on_wait is not None and not notified:
                    notified = True
                    on_wait(pos)
                time.sleep(poll_s)
        except BaseException:
            ticket_path.unlink(missing_ok=True)
            raise

    def snapshot(self) -> dict[str, dict[str, Any]]:
        """Situação atual da fila, indexada por ``schedule_id`` (para a tela de Agendamentos)."""
        if not self.folder.is_dir():
            return {}
        try:
            with _file_lock(self.lock_path, timeout_s=2.0):
                live = self._live_tickets()
        except OSError:
            live = []
        out: dict[str, dict[str, Any]] = {}
        pos = 0
        for _path, data in live:
            sid = str(data.get("schedule_id") or "")
            if not sid:
                continue
            if data.get("status") == "running":
                out[sid] = {
                    "state": "running",
                    "position": 0,
                    "queued_at": data.get("queued_at") or "",
                    "started_at": data.get("started_at") or "",
                }
            else:
                pos += 1
                # Se o mesmo agendamento tem um rodando e outro na fila, preserva o rodando ou o primeiro.
                if sid not in out:
                    out[sid] = {
                        "state": "queued",
                        "position": pos,
                        "queued_at": data.get("queued_at") or "",
                    }
        return out


# ------------------------------------------------------------------ marca do mesmo fluxo (RF-5253)


@dataclass
class FlowMark:
    path: Path
    lock_path: Path
    token: str
    wait_seconds: float
    waited_for: dict[str, Any] | None = None
    released: bool = False

    def release(self) -> None:
        if self.released:
            return
        self.released = True
        try:
            with _file_lock(self.lock_path, timeout_s=3.0):
                cur = _read_json(self.path)
                if cur and cur.get("token") == self.token:
                    self.path.unlink(missing_ok=True)
        except OSError:
            pass


class FlowRunLock:
    """Coordena o mesmo fluxo entre a tela aberta e o agendador (RF-5253): ``<dados>/rodando/<fluxo>.marca``."""

    def __init__(self, storage_dir: Path) -> None:
        self.folder = storage_dir / RUNNING_DIR
        self.lock_path = self.folder / "coord.lock"

    def _path(self, workflow_id: str) -> Path:
        return self.folder / f"{_safe(workflow_id)}.marca"

    def holder(self, workflow_id: str) -> dict[str, Any] | None:
        path = self._path(workflow_id)
        data = _read_json(path)
        if not data:
            return None
        if not pid_alive(int(data.get("pid") or 0)):
            path.unlink(missing_ok=True)
            return None
        return data

    def acquire(
        self,
        workflow_id: str,
        workflow_name: str,
        origin: Literal["tela", "agendado"],
        *,
        poll_s: float = 0.15,
        on_wait: Callable[[dict[str, Any]], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> FlowMark | None:
        """Grava ``<fluxo>.marca``; se outra execução do mesmo fluxo está ativa, espera terminar."""
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(workflow_id)
        token = uuid.uuid4().hex
        started_wait = time.perf_counter()
        waited_for: dict[str, Any] | None = None
        notified = False
        while True:
            if cancel_check is not None and cancel_check():
                return None
            with _file_lock(self.lock_path):
                cur = _read_json(path)
                busy = bool(cur and pid_alive(int(cur.get("pid") or 0)))
                if not busy:
                    _write_json(
                        path,
                        {
                            "workflow_id": workflow_id,
                            "workflow_name": workflow_name,
                            "origin": origin,
                            "pid": os.getpid(),
                            "token": token,
                            "started_at": datetime.now().isoformat(timespec="seconds"),
                        },
                    )
                    return FlowMark(
                        path=path,
                        lock_path=self.lock_path,
                        token=token,
                        wait_seconds=time.perf_counter() - started_wait if waited_for else 0.0,
                        waited_for=waited_for,
                    )
                waited_for = cur
            if on_wait is not None and not notified and waited_for is not None:
                notified = True
                on_wait(waited_for)
            time.sleep(poll_s)


@contextmanager
def hold_flow_mark(
    storage_dir: Path | None,
    workflow: Any,
    progress: dict[str, Any],
) -> Iterator[None]:
    """Na tela: coordena com execução agendada do mesmo fluxo (RF-5253)."""
    progress["queued"] = False
    if storage_dir is None or progress.get("external_lock_held"):
        yield
        return

    def _on_wait(holder: dict[str, Any]) -> None:
        origin = holder.get("origin")
        who = "execução agendada deste fluxo" if origin == "agendado" else "outra execução deste fluxo"
        progress["waiting_external"] = who
        progress["detail"] = f"Esperando a {who} terminar…"

    mark = FlowRunLock(storage_dir).acquire(
        workflow.id,
        workflow.name,
        "tela",
        on_wait=_on_wait,
        cancel_check=lambda: bool(progress.get("cancel")),
    )
    progress["waiting_external"] = None
    progress["detail"] = None
    try:
        yield
    finally:
        if mark is not None:
            mark.release()
