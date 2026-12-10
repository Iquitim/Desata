"""Filter básico com datas, horas e durações (spec 062, RF-6231 e RF-6232).

As operações novas (entre, nas últimas N, hoje, ontem, neste mês, pela hora do dia) e as comparações numa coluna de
Hora ou de Duração. Cada uma existe duas vezes, lado a lado: como expressão do Polars (o modo memória e o grande
volume, spec 053) e como SQL do DuckDB (o código gerado, spec 020), com o mesmo valor lido do campo.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

import polars as pl

from prodata.engine.convert import duration_seconds_expr
from prodata.engine.dates import date_or_error, moment_or_error
from prodata.engine.sql.fragment import lit
from prodata.ingestion.temporal import time_of_day_seconds

TIME_OPERATORS = ("between", "last_n", "today", "yesterday", "this_month", "time_between")
NO_VALUE = ("today", "yesterday", "this_month")
UNITS = {"hours": "horas", "days": "dias", "months": "meses"}
_SQL_UNIT = {"hours": "HOUR", "days": "DAY", "months": "MONTH"}
_POLARS_UNIT = {"hours": "h", "days": "d", "months": "mo"}
_SQL_OP = {"==": "=", "!=": "<>"}


def family(dtype: pl.DataType) -> str:
    """O tipo da coluna com os nomes do SQL (``fragment.kind_of``): os dois lados decidem igual."""
    if dtype.is_integer():
        return "Int"
    if dtype.is_float():
        return "Float"
    if isinstance(dtype, pl.Datetime):
        return "Datetime"
    if isinstance(dtype, pl.Duration):
        return "Duration"
    for simple, name in (
        (pl.Date, "Date"),
        (pl.Time, "Time"),
        (pl.Boolean, "Boolean"),
        (pl.String, "String"),
    ):
        if dtype == simple:
            return name
    return "Other"


def clock_or_error(text: str, column: str) -> time:
    """ "14:30", "14h30", "2:30 PM" → a hora; senão, o erro que diz como escrever."""
    seconds = pl.select(time_of_day_seconds(pl.lit(text.strip()))).item()
    if seconds is None:
        raise ValueError(f"'{text}' não é uma hora para comparar com a coluna '{column}': escreva 14:30.")
    whole = int(seconds)
    return time(whole // 3600, whole % 3600 // 60, whole % 60)


def span_or_error(text: str, column: str) -> timedelta:
    """ "1:30", "90 min", "2h30", "1,5 h" → a duração; senão, o erro que diz como escrever."""
    seconds = pl.select(duration_seconds_expr(pl.lit(text.strip()))).item()
    if seconds is None:
        raise ValueError(
            f"'{text}' não é uma duração para comparar com a coluna '{column}': escreva 1:30 ou 90 min."
        )
    return timedelta(seconds=float(seconds))


def _value(kind: str, text: str, column: str) -> Any:
    if kind in ("Int", "Float"):
        try:
            return float(text.replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"'{text}' não é um número válido para a coluna '{column}'.") from exc
    if kind == "Date":
        return date_or_error(text, column)
    if kind == "Datetime":
        return moment_or_error(text, column)
    if kind == "Time":
        return clock_or_error(text, column)
    if kind == "Duration":
        return span_or_error(text, column)
    return text


def _micros(span: timedelta) -> int:
    return span.days * 86_400_000_000 + span.seconds * 1_000_000 + span.microseconds


def _sql_literal(value: Any) -> str:
    if isinstance(value, datetime):
        return f"TIMESTAMP {lit(value.isoformat(sep=' '))}"
    if isinstance(value, date):
        return f"DATE {lit(value.isoformat())}"
    if isinstance(value, time):
        return f"TIME {lit(value.isoformat())}"
    if isinstance(value, timedelta):
        return f"to_microseconds({_micros(value)})"
    if isinstance(value, float):
        return repr(value)
    return lit(value)


def compare_expr(s: pl.Expr, kind: str, op: str, text: str, column: str) -> pl.Expr:
    """Uma comparação (==, <, >= …) numa coluna de data e hora (só a data quando o valor não tem hora), hora ou
    duração, ou nas que já existiam."""
    value = _value(kind, text, column)
    if kind == "Datetime" and not isinstance(value, datetime):
        s = s.dt.date()  # só a data: compara o dia, não o instante
    elif kind in ("String", "Other", "Boolean"):
        s = s.cast(pl.String)
    ops = {"==": s.__eq__, "!=": s.__ne__, ">": s.__gt__, ">=": s.__ge__, "<": s.__lt__, "<=": s.__le__}
    return ops[op](pl.lit(value)).fill_null(False)


def compare_sql(column: str, kind: str, op: str, text: str, name: str) -> str:
    value = _value(kind, text, name)
    target = f"CAST({column} AS DATE)" if kind == "Datetime" and not isinstance(value, datetime) else column
    return f"{target} {_SQL_OP.get(op, op)} {_sql_literal(value)}"


def _check(kind: str, op: str, column: str) -> None:
    clock = op == "time_between"
    if clock and kind not in ("Time", "Datetime"):
        raise ValueError(f"'Pela hora do dia' vale para coluna de hora ou de data e hora; [{column}] não é.")
    if op in ("last_n", *NO_VALUE) and kind not in ("Date", "Datetime"):
        raise ValueError(f"Essa opção vale para coluna de data ou de data e hora; [{column}] não é.")


def _last_n(value: str, column: str) -> int:
    try:
        n = int(value.strip())
    except ValueError:
        n = 0
    if n < 1:
        raise ValueError(
            f"Escreva quantos (um número inteiro maior que zero) para 'nas últimas' em [{column}]."
        )
    return n


def time_expr(s: pl.Expr, kind: str, cfg: Any) -> pl.Expr:
    """As operações novas como expressão do Polars."""
    op, column = cfg.operator, cfg.column
    _check(kind, op, column)
    if op == "between":
        return compare_expr(s, kind, ">=", cfg.value, column) & compare_expr(
            s, kind, "<=", cfg.value2, column
        )
    if (
        op == "time_between"
    ):  # do início (incluído) até o fim (fora); com o início depois do fim, passa a meia-noite
        start, end = clock_or_error(cfg.value, column), clock_or_error(cfg.value2, column)
        clock = s.dt.time() if kind == "Datetime" else s
        inside = (clock >= start) & (clock < end) if start <= end else (clock >= start) | (clock < end)
        return inside.fill_null(False)
    today = date.today()
    day = s if kind == "Date" else s.dt.date()
    if op == "today":
        return (day == today).fill_null(False)
    if op == "yesterday":
        return (day == today - timedelta(days=1)).fill_null(False)
    if op == "this_month":
        return ((day.dt.year() == today.year) & (day.dt.month() == today.month)).fill_null(False)
    n = _last_n(cfg.value, column)  # last_n: de N unidades atrás até agora (numa Data, até hoje)
    now = datetime.now() if kind == "Datetime" else today
    since = pl.lit(now).dt.offset_by(f"-{n}{_POLARS_UNIT[cfg.unit]}")
    return ((s >= since) & (s <= pl.lit(now))).fill_null(False)


def time_sql(column: str, kind: str, cfg: Any) -> str:
    """As mesmas operações em SQL do DuckDB, com ``current_date`` e ``localtimestamp`` (o horário deste computador)."""
    op, name = cfg.operator, cfg.column
    _check(kind, op, name)
    if op == "between":
        return f"({compare_sql(column, kind, '>=', cfg.value, name)} AND {compare_sql(column, kind, '<=', cfg.value2, name)})"
    if op == "time_between":
        start, end = clock_or_error(cfg.value, name), clock_or_error(cfg.value2, name)
        clock = f"CAST({column} AS TIME)"
        low, high = f"{clock} >= {_sql_literal(start)}", f"{clock} < {_sql_literal(end)}"
        return f"({low} AND {high})" if start <= end else f"({low} OR {high})"
    day = column if kind == "Date" else f"CAST({column} AS DATE)"
    if op == "today":
        return f"{day} = current_date"
    if op == "yesterday":
        return f"{day} = current_date - 1"
    if op == "this_month":
        return f"date_trunc('month', {day}) = date_trunc('month', current_date)"
    n = _last_n(cfg.value, name)
    now = "localtimestamp" if kind == "Datetime" else "current_date"
    return f"({column} >= {now} - INTERVAL {n} {_SQL_UNIT[cfg.unit]} AND {column} <= {now})"


# --- O campo Operador do Filter ------------------------------------------------------------------------------------

OPERATOR_LABELS = {
    "==": "igual a",
    "!=": "diferente de",
    ">": "maior que",
    ">=": "maior ou igual a",
    "<": "menor que",
    "<=": "menor ou igual a",
    "contains": "contém",
    "starts_with": "começa com",
    "is_null": "é nulo",
    "is_not_null": "não é nulo",
    "is_empty": "está vazio (nulo ou em branco)",
    "is_not_empty": "está preenchido",
    "between": "entre",
    "last_n": "nas últimas…",
    "today": "hoje",
    "yesterday": "ontem",
    "this_month": "neste mês",
    "time_between": "pela hora do dia (entre)",
}
_COMPARE = ["==", "!=", ">", ">=", "<", "<="]
_NULLS = ["is_null", "is_not_null", "is_empty", "is_not_empty"]
_DATES = [
    *_COMPARE,
    "between",
    "last_n",
    "today",
    "yesterday",
    "this_month",
    "contains",
    "starts_with",
    *_NULLS,
]
# Só as operações que fazem sentido para o tipo da coluna (spec 026, ``options_by_type``)
OPERATORS_BY_TYPE = {
    "String": [*_COMPARE, "between", "contains", "starts_with", *_NULLS],
    "Int64": [*_COMPARE, "between", "contains", "starts_with", *_NULLS],
    "Float64": [*_COMPARE, "between", "contains", "starts_with", *_NULLS],
    "Boolean": ["==", "!=", *_NULLS],
    "Date": _DATES,
    "Datetime": [*_DATES, "time_between"],
    "Time": [*_COMPARE, "between", "time_between", *_NULLS],
    "Duration": [">", ">=", "<", "<=", "between", *_NULLS],
}


def annotation(column: str, op: str, value: str, value2: str, unit: str) -> str:
    """O texto da caixa no fluxo para as operações novas."""
    if op == "between":
        return f"[{column}] entre {value} e {value2}"
    if op == "time_between":
        return f"[{column}] das {value} às {value2}"
    if op == "last_n":
        return f"[{column}] nas últimas {value} {UNITS.get(unit, unit)}"
    return f"[{column}] {OPERATOR_LABELS[op]}"
