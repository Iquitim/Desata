"""As contas da caixa Data e hora (specs 062 e 069), sobre planos: as mesmas na memória e em partes.

Cada cartão vira expressões do Polars sobre a tabela que chega. O que precisa olhar os dados antes (o formato achado nas
primeiras linhas, os anos dos feriados) lê só o necessário. As contagens do verso (o que não converteu, o que ficou
negativo, o que caiu fora do expediente) são expressões sobre a mesma tabela.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

import polars as pl

from prodata.engine import business_time
from prodata.engine.convert import convert_expr, duration_seconds_expr, lost_expr, text_expr
from prodata.ingestion import temporal
from prodata.nodes.filter_time import family

HolidaysFor = Callable[[int, int], list[date]]
HolidaysOf = Callable[[str], HolidaysFor]  # o lugar de cada operação → os feriados dele
DAY = 86_400
# Formatos comuns, na ordem de preferência (o brasileiro antes do americano quando os dois servem).
DATE_FORMATS = ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y", "%Y%m%d", "%m/%d/%Y"]
DATETIME_FORMATS = [
    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
    "%d-%m-%Y %H:%M", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M %p",
]  # fmt: skip
TIME_FORMATS = ["%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p"]
FORMATS = {"Date": DATE_FORMATS, "Datetime": DATETIME_FORMATS + DATE_FORMATS, "Time": TIME_FORMATS}
TYPE_WORDS = {"Date": "data", "Datetime": "data e hora", "Time": "hora", "Duration": "duração"}
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]  # fmt: skip
WEEKDAY_NAMES = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]
PART_SUFFIX = {
    "date": "data", "time": "hora", "year": "ano", "month": "mes", "month_name": "nome_mes", "day": "dia",
    "weekday": "dia_semana", "weekday_name": "nome_dia", "week": "semana", "quarter": "trimestre",
    "hour": "hora_do_dia", "minute": "minuto", "year_month": "ano_mes",
}  # fmt: skip
NEEDS_DATE = {
    "date",
    "year",
    "month",
    "month_name",
    "day",
    "weekday",
    "weekday_name",
    "week",
    "quarter",
    "year_month",
}
NEEDS_TIME = {"time", "hour", "minute"}
UNIT_SECONDS = {"minutes": 60, "hours": 3600, "days": DAY}
SHIFT_SECONDS = {"seconds": 1, "minutes": 60, "hours": 3600, "days": DAY, "weeks": 7 * DAY}
NUMBER_UNITS = (*SHIFT_SECONDS, "business_days", "months", "years")  # as unidades de uma quantidade em número
PERIOD_EVERY = {"minute": "1m", "5min": "5m", "15min": "15m", "30min": "30m", "hour": "1h", "day": "1d", "week": "1w",
                "month": "1mo"}  # fmt: skip
PERIOD_SECONDS = {
    "minute": 60,
    "5min": 300,
    "15min": 900,
    "30min": 1800,
    "hour": 3600,
    "day": DAY,
    "week": 7 * DAY,
}
PERIOD_SUFFIX = {"minute": "minuto", "5min": "5min", "15min": "15min", "30min": "30min", "hour": "hora",
                 "day": "dia", "week": "semana", "month": "mes"}  # fmt: skip
SUB_DAY = {"minute", "5min", "15min", "30min", "hour"}
UNIT_NAME = {"minutes": "minutos", "hours": "horas", "days": "dias", "duration": "tempo"}


@dataclass
class Planned:
    """O plano da saída e o que contar para o verso, sobre a tabela que chegou."""

    frame: pl.LazyFrame
    source: pl.LazyFrame
    counts: dict[str, pl.Expr] = field(default_factory=dict)
    info: dict[str, Any] = field(default_factory=dict)
    failed_column: str = ""
    failed_mask: pl.Expr | None = None

    def report(self, counted: bool = True) -> dict[str, Any]:
        info = dict(self.info)
        warnings: list[str] = []
        if counted and self.counts:
            values = self.source.select(**self.counts).collect().row(0, named=True)
            info.update({k: int(v or 0) for k, v in values.items()})
            if info.get("falhas") and self.failed_mask is not None:
                examples = (
                    self.source.filter(self.failed_mask)
                    .select(pl.col(self.failed_column).cast(pl.String))
                    .unique(maintain_order=True)
                    .head(3)
                    .collect()
                    .to_series()
                    .to_list()
                )
                info["exemplos_falha"] = examples
                shown = ", ".join(f"'{e}'" for e in examples)
                warnings.append(
                    f"{info['falhas']} valor(es) de [{self.failed_column}] não viraram {info.get('tipo', 'tempo')}"
                    f" (ex.: {shown}). Confira o formato."
                )
            if info.get("negativas"):
                warnings.append(f"{info['negativas']} linha(s) com o fim antes do início ficaram negativas.")
        out: dict[str, Any] = {"datetime": info}
        if warnings:
            out["warnings"] = warnings
        return out


class MissingColumnError(ValueError):
    """Uma coluna que a operação usa não chegou nela."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Coluna [{name}] não existe na entrada.")
        self.name = name


