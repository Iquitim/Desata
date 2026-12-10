"""Consulta paginada das tabelas em cache: busca, filtros exploratórios, ordenação e perfil."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import polars as pl
from pydantic import BaseModel

from prodata.engine import profiling, table_parts
from prodata.engine.as_text import text_expr, text_series
from prodata.engine.cache import ResultCache
from prodata.engine.dates import date_or_error, moment_or_error
from prodata.engine.serialize import json_rows
from prodata.engine.table_parts import Parts
from prodata.errors import InvalidInputError, NotFoundError

FilterOp = Literal[
    "eq", "ne", "gt", "ge", "lt", "le", "between",
    "contains", "not_contains", "starts_with", "ends_with", "in",
    "is_null", "not_null",
]  # fmt: skip


class ExploreFilter(BaseModel):
    """Condição exploratória: só afeta a visualização, nunca o fluxo."""

    column: str
    op: FilterOp
    value: Any = None
    value2: Any = None


def _typed(series_dtype: pl.DataType, raw: Any, column: str) -> Any:
    if raw is None:
        raise InvalidInputError(f"Informe um valor para filtrar '{column}'.")
    if series_dtype.is_numeric():
        try:
            return float(str(raw).replace(",", "."))
        except ValueError as exc:
            raise InvalidInputError(f"'{raw}' não é um número válido para '{column}'.") from exc
    if series_dtype == pl.Boolean:
        return str(raw).strip().lower() in ("true", "1", "sim", "verdadeiro")
    if _is_date(series_dtype):  # spec 040: "07/08/2026" e "2026-08-07" são o mesmo dia; com hora, o instante
        try:
            if isinstance(series_dtype, pl.Datetime):
                return moment_or_error(str(raw), column)
            return date_or_error(str(raw), column)
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from None
    return str(raw)


def _is_date(dtype: pl.DataType) -> bool:
    return dtype == pl.Date or isinstance(dtype, pl.Datetime)


def _expr(f: ExploreFilter, dtype: pl.DataType) -> pl.Expr:
    col = pl.col(f.column)
    if f.op == "is_null":
        return col.is_null()
    if f.op == "not_null":
        return col.is_not_null()

    text = text_expr(col, dtype).str.to_lowercase()
    needle = str(f.value or "").lower()
    match f.op:
        case "contains":
            return text.str.contains(needle, literal=True)
        case "not_contains":
            return ~text.str.contains(needle, literal=True)
        case "starts_with":
            return text.str.starts_with(needle)
        case "ends_with":
            return text.str.ends_with(needle)
        case "in":
            items = f.value if isinstance(f.value, list) else str(f.value or "").split(",")
            values = [str(v).strip() for v in items if str(v).strip()]
            return text_expr(col, dtype).is_in(values)
    if dtype == pl.Time or isinstance(dtype, pl.Duration):
        return _clock_compare(f, dtype)
    return _compare(f, dtype, col)


def _compare(f: ExploreFilter, dtype: pl.DataType, col: pl.Expr) -> pl.Expr:
    """Comparações: números como número, datas como data (spec 040) e textos como texto."""
    if _is_date(dtype):
        value = _typed(dtype, f.value, f.column)
        # data e hora sem hora no valor: compara o dia inteiro; com hora, o instante
        target = col.dt.date() if isinstance(dtype, pl.Datetime) and not isinstance(value, datetime) else col
    else:
        target = col if dtype.is_numeric() or dtype == pl.Boolean else col.cast(pl.String)
    value = _typed(dtype, f.value, f.column)
    match f.op:
        case "eq":
            return target == value
        case "ne":
            return target != value
        case "gt":
            return target > value
        case "ge":
            return target >= value
        case "lt":
            return target < value
        case "le":
            return target <= value
        case _:  # between
            return target.is_between(value, _typed(dtype, f.value2, f.column))


_OPS = {"eq": "==", "ne": "!=", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}


def _clock_compare(f: ExploreFilter, dtype: pl.DataType) -> pl.Expr:
    """Hora e duração comparam como tempo (spec 062): "9:00" antes de "10:00", "1:30" ou "90 min" na duração."""
    from prodata.nodes import filter_time  # aqui: o pacote das ferramentas importa o motor

    col, kind = pl.col(f.column), filter_time.family(dtype)
    try:
        if f.op == "between":
            low = filter_time.compare_expr(col, kind, ">=", str(f.value or ""), f.column)
            return low & filter_time.compare_expr(col, kind, "<=", str(f.value2 or ""), f.column)
        return filter_time.compare_expr(col, kind, _OPS[f.op], str(f.value or ""), f.column)
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from None


def apply_filters[F: (pl.DataFrame, pl.LazyFrame)](df: F, filters: list[ExploreFilter]) -> F:
    if not filters:
        return df
    schema = df.collect_schema()
    missing = [f.column for f in filters if f.column not in schema]
    if missing:
        raise InvalidInputError(f"Coluna(s) inexistente(s) no filtro: {', '.join(missing)}")
    return df.filter(pl.all_horizontal(_expr(f, schema[f.column]).fill_null(False) for f in filters))


UNREADABLE = (
    "O resultado guardado desta caixa não está mais no disco ou estava estragado: execute o fluxo de novo."
)
READ_ERRORS = (OSError, ValueError, pl.exceptions.PolarsError)  # o pyarrow dá ArrowInvalid, um ValueError


def _guarded[T](cache: ResultCache, ids: tuple[str, str, str], work: Callable[[], T]) -> T:
    """Lê a saída; o arquivo do disco estragado dá a mesma mensagem da leitura inteira (e é descartado)."""
    try:
        return work()
    except READ_ERRORS as exc:
        if cache.unreadable(*ids):
            raise InvalidInputError(UNREADABLE) from exc
        raise


def _parts(cache: ResultCache, ids: tuple[str, str, str]) -> Parts:
    parts = _guarded(cache, ids, lambda: cache.parts(*ids))
    if parts is None:
        raise NotFoundError("Sem resultado para esta saída. Execute o fluxo.")
    return parts


def page(
    cache: ResultCache,
    workflow_id: str,
    node_id: str,
    anchor: str,
    *,
    offset: int = 0,
    limit: int = 100,
    search: str = "",
    sort_col: str | None = None,
    sort_desc: bool = False,
    filters: list[ExploreFilter] | None = None,
) -> dict[str, Any]:
    """Uma página da saída, lida lote a lote (spec 053, RF-5316): filtros e busca valem em cada lote; com ordem, fica
    guardado só o que cabe até o fim da página, com os empates na ordem de chegada."""
    ids = (workflow_id, node_id, anchor)
    source = _parts(cache, ids)
    columns = source.columns
    view = source
    if filters:
        missing = [f.column for f in filters if f.column not in source.schema]
        if missing:
            raise InvalidInputError(f"Coluna(s) inexistente(s) no filtro: {', '.join(missing)}")
        view = view.where(
            pl.all_horizontal(_expr(f, source.schema[f.column]).fill_null(False) for f in filters)
        )
    if search.strip() and columns:
        needle = search.strip().lower()
        view = view.where(
            pl.any_horizontal(
                text_expr(pl.col(c), source.schema[c])
                .str.to_lowercase()
                .str.contains(needle, literal=True)
                .fill_null(False)
                for c in columns
            )
        )
    narrowed = bool(filters) or bool(search.strip())
    order = sort_col if sort_col and sort_col in columns else None
    rows, matched = _guarded(cache, ids, lambda: table_parts.page(view, offset, limit, order, sort_desc))
    total = matched if not narrowed else _guarded(cache, ids, source.total_rows)
    # com filtros/busca, o perfil descreve só as linhas visíveis (exploração)
    profile = _guarded(cache, ids, lambda: profiling.profile(view) if narrowed else cache.profile(*ids))
    return {
        "row_count": total,
        "filtered_count": matched,
        "col_count": len(columns),
        "offset": offset,
        "limit": limit,
        "profile": profile,
        "profile_scope": "filtered" if narrowed else "all",
        "rows": json_rows(rows),
    }


def distinct_values(
    cache: ResultCache,
    workflow_id: str,
    node_id: str,
    anchor: str,
    column: str,
    limit: int = 500,
    search: str = "",
) -> dict[str, Any]:
    """Valores distintos de uma coluna da saída, do mais frequente ao menos (spec 015, RF-1503).

    ``search`` filtra no servidor (sem diferenciar maiúsculas): serve para colunas com milhares de valores. Só a coluna
    é lida, lote a lote (spec 053).
    """
    ids = (workflow_id, node_id, anchor)
    source = _parts(cache, ids)
    if column not in source.columns:
        raise InvalidInputError(f"Coluna não encontrada: {column}")

    def count() -> pl.DataFrame:
        counter = table_parts.Counter()
        for batch in source.batches([column]):
            counter.add(text_series(batch[column]))
        return counter.result()

    counts = (
        _guarded(cache, ids, count)
        .drop_nulls("v")
        .rename({"v": "value", "c": "count"})
        .sort(["count", "value"], descending=[True, False])
    )
    total = counts.height
    if search.strip():
        counts = counts.filter(
            pl.col("value")
            .cast(pl.String)
            .str.to_lowercase()
            .str.contains(search.strip().lower(), literal=True)
        )
    return {
        "column": column,
        "distinct": total,
        "matches": counts.height,
        "values": counts.head(limit).with_columns(pl.col("count").cast(pl.Int64)).to_dicts(),
        "truncated": counts.height > limit,
    }
