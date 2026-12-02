"""Versões em partes das caixas linha a linha (spec 053, RF-5313): Filter, Formula, Data Cleansing, Unique, Sort,
Sample, Union e Text To Columns.

Cada uma devolve planos (``LazyFrame``) com a **mesma lógica** do modo memória: as expressões vêm das mesmas funções
(``simple_condition``, ``cleanse_exprs``, ``sort_keys``), e a Formula e o Filter por expressão rodam o mesmo SQL no
DuckDB, que lê e devolve em partes. ``tests/test_streaming_equiv.py`` confere, caixa por caixa, que os dois modos dão a
mesma tabela.
"""

from __future__ import annotations

from typing import Any

import duckdb
import polars as pl

from prodata.engine import formula
from prodata.nodes.base import LazyOutput, NodeContext, NotStreamableError, lazy_of
from prodata.nodes.prep import (
    CleanseConfig,
    FilterConfig,
    FormulaConfig,
    SampleConfig,
    SortConfig,
    UniqueConfig,
    cleanse_exprs,
    simple_condition,
    sort_keys,
)
from prodata.nodes.reshape import MAX_NEW_COLUMNS, TextToColumnsConfig
from prodata.nodes.transform import UnionConfig

_MASK = "__pd_condicao"


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _duck(ctx: NodeContext, lf: pl.LazyFrame, used: list[str]) -> duckdb.DuckDBPyConnection:
    """Uma conexão do DuckDB com só as colunas que a fórmula usa (lidas em partes), como ``t0``. Fica aberta até
    o plano rodar. As outras colunas nunca passam pelo DuckDB, como no modo memória: o tipo delas não muda (e tipos
    que o DuckDB não devolve ao Polars, como a duração, não atrapalham)."""
    con = formula.connect()
    ctx.keep_alive.append(con)
    con.register("t0", lf.select(used) if used else lf.select(pl.lit(None).alias("__pd_vazio")))
    return con


def _side_by_side(lf: pl.LazyFrame, computed: pl.LazyFrame, order: list[str]) -> pl.LazyFrame:
    """Junta as colunas calculadas ao lado das originais, linha a linha (o DuckDB mantém a ordem das linhas:
    ``preserve_insertion_order``), e põe as colunas na ordem do modo memória."""
    names = computed.collect_schema().names()
    return pl.concat([lf.drop(names, strict=False), computed], how="horizontal").select(order)


def _used(expressions: list[str], columns: list[str]) -> list[str]:
    wanted = {c for e in expressions for c in formula.referenced_columns(e)}
    return [c for c in columns if c in wanted]


# ------------------------------------------------------------------ Filter