def _need(name: str, columns: list[str], label: str) -> str:
    if not name:
        raise ValueError(f"Escolha a {label}.")
    if name not in columns:
        raise MissingColumnError(name)
    return name


def targets(cfg: Any) -> list[str]:
    """As colunas que a operação grava: o nome escolhido ou o sugerido (o mesmo no motor, no SQL e na tela)."""
    if cfg.recipe == "parts":
        return [name for _part, name in part_names(cfg.column, cfg.parts)]
    if chosen := cfg.target.strip():
        return [chosen]
    match cfg.recipe:
        case "convert":
            return [cfg.column]
        case "diff":
            return ["dias_uteis_entre" if cfg.business_days else f"{UNIT_NAME[cfg.unit]}_entre"]
        case "shift":
            return [f"{cfg.column}_{'somado' if cfg.direction == 'add' else 'subtraido'}"]
        case "round":
            return [f"{cfg.column}_{PERIOD_SUFFIX[cfg.period]}"]
        case "combine":
            return ["data_hora"]
        case "bands":
            return [f"{cfg.column}_faixa"]
        case _:
            return ["tempo_util" if cfg.end else "no_expediente"]


def _kind(schema: pl.Schema, name: str) -> str:
    return family(schema[name])


def _require(kind: str, allowed: tuple[str, ...], name: str, what: str) -> None:
    if kind not in allowed:
        words = " ou ".join(TYPE_WORDS.get(k, k) for k in allowed)
        raise ValueError(
            f"[{name}] é {TYPE_WORDS.get(kind, 'texto' if kind == 'String' else kind)}: {what} {words}."
        )


def _seconds_of_day(value: pl.Expr, kind: str) -> pl.Expr:
    if kind == "Time":
        return value.cast(pl.Int64) / 1_000_000_000
    stamp = value.cast(pl.Datetime("us"))
    return (stamp - stamp.dt.truncate("1d")).dt.total_microseconds() / 1_000_000


def _time_from_seconds(seconds: pl.Expr) -> pl.Expr:
    return ((seconds % DAY) * 1_000_000).round().cast(pl.Int64).mul(1000).cast(pl.Time)


def _micros(seconds: pl.Expr) -> pl.Expr:
    return (seconds * 1_000_000).round().cast(pl.Int64).cast(pl.Duration("us"))


# ------------------------------------------------------------------ Converter texto em data/hora (RF-6242)


def parse_with(text: pl.Expr, fmt: str, result: str) -> pl.Expr:
    """O texto num formato escrito; o resultado no tipo pedido (data só com data vira 00:00)."""
    has_clock = any(code in fmt for code in ("%H", "%I", "%M", "%S"))
    has_day = any(code in fmt for code in ("%d", "%m", "%Y", "%y"))
    if result == "Time":
        return text.str.to_time(fmt, strict=False)
    if not has_clock:
        day = text.str.to_date(fmt, strict=False)
        return day if result == "Date" else day.cast(pl.Datetime("us"))
    if not has_day:
        raise ValueError(f"O formato {fmt} só tem hora: escolha o resultado Hora.")
    stamp = text.str.to_datetime(fmt, strict=False, time_unit="us")
    return stamp.dt.date() if result == "Date" else stamp


