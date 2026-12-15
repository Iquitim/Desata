"""Tempo nos visuais (spec 062, RF-6214): o eixo de data e hora agrupado por hora, dia, semana ou mês, sem o texto
técnico, e a duração (ou a hora do dia) somada e com média em segundos, formatada na tela como duração ou hora.

O eixo vira o rótulo em texto e ganha uma coluna de apoio (``AXIS_KEY``) com o valor que ordena: o começo do período,
a hora do dia ou o próprio valor. ``bi_series`` usa essa coluna para a linha e a área seguirem a ordem do tempo. O
espelho em JavaScript fica em ``web/js/dash_time.js`` (o HTML exportado calcula igual).
"""

from __future__ import annotations

from typing import Any, Literal

import polars as pl

AXIS_KEY = "__pd_eixo"
TimePeriod = Literal["auto", "hour", "hour_of_day", "day", "week", "month"]
PERIOD_LABELS = {
    "auto": "Como está (cada valor)",
    "hour": "Hora (dia a dia)",
    "hour_of_day": "Hora do dia (0h a 23h)",
    "day": "Dia",
    "week": "Semana (começa na segunda)",
    "month": "Mês",
}
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
EMPTY = "(vazio)"
TIMES = ("Date", "Datetime", "Time")


def kind(dtype: pl.DataType) -> str | None:
    """A família de tempo da coluna, ou None."""
    if isinstance(dtype, pl.Datetime):
        return "Datetime"
    if isinstance(dtype, pl.Duration):
        return "Duration"
    if dtype == pl.Date:
        return "Date"
    if dtype == pl.Time:
        return "Time"
    return None


def _two(e: pl.Expr) -> pl.Expr:
    return e.cast(pl.String).str.zfill(2)


def _clock(e: pl.Expr) -> pl.Expr:
    """ "08:05", ou "08:05:30" quando aquele valor tem segundos (cada valor, para o rótulo não depender do resto)."""
    return pl.when(e.dt.second() != 0).then(e.dt.strftime("%H:%M:%S")).otherwise(e.dt.strftime("%H:%M"))


def _stamp(e: pl.Expr) -> pl.Expr:
    return e.dt.strftime("%d/%m/%Y ") + _clock(e)