@lazy_of("prep.filter")
def filter_lazy(ctx: NodeContext, cfg: FilterConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    schema = lf.collect_schema()
    if cfg.mode == "expression":
        if not cfg.expression.strip():
            raise ValueError("Escreva a expressão do filtro.")
        formula.check_columns(cfg.expression, list(schema))
        sql = formula.transpile(cfg.expression)
        con = _duck(ctx, lf, _used([cfg.expression], list(schema)))
        formula._one_command(con, sql)
        mask = con.sql(f"SELECT COALESCE(CAST(({sql}) AS BOOLEAN), FALSE) AS {_quote(_MASK)} FROM t0 AS t")
        marked = _side_by_side(lf, mask.pl(lazy=True), [*schema, _MASK])
    else:
        marked = lf.with_columns(simple_condition(schema, cfg).alias(_MASK))
    return LazyOutput(
        tables={
            "T": marked.filter(pl.col(_MASK)).drop(_MASK),
            "F": marked.filter(~pl.col(_MASK)).drop(_MASK),
        }
    )


# ------------------------------------------------------------------ Formula


@lazy_of("prep.formula")
def formula_lazy(ctx: NodeContext, cfg: FormulaConfig) -> LazyOutput:
    """Cada fórmula vira uma camada de SQL sobre a anterior, como no modo memória (uma fórmula pode usar as colunas
    criadas pelas anteriores). O SQL e a conversão de tipo são os mesmos de ``formula.evaluate_columns``; o DuckDB
    só vê as colunas usadas e devolve só as calculadas."""
    lf = ctx.lazy_input()
    columns = list(lf.collect_schema())
    original = list(columns)
    layers: list[tuple[str, str]] = []  # (coluna, SQL já com a conversão de tipo)
    for rule in (f.model_dump() for f in cfg.formulas):
        replace = rule.get("target") == "existing"
        column = (rule.get("existing" if replace else "column") or "").strip()
        expression = (rule.get("expression") or "").strip()
        if not column or not expression:
            continue
        if replace and column not in columns:
            raise formula.FormulaError(f"A coluna [{column}] não existe para ser alterada.")
        formula.check_columns(expression, columns)
        sql = formula.transpile(expression)
        cast = formula.CASTS.get(rule.get("type") or "Auto")
        layers.append((column, cast.format(sql) if cast else sql))
        if column not in columns:
            columns.append(column)
    if not layers:
        return LazyOutput(tables={"out": lf})
    exprs = [
        e for e in (r.get("expression") or "" for r in (f.model_dump() for f in cfg.formulas)) if e.strip()
    ]
    con = _duck(ctx, lf, _used(exprs, original))
    for _, sql in layers:
        formula._one_command(con, sql)
    query, present = "t0", set(_used(exprs, original))
    for column, sql in layers:
        if column in present:  # troca no lugar, como o with_columns do modo memória
            query = f"(SELECT * REPLACE (({sql}) AS {_quote(column)}) FROM {query} AS t)"
        else:
            query = f"(SELECT *, ({sql}) AS {_quote(column)} FROM {query} AS t)"
            present.add(column)
    changed = list(dict.fromkeys(c for c, _ in layers))
    computed = con.sql(f"SELECT {', '.join(_quote(c) for c in changed)} FROM {query} AS t").pl(lazy=True)
    return LazyOutput(tables={"out": _side_by_side(lf, computed, columns)})


# ------------------------------------------------------------------ Data Cleansing, Unique, Sort, Sample


@lazy_of("prep.cleanse")
def cleanse_lazy(ctx: NodeContext, cfg: CleanseConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    exprs = cleanse_exprs(lf.collect_schema(), cfg)
    return LazyOutput(tables={"out": lf.with_columns(exprs) if exprs else lf})


@lazy_of("prep.unique")
def unique_lazy(ctx: NodeContext, cfg: UniqueConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    columns = list(lf.collect_schema())
    if missing := [k for k in cfg.keys if k not in columns]:
        raise ValueError(f"Coluna(s)-chave inexistente(s): {', '.join(missing)}")
    marked = lf.with_columns(pl.struct(cfg.keys or columns).is_first_distinct().alias(_MASK))
    return LazyOutput(
        tables={
            "U": marked.filter(pl.col(_MASK)).drop(_MASK),
            "D": marked.filter(~pl.col(_MASK)).drop(_MASK),
        }
    )


@lazy_of("prep.sort")
def sort_lazy(ctx: NodeContext, cfg: SortConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    columns = list(lf.collect_schema())
    items = [s for s in cfg.sorts if s.column]
    if missing := [s.column for s in items if s.column not in columns]:
        raise ValueError(f"Coluna(s) inexistente(s): {', '.join(missing)}")
    if not items:
        return LazyOutput(tables={"out": lf})
    by, descending = sort_keys(items)
    return LazyOutput(
        tables={"out": lf.sort(by, descending=descending, nulls_last=True, maintain_order=True)}
    )


@lazy_of("prep.sample")
def sample_lazy(ctx: NodeContext, cfg: SampleConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    match cfg.mode:
        case "first":
            return LazyOutput(tables={"out": lf.head(cfg.n)})
        case "last":
            return LazyOutput(tables={"out": lf.tail(cfg.n)})
        case _:
            raise NotStreamableError(
                "A amostra aleatória sorteia entre todas as linhas: precisa da tabela inteira."
            )


# ------------------------------------------------------------------ Union


@lazy_of("transform.union")
def union_lazy(ctx: NodeContext, cfg: UnionConfig) -> LazyOutput:
    frames = [ctx.lazy_input(p) for p in ("in1", "in2") if p in ctx.lazy_inputs or p in ctx.inputs]
    if cfg.source_column:
        frames = [f.with_columns(pl.lit(i + 1).alias(cfg.source_column)) for i, f in enumerate(frames)]
    if cfg.mode == "by_position":
        names = [list(f.collect_schema()) for f in frames]
        if any(len(n) != len(names[0]) for n in names):
            raise ValueError("Para alinhar pela posição as entradas precisam ter o mesmo número de colunas.")
        frames = [
            frames[0],
            *(
                f.rename(dict(zip(n, names[0], strict=True)))
                for f, n in zip(frames[1:], names[1:], strict=True)
            ),
        ]
        return LazyOutput(tables={"out": pl.concat(frames, how="vertical_relaxed")})
    return LazyOutput(tables={"out": pl.concat(frames, how="diagonal_relaxed")})


# ------------------------------------------------------------------ Text To Columns


@lazy_of("prep.text_to_columns")
def text_to_columns_lazy(ctx: NodeContext, cfg: TextToColumnsConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    columns = list(lf.collect_schema())
    if not cfg.column:
        raise ValueError("Escolha a coluna a dividir.")
    if not cfg.delimiter:
        raise ValueError("Informe o separador.")
    if cfg.column not in columns:
        raise ValueError(f"Coluna(s) inexistente(s): {cfg.column}")
    parts = pl.col(cfg.column).cast(pl.String).str.split(cfg.delimiter.replace("\\t", "\t"))
    if cfg.trim:
        parts = parts.list.eval(pl.element().str.strip_chars())
    if cfg.mode == "rows":
        return LazyOutput(tables={"out": lf.with_columns(parts.alias(cfg.column)).explode(cfg.column)})
    n = cfg.max_parts or int(_longest(lf, parts) or 1)  # quantas colunas: uma passada só para contar
    if n > MAX_NEW_COLUMNS:
        raise ValueError(f"A divisão geraria {n} colunas; o limite é {MAX_NEW_COLUMNS}.")
    names = [f"{cfg.column}_{i + 1}" for i in range(n)]
    out = lf.with_columns(parts.list.get(i, null_on_oob=True).alias(name) for i, name in enumerate(names))
    position = columns.index(cfg.column)
    before = [c for c in columns[:position] if c not in names]
    after = [c for c in columns[position + 1 :] if c not in names]
    original = [cfg.column] if cfg.keep_original else []
    return LazyOutput(tables={"out": out.select([*before, *original, *names, *after])})


def _longest(lf: pl.LazyFrame, parts: pl.Expr) -> Any:
    return lf.select(parts.list.len().max()).collect(engine="streaming").item()