def detect_formats(values: list[str], result: str) -> list[str]:
    """Os formatos comuns que convertem valores das primeiras linhas, do que mais acerta ao que menos (empate: a ordem
    da lista, o brasileiro antes). Uma coluna com "08:00" e "8:05 PM" usa os dois."""
    sample = pl.Series("v", [v.strip() for v in values if v and v.strip()][:200], dtype=pl.String)
    if sample.is_empty():
        return []
    hits = []
    for order, fmt in enumerate(FORMATS.get(result, [])):
        converted = pl.select(parse_with(pl.lit(sample), fmt, result)).to_series().is_not_null()
        if converted.any():
            hits.append((-int(converted.sum()), order, fmt, converted))
    chosen: list[str] = []
    covered = pl.Series([False] * sample.len())
    for _count, _order, fmt, converted in sorted(hits, key=lambda h: (h[0], h[1])):
        if (converted & ~covered).any():  # só entra se converte o que os anteriores não converteram
            chosen.append(fmt)
            covered = covered | converted
    return chosen


def _convert(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema) -> Planned:
    name = _need(cfg.column, schema.names(), "coluna")
    source = schema[name]
    result = cfg.result_type
    fmt = (cfg.text_format or "auto").strip() or "auto"
    info: dict[str, Any] = {"tipo": TYPE_WORDS[result]}
    target_dtype: Any = {
        "Date": pl.Date,
        "Datetime": pl.Datetime("us"),
        "Time": pl.Time,
        "Duration": pl.Duration,
    }
    if source != pl.String or result == "Duration":
        if fmt != "auto" and result == "Duration":
            raise ValueError("Duração não usa formato: deixe Automático (aceita 1:30, 90 min, 2h30).")
        if fmt != "auto":
            raise ValueError(f"[{name}] já não é texto: o formato só vale para texto. Deixe Automático.")
        expr = convert_expr(pl.col(name), source, target_dtype[result])
    else:
        text = text_expr(pl.col(name))
        if fmt == "auto":
            head = lf.select(pl.col(name)).drop_nulls().head(200).collect().to_series().to_list()
            found = detect_formats(head, result)
            info["formato"] = " · ".join(found)
            expr = (
                pl.coalesce([parse_with(text, f, result) for f in found])
                if found
                else convert_expr(pl.col(name), source, target_dtype[result])
            )
        else:
            if "%" not in fmt:
                raise ValueError(f"Formato '{fmt}' sem códigos: use %d/%m/%Y, %H:%M e parecidos.")
            info["formato"] = fmt
            expr = parse_with(text, fmt, result)
    [target] = targets(cfg)
    failed = lost_expr(pl.col(name), expr, source)
    counts = {"convertidas": expr.is_not_null().sum(), "falhas": failed.sum()}
    return Planned(lf.with_columns(expr.alias(target)), lf, counts, info, name, failed)


# ------------------------------------------------------------------ Separar em partes (RF-6243)


def part_expr(value: pl.Expr, part: str) -> pl.Expr:
    stamp = value
    match part:
        case "date":
            return stamp.dt.date()
        case "time":
            return stamp.dt.time()
        case "year" | "month" | "day" | "quarter" | "hour" | "minute":
            return getattr(stamp.dt, part)().cast(pl.Int64)
        case "weekday":
            return stamp.dt.weekday().cast(pl.Int64)
        case "week":
            return stamp.dt.week().cast(pl.Int64)
        case "month_name":
            return stamp.dt.month().replace_strict(dict(enumerate(MONTHS, 1)), return_dtype=pl.String)
        case "weekday_name":
            return stamp.dt.weekday().replace_strict(
                dict(enumerate(WEEKDAY_NAMES, 1)), return_dtype=pl.String
            )
        case "year_month":
            return stamp.dt.strftime("%Y-%m")
    raise ValueError(f"Parte desconhecida: {part}")


