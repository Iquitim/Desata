"""Fila de execução (spec 052, RF-5201..5204): quem espera vê que está na fila e por quê.

Antes, uma trava muda: um fluxo pesado segurava a execução de qualquer outra aba sem a tela dizer nada. Agora cada
execução pega uma senha; a manual passa na frente da automática (a que roda sozinha ao abrir o fluxo para mostrar o
cache), e entre iguais vale a ordem de chegada. Sair da fila cancela a senha.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from prodata.errors import ProdataError


class LeftQueueError(ProdataError):
    """A pessoa saiu da fila antes da vez."""

    code = "conflict"


@dataclass
class Ticket:
    number: int
    workflow_id: str
    name: str
    manual: bool
    since: float = field(default_factory=time.time)
    left: bool = False


class RunQueue:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._waiting: list[Ticket] = []
        self._running: Ticket | None = None
        self._numbers = itertools.count(1)

    def _insert(self, ticket: Ticket) -> None:
        # Manual na frente de todas as automáticas que esperam; entre iguais, ordem de chegada.
        if ticket.manual:
            at = next((i for i, t in enumerate(self._waiting) if not t.manual), len(self._waiting))
            self._waiting.insert(at, ticket)
        else:
            self._waiting.append(ticket)

    @contextmanager
    def turn(self, workflow_id: str, name: str, *, manual: bool = True) -> Iterator[Ticket]:
        """Espera a vez (sem limite de tempo; quem desiste usa ``leave``) e executa."""
        ticket = Ticket(next(self._numbers), workflow_id, name, manual)
        with self._cond:
            self._insert(ticket)
            while self._running is not None or self._waiting[0] is not ticket:
                if ticket.left:
                    self._waiting.remove(ticket)
                    self._cond.notify_all()
                    raise LeftQueueError(f"{name} saiu da fila antes de começar.")
                self._cond.wait(0.5)
            self._waiting.remove(ticket)
            self._running = ticket
        try:
            yield ticket
        finally:
            with self._cond:
                self._running = None
                self._cond.notify_all()

    def leave(self, workflow_id: str) -> bool:
        """Sair da fila (RF-5201): só quem ainda espera; a que está rodando para pelo Parar."""
        with self._cond:
            mine = [t for t in self._waiting if t.workflow_id == workflow_id and not t.left]
            for t in mine:
                t.left = True
            self._cond.notify_all()
        return bool(mine)

    def status(self, workflow_id: str) -> dict[str, object] | None:
        """Posição na fila e quem está na frente (None: este fluxo não está esperando)."""
        with self._cond:
            for i, t in enumerate(self._waiting):
                if t.workflow_id == workflow_id and not t.left:
                    ahead = self._running or (self._waiting[0] if i else None)
                    return {
                        "position": i + 1,
                        "waiting_for": ahead.name if ahead else None,
                        "since": t.since,
                    }
        return None

    def snapshot(self) -> dict[str, object]:
        """O que roda e o que espera, para o painel de desempenho (RF-5204)."""
        with self._cond:
            running = self._running
            return {
                "running": {"workflow_id": running.workflow_id, "name": running.name, "since": running.since}
                if running
                else None,
                "waiting": [
                    {"workflow_id": t.workflow_id, "name": t.name, "since": t.since, "manual": t.manual}
                    for t in self._waiting
                    if not t.left
                ],
            }
