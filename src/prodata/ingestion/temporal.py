"""Hora, duração e data com hora na leitura (spec 062, RF-6202 a RF-6204).

O leitor do Polars já reconhece "08/12/2026 14:30" e "14:30". Aqui fica o resto, sempre com a coluna inteira: uma
coluna só muda de tipo quando **todos** os valores preenchidos servem, para nada virar vazio sem aviso.

- texto "26:30:00" ou "-0:15" (passa de 23:59:59 ou é negativo) vira **duração**; "14:30" numa coluna com nome de
  tempo gasto ("duração", "tempo", "tma", "sla"…) também, e o mesmo vale para a hora que o Polars já leu;
- "14h30", "2:30 PM" viram **hora**; "08/12/2026 14h30" e "08/12/2026 2:30 PM" viram **data e hora**;
- data e hora com fuso vai para o horário do computador (``engine.local_time``);
- no Excel, a data e hora sempre às 00:00 vira **data**, e a do dia 30 ou 31/12/1899 (a hora sozinha) vira **hora**.

A decisão sai de contagens (``stats``): no modo memória, uma consulta na tabela; no grande volume, somadas bloco a
bloco pela leitura em partes. A mesma ``decide`` vale para os dois, então os dois modos dão o mesmo tipo.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from datetime import date
from typing import Any

import polars as pl

from prodata.engine.local_time import to_local, zoned_columns

_DURATION_NAME = re.compile(r"(^|[^a-z])(duracao|duracoes|tempo|tma|tme|sla|espera|permanencia)([^a-z]|$)")
CLOCK = r"^\s*(-)?(\d{1,4}):([0-5]\d)(?::([0-5]\d)(?:[.,](\d{1,6}))?)?\s*$"
HOURS_TEXT = r"^\s*(\d{1,2})\s*[hH]\s*([0-5]\d)?\s*$"
AMPM = r"^\s*(\d{1,2}):([0-5]\d)(?::([0-5]\d))?\s*([AaPp])\.?\s*[Mm]\.?\s*$"
DATE_BR = r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})[ T]+(.+)$"
DATE_ISO = r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})[ T]+(.+)$"
_DAY = 86_400
_EXCEL_DAYS = [date(1899, 12, 30), date(1899, 12, 31)]  # a hora sozinha, no Excel

# O que fazer com cada coluna: decidido uma vez e aplicado igual na tabela inteira ou em cada parte.
TEXT_DURATION, TEXT_TIME, TEXT_DATETIME = "texto_duracao", "texto_hora", "texto_data_hora"
TIME_DURATION, ZONED, EXCEL_DATE, EXCEL_TIME = "hora_duracao", "fuso", "excel_data", "excel_hora"


def is_duration_name(name: str) -> bool:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return _DURATION_NAME.search(folded) is not None


def _int(text: pl.Expr, pattern: str, group: int) -> pl.Expr:
    return text.str.extract(pattern, group).cast(pl.Int64, strict=False)


def clock_seconds(text: pl.Expr) -> pl.Expr:
    """ "26:30:00" → 95400; "-0:15" → -900. Fora do padrão: nulo."""
    seconds = _int(text, CLOCK, 2) * 3600 + _int(text, CLOCK, 3) * 60 + _int(text, CLOCK, 4).fill_null(0)
    negative = text.str.extract(CLOCK, 1).is_not_null()
    return pl.when(text.str.contains(CLOCK)).then(pl.when(negative).then(-seconds).otherwise(seconds))


def hours_text_seconds(text: pl.Expr) -> pl.Expr:
    """ "14h30" → 52200; "8h" → 28800."""
    hours, minutes = _int(text, HOURS_TEXT, 1), _int(text, HOURS_TEXT, 2).fill_null(0)
    return pl.when(text.str.contains(HOURS_TEXT) & (hours < 24)).then(hours * 3600 + minutes * 60)


def ampm_seconds(text: pl.Expr) -> pl.Expr:
    """ "2:30 PM" → 52200; "12:05 AM" → 300."""
    hours, minutes = _int(text, AMPM, 1), _int(text, AMPM, 2)
    seconds = _int(text, AMPM, 3).fill_null(0)
    pm = text.str.extract(AMPM, 4).str.to_lowercase() == "p"
    hour24 = (hours % 12) + pl.when(pm).then(12).otherwise(0)
    return pl.when(text.str.contains(AMPM) & (hours >= 1) & (hours <= 12)).then(
        hour24 * 3600 + minutes * 60 + seconds
    )


def time_of_day_seconds(text: pl.Expr) -> pl.Expr:
    clock = clock_seconds(text)
    return pl.coalesce(
        pl.when((clock >= 0) & (clock < _DAY)).then(clock), hours_text_seconds(text), ampm_seconds(text)
    )


def datetime_expr(text: pl.Expr) -> pl.Expr:
    """Data (dd/mm/aaaa ou aaaa-mm-dd) e hora em qualquer dos formatos de hora. Data que não existe: nulo."""
    br = pl.concat_str(
        text.str.extract(DATE_BR, 3),
        text.str.extract(DATE_BR, 2).str.zfill(2),
        text.str.extract(DATE_BR, 1).str.zfill(2),
        separator="-",
    )
    iso = pl.concat_str(
        text.str.extract(DATE_ISO, 1),
        text.str.extract(DATE_ISO, 2).str.zfill(2),
        text.str.extract(DATE_ISO, 3).str.zfill(2),
        separator="-",
    )
    day = pl.coalesce(br, iso).str.to_date("%Y-%m-%d", strict=False)
    rest = pl.coalesce(text.str.extract(DATE_BR, 4), text.str.extract(DATE_ISO, 4))
    seconds = time_of_day_seconds(rest)
    return day.cast(pl.Datetime("us")) + pl.duration(seconds=seconds)


def _filled(name: str) -> tuple[pl.Expr, pl.Expr]:
    text = pl.col(name).cast(pl.String).str.strip_chars()
    return text, text.is_not_null() & (text != "")


def stats(schema: Mapping[str, Any], excel: bool = False) -> list[pl.Expr]:
    """As contagens que decidem cada coluna, como agregações (somáveis entre partes; o máximo, pelo maior)."""
    exprs: list[pl.Expr] = []
    for i, (name, dtype) in enumerate(schema.items()):
        if dtype == pl.String:
            text, filled = _filled(name)
            clock = clock_seconds(text)
            exprs += [
                filled.sum().alias(f"__t{i}_n"),
                (filled & clock.is_not_null()).sum().alias(f"__t{i}_clock"),
                clock.max().alias(f"__t{i}_max"),
                clock.min().alias(f"__t{i}_min"),
                (filled & time_of_day_seconds(text).is_not_null()).sum().alias(f"__t{i}_hora"),
                (filled & datetime_expr(text).is_not_null()).sum().alias(f"__t{i}_dh"),
            ]
        elif excel and isinstance(dtype, pl.Datetime) and dtype.time_zone is None:
            value = pl.col(name)
            exprs += [
                value.is_not_null().sum().alias(f"__t{i}_n"),
                (value.dt.time() == pl.time(0, 0)).sum().alias(f"__t{i}_meia"),
                value.dt.date().is_in(_EXCEL_DAYS).sum().alias(f"__t{i}_1899"),
            ]
    return exprs


def merge(total: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
    """Soma as contagens de mais uma parte (o máximo e o mínimo ficam com o extremo)."""
    for key, value in part.items():
        if value is None:
            total.setdefault(key, None)
        elif key.endswith("_max"):
            total[key] = value if total.get(key) is None else max(total[key], value)
        elif key.endswith("_min"):
            total[key] = value if total.get(key) is None else min(total[key], value)
        else:
            total[key] = int(total.get(key) or 0) + int(value)
    return total


def decide(schema: Mapping[str, Any], counts: dict[str, Any], excel: bool = False) -> dict[str, str]:
    """Coluna → conversão. Só entra quem tem todos os valores preenchidos no mesmo formato."""
    out: dict[str, str] = {}
    for i, (name, dtype) in enumerate(schema.items()):
        if isinstance(dtype, pl.Datetime) and dtype.time_zone:
            out[name] = ZONED
        elif dtype == pl.Time and is_duration_name(name):
            out[name] = TIME_DURATION
        elif dtype == pl.String:
            filled = int(counts.get(f"__t{i}_n") or 0)
            if not filled:
                continue
            biggest, smallest = counts.get(f"__t{i}_max"), counts.get(f"__t{i}_min")
            if counts.get(f"__t{i}_clock") == filled and (
                (biggest is not None and biggest >= _DAY) or (smallest is not None and smallest < 0)
            ):
                out[name] = TEXT_DURATION
            elif counts.get(f"__t{i}_hora") == filled:  # relógio dentro do dia: hora, ou duração pelo nome
                out[name] = TEXT_DURATION if is_duration_name(name) else TEXT_TIME
            elif counts.get(f"__t{i}_dh") == filled:
                out[name] = TEXT_DATETIME
        elif excel and isinstance(dtype, pl.Datetime):
            filled = int(counts.get(f"__t{i}_n") or 0)
            if filled and counts.get(f"__t{i}_1899") == filled:
                out[name] = EXCEL_TIME
            elif filled and counts.get(f"__t{i}_meia") == filled:
                out[name] = EXCEL_DATE
    return out


def _expr(name: str, kind: str, dtype: pl.DataType) -> pl.Expr:
    text, _ = _filled(name)
    match kind:
        case "fuso":
            assert isinstance(dtype, pl.Datetime)
            return to_local(name, dtype)
        case "hora_duracao":
            return pl.col(name).cast(pl.Int64).cast(pl.Duration("ns")).cast(pl.Duration("us"))
        case "texto_duracao":
            seconds = pl.coalesce(clock_seconds(text), hours_text_seconds(text))
            return pl.duration(seconds=seconds).cast(pl.Duration("us"))
        case "texto_hora":
            return (time_of_day_seconds(text) * 1_000_000_000).cast(pl.Time)
        case "texto_data_hora":
            return datetime_expr(text)
        case "excel_data":
            return pl.col(name).dt.date()
        case "excel_hora":
            return pl.col(name).dt.time()
    raise ValueError(f"Conversão desconhecida: {kind}")


def apply[T: (pl.DataFrame, pl.LazyFrame)](frame: T, schema: Mapping[str, Any],
                                           decisions: dict[str, str]) -> T:  # fmt: skip
    if not decisions:
        return frame
    return frame.with_columns(_expr(n, k, schema[n]).alias(n) for n, k in decisions.items())


_NOTES = {
    "texto_duracao": "Lida(s) como duração (quanto tempo levou)",
    "hora_duracao": "Lida(s) como duração (o nome indica tempo gasto)",
    "texto_hora": "Lida(s) como hora do dia",
    "texto_data_hora": "Lida(s) como data e hora",
    "excel_data": "Lida(s) como data (no Excel, todas às 00:00)",
    "excel_hora": "Lida(s) como hora (no Excel, a hora vem com o dia 30/12/1899)",
}


def notes(decisions: dict[str, str]) -> list[str]:
    """As notas da leitura, uma por tipo de conversão, com o que fazer para trocar."""
    out: list[str] = []
    zoned = [c for c, k in decisions.items() if k == ZONED]
    if zoned:
        out.append(f"Convertida(s) para o horário deste computador (vinham com fuso): {', '.join(zoned)}.")
    for kind, text in _NOTES.items():
        columns = [c for c, k in decisions.items() if k == kind]
        if columns:
            out.append(f"{text}: {', '.join(columns)}. Para outro tipo, use um Select.")
    return out


def refine(df: pl.DataFrame, excel: bool = False) -> tuple[pl.DataFrame, dict[str, str], list[str]]:
    """A tabela lida com os tipos de tempo certos, as decisões e as notas (modo memória)."""
    exprs = stats(df.schema, excel)
    counts = df.select(exprs).row(0, named=True) if exprs and df.height else {}
    decisions = decide(df.schema, counts, excel)
    if not decisions and not zoned_columns(df.schema):
        return df, {}, []
    return apply(df, df.schema, decisions), decisions, notes(decisions)
