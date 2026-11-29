"""Vigia de tempo máximo para execuções agendadas (spec 052, RF-5255).

Numa execução agendada, uma caixa travada no processo principal (por exemplo, um SQL que demora minutos)
não devolve o controle para o Python conferir o relógio. O vigia corre numa thread daemon separada:
quando vence o tempo máximo do fluxo, ele grava o motivo no histórico, limpa as marcas de fila/execução
e encerra o processo com código de erro. Na tela aberta este vigia não é usado.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable


class ScheduleWatchdog:
    """Dispara ``on_timeout`` e encerra o processo se ``disarm()`` não for chamado dentro de ``limit_seconds``."""

    def __init__(
        self,
        limit_seconds: float,
        on_timeout: Callable[[], None],
        *,
        exit_fn: Callable[[int], None] | None = None,
        exit_code: int = 1,
    ) -> None:
        self.limit_seconds = float(limit_seconds)
        self._on_timeout = on_timeout
        self._exit_fn: Callable[[int], None] = exit_fn or os._exit
        self._exit_code = exit_code
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._fired = False
        self._disarmed = False
        self._thread: threading.Thread | None = None

    def start(self) -> ScheduleWatchdog:
        if self.limit_seconds <= 0:
            return self
        self._thread = threading.Thread(target=self._watch, name="prodata-schedule-watchdog", daemon=True)
        self._thread.start()
        return self

    def _watch(self) -> None:
        if self._done.wait(timeout=self.limit_seconds):
            return
        with self._lock:
            if self._disarmed:
                return
            self._fired = True
        try:
            self._on_timeout()
        finally:
            self._exit_fn(self._exit_code)

    def disarm(self) -> bool:
        """Cancela o vigia. Devolve ``False`` se o prazo já venceu e o vigia assumiu o encerramento."""
        with self._lock:
            if self._fired:
                return False
            self._disarmed = True
        self._done.set()
        return True
