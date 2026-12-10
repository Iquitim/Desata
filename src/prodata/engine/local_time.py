"""Data e hora com fuso vira o horário deste computador, sem fuso (spec 062, RF-6203).

O programa trabalha no horário do computador. Uma coluna com fuso ("2026-12-08T17:30:00Z", uma tabela Parquet em UTC)
também quebrava a tela: para mostrar as linhas, o Python precisa da base de fusos (tzdata), que não existe no Windows.
A conversão é feita pelo Polars (que tem a própria base de fusos), e o deslocamento do computador vem do Windows, dia a
dia, para acompanhar um eventual horário de verão.
"""

from __future__ import annotations

import calendar
import time
from datetime import date

import polars as pl

_FIRST_SAFE_YEAR = 1971  # antes de 1970 o Windows não converte (OSError); usa-se o deslocamento de 1971


def _offset_seconds(day: date) -> int:
    """Quanto o relógio do computador está à frente do UTC (negativo no Brasil) ao meio-dia desse dia."""
    year = min(max(day.year, _FIRST_SAFE_YEAR), 3000)
    noon = calendar.timegm((year, day.month, min(day.day, 28 if day.month == 2 else day.day), 12, 0, 0))
    try:
        return int(time.localtime(noon).tm_gmtoff)
    except OSError, OverflowError, ValueError:
        return -time.timezone


def to_local_series(series: pl.Series) -> pl.Series:
    """A série com fuso convertida para o horário deste computador, já sem fuso. Sem fuso, volta como veio."""
    dtype = series.dtype
    if not isinstance(dtype, pl.Datetime) or dtype.time_zone is None:
        return series
    utc = series.dt.convert_time_zone("UTC").dt.replace_time_zone(None)
    days = utc.dt.date()
    offsets = {d: _offset_seconds(d) for d in days.unique().drop_nulls().to_list()}
    shift = days.replace_strict(offsets, default=None, return_dtype=pl.Int64)
    return (
        (utc + (shift * 1_000_000).cast(pl.Duration("us")))
        .alias(series.name)
        .cast(pl.Datetime(dtype.time_unit))
    )


def to_local(column: str, dtype: pl.Datetime) -> pl.Expr:
    """A mesma conversão como expressão, para o modo memória e para a leitura em partes."""
    return pl.col(column).map_batches(
        to_local_series, return_dtype=pl.Datetime(dtype.time_unit), is_elementwise=True
    )


def zoned_columns(schema: pl.Schema | dict[str, pl.DataType]) -> list[str]:
    return [name for name, dtype in schema.items() if isinstance(dtype, pl.Datetime) and dtype.time_zone]


def local_frame(df: pl.DataFrame) -> pl.DataFrame:
    """A tabela sem nenhuma coluna com fuso (rede de proteção da tela: a leitura já converte)."""
    zoned = zoned_columns(df.schema)
    return df.with_columns(to_local_series(df[c]) for c in zoned) if zoned else df
