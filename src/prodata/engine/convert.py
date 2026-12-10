"""Conversão de tipos tolerante, com relatório do que não converteu (spec 018, RF-1804).

O ``cast`` do Polars é estrito demais para dados de planilha brasileira: "1.234,56", " 12 " ou "12.0"
viram vazio sem aviso, e texto → data/booleano nem existe. Aqui cada conversão entende os formatos
comuns e devolve quantos valores (e quais) não puderam ser convertidos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import polars as pl

from prodata.ingestion import temporal

TRUE_WORDS = ["true", "1", "sim", "s", "yes", "y", "verdadeiro", "v", "x"]
FALSE_WORDS = ["false", "0", "não", "nao", "n", "no", "falso", "f"]
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"]
DATETIME_FORMATS = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"]
# O Excel guarda datas como dias desde 30/12/1899.
EXCEL_EPOCH = pl.date(1899, 12, 30)


@dataclass
class Conversion:
    series: pl.Series
    failed: int = 0
    examples: list[str] = field(default_factory=list)
    number_format: str = ""  # número em texto: "br" ou "us", o formato usado (spec 048)
    time_dropped: int = 0  # data e hora → data: linhas com hora diferente de 00:00 (spec 062, RF-6206)


def _text(series: pl.Series) -> pl.Series:
    return series.cast(pl.String).str.strip_chars()


NumberFormat = Literal["auto", "br", "us"]
# Valores que só existem num dos padrões (spec 048, RF-4836). Os mesmos padrões estão nas macros do SQL.
US_ONLY = (
    r"^-?\d{1,3}(,\d{3})+\.\d+$"  # 1,234.56
    r"|^-?\d{1,3}(,\d{3}){2,}$"  # 1,234,567
    r"|^-?0\.\d+$"  # 0.5
    r"|^-?\d*\.(\d{1,2}|\d{4,})$"  # 3.75, 12.5, 2.12345 (nunca 3 casas: "1.200" é ambíguo)
)
BR_ONLY = (
    r"^-?\d{1,3}(\.\d{3})+,\d+$"  # 1.234,56
    r"|^-?\d{1,3}(\.\d{3}){2,}$"  # 1.234.567
    r"|^-?0,\d+$"  # 0,5
    r"|^-?\d*,(\d{1,2}|\d{4,})$"  # 12,5, 1234,56
)


def _number_text(text: pl.Expr) -> pl.Expr:
    return text.str.replace_all(r"(?i)r\$|\s", "")


def text_expr(column: pl.Expr) -> pl.Expr:
    """O texto como a conversão o lê: sem espaços nas pontas."""
    return column.cast(pl.String).str.strip_chars()


def number_votes(text: pl.Expr) -> tuple[pl.Expr, pl.Expr]:
    """Quantos valores só existem no padrão americano e quantos só no brasileiro (spec 048, RF-4836). Agregações:
    no grande volume (spec 053) a decisão do formato é uma passada em partes antes da conversão."""
    s = _number_text(text)
    return s.str.contains(US_ONLY).sum(), s.str.contains(BR_ONLY).sum()


def number_format_of(text: pl.Series) -> Literal["br", "us"]:
    """O formato da coluna: o que tiver mais valores que só existem nele. Empate ou ambíguo: brasileiro."""
    us, br = number_votes(pl.col("v"))
    row = pl.DataFrame({"v": text}).select(us.alias("us"), br.alias("br")).row(0)
    return "us" if int(row[0] or 0) > int(row[1] or 0) else "br"


def parse_number_expr(text: pl.Expr, number_format: Literal["br", "us"]) -> pl.Expr:
    """Número a partir de texto, com "R$" e espaços. Padrão brasileiro: ponto separa o milhar e vírgula o decimal
    ("1.200" é mil e duzentos). Padrão americano: vírgula separa o milhar e ponto o decimal."""
    s = _number_text(text)
    if number_format == "us":
        normalized = s.str.replace_all(",", "", literal=True)
    else:
        normalized = s.str.replace_all(r"\.", "").str.replace(",", ".", literal=True)
    return normalized.cast(pl.Float64, strict=False)


def parse_number(text: pl.Series, number_format: NumberFormat = "auto") -> pl.Series:
    """Como ``parse_number_expr``; ``auto`` decide pela coluna inteira (spec 048, RF-4836): dados de fora do
    Brasil são reconhecidos, e o ambíguo fica brasileiro."""
    fmt = number_format_of(text) if number_format == "auto" else number_format
    return pl.DataFrame({"v": text}).select(parse_number_expr(pl.col("v"), fmt)).to_series().alias(text.name)


def parse_date_expr(text: pl.Expr) -> pl.Expr:
    attempts = [text.str.to_date(fmt, strict=False) for fmt in DATE_FORMATS]
    attempts += [text.str.to_datetime(fmt, strict=False).dt.date() for fmt in DATETIME_FORMATS]
    attempts.append((text + "-01").str.to_date("%Y-%m-%d", strict=False))  # 2026-10
    return pl.coalesce(attempts)


def parse_date(text: pl.Series) -> pl.Series:
    return pl.DataFrame({"v": text}).select(parse_date_expr(pl.col("v"))).to_series().alias(text.name)


DurationUnit = Literal["seconds", "minutes", "hours", "days"]
UNIT_SECONDS: dict[str, int] = {"seconds": 1, "minutes": 60, "hours": 3600, "days": 86_400}
_DAY_SECONDS = 86_400
UNIT_TEXT = (
    r"^\s*(-?\d+(?:[.,]\d+)?)\s*(h|hs|hora|horas|min|mins|minuto|minutos|m|s|seg|segundo|segundos)\s*$"
)
HOURS_MINUTES = r"^\s*(-?\d+)\s*h\s*(\d{1,2})\s*(?:min|m)?\s*$"
UNIT_FACTOR = {"h": 3600, "hs": 3600, "hora": 3600, "horas": 3600, "min": 60, "mins": 60, "minuto": 60,
                "minutos": 60, "m": 60, "s": 1, "seg": 1, "segundo": 1, "segundos": 1}  # fmt: skip


def _decimal(text: pl.Expr) -> pl.Expr:
    return text.str.replace(",", ".", literal=True).cast(pl.Float64, strict=False)


def duration_seconds_expr(text: pl.Expr) -> pl.Expr:
    """Duração em texto, em segundos (spec 062, RF-6205): "1:30:00", "26:30", "-0:15", "2h30", "90 min", "1,5 h"."""
    amount = _decimal(text.str.extract(UNIT_TEXT, 1))
    unit = (
        text.str.extract(UNIT_TEXT, 2)
        .str.to_lowercase()
        .replace_strict(UNIT_FACTOR, default=None, return_dtype=pl.Int64)
    )
    hours = text.str.extract(HOURS_MINUTES, 1).cast(pl.Int64, strict=False)
    minutes = text.str.extract(HOURS_MINUTES, 2).cast(pl.Int64, strict=False)
    return pl.coalesce(
        temporal.clock_seconds(text).cast(pl.Float64),
        (hours * 3600 + pl.when(hours < 0).then(-minutes).otherwise(minutes) * 60).cast(pl.Float64),
        amount * unit,
    )


def _seconds_to_duration(seconds: pl.Expr) -> pl.Expr:
    return (seconds * 1_000_000).round().cast(pl.Int64, strict=False).cast(pl.Duration("us"))


def _seconds_to_time(seconds: pl.Expr) -> pl.Expr:
    ok = (seconds >= 0) & (seconds < _DAY_SECONDS)
    return (
        pl.when(ok).then((seconds * 1_000_000).round().cast(pl.Int64) * 1000).cast(pl.Time)
    )  # em µs, como o SQL


def _datetime_from_text(text: pl.Expr) -> pl.Expr:
    attempts = [text.str.to_datetime(fmt, strict=False, time_unit="us") for fmt in DATETIME_FORMATS]
    attempts.append(temporal.datetime_expr(text))
    attempts += [text.str.to_date(fmt, strict=False).cast(pl.Datetime("us")) for fmt in DATE_FORMATS]
    return pl.coalesce(attempts)


def _to_temporal(column: pl.Expr, source: pl.DataType, target: Any, unit: str) -> pl.Expr | None:
    """Data e hora, hora e duração (spec 062, RF-6205). ``None``: não é um desses alvos."""
    is_datetime, is_duration = isinstance(target, pl.Datetime) or target == pl.Datetime, target == pl.Duration
    if not (is_datetime or is_duration or target == pl.Time):
        return None
    if source == pl.String:
        text = text_expr(column)
        if is_datetime:
            return _datetime_from_text(text)
        if is_duration:
            return _seconds_to_duration(duration_seconds_expr(text))
        return _seconds_to_time(temporal.time_of_day_seconds(text).cast(pl.Float64))
    if source.is_numeric():
        number = column.cast(pl.Float64, strict=False)
        if is_duration:
            return _seconds_to_duration(number * UNIT_SECONDS[unit])
        if target == pl.Time:  # fração do dia, como o Excel guarda a hora
            return _seconds_to_time(number * _DAY_SECONDS)
        return EXCEL_EPOCH.cast(pl.Datetime("us")) + _seconds_to_duration(number * _DAY_SECONDS)
    if is_datetime and source == pl.Date:
        return column.cast(pl.Datetime("us"))
    if target == pl.Time and isinstance(source, pl.Datetime):
        return column.dt.time()
    if target == pl.Time and isinstance(source, pl.Duration):
        return _seconds_to_time(column.dt.total_microseconds().cast(pl.Float64) / 1_000_000)
    if is_duration and source == pl.Time:
        return column.cast(pl.Int64).cast(pl.Duration("ns")).cast(pl.Duration("us"))
    return None


def duration_text_expr(column: pl.Expr) -> pl.Expr:
    """Duração como texto "26:30:00" ("-0:15:00" quando negativa): a mesma do SQL (``pd_duracao_texto``)."""
    seconds = column.dt.total_seconds()
    whole = seconds.abs()
    return pl.concat_str(
        pl.when(seconds < 0).then(pl.lit("-")).otherwise(pl.lit("")),
        (whole // 3600).cast(pl.String),
        pl.lit(":"),
        ((whole % 3600) // 60).cast(pl.String).str.zfill(2),
        pl.lit(":"),
        (whole % 60).cast(pl.String).str.zfill(2),
    )


def time_dropped_expr(column: pl.Expr, source: pl.DataType, target: Any) -> pl.Expr | None:
    """RF-6206: data e hora → data descarta a hora; quantas linhas tinham hora diferente de 00:00."""
    if target == pl.Date and isinstance(source, pl.Datetime):
        return (column.dt.time() != pl.time(0, 0)).sum()
    return None


def convert_expr(
    column: pl.Expr,
    source: pl.DataType,
    target: pl.DataType | type[pl.DataType],
    number_format: Literal["br", "us"] = "br",
    duration_unit: str = "seconds",
) -> pl.Expr:
    """A conversão de uma coluna como expressão, valor a valor (spec 053: a mesma nos dois modos). O formato do
    número em texto já vem decidido (``number_votes`` sobre a coluna inteira, quando é automático)."""
    if target == pl.String:
        return duration_text_expr(column) if isinstance(source, pl.Duration) else column.cast(pl.String)
    timed = _to_temporal(column, source, target, duration_unit)
    if timed is not None:
        return timed
    if source == pl.String:
        text = text_expr(column)
        if target in (pl.Float64, pl.Int64):
            number = parse_number_expr(text, number_format)
            return number if target == pl.Float64 else number.cast(pl.Int64, strict=False)
        if target == pl.Boolean:
            lower = text.str.to_lowercase()
            return pl.when(lower.is_in(TRUE_WORDS)).then(True).when(lower.is_in(FALSE_WORDS)).then(False)
        if target == pl.Date:
            return parse_date_expr(text)
    if target == pl.Date and source.is_numeric():
        return EXCEL_EPOCH + pl.duration(days=column.cast(pl.Int64, strict=False))
    if target == pl.Date and isinstance(source, pl.Datetime):
        return column.dt.date()
    return column.cast(target, strict=False)


def lost_expr(column: pl.Expr, converted: pl.Expr, source: pl.DataType) -> pl.Expr:
    """Valores preenchidos que viraram vazio na conversão."""
    filled = column.is_not_null()
    if source == pl.String:
        filled = filled & (column.str.strip_chars() != "")
    return filled & converted.is_null()


def needs_number_format(source: pl.DataType, target: pl.DataType | type[pl.DataType]) -> bool:
    return source == pl.String and target in (pl.Float64, pl.Int64)


def _convert(
    series: pl.Series,
    target: pl.DataType | type[pl.DataType],
    number_format: NumberFormat = "auto",
    duration_unit: str = "seconds",
) -> tuple[pl.Series, str]:
    decided: Literal["br", "us"] = "br"
    if needs_number_format(series.dtype, target):
        decided = (
            number_format_of(series.cast(pl.String).str.strip_chars())
            if number_format == "auto"
            else number_format
        )
    frame = pl.DataFrame({"v": series})
    out = (
        frame.select(convert_expr(pl.col("v"), series.dtype, target, decided, duration_unit))
        .to_series()
        .alias(series.name)
    )
    return out, decided if needs_number_format(series.dtype, target) else ""


def convert(
    series: pl.Series,
    target: pl.DataType | type[pl.DataType],
    number_format: NumberFormat = "auto",
    duration_unit: str = "seconds",
) -> Conversion:
    """Converte e conta o que se perdeu: valores preenchidos que viraram vazio."""
    out, decided = _convert(series, target, number_format, duration_unit)
    frame = pl.DataFrame({"v": series, "o": out})
    lost = frame.select(lost_expr(pl.col("v"), pl.col("o"), series.dtype)).to_series()
    failed = int(lost.sum())
    examples = (
        [str(v) for v in series.filter(lost).unique(maintain_order=True).head(3).to_list()] if failed else []
    )
    dropped = time_dropped_expr(pl.col("v"), series.dtype, target)
    lost_time = int(frame.select(dropped).item() or 0) if dropped is not None else 0
    return Conversion(out, failed, examples, decided, lost_time)