def part_names(column: str, parts: list[Any]) -> list[tuple[str, str]]:
    names = [(p.part, p.name.strip() or f"{column}_{PART_SUFFIX[p.part]}") for p in parts]
    repeated = {n for _p, n in names if [x for _q, x in names].count(n) > 1}
    if repeated:
        raise ValueError(f"Duas partes com o mesmo nome de coluna: {', '.join(sorted(repeated))}.")
    return names


def _parts(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema) -> Planned:
    name = _need(cfg.column, schema.names(), "coluna")
    kind = _kind(schema, name)
    _require(kind, ("Date", "Datetime", "Time"), name, "separe uma coluna de")
    if not cfg.parts:
        raise ValueError("Marque ao menos uma parte.")
    exprs = []
    for part, target in part_names(name, cfg.parts):
        if kind == "Date" and part in NEEDS_TIME:
            raise ValueError(
                f"[{name}] é data, sem hora: tire a parte '{part}' ou use uma coluna de data e hora."
            )
        if kind == "Time" and part in NEEDS_DATE:
            raise ValueError(f"[{name}] é hora, sem data: só dá para tirar a hora do dia e o minuto.")
        value = pl.col(name)
        if kind == "Time" and part == "time":
            exprs.append(value.alias(target))
            continue
        exprs.append(part_expr(value, part).alias(target))
    return Planned(lf.with_columns(exprs), lf)


# ------------------------------------------------------------------ Quanto tempo entre duas (RF-6244)


def _diff(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema, holidays_for: HolidaysFor) -> Planned:
    start = _need(cfg.start, schema.names(), "coluna do início")
    a_kind = _kind(schema, start)
    _require(a_kind, ("Date", "Datetime", "Time"), start, "o início precisa ser")
    if cfg.end_now:
        end_expr, b_kind = pl.lit(datetime.now().replace(microsecond=0)), "Datetime"
    else:
        end = _need(cfg.end, schema.names(), "coluna do fim (ou marque Até agora)")
        b_kind = _kind(schema, end)
        _require(b_kind, ("Date", "Datetime", "Time"), end, "o fim precisa ser")
        end_expr = pl.col(end)
    if (a_kind == "Time") != (b_kind == "Time"):
        raise ValueError("Hora só se compara com hora: as duas colunas precisam ser do mesmo jeito.")
    [target] = targets(cfg)
    if a_kind == "Time":
        seconds = _seconds_of_day(end_expr, "Time") - _seconds_of_day(pl.col(start), "Time")
        negative = seconds < 0
    else:
        a, b = pl.col(start).cast(pl.Datetime("us")), end_expr.cast(pl.Datetime("us"))
        seconds = (b - a).dt.total_microseconds() / 1_000_000
        negative = b < a
    if cfg.business_days:
        if a_kind == "Time":
            raise ValueError("Dias úteis precisam de datas: a coluna é só de hora.")
        columns = [start] + ([] if cfg.end_now else [cfg.end])
        span = business_time.year_span(lf, columns) or (date.today().year, date.today().year)
        span = (span[0], max(span[1], date.today().year + 1)) if cfg.end_now else span
        days = business_time.business_day_count(pl.col(start), end_expr, holidays_for(*span))
        result = days.cast(pl.Int64)
    elif cfg.unit == "duration":
        result = _micros(seconds)
    else:
        result = seconds / UNIT_SECONDS[cfg.unit]
    return Planned(lf.with_columns(result.alias(target)), lf, {"negativas": negative.sum()})


# ------------------------------------------------------------------ Somar ou tirar tempo (RF-6245)


def typed_duration(text: str) -> float:
    """A duração escrita na tela, em segundos, com as regras de "Converter texto" (RF-6914)."""
    value = pl.select(duration_seconds_expr(pl.lit(text.strip(), dtype=pl.String))).item()
    if value is None:
        raise ValueError(f"'{text}' não é uma duração: escreva como 1:30:00, 90 min ou 2h30.")
    return float(value)


