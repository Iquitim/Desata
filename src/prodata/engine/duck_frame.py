"""Resultado do DuckDB como tabela do Polars, com a duração (spec 062, RF-6226).

A duração vira INTERVAL no DuckDB, e o Polars não lê INTERVAL ("could not import from month_day_nano_interval"): uma
fórmula ``[fim] - [inicio]``, uma coluna de duração repassada pela caixa SQL ou o teste de equivalência quebravam com
esse erro técnico. Aqui o INTERVAL sai em microssegundos e volta como ``pl.Duration``. Um mês do INTERVAL conta 30 dias
(a regra do ``epoch`` do DuckDB); as durações que vêm dos dados não têm meses.
"""

from __future__ import annotations

import duckdb
import polars as pl


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def to_polars(relation: duckdb.DuckDBPyRelation) -> pl.DataFrame:
    intervals = [name for name, kind in zip(relation.columns, relation.types, strict=True)
                 if str(kind).upper() == "INTERVAL"]  # fmt: skip
    if not intervals:
        return relation.pl()
    items = [
        f"CAST(round(epoch({_quoted(n)}) * 1000000) AS BIGINT) AS {_quoted(n)}"
        if n in intervals
        else _quoted(n)
        for n in relation.columns
    ]
    return relation.select(", ".join(items)).pl().with_columns(pl.col(intervals).cast(pl.Duration("us")))