def duration_text(e: pl.Expr) -> pl.Expr:
    """ "1:30:00", passando de 24 horas ("26:30:00"), com o sinal ("-0:15:00"); o mesmo de ``durationText``."""
    whole = e.dt.total_microseconds().abs() // 1_000_000
    text = (whole // 3600).cast(pl.String) + ":" + _two((whole % 3600) // 60) + ":" + _two(whole % 60)
    return pl.when((e.dt.total_microseconds() < 0) & (whole > 0)).then("-" + text).otherwise(text)


def _month(e: pl.Expr) -> pl.Expr:
    names = pl.lit(pl.Series(MONTHS))
    return names.get(e.dt.month().cast(pl.Int64) - 1) + "/" + e.dt.year().cast(pl.String)


def plain_label(column: str, dtype: pl.DataType) -> pl.Expr:
    """O valor como a pessoa lê, sem agrupar: o mesmo texto no gráfico, na lista do filtro e no clique na barra."""
    col = pl.col(column)
    match kind(dtype):
        case "Datetime":
            text = _stamp(col)
        case "Time":
            text = _clock(col)
        case "Duration":
            text = duration_text(col)
        case _:
            text = col.cast(pl.String)
    return text.fill_null(EMPTY).alias(column)


def _period_error(column: str, family: str, period: str) -> ValueError:
    if family == "Date":
        return ValueError(f"A coluna {column} só tem a data, sem a hora: agrupe por dia, semana ou mês.")
    if family == "Time":
        return ValueError(f"A coluna {column} só tem a hora, sem o dia: agrupe por hora ou deixe como está.")
    return ValueError(
        f"A coluna {column} é uma duração: ela não se agrupa por {PERIOD_LABELS[period].lower()}. "
        "Deixe 'Como está' ou use a duração como valor (soma ou média)."
    )


def axis(column: str, dtype: pl.DataType, period: str) -> tuple[pl.Expr, pl.Expr] | None:
    """Rótulo e chave de ordem do eixo, ou None quando a coluna fica como está (texto, número, data sem agrupar)."""
    family = kind(dtype)
    if family is None or (family == "Date" and period == "auto"):
        return None
    col = pl.col(column)
    if period == "auto":
        return plain_label(column, dtype), col
    by_hour = period in ("hour", "hour_of_day")
    if (family == "Date" and by_hour) or (family == "Time" and not by_hour) or family == "Duration":
        raise _period_error(column, family, period)
    if family == "Time" or period == "hour_of_day":
        key: pl.Expr = col.dt.hour().cast(pl.Int64)
        label = _two(key) + "h"
    elif period == "hour":
        key = col.dt.truncate("1h")
        label = key.dt.strftime("%d/%m/%Y %Hh")
    elif period == "day":
        key = col.dt.date() if family == "Datetime" else col
        label = key.dt.strftime("%d/%m/%Y")
    elif period == "week":
        key = (col.dt.date() if family == "Datetime" else col).dt.truncate("1w")
        label = "sem. " + key.dt.strftime("%d/%m/%y")
    else:
        key = (col.dt.date() if family == "Datetime" else col).dt.truncate("1mo")
        label = _month(key)
    return label.fill_null(EMPTY), key


def seconds(column: str, dtype: pl.DataType) -> pl.Expr | None:
    """Duração em segundos, ou a hora do dia em segundos desde a meia-noite; None para os demais tipos."""
    col = pl.col(column)
    match kind(dtype):
        case "Duration":
            return col.dt.total_microseconds() / 1_000_000
        case "Time":
            return col.cast(pl.Int64) / 1_000_000_000
    return None


def value_kind(dtype: pl.DataType) -> str | None:
    """Como a tela formata o valor agregado: "duration" ou "time" (a hora média, a primeira, a última)."""
    return {"Duration": "duration", "Time": "time"}.get(kind(dtype) or "")


def check_value(column: str, dtype: pl.DataType, agg: str) -> None:
    if kind(dtype) == "Time" and agg == "sum":
        raise ValueError(
            f"Somar a hora do dia ({column}) não dá um número com sentido: use Média, Mínimo ou Máximo. "
            "Para somar tempo, calcule a duração na caixa DateTime (Tempo entre duas)."
        )


def prepare_chart(df: pl.DataFrame, cfg: Any) -> tuple[pl.DataFrame, dict[str, Any]]:
    """A tabela do gráfico com o eixo em texto (e a chave de ordem), a série em texto e os valores em segundos."""
    schema = df.schema
    exprs: list[pl.Expr] = []
    info: dict[str, Any] = {}
    plotted = cfg.chart_type != "scatter"  # na dispersão o eixo X é um número; nas bolhas, a categoria
    if plotted and (made := axis(cfg.x_column, schema[cfg.x_column], cfg.x_period)):
        label, key = made
        exprs += [key.alias(AXIS_KEY), label.alias(cfg.x_column)]
        if cfg.x_period != "auto":
            info["x_period"] = cfg.x_period
    # o eixo e a série de tempo: a tela mostra no modelo de Exibir › Datas (spec 072); o mesmo de dash_time.js
    if plotted and (x_kind := kind(schema[cfg.x_column])) in TIMES:
        info["x_time"] = x_kind.lower()
    if plotted and cfg.series_column in schema and (s_kind := kind(schema[cfg.series_column])) in TIMES:
        info["series_time"] = s_kind.lower()
    if plotted and cfg.series_column in schema and kind(schema[cfg.series_column]) not in (None, "Date"):
        exprs.append(plain_label(cfg.series_column, schema[cfg.series_column]).alias(cfg.series_column))
    if cfg.agg != "count" and cfg.y_column in schema:
        check_value(cfg.y_column, schema[cfg.y_column], cfg.agg)
        if vk := value_kind(schema[cfg.y_column]):
            info["value_kind"] = vk
    for name in {cfg.y_column, *cfg.tip_columns} - {cfg.x_column, cfg.series_column, ""}:
        if name in schema and (as_seconds := seconds(name, schema[name])) is not None:
            exprs.append(as_seconds.alias(name))
    return (df.with_columns(exprs) if exprs else df), info


def prepare_kpi(df: pl.DataFrame, column: str, metric: str) -> tuple[pl.DataFrame, str | None]:
    """O indicador de uma duração ou hora: o valor em segundos, e como a tela formata."""
    if metric in ("count", "n_unique") or column not in df.columns:
        return df, None
    dtype = df.schema[column]
    check_value(column, dtype, metric)
    as_seconds = seconds(column, dtype)
    if as_seconds is None:
        return df, None
    return df.with_columns(as_seconds.alias(column)), value_kind(dtype)


def sql_axis(x: str, kind_name: str, period: str) -> str:
    """O eixo agrupado na consulta base do visual (spec 020): o começo do período ou a hora do dia."""
    if period == "auto" or kind_name not in ("Datetime", "Date", "Time"):
        return x
    if kind_name == "Time" or period == "hour_of_day":
        return f"hour({x})"
    unit = {"hour": "hour", "day": "day", "week": "week", "month": "month"}[period]
    return f"date_trunc('{unit}', {x})"


def sql_value(y: str, kind_name: str) -> str:
    """Duração e hora entram na soma e na média em segundos (o DuckDB não soma INTERVAL nem TIME)."""
    if kind_name in ("Duration", "Time"):
        return f"epoch({y})"
    return y
