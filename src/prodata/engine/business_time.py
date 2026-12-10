"""Expediente, dias úteis e tempo útil (spec 062, RF-6244, RF-6245 e RF-6249).

O tempo útil entre duas datas e horas soma, dia a dia, só o que caiu dentro do expediente daquele dia da semana, menos
o almoço, pulando feriados e dias sem expediente. Fim antes do início dá o mesmo tempo, negativo. Os feriados são os do
programa (spec 049), com as edições da pessoa ou da equipe.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from prodata.catalog import holidays as catalog_holidays

DAY_SECONDS = 86_400
CLOCK = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
WEEKDAYS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


@dataclass(frozen=True)
class Shift:
    """O expediente de um dia da semana, em segundos desde a meia-noite (almoço 0–0: sem almoço)."""

    on: bool
    start: int
    end: int
    lunch_start: int = 0
    lunch_end: int = 0


def clock_seconds(text: str) -> int:
    """ "08:30" → 30600, para o expediente e as faixas (só horas e minutos, de 00:00 a 23:59)."""
    match = CLOCK.match(text.strip())
    if not match:
        raise ValueError(f"Hora '{text}' inválida: escreva como 08:00.")
    return int(match[1]) * 3600 + int(match[2]) * 60


def edits_for(team: Any, root: Path | None) -> Any:
    """As edições de feriados que valem: as da equipe num fluxo do espaço, senão as da pessoa (como os Dados públicos)."""
    if team is not None:
        return team
    return catalog_holidays.load_edits(root) if root is not None else None


def holiday_dates(first_year: int, last_year: int, place: str, edits: Any = None) -> list[date]:
    """Os feriados (e pontos facultativos, como nos dias úteis do programa) que valem no lugar, nesses anos."""
    table = catalog_holidays.table(first_year, last_year, place, edits=edits)
    return sorted(set(table["data"].to_list()))


def year_span(frame: pl.LazyFrame, columns: Iterable[str]) -> tuple[int, int] | None:
    """Os anos que as colunas cobrem (com um a mais nas pontas, para somar dias úteis além da data)."""
    exprs = [pl.col(c).dt.year().min().alias(f"a{i}") for i, c in enumerate(columns)]
    exprs += [pl.col(c).dt.year().max().alias(f"b{i}") for i, c in enumerate(columns)]
    row = frame.select(exprs).collect().row(0)
    years = [y for y in row if y is not None]
    return (min(years) - 1, max(years) + 1) if years else None


def _of_day(stamp: pl.Expr) -> pl.Expr:
    """Segundos desde a meia-noite (com fração)."""
    return (stamp - stamp.dt.truncate("1d")).dt.total_microseconds() / 1_000_000


def _overlap(a: pl.Expr, b: pl.Expr, c: int | pl.Expr, d: int | pl.Expr) -> pl.Expr:
    return pl.max_horizontal(pl.min_horizontal(b, d) - pl.max_horizontal(a, c), pl.lit(0.0))


def _by_weekday(schedule: Sequence[Shift], weekday: pl.Expr, pick: str) -> pl.Expr:
    """O campo do expediente para o dia da semana (1 = segunda, como o Polars)."""
    values = {i + 1: float(getattr(s, pick)) if s.on else 0.0 for i, s in enumerate(schedule)}
    return weekday.replace_strict(values, return_dtype=pl.Float64)


def business_column(
    frame: pl.LazyFrame,
    start: str,
    end: str,
    schedule: Sequence[Shift],
    holidays: Sequence[date],
    name: str,
) -> pl.LazyFrame:
    """A tabela com a coluna ``name``: os segundos úteis entre ``start`` e ``end`` (negativo com o fim antes)."""
    row, day = "__pd_linha", "__pd_dia"
    a, b = pl.col(start).cast(pl.Datetime("us")), pl.col(end).cast(pl.Datetime("us"))
    low, high = pl.min_horizontal(a, b), pl.max_horizontal(a, b)
    base = frame.with_row_index(row)
    days = (
        base.select(pl.col(row), low.alias("__pd_ini"), high.alias("__pd_fim"))
        .filter(pl.col("__pd_ini").is_not_null() & pl.col("__pd_fim").is_not_null())
        .with_columns(pl.date_ranges(pl.col("__pd_ini").dt.date(), pl.col("__pd_fim").dt.date()).alias(day))
        .explode(day)
    )
    weekday = pl.col(day).dt.weekday()
    first = (
        pl.when(pl.col(day) == pl.col("__pd_ini").dt.date()).then(_of_day(pl.col("__pd_ini"))).otherwise(0.0)
    )
    last = (
        pl.when(pl.col(day) == pl.col("__pd_fim").dt.date())
        .then(_of_day(pl.col("__pd_fim")))
        .otherwise(float(DAY_SECONDS))
    )
    work = _overlap(
        first, last, _by_weekday(schedule, weekday, "start"), _by_weekday(schedule, weekday, "end")
    )
    lunch = _overlap(
        first,
        last,
        _by_weekday(schedule, weekday, "lunch_start"),
        _by_weekday(schedule, weekday, "lunch_end"),
    )
    useful = pl.when(pl.col(day).is_in(list(holidays))).then(0.0).otherwise(work - lunch)
    totals = days.group_by(row).agg(useful.sum().alias("__pd_util"))
    sign = pl.when(b < a).then(-1.0).otherwise(1.0)
    return (
        base.join(totals, on=row, how="left", maintain_order="left")
        .with_columns(
            pl.when(a.is_null() | b.is_null())
            .then(None)
            .otherwise(pl.col("__pd_util").fill_null(0.0) * sign)
            .alias(name)
        )
        .drop(row, "__pd_util")
    )


def inside(stamp: pl.Expr, schedule: Sequence[Shift], holidays: Sequence[date]) -> pl.Expr:
    """Se o instante caiu dentro do expediente (o fim e a volta do almoço já são fora e dentro, como num relógio)."""
    stamp = stamp.cast(pl.Datetime("us"))
    weekday, second = stamp.dt.weekday(), _of_day(stamp)
    working = (second >= _by_weekday(schedule, weekday, "start")) & (
        second < _by_weekday(schedule, weekday, "end")
    )
    lunch = (second >= _by_weekday(schedule, weekday, "lunch_start")) & (
        second < _by_weekday(schedule, weekday, "lunch_end")
    )
    return working & ~lunch & ~stamp.dt.date().is_in(list(holidays))


def business_day_count(start: pl.Expr, end: pl.Expr, holidays: Sequence[date]) -> pl.Expr:
    """Dias úteis do início até o fim, sem contar o dia do fim (segunda a terça = 1; sexta a segunda = 1). Ao
    contrário, o mesmo número negativo (o Polars contaria outros dias)."""
    a, b, days = start.cast(pl.Date), end.cast(pl.Date), list(holidays)
    forward = pl.business_day_count(a, b, holidays=days)
    return pl.when(b < a).then(-pl.business_day_count(b, a, holidays=days)).otherwise(forward)


def add_business_days(value: pl.Expr, amount: pl.Expr, holidays: Sequence[date]) -> pl.Expr:
    """Soma dias úteis como o DIATRABALHO do Excel: de um sábado, +1 é a segunda e -1 é a sexta. 0 não muda."""
    n = amount.cast(pl.Int64)
    ahead = value.dt.add_business_days(n, holidays=list(holidays), roll="backward")
    behind = value.dt.add_business_days(n, holidays=list(holidays), roll="forward")
    return pl.when(n == 0).then(value).when(n > 0).then(ahead).otherwise(behind)
