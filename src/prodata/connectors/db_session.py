"""Trava nativa contra sobrecarga (spec 070, seção D): o que uma leitura de banco precisa saber da execução.

- **Fila por banco** (RF-7033): no máximo N consultas ao mesmo tempo na mesma conexão; as outras esperam a vez, e o
  andamento da caixa diz isso.
- **Parar cancela no servidor** (RF-7034): cada leitura em curso registra como se cancela; o Parar da execução chama
  todas as do fluxo.

A execução se apresenta por um ``ContextVar`` posto quando a caixa recebe o contexto (``node_context.build``): a caixa
roda na mesma thread, e os conectores não precisam conhecer o motor. Fora de uma execução (a prévia da tela), vale um
contexto vazio: a fila continua valendo, e não há o que parar.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from prodata.errors import InvalidInputError

log = logging.getLogger(__name__)
DEFAULT_PARALLEL = 2
WAIT_STEP_S = 0.25


class StoppedError(InvalidInputError):
    """A execução foi parada enquanto a consulta esperava a vez ou rodava no banco."""

    def __init__(self, name: str) -> None:
        super().__init__(f"{name}: execução parada. A consulta foi cancelada no banco.")


@dataclass
class Run:
    workflow_id: str = ""
    report: Callable[[str], None] = field(default=lambda _text: None)
    cancelled: Callable[[], bool] = field(default=lambda: False)


CURRENT: ContextVar[Run] = ContextVar("prodata_db_run", default=Run())  # noqa: B039 - o padrão é imutável na prática

_lock = threading.Lock()
_slots: dict[str, threading.BoundedSemaphore] = {}
_active: dict[str, list[Callable[[], None]]] = defaultdict(list)


def enter(run: Run) -> None:
    """A caixa que vai rodar nesta thread. Vale até a próxima caixa da mesma thread se apresentar."""
    CURRENT.set(run)


def _semaphore(key: str, limit: int) -> threading.BoundedSemaphore:
    """Um semáforo por conexão e por tamanho da fila: mudar o tamanho vale para as próximas leituras."""
    with _lock:
        name = f"{key}|{limit}"
        if name not in _slots:
            _slots[name] = threading.BoundedSemaphore(max(1, limit))
        return _slots[name]


@contextmanager
def slot(key: str, name: str, limit: int = DEFAULT_PARALLEL) -> Generator[None]:
    """Espera a vez na fila da conexão ``key`` (RF-7033). Parar durante a espera desiste sem ir ao banco."""
    run = CURRENT.get()
    if run.cancelled():
        raise StoppedError(name)
    sem = _semaphore(key, limit)
    if not sem.acquire(blocking=False):
        many = "1 consulta" if limit == 1 else f"{limit} consultas"
        run.report(f"Esperando a vez no banco {name} (até {many} ao mesmo tempo)")
        while not sem.acquire(timeout=WAIT_STEP_S):
            if run.cancelled():
                raise StoppedError(name)
        if run.cancelled():  # a vez chegou junto com o Parar: devolve sem ir ao banco
            sem.release()
            raise StoppedError(name)
        run.report(f"Lendo de {name}")
    try:
        yield
    finally:
        sem.release()


@contextmanager
def cancellable(name: str, cancel: Callable[[], None]) -> Generator[None]:
    """A leitura em curso, com o jeito de cancelá-la no servidor (RF-7034). Se Parar chegou, a leitura falha."""
    run = CURRENT.get()
    if run.cancelled():
        raise StoppedError(name)
    with _lock:
        _active[run.workflow_id].append(cancel)
    try:
        yield
    except Exception:
        if run.cancelled():  # o erro veio do cancelamento: a mensagem certa é a de parada
            raise StoppedError(name) from None
        raise
    finally:
        with _lock:
            items = _active.get(run.workflow_id, [])
            if cancel in items:
                items.remove(cancel)
            if not items:
                _active.pop(run.workflow_id, None)


def cancel(workflow_id: str) -> int:
    """Cancela no banco as leituras em curso do fluxo. Cada cancelamento roda à parte: o Parar responde na hora."""
    with _lock:
        pending = list(_active.get(workflow_id, []))
    for item in pending:
        threading.Thread(target=_safe, args=(item,), name="prodata-cancelar-consulta", daemon=True).start()
    return len(pending)


def running(workflow_id: str) -> int:
    with _lock:
        return len(_active.get(workflow_id, []))


def _safe(item: Callable[[], None]) -> None:
    try:
        item()
    except Exception:  # o driver pode recusar; a consulta para pelo tempo máximo
        log.info("O banco não aceitou o cancelamento da consulta", exc_info=True)
