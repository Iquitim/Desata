"""Progresso de verdade (spec 053, RF-5331..5333): linhas lidas sobre o total, nunca uma animação que finge andar.

No grande volume, cada fonte do plano passa por um contador (``tap``) que só conta as linhas e as devolve como vieram.
A leitura continua lendo só as colunas que o fluxo usa (a projeção passa pelo contador); o filtro fica depois dele,
para o contador ver as linhas lidas, e não só as que passam. O total vem dos metadados (exato) ou da estimativa da
fonte (com "~"); sem total, a contagem aparece sem porcentagem (RF-5333).
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import polars as pl

ETA_AFTER_FRACTION = 0.10  # RF-5331: a estimativa do que falta aparece depois de 10%...
ETA_AFTER_SECONDS = 5.0  # ...e de 5 s
# Só para a conferência de tela (scripts/conferir_tela_097.py): uma pausa por lote, para a barra ficar visível num
# computador rápido, onde milhões de linhas leem em décimos de segundo. Sem a variável, nada muda.
PAUSE_S = float(os.environ.get("PRODATA_CONFERIR_LOTE_MS") or 0) / 1000


@dataclass
class Meter:
    """As linhas que já passaram por uma fonte. ``estimated``: o total é uma estimativa."""

    total: int | None
    estimated: bool = False
    unit: str = "linhas"
    done: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, rows: int) -> None:
        with self._lock:  # o Polars chama de várias threads
            self.done += rows


def tap(lf: pl.LazyFrame, meter: Meter, *, filter_below: bool = False) -> pl.LazyFrame:
    """O plano com o contador logo depois da leitura. ``filter_below``: deixa o filtro descer até a leitura (o
    Parquet pula grupos de linhas por ele); aí o contador vê só as que passam, e o total não vale mais."""

    def count(frame: pl.DataFrame) -> pl.DataFrame:
        meter.add(frame.height)
        if PAUSE_S:
            time.sleep(PAUSE_S)
        return frame

    if filter_below:
        meter.total = None
    # Sem esquema declarado, o Polars sabe que a função não muda as colunas e ajusta o que a projeção tirou (com o
    # esquema completo declarado, as caixas seguintes usavam as posições erradas e o Polars quebrava).
    return lf.map_batches(
        count,
        predicate_pushdown=filter_below,
        projection_pushdown=True,
        slice_pushdown=False,
        streamable=True,
    )


def count_text(n: int) -> str:
    """3200000 -> '3,2 mi'; 85000 -> '85 mil'; 1234 -> '1.234'."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} mi".replace(".", ",")
    if n >= 10_000:
        return f"{round(n / 1000)} mil"
    return f"{n:,}".replace(",", ".")


def _eta_text(seconds: float) -> str:
    if seconds < 60:
        return f"~{max(1, round(seconds))} s"
    if seconds < 3600:
        return f"~{round(seconds / 60)} min"
    return f"~{seconds / 3600:.1f} h".replace(".", ",")


def describe(done: int, total: int | None, unit: str, estimated: bool, elapsed: float) -> dict[str, Any]:
    """O andamento para a tela: feitas, total, fração, segundos que faltam e a frase da barra de status."""
    if not total:
        return {"done": done, "total": None, "unit": unit, "fraction": None, "eta_s": None,
                "text": f"lidas {count_text(done)} {unit}"}  # fmt: skip
    total = max(total, done)
    fraction = done / total
    if estimated:
        fraction = min(fraction, 0.99)  # o total é estimado: 100% só quando acabar de verdade
    eta = None
    if fraction >= ETA_AFTER_FRACTION and elapsed >= ETA_AFTER_SECONDS and fraction < 1:
        eta = elapsed * (1 - fraction) / fraction
    mark = "~" if estimated else ""
    text = f"lendo {count_text(done)} de {mark}{count_text(total)} {unit} ({fraction:.0%})"
    if eta is not None:
        text += f" · faltam {_eta_text(eta)}"
    return {
        "done": done,
        "total": total,
        "unit": unit,
        "fraction": round(fraction, 4),
        "eta_s": eta,
        "text": text,
    }


def snapshot(meters: list[Meter], started: float) -> dict[str, Any] | None:
    """A soma dos contadores do plano que está rodando."""
    if not meters:
        return None
    done = sum(m.done for m in meters)
    totals = [m.total for m in meters]
    total = None if any(t is None for t in totals) else sum(t for t in totals if t is not None)
    unit = meters[0].unit
    return describe(done, total, unit, any(m.estimated for m in meters), time.perf_counter() - started)
