"""O valor de qualquer coluna como texto, para buscar, contar e comparar (spec 062).

O polars não converte duração em texto (``cast(pl.String)`` dá erro): a busca da grade, o perfil da coluna e a lista
de valores caíam com uma coluna de Duração. Aqui a duração vira "26:30:00", o mesmo texto da tela e do CSV.
"""

from __future__ import annotations

import polars as pl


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


def text_expr(column: pl.Expr, dtype: pl.DataType) -> pl.Expr:
    """A coluna como texto; a duração como "26:30:00"."""
    if isinstance(dtype, pl.Duration):
        return duration_text_expr(column)
    return column.cast(pl.String)


def text_series(series: pl.Series) -> pl.Series:
    """A série como texto, com o mesmo nome; a duração como "26:30:00"."""
    if not isinstance(series.dtype, pl.Duration):
        return series.cast(pl.String)
    return (
        series.to_frame().select(text_expr(pl.col(series.name), series.dtype).alias(series.name)).to_series()
    )
