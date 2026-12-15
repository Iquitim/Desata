"""O SQL da caixa Data e hora (specs 062 e 069): o mesmo resultado do motor, operação a operação.

Dias úteis e tempo útil levam os feriados como tabela no próprio SQL (``VALUES``), com os anos escritos na nota: nada é
cortado em silêncio. O formato achado na conversão vem da última execução da entrada; sem ela, a leitura automática.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from functools import cache

import polars as pl

from prodata.engine import business_time
from prodata.engine import datetime_recipes as dr
from prodata.engine.sql.fragment import Fragment, SqlContext, SqlInput, q, sql_for
from prodata.nodes.datetime_tool import RECIPES, DateTimeConfig, DateTimeStep
from prodata.nodes.prep_sql import cast_sql

DAY = 86_400
_DTYPES: dict[str, pl.DataType] = {
    "Boolean": pl.Boolean(), "Date": pl.Date(), "Datetime": pl.Datetime("us"), "Time": pl.Time(),
    "Duration": pl.Duration("us"), "Float": pl.Float64(), "Int": pl.Int64(),
}  # fmt: skip
Items = list[tuple[str, str]]  # (coluna, expressão)


def _lit(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _need(name: str, source: SqlInput, label: str) -> str:
    if not name:
        raise ValueError(f"Escolha a {label}.")
    if name not in source.columns:
        raise dr.MissingColumnError(name)
    return name


def _of_day(expr: str, kind: str) -> str:
    """Segundos desde a meia-noite (com fração), como ``_seconds_of_day`` do motor."""
    return f"epoch(CAST({expr} AS TIME))" if kind in ("Time", "Datetime") else "0"


def _seconds_between(a: str, b: str) -> str:
    return f"(epoch(CAST({b} AS TIMESTAMP)) - epoch(CAST({a} AS TIMESTAMP)))"


class _Holidays:
    """Os feriados que o SQL leva: os anos vêm da última execução (ou de cinco anos para cada lado de hoje)."""

    def __init__(self, ctx: SqlContext, cfg: DateTimeStep, columns: list[str], margin: int = 0) -> None:
        sample = ctx.sample("in")
        span = None
        if sample is not None and all(c in sample.columns for c in columns):
            span = business_time.year_span(sample.lazy(), columns)
        today = date.today().year
        first, last = span or (today - 5, today + 5)
        if cfg.end_now and cfg.recipe == "diff":
            last = max(last, today + 1)
        self.first, self.last = first - margin, last + margin
        self.days = business_time.holiday_dates(self.first, self.last, cfg.place, ctx.holiday_edits)
        self.note = (
            f"Feriados de {cfg.place} de {self.first} a {self.last} vão no SQL como tabela (VALUES): "
            "datas fora desses anos não descontam feriados."
        )

    def join(self) -> str:
        if not self.days:
            return "CROSS JOIN (SELECT CAST([] AS DATE[]) AS dias) AS fer"
        values = ",\n    ".join(f"(DATE '{d.isoformat()}')" for d in self.days)
        return f"CROSS JOIN (\n  SELECT list(dia) AS dias FROM (VALUES\n    {values}\n  ) AS pd_feriados(dia)\n) AS fer"


def _select(source: SqlInput, origin: str, items: Items, holidays: _Holidays | None = None) -> str:
    """As colunas que chegam, com as novas no fim e as que já existem trocadas no lugar."""
    replaced = [(n, e) for n, e in items if n in source.columns]
    added = [(n, e) for n, e in items if n not in source.columns]
    star = "src.*"
    if replaced:
        star += " REPLACE (" + ", ".join(f"{e} AS {q(n)}" for n, e in replaced) + ")"
    columns = [star, *(f"{e} AS {q(n)}" for n, e in added)]
    body = ",\n  ".join(columns)
    tail = f"\n{holidays.join()}" if holidays else ""
    return f"SELECT\n  {body}\nFROM {origin} AS src{tail}"


def _week_list(cfg: DateTimeStep, pick: str) -> str:
    """O campo do expediente por dia da semana, para indexar por ``isodow`` (1 = segunda)."""
    values = [float(getattr(s, pick)) if s.on else 0.0 for s in cfg.week()]
    return "[" + ", ".join(repr(v) for v in values) + "]"


# ------------------------------------------------------------------ os cartões


def _convert(ctx: SqlContext, cfg: DateTimeStep, source: SqlInput) -> tuple[Items, list[str]]:
    name = _need(cfg.column, source, "coluna")
    kind, result = source.kinds[name], cfg.result_type
    fmt = (cfg.text_format or "auto").strip() or "auto"
    col = f"src.{q(name)}"
    notes: list[str] = []
    if kind != "String" or result == "Duration":
        if fmt != "auto":
            raise ValueError("O formato só vale para texto e não vale para duração: deixe Automático.")
        return [(dr.targets(cfg)[0], cast_sql(col, kind, result))], notes
    if fmt == "auto":
        sample = ctx.sample("in")
        head = (
            []
            if sample is None or name not in sample.columns
            else sample[name].drop_nulls().head(200).to_list()
        )
        found = dr.detect_formats([str(v) for v in head], result)
        if not found:
            notes.append(
                "Sem um formato comum nas linhas da última execução: o SQL usa a leitura automática."
            )
            return [(dr.targets(cfg)[0], cast_sql(col, "String", result))], notes
        notes.append(f"Formato achado nas primeiras linhas: {' · '.join(found)}.")
    elif "%" not in fmt:
        raise ValueError(f"Formato '{fmt}' sem códigos: use %d/%m/%Y, %H:%M e parecidos.")
    else:
        found = [fmt]
    text = f"trim(CAST({col} AS VARCHAR))"
    parsed = [_parsed(text, f, result) for f in found]
    expr = parsed[0] if len(parsed) == 1 else f"COALESCE({', '.join(parsed)})"
    return [(dr.targets(cfg)[0], expr)], notes


def _parsed(text: str, fmt: str, result: str) -> str:
    """O texto num formato, no tipo pedido: o mesmo de ``datetime_recipes.parse_with``."""
    parsed = f"try_strptime({text}, {_lit(fmt)})"
    has_clock = any(code in fmt for code in ("%H", "%I", "%M", "%S"))
    if result == "Time":
        return f"CAST({parsed} AS TIME)"
    if result == "Date":
        return f"CAST({parsed} AS DATE)"
    return parsed if has_clock else f"CAST(CAST({parsed} AS DATE) AS TIMESTAMP)"


def _part(expr: str, part: str, kind: str) -> str:
    months = "[" + ", ".join(_lit(m) for m in dr.MONTHS) + "]"
    days = "[" + ", ".join(_lit(d) for d in dr.WEEKDAY_NAMES) + "]"
    return {
        "date": f"CAST({expr} AS DATE)",
        "time": f"CAST({expr} AS TIME)",
        "year": f"year({expr})",
        "month": f"month({expr})",
        "day": f"day({expr})",
        "quarter": f"quarter({expr})",
        "hour": f"hour({expr})",
        "minute": f"minute({expr})",
        "weekday": f"isodow({expr})",
        "week": f"weekofyear({expr})",
        "month_name": f"{months}[month({expr})]",
        "weekday_name": f"{days}[isodow({expr})]",
        "year_month": f"strftime(CAST({expr} AS DATE), '%Y-%m')",
    }[part]


def _parts(cfg: DateTimeStep, source: SqlInput) -> Items:
    name = _need(cfg.column, source, "coluna")
    kind = source.kinds[name]
    if kind not in ("Date", "Datetime", "Time"):
        raise ValueError(f"[{name}] precisa ser data, data e hora ou hora para separar em partes.")
    items = []
    for part, target in dr.part_names(name, cfg.parts):
        if (kind == "Date" and part in dr.NEEDS_TIME) or (kind == "Time" and part in dr.NEEDS_DATE):
            raise ValueError(f"[{name}] não tem a parte '{part}'.")
        items.append((target, _part(f"src.{q(name)}", part, kind)))
    return items


def _diff(ctx: SqlContext, cfg: DateTimeStep, source: SqlInput) -> tuple[Items, _Holidays | None]:
    start = _need(cfg.start, source, "coluna do início")
    a, a_kind = f"src.{q(start)}", source.kinds[start]
    if cfg.end_now:
        b, b_kind = "localtimestamp", "Datetime"
    else:
        end = _need(cfg.end, source, "coluna do fim")
        b, b_kind = f"src.{q(end)}", source.kinds[end]
    [target] = dr.targets(cfg)
    if a_kind == "Time" and b_kind == "Time":
        seconds = f"({_of_day(b, 'Time')} - {_of_day(a, 'Time')})"
    elif "Time" in (a_kind, b_kind):
        raise ValueError("Hora só se compara com hora: as duas colunas precisam ser do mesmo jeito.")
    else:
        seconds = _seconds_between(a, b)
    if cfg.business_days:
        holidays = _Holidays(ctx, cfg, [start] + ([] if cfg.end_now else [cfg.end]))
        da, db = f"CAST({a} AS DATE)", f"CAST({b} AS DATE)"
        count = (
            "len(list_filter(generate_series({lo}, {hi} - INTERVAL 1 DAY, INTERVAL 1 DAY), "
            "lambda d: isodow(d) < 6 AND NOT list_contains(fer.dias, CAST(d AS DATE))))"
        )
        expr = (
            f"CASE WHEN {da} IS NULL OR {db} IS NULL THEN NULL WHEN {db} >= {da} THEN "
            f"{count.format(lo=da, hi=db)} ELSE -{count.format(lo=db, hi=da)} END"
        )
        return [(target, expr)], holidays
    if cfg.unit == "duration":
        return [(target, f"pd_micros({seconds})")], None
    return [(target, f"{seconds} / {dr.UNIT_SECONDS[cfg.unit]}")], None


def _business_add(value: str, kind: str, n: str) -> str:
    """Dias úteis como o DIATRABALHO do Excel: a lista dos dias seguintes (ou anteriores) que são úteis, e o n-ésimo."""
    d = f"CAST({value} AS DATE)"
    useful = "lambda d: isodow(d) < 6 AND NOT list_contains(fer.dias, CAST(d AS DATE))"
    reach = f"CAST(abs({n}) * 2 + 30 AS INTEGER)"
    ahead = f"list_filter(generate_series({d} + 1, {d} + {reach}, INTERVAL 1 DAY), {useful})[{n}]"
    behind = f"list_filter(generate_series({d} - {reach}, {d} - 1, INTERVAL 1 DAY), {useful})[{n}]"
    day = f"CAST(CASE WHEN {n} > 0 THEN {ahead} ELSE {behind} END AS DATE)"
    if kind == "Datetime":
        day = f"CAST({day} AS TIMESTAMP) + (CAST({value} AS TIMESTAMP) - CAST({d} AS TIMESTAMP))"
    return f"CASE WHEN {n} = 0 THEN {value} ELSE {day} END"


def _amount_of(cfg: DateTimeStep, source: SqlInput) -> tuple[str, bool]:
    """Quanto somar, com o sinal: em segundos quando é um tempo (``True``), ou o número na unidade escolhida."""
    column = _need(cfg.amount_column, source, "coluna da quantidade") if cfg.amount_column else ""
    kind = source.kinds[column] if column else None
    timed = dr.shift_by(cfg, kind) == "duration"
    if timed and column:
        amount = f"epoch(src.{q(column)})"
    elif timed:
        amount = repr(dr.typed_duration(cfg.amount_text))
    elif column:
        amount = f"CAST(src.{q(column)} AS DOUBLE)"
    else:
        amount = repr(float(cfg.amount) * (-1 if cfg.direction == "subtract" else 1))
        return amount, False
    return (f"-({amount})" if cfg.direction == "subtract" else amount), timed


def _shift(ctx: SqlContext, cfg: DateTimeStep, source: SqlInput) -> tuple[Items, _Holidays | None]:
    name = _need(cfg.column, source, "coluna")
    kind, value = source.kinds[name], f"src.{q(name)}"
    if kind not in ("Date", "Datetime", "Time", "Duration"):
        raise ValueError(f"[{name}] precisa ser data, data e hora, hora ou duração para somar tempo.")
    amount, timed = _amount_of(cfg, source)
    unit, [target] = cfg.shift_unit, dr.targets(cfg)
    base = {"Time": f"CAST({value} AS TIME)", "Duration": value}.get(kind, f"CAST({value} AS TIMESTAMP)")
    if timed:
        return [(target, f"{base} + pd_micros({amount})")], None
    dr.check_shift(name, kind, unit)
    if kind == "Date" and unit in ("days", "weeks"):
        return [
            (target, f"{value} + CAST(trunc({amount} * {dr.SHIFT_SECONDS[unit] // DAY}) AS INTEGER)")
        ], None
    if unit in dr.SHIFT_SECONDS:
        return [(target, f"{base} + pd_micros({amount} * {dr.SHIFT_SECONDS[unit]})")], None
    if unit in ("months", "years"):
        months = f"CAST(trunc({amount} * {12 if unit == 'years' else 1}) AS INTEGER)"
        expr = f"{value} + to_months({months})"
        return [(target, f"CAST({expr} AS DATE)" if kind == "Date" else expr)], None
    reach = abs(cfg.amount)
    sample = ctx.sample("in")
    if cfg.amount_column and sample is not None and cfg.amount_column in sample.columns:
        reach = float(sample[cfg.amount_column].abs().max() or 0)  # type: ignore[arg-type]
    holidays = _Holidays(ctx, cfg, [name], math.ceil(reach / 200) + 1)
    return [(target, _business_add(value, kind, f"CAST(trunc({amount}) AS BIGINT)"))], holidays


def _round(cfg: DateTimeStep, source: SqlInput) -> Items:
    name = _need(cfg.column, source, "coluna")
    kind, value, period = source.kinds[name], f"src.{q(name)}", cfg.period
    nearest = cfg.round_mode == "nearest"
    [target] = dr.targets(cfg)
    if kind == "Time":
        if period not in dr.SUB_DAY:
            raise ValueError(f"[{name}] é hora: arredonde por minuto, 5, 15 ou 30 minutos, ou por hora.")
        size = dr.PERIOD_SECONDS[period]
        shifted = f"{_of_day(value, 'Time')} + {size / 2 if nearest else 0}"
        return [(target, f"pd_hora_de_seg((floor(({shifted}) / {size}) * {size}) % 86400)")]
    if kind not in ("Date", "Datetime"):
        raise ValueError(f"[{name}] precisa ser data, data e hora ou hora para arredondar.")
    if kind == "Date" and period in dr.SUB_DAY:
        raise ValueError(f"[{name}] é data, sem hora: arredonde por dia, semana ou mês.")
    stamp = f"CAST({value} AS TIMESTAMP)"

    def bucket(x: str) -> str:
        if period in dr.SUB_DAY:
            return f"time_bucket(INTERVAL {dr.PERIOD_SECONDS[period]} SECOND, {x})"
        return f"CAST(date_trunc('{period}', {x}) AS TIMESTAMP)"

    if not nearest:
        expr = bucket(stamp)
    elif period == "month":
        first = bucket(stamp)
        following = f"({first} + INTERVAL 1 MONTH)"
        expr = (
            f"CASE WHEN epoch({stamp}) - epoch({first}) >= (epoch({following}) - epoch({first})) / 2 "
            f"THEN {following} ELSE {first} END"
        )
    else:
        expr = bucket(f"{stamp} + pd_micros({dr.PERIOD_SECONDS[period] / 2})")
    return [(target, f"CAST({expr} AS DATE)" if kind == "Date" else expr)]


def _combine(cfg: DateTimeStep, source: SqlInput) -> Items:
    day = _need(cfg.date_column, source, "coluna da data")
    clock = _need(cfg.time_column, source, "coluna da hora")
    d, t, t_kind = f"src.{q(day)}", f"src.{q(clock)}", source.kinds[clock]
    if source.kinds[day] not in ("Date", "Datetime"):
        raise ValueError(f"[{day}] precisa ser data.")
    if t_kind == "String":
        text = f"trim({t})"
        empty, seconds = f"({t} IS NULL OR {text} = '')", f"pd_hora_seg({text})"
    elif t_kind in ("Time", "Datetime"):
        empty, seconds = f"({t} IS NULL)", _of_day(t, t_kind)
    else:
        raise ValueError(f"[{clock}] precisa ser hora ou texto de hora.")
    if cfg.empty_time == "midnight":
        seconds = f"CASE WHEN {empty} THEN 0 ELSE {seconds} END"
    return [(dr.targets(cfg)[0], f"CAST(CAST({d} AS DATE) AS TIMESTAMP) + pd_micros({seconds})")]


def _bands(cfg: DateTimeStep, source: SqlInput) -> Items:
    name = _need(cfg.column, source, "coluna")
    kind = source.kinds[name]
    if kind not in ("Time", "Datetime"):
        raise ValueError(f"[{name}] precisa ser hora ou data e hora para a faixa de horário.")
    if not cfg.bands:
        raise ValueError("Crie ao menos uma faixa.")
    seconds = _of_day(f"src.{q(name)}", kind)
    bands = [(business_time.clock_seconds(b.start), b.name.strip()) for b in cfg.bands]
    whens = " ".join(f"WHEN {seconds} >= {s} THEN {_lit(label)}" for s, label in reversed(bands[1:]))
    expr = f"CASE WHEN {seconds} IS NULL THEN NULL {whens} ELSE {_lit(bands[0][1])} END"
    return [(dr.targets(cfg)[0], expr)]


def _business(ctx: SqlContext, cfg: DateTimeStep, source: SqlInput) -> tuple[Items, _Holidays]:
    start = _need(cfg.start, source, "coluna do início")
    columns = [start] + ([_need(cfg.end, source, "coluna do fim")] if cfg.end else [])
    if any(source.kinds[c] not in ("Date", "Datetime") for c in columns):
        raise ValueError("O horário comercial precisa de colunas de data e hora.")
    if not any(s.on for s in cfg.week()):
        raise ValueError("Marque ao menos um dia com expediente.")
    holidays = _Holidays(ctx, cfg, columns)
    ws, we, ls, le = (_week_list(cfg, p) for p in ("start", "end", "lunch_start", "lunch_end"))
    if not cfg.end:
        t = f"CAST(src.{q(start)} AS TIMESTAMP)"
        s, dow = _of_day(t, "Datetime"), f"isodow({t})"
        expr = (
            f"({s} >= {ws}[{dow}] AND {s} < {we}[{dow}] AND NOT ({s} >= {ls}[{dow}] AND {s} < {le}[{dow}]) "
            f"AND NOT list_contains(fer.dias, CAST({t} AS DATE)))"
        )
        return [(dr.targets(cfg)[0], expr)], holidays
    if cfg.unit == "days":
        raise ValueError(
            "No tempo útil, escolha minutos, horas ou duração: um dia de expediente não tem 24 horas."
        )
    a, b = f"CAST(src.{q(start)} AS TIMESTAMP)", f"CAST(src.{q(cfg.end)} AS TIMESTAMP)"
    lo, hi = f"least({a}, {b})", f"greatest({a}, {b})"
    first = f"CASE WHEN CAST(d AS DATE) = CAST({lo} AS DATE) THEN {_of_day(lo, 'Datetime')} ELSE 0 END"
    last = f"CASE WHEN CAST(d AS DATE) = CAST({hi} AS DATE) THEN {_of_day(hi, 'Datetime')} ELSE {DAY} END"
    dow = "isodow(d)"
    work = f"greatest(least({last}, {we}[{dow}]) - greatest({first}, {ws}[{dow}]), 0)"
    lunch = f"greatest(least({last}, {le}[{dow}]) - greatest({first}, {ls}[{dow}]), 0)"
    per_day = f"CASE WHEN list_contains(fer.dias, CAST(d AS DATE)) THEN 0 ELSE {work} - {lunch} END"
    days = f"generate_series(CAST({lo} AS DATE), CAST({hi} AS DATE), INTERVAL 1 DAY)"
    total = f"list_sum(list_transform({days}, lambda d: {per_day}))"
    seconds = f"CASE WHEN {a} IS NULL OR {b} IS NULL THEN NULL WHEN {b} < {a} THEN -{total} ELSE {total} END"
    result = f"pd_micros({seconds})" if cfg.unit == "duration" else f"{seconds} / {dr.UNIT_SECONDS[cfg.unit]}"
    return [(dr.targets(cfg)[0], result)], holidays


def _step(ctx: SqlContext, cfg: DateTimeStep, source: SqlInput) -> tuple[Items, _Holidays | None, list[str]]:
    """As colunas de uma operação, os feriados que ela leva e as notas."""
    match cfg.recipe:
        case "convert":
            items, notes = _convert(ctx, cfg, source)
            return items, None, notes
        case "parts":
            return _parts(cfg, source), None, []
        case "diff":
            return *_diff(ctx, cfg, source), []
        case "shift":
            return *_shift(ctx, cfg, source), []
        case "round":
            return _round(cfg, source), None, []
        case "combine":
            return _combine(cfg, source), None, []
        case "bands":
            return _bands(cfg, source), None, []
        case _:
            return *_business(ctx, cfg, source), []


def _after(ctx: SqlContext, cfg: DateTimeStep, source: SqlInput) -> tuple[SqlContext, SqlInput]:
    """O que a operação de baixo encontra: as colunas com os tipos novos e a amostra já transformada (pelo motor, só
    quando alguém pede)."""
    empty = pl.LazyFrame(
        schema={c: _DTYPES.get(source.kinds.get(c, ""), pl.String()) for c in source.columns}
    )
    schema = dr.apply(empty, cfg, lambda _first, _last: []).frame.collect_schema()
    kinds = dict(source.kinds)
    for name in dr.targets(cfg):
        kinds[name] = dr.family(schema[name])
    before: Callable[[str], pl.DataFrame | None] = ctx.sample

    @cache
    def sample(port: str) -> pl.DataFrame | None:
        frame = before(port)
        if frame is None or any(c not in frame.columns for c in source.columns):
            return None
        edits = ctx.holiday_edits
        days = lambda first, last: business_time.holiday_dates(first, last, cfg.place, edits)  # noqa: E731
        return dr.apply(frame.lazy(), cfg, days).frame.collect()

    following = SqlInput(source.block, list(schema.names()), kinds)
    return replace(ctx, inputs={**ctx.inputs, "in": following}, sample=sample), following


@sql_for("prep.datetime")
def datetime_sql(ctx: SqlContext, cfg: DateTimeConfig) -> dict[str, Fragment]:
    source = ctx.input()
    if not cfg.steps:
        raise ValueError("Adicione ao menos uma operação.")
    origin, query = q(source.block), ""
    notes: list[str] = []
    explains: list[str] = []
    for i, step in enumerate(cfg.steps):
        try:
            items, holidays, found = _step(ctx, step, source)
            query = _select(source, origin, items, holidays)
            notes += found + ([holidays.note] if holidays else [])
            explains.append(f"{RECIPES[step.recipe]}: {', '.join(n for n, _e in items)}")
            if i + 1 < len(cfg.steps):
                ctx, source = _after(ctx, step, source)
                origin = f"(\n{query}\n)"
        except ValueError as exc:
            raise dr.step_error(list(cfg.steps), i, exc) from exc
    return {"out": Fragment(query, "; ".join(explains), list(dict.fromkeys(notes)))}