def shift_by(cfg: Any, kind: str | None) -> Literal["number", "duration"]:
    """Como ler a quantidade: um número na unidade escolhida ou um tempo. ``kind``: a família da coluna, se houver."""
    if kind is None:
        return "duration" if cfg.shift_unit == "duration" else "number"
    if kind in ("Duration", "Time"):
        return "duration"
    if kind not in ("Int", "Float"):
        raise ValueError(f"[{cfg.amount_column}] precisa ser número ou duração para dizer quanto tempo.")
    if cfg.shift_unit == "duration":
        raise ValueError(f"[{cfg.amount_column}] é número: escolha a unidade (minutos, horas, dias…).")
    return "number"


def check_shift(name: str, kind: str, unit: str) -> None:
    """A unidade que a coluna aceita, quando a quantidade é um número."""
    if kind == "Time" and unit not in ("seconds", "minutes", "hours"):
        raise ValueError(
            f"[{name}] é hora: some segundos, minutos ou horas (a hora volta depois da meia-noite)."
        )
    if kind == "Duration" and unit not in SHIFT_SECONDS:
        raise ValueError(
            f"[{name}] é duração: meses, anos e dias úteis não têm um tamanho fixo. Use dias, horas ou minutos."
        )


def _seconds_of(column: pl.Expr, kind: str) -> pl.Expr:
    """Uma coluna de duração (ou de hora, lida como duração) em segundos."""
    if kind == "Time":
        return _seconds_of_day(column, "Time")
    return column.cast(pl.Duration("us")).dt.total_microseconds() / 1_000_000


def _add_seconds(value: pl.Expr, kind: str, seconds: pl.Expr) -> pl.Expr:
    if kind == "Time":
        return _time_from_seconds(_seconds_of_day(value, "Time") + seconds)
    base = pl.Duration("us") if kind == "Duration" else pl.Datetime("us")
    return value.cast(base) + _micros(seconds)


