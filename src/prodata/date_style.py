"""As datas no modelo escolhido na tela (spec 072, RF-7204): Brasil (31/12/2026 14:30) ou Estados Unidos
(12/31/2026 2:30 PM), para os textos com data que o servidor monta (a próxima execução do agendamento, os avisos do
catálogo, a regra dos feriados).

A tela manda a escolha em cada pedido, no cabeçalho ``X-Prodata-Datas``; um middleware a põe num ``ContextVar`` que
vale até o fim do pedido. Fora de um pedido (agendamento, linha de comando), vale o modelo brasileiro.
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import date, datetime, time

HEADER = "X-Prodata-Datas"
STYLE: ContextVar[str] = ContextVar("prodata_datas", default="br")


def use(value: str | None) -> None:
    STYLE.set("us" if value == "us" else "br")


def day(d: date, year: bool = True) -> str:
    """31/12/2026 ou 12/31/2026; ``year=False``: 31/12 ou 12/31."""
    head = f"{d.month:02d}/{d.day:02d}" if STYLE.get() == "us" else f"{d.day:02d}/{d.month:02d}"
    return f"{head}/{d.year}" if year else head


def clock(t: datetime | time) -> str:
    """14:30 ou 2:30 PM."""
    if STYLE.get() != "us":
        return f"{t.hour:02d}:{t.minute:02d}"
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"
