"""O SQL da caixa Data e hora (spec 062, RF-6250): o mesmo resultado do motor, cartão a cartão.

Dias úteis e tempo útil levam os feriados como tabela no próprio SQL (``VALUES``), com os anos escritos na nota: nada é
cortado em silêncio. O formato achado na conversão vem da última execução da entrada; sem ela, a leitura automática.
"""

from __future__ import annotations

import math
from datetime import date

from prodata.engine import business_time
from prodata.engine import datetime_recipes as dr
from prodata.engine.sql.fragment import Fragment, SqlContext, SqlInput, q, sql_for
from prodata.nodes.datetime_tool import RECIPES, DateTimeConfig
from prodata.nodes.prep_sql import cast_sql

DAY = 86_400
_DUCK = {"Date": "DATE", "Datetime": "TIMESTAMP", "Time": "TIME"}


def _lit(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _need(name: str, source: SqlInput, label: str) -> str:
    if not name:
        raise ValueError(f"Escolha a {label}.")
    if name not in source.columns:
        raise ValueError(f"Coluna [{name}] não existe na entrada.")
    return name


def _of_day(expr: str, kind: str) -> str:
    """Segundos desde a meia-noite (com fração), como ``_seconds_of_day`` do motor."""
    return f"epoch(CAST({expr} AS TIME))" if kind in ("Time", "Datetime") else "0"


def _seconds_between(a: str, b: str) -> str:
    return f"(epoch(CAST({b} AS TIMESTAMP)) - epoch(CAST({a} AS TIMESTAMP)))"


class _Holidays:
    """Os feriados que o SQL leva: os anos vêm da última execução (ou de cinco anos para cada lado de hoje)."""

    def __init__(self, ctx: SqlContext, cfg: DateTimeConfig, columns: list[str], margin: int = 0) -> None:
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


def _select(source: SqlInput, items: list[tuple[str, str]], holidays: _Holidays | None = None) -> str:
    """As colunas que chegam, com as novas no fim e as que já existem trocadas no lugar."""
    replaced = [(n, e) for n, e in items if n in source.columns]
    added = [(n, e) for n, e in items if n not in source.columns]
    star = "src.*"
    if replaced:
        star += " REPLACE (" + ", ".join(f"{e} AS {q(n)}" for n, e in replaced) + ")"
    columns = [star, *(f"{e} AS {q(n)}" for n, e in added)]
    body = ",\n  ".join(columns)
    tail = f"\n{holidays.join()}" if holidays else ""
    return f"SELECT\n  {body}\nFROM {q(source.block)} AS src{tail}"


def _week_list(cfg: DateTimeConfig, pick: str) -> str:
    """O campo do expediente por dia da semana, para indexar por ``isodow`` (1 = segunda)."""
    values = [float(getattr(s, pick)) if s.on else 0.0 for s in cfg.week()]
    return "[" + ", ".join(repr(v) for v in values) + "]"


# ------------------------------------------------------------------ os cartões


def _convert(
    ctx: SqlContext, cfg: DateTimeConfig, source: SqlInput
) -> tuple[list[tuple[str, str]], list[str]]:
    name = _need(cfg.column, source, "coluna")
    kind, result = source.kinds[name], cfg.result_type
    fmt = (cfg.text_format or "auto").strip() or "auto"
    col = f"src.{q(name)}"
    notes: list[str] = []
    if kind != "String" or result == "Duration":
        if fmt != "auto":
            raise ValueError("O formato só vale para texto e não vale para duração: deixe Automático.")
        return [(cfg.target.strip() or name, cast_sql(col, kind, result))], notes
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
            return [(cfg.target.strip() or name, cast_sql(col, "String", result))], notes
        notes.append(f"Formato achado nas primeiras linhas: {' · '.join(found)}.")
    elif "%" not in fmt:
        raise ValueError(f"Formato '{fmt}' sem códigos: use %d/%m/%Y, %H:%M e parecidos.")
    else:
        found = [fmt]
    text = f"trim(CAST({col} AS VARCHAR))"
    parsed = [_parsed(text, f, result) for f in found]
    expr = parsed[0] if len(parsed) == 1 else f"COALESCE({', '.join(parsed)})"
    return [(cfg.target.strip() or name, expr)], notes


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


def _parts(cfg: DateTimeConfig, source: SqlInput) -> list[tuple[str, str]]:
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


def _diff(
    ctx: SqlContext, cfg: DateTimeConfig, source: SqlInput
) -> tuple[list[tuple[str, str]], _Holidays | None]:
    start = _need(cfg.start, source, "coluna do início")
    a, a_kind = f"src.{q(start)}", source.kinds[start]
    if cfg.end_now:
        b, b_kind = "localtimestamp", "Datetime"
    else:
        end = _need(cfg.end, source, "coluna do fim")
        b, b_kind = f"src.{q(end)}", source.kinds[end]
    target = cfg.target.strip() or (
        "dias_uteis_entre" if cfg.business_days else f"{dr.UNIT_NAME[cfg.unit]}_entre"
    )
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


def _shift(
    ctx: SqlContext, cfg: DateTimeConfig, source: SqlInput
) -> tuple[list[tuple[str, str]], _Holidays | None]:
    name = _need(cfg.column, source, "coluna")
    kind, value = source.kinds[name], f"src.{q(name)}"
    if kind not in ("Date", "Datetime", "Time"):
        raise ValueError(f"[{name}] precisa ser data, data e hora ou hora para somar tempo.")
    amount = (
        f"CAST(src.{q(_need(cfg.amount_column, source, 'coluna'))} AS DOUBLE)"
        if cfg.amount_column
        else repr(float(cfg.amount))
    )
    unit, target = cfg.shift_unit, cfg.target.strip() or f"{name}_somado"
    holidays = None
    if kind == "Time":
        if unit not in ("seconds", "minutes", "hours"):
            raise ValueError(f"[{name}] é hora: some segundos, minutos ou horas.")
        expr = f"CAST({value} AS TIME) + pd_micros({amount} * {dr.SHIFT_SECONDS[unit]})"
    elif unit in dr.SHIFT_SECONDS:
        if kind == "Date" and unit in ("days", "weeks"):
            expr = f"{value} + CAST(trunc({amount} * {dr.SHIFT_SECONDS[unit] // DAY}) AS INTEGER)"
        else:
            expr = f"CAST({value} AS TIMESTAMP) + pd_micros({amount} * {dr.SHIFT_SECONDS[unit]})"
    elif unit in ("months", "years"):
        months = f"CAST(trunc({amount} * {12 if unit == 'years' else 1}) AS INTEGER)"
        expr = f"{value} + to_months({months})"
        expr = f"CAST({expr} AS DATE)" if kind == "Date" else expr
    else:
        reach = abs(cfg.amount)
        sample = ctx.sample("in")
        if cfg.amount_column and sample is not None and cfg.amount_column in sample.columns:
            reach = float(sample[cfg.amount_column].abs().max() or 0)  # type: ignore[arg-type]
        holidays = _Holidays(ctx, cfg, [name], math.ceil(reach / 200) + 1)
        expr = _business_add(value, kind, f"CAST(trunc({amount}) AS BIGINT)")
    return [(target, expr)], holidays


def _round(cfg: DateTimeConfig, source: SqlInput) -> list[tuple[str, str]]:
    name = _need(cfg.column, source, "coluna")
    kind, value, period = source.kinds[name], f"src.{q(name)}", cfg.period
    nearest = cfg.round_mode == "nearest"
    target = cfg.target.strip() or f"{name}_{dr.PERIOD_SUFFIX[period]}"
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


def _combine(cfg: DateTimeConfig, source: SqlInput) -> list[tuple[str, str]]:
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
    return [
        (cfg.target.strip() or "data_hora", f"CAST(CAST({d} AS DATE) AS TIMESTAMP) + pd_micros({seconds})")
    ]


def _bands(cfg: DateTimeConfig, source: SqlInput) -> list[tuple[str, str]]:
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
    return [(cfg.target.strip() or f"{name}_faixa", expr)]


def _business(
    ctx: SqlContext, cfg: DateTimeConfig, source: SqlInput
) -> tuple[list[tuple[str, str]], _Holidays]:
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
        return [(cfg.target.strip() or "no_expediente", expr)], holidays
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
    return [(cfg.target.strip() or "tempo_util", result)], holidays


@sql_for("prep.datetime")
def datetime_sql(ctx: SqlContext, cfg: DateTimeConfig) -> dict[str, Fragment]:
    source = ctx.input()
    holidays: _Holidays | None = None
    notes: list[str] = []
    items: list[tuple[str, str]]
    match cfg.recipe:
        case "convert":
            items, notes = _convert(ctx, cfg, source)
        case "parts":
            items = _parts(cfg, source)
        case "diff":
            items, holidays = _diff(ctx, cfg, source)
        case "shift":
            items, holidays = _shift(ctx, cfg, source)
        case "round":
            items = _round(cfg, source)
        case "combine":
            items = _combine(cfg, source)
        case "bands":
            items = _bands(cfg, source)
        case _:
            items, holidays = _business(ctx, cfg, source)
    if holidays is not None:
        notes.append(holidays.note)
    names = ", ".join(n for n, _e in items)
    return {"out": Fragment(_select(source, items, holidays), f"{RECIPES[cfg.recipe]}: {names}", notes)}