def _shift(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema, holidays_for: HolidaysFor) -> Planned:
    name = _need(cfg.column, schema.names(), "coluna")
    kind = _kind(schema, name)
    _require(kind, ("Date", "Datetime", "Time", "Duration"), name, "some tempo a uma coluna de")
    [target] = targets(cfg)
    value, unit = pl.col(name), cfg.shift_unit
    sign = -1.0 if cfg.direction == "subtract" else 1.0
    column = _need(cfg.amount_column, schema.names(), "coluna da quantidade") if cfg.amount_column else ""
    amount_kind = None
    if column:
        amount_kind = "Float" if schema[column].is_numeric() else _kind(schema, column)
    if shift_by(cfg, amount_kind) == "duration":
        seconds = (
            _seconds_of(pl.col(column), str(amount_kind))
            if column
            else pl.lit(typed_duration(cfg.amount_text))
        )
        return Planned(lf.with_columns(_add_seconds(value, kind, seconds * sign).alias(target)), lf)
    check_shift(name, kind, unit)
    amount = (pl.col(column).cast(pl.Float64) if column else pl.lit(float(cfg.amount))) * sign
    if kind == "Date" and unit in ("days", "weeks"):
        result = value + pl.duration(days=(amount * (SHIFT_SECONDS[unit] // DAY)).cast(pl.Int64))
    elif unit in SHIFT_SECONDS:
        result = _add_seconds(value, kind, amount * SHIFT_SECONDS[unit])
    elif unit in ("months", "years"):
        months = (amount * (12 if unit == "years" else 1)).cast(pl.Int64)
        result = value.dt.offset_by(pl.format("{}mo", months))
    else:  # dias úteis
        span = business_time.year_span(lf, [name]) or (date.today().year, date.today().year)
        reach = lf.select(amount.abs().max()).collect().item() if column else abs(cfg.amount)
        extra_years = math.ceil((reach or 0) / 200) + 1
        result = business_time.add_business_days(
            value, amount, holidays_for(span[0] - extra_years, span[1] + extra_years)
        )
    return Planned(lf.with_columns(result.alias(target)), lf)


# ------------------------------------------------------------------ Arredondar (RF-6246)


def _round(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema) -> Planned:
    name = _need(cfg.column, schema.names(), "coluna")
    kind = _kind(schema, name)
    _require(kind, ("Date", "Datetime", "Time"), name, "arredonde uma coluna de")
    period, nearest = cfg.period, cfg.round_mode == "nearest"
    [target] = targets(cfg)
    value = pl.col(name)
    if kind == "Time":
        if period not in SUB_DAY:
            raise ValueError(f"[{name}] é hora: arredonde por minuto, 5, 15 ou 30 minutos, ou por hora.")
        size = PERIOD_SECONDS[period]
        seconds = _seconds_of_day(value, "Time") + (size / 2 if nearest else 0)
        result = _time_from_seconds((seconds / size).floor() * size)
    else:
        if kind == "Date" and period in SUB_DAY:
            raise ValueError(f"[{name}] é data, sem hora: arredonde por dia, semana ou mês.")
        stamp = value.cast(pl.Datetime("us"))
        every = PERIOD_EVERY[period]
        if not nearest:
            result = stamp.dt.truncate(every)
        elif period == "month":
            first = stamp.dt.truncate("1mo")
            following = first.dt.offset_by("1mo")
            result = pl.when(stamp - first >= (following - first) / 2).then(following).otherwise(first)
        else:
            result = (stamp + _micros(pl.lit(PERIOD_SECONDS[period] / 2))).dt.truncate(every)
        result = result.dt.date() if kind == "Date" else result
    return Planned(lf.with_columns(result.alias(target)), lf)


# ------------------------------------------------------------------ Juntar data e hora (RF-6247)


def _combine(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema) -> Planned:
    day = _need(cfg.date_column, schema.names(), "coluna da data")
    clock = _need(cfg.time_column, schema.names(), "coluna da hora")
    day_kind, clock_kind = _kind(schema, day), _kind(schema, clock)
    _require(day_kind, ("Date", "Datetime"), day, "a data precisa ser")
    _require(clock_kind, ("Time", "Datetime", "String"), clock, "a hora precisa ser")
    if clock_kind == "String":
        text = pl.col(clock).str.strip_chars()
        seconds = temporal.time_of_day_seconds(text).cast(pl.Float64)
        empty = pl.col(clock).is_null() | (text == "")
        failed = ~empty & seconds.is_null()
    else:
        seconds = _seconds_of_day(pl.col(clock), clock_kind)
        empty, failed = pl.col(clock).is_null(), pl.lit(False)
    if cfg.empty_time == "midnight":
        seconds = pl.when(empty).then(0.0).otherwise(seconds)
    base = pl.col(day).cast(pl.Date).cast(pl.Datetime("us"))
    [target] = targets(cfg)
    counts = {"falhas": failed.sum()}
    info = {"tipo": "hora"}
    return Planned(lf.with_columns((base + _micros(seconds)).alias(target)), lf, counts, info, clock, failed)


# ------------------------------------------------------------------ Faixa de horário (RF-6248)


def _bands(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema) -> Planned:
    name = _need(cfg.column, schema.names(), "coluna")
    kind = _kind(schema, name)
    _require(kind, ("Time", "Datetime"), name, "a faixa sai de uma coluna de")
    if not cfg.bands:
        raise ValueError("Crie ao menos uma faixa.")
    seconds = _seconds_of_day(pl.col(name), kind)
    bands = [(business_time.clock_seconds(b.start), b.name.strip()) for b in cfg.bands]
    chain: Any = pl
    for start, label in reversed(bands[1:]):
        chain = chain.when(seconds >= start).then(pl.lit(label))
    first = pl.lit(bands[0][1])
    result = chain.otherwise(first) if len(bands) > 1 else first
    result = pl.when(seconds.is_null()).then(None).otherwise(result)
    return Planned(lf.with_columns(result.cast(pl.String).alias(targets(cfg)[0])), lf)


# ------------------------------------------------------------------ Horário comercial (RF-6249)


def _business(lf: pl.LazyFrame, cfg: Any, schema: pl.Schema, holidays_for: HolidaysFor) -> Planned:
    start = _need(cfg.start, schema.names(), "coluna do início")
    _require(_kind(schema, start), ("Date", "Datetime"), start, "o início precisa ser")
    week = cfg.week()
    if not any(s.on for s in week):
        raise ValueError("Marque ao menos um dia com expediente.")
    columns = [start] + ([cfg.end] if cfg.end else [])
    if cfg.end:
        _need(cfg.end, schema.names(), "coluna do fim")
        _require(_kind(schema, cfg.end), ("Date", "Datetime"), cfg.end, "o fim precisa ser")
        if cfg.unit == "days":
            raise ValueError(
                "No tempo útil, escolha minutos, horas ou duração: um dia de expediente não tem 24 horas."
            )
    span = business_time.year_span(lf, columns) or (date.today().year, date.today().year)
    holidays = holidays_for(*span)
    [target] = targets(cfg)
    if not cfg.end:
        mark = business_time.inside(pl.col(start), week, holidays)
        return Planned(lf.with_columns(mark.alias(target)), lf, {"fora": (~mark).sum()})
    helper = "__pd_util_seg"
    frame = business_time.business_column(lf, start, cfg.end, week, holidays, helper)
    seconds = pl.col(helper)
    result = _micros(seconds) if cfg.unit == "duration" else seconds / UNIT_SECONDS[cfg.unit]
    negative = pl.col(cfg.end).cast(pl.Datetime("us")) < pl.col(start).cast(pl.Datetime("us"))
    return Planned(frame.with_columns(result.alias(target)).drop(helper), lf, {"negativas": negative.sum()})


@dataclass
class Chain:
    """As operações em fila (spec 069): o plano final e o que cada uma tem para contar."""

    frame: pl.LazyFrame
    steps: list[Planned]

    def extra(self, counted: bool = True) -> dict[str, Any]:
        infos: list[dict[str, Any]] = []
        warnings: list[str] = []
        for i, step in enumerate(self.steps, 1):
            found = step.report(counted)
            infos.append({"operacao": i, **found["datetime"]})
            warnings += [f"{_place(i, len(self.steps))}{w}" for w in found.get("warnings", [])]
        out: dict[str, Any] = {"datetime": infos}
        if warnings:
            out["warnings"] = warnings
        return out


def _place(number: int, total: int) -> str:
    return f"Operação {number}: " if total > 1 else ""


def _later(steps: list[Any], index: int, name: str) -> int | None:
    """A operação de baixo que cria a coluna ``name``, contada de 1."""
    return next((j for j, s in enumerate(steps[index + 1 :], index + 2) if name in targets(s)), None)


def step_error(steps: list[Any], index: int, exc: ValueError) -> ValueError:
    """O erro com o número da operação e, se a coluna nasce mais abaixo, como resolver (RF-6905)."""
    text = str(exc)
    if isinstance(exc, MissingColumnError) and (at := _later(steps, index, exc.name)):
        text = f"[{exc.name}] só existe a partir da operação {at}: suba essa operação ou mude a ordem."
    return ValueError(_place(index + 1, len(steps)) + text)


def apply_many(lf: pl.LazyFrame, steps: list[Any], holidays_of: HolidaysOf) -> Chain:
    """Cada operação lê a tabela que a de cima deixou (RF-6902, RF-6903)."""
    if not steps:
        raise ValueError("Adicione ao menos uma operação.")
    done: list[Planned] = []
    for i, step in enumerate(steps):
        try:
            planned = apply(lf, step, holidays_of(step.place))
        except ValueError as exc:
            raise step_error(steps, i, exc) from exc
        done.append(planned)
        lf = planned.frame
    return Chain(lf, done)


def apply(lf: pl.LazyFrame, cfg: Any, holidays_for: HolidaysFor) -> Planned:
    schema = lf.collect_schema()
    match cfg.recipe:
        case "convert":
            planned = _convert(lf, cfg, schema)
        case "parts":
            planned = _parts(lf, cfg, schema)
        case "diff":
            planned = _diff(lf, cfg, schema, holidays_for)
        case "shift":
            planned = _shift(lf, cfg, schema, holidays_for)
        case "round":
            planned = _round(lf, cfg, schema)
        case "combine":
            planned = _combine(lf, cfg, schema)
        case "bands":
            planned = _bands(lf, cfg, schema)
        case _:
            planned = _business(lf, cfg, schema, holidays_for)
    planned.info.setdefault("receita", cfg.recipe)
    return planned
