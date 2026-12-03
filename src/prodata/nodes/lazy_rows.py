"""Versões em partes das caixas linha a linha (spec 053, RF-5313): Filter, Formula, Data Cleansing, Unique, Sort,
Sample, Union e Text To Columns.

Cada uma devolve planos (``LazyFrame``) com a **mesma lógica** do modo memória: as expressões vêm das mesmas funções
(``simple_condition``, ``cleanse_exprs``, ``sort_keys``), e a Formula e o Filter por expressão rodam o próprio código do
modo memória, lote a lote. ``tests/test_streaming_equiv.py`` confere, caixa por caixa, que os dois modos dão a
mesma tabela.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import polars as pl

from prodata.engine import formula
from prodata.nodes.base import LazyOutput, NodeContext, lazy_of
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


def _batches(lf: pl.LazyFrame, apply: Callable[[pl.DataFrame], pl.DataFrame]) -> pl.LazyFrame:
    """O código do modo memória aplicado lote a lote, em partes (spec 053). As funções da linguagem de fórmulas
    trabalham valor a valor (até ``Sum``, ``Average`` e ``Median`` somam colunas da mesma linha), então cada
    lote dá o mesmo que a tabela inteira. Antes, o código roda uma vez numa tabela vazia com as mesmas colunas: confere
    a fórmula (o erro aparece ao montar o plano, como no modo memória) e diz os tipos do resultado.

    (O DuckDB lendo o plano do Polars e devolvendo todas as linhas não fica em partes: com 120 mi de linhas, o pico
    passava de 2 GB. Lote a lote, ficou em ~350 MB.)"""
    schema = apply(lf.head(0).collect()).schema
    return lf.map_batches(lambda df: apply(df).cast(schema), schema=schema, streamable=True)


# ------------------------------------------------------------------ Filter


@lazy_of("prep.filter")
def filter_lazy(ctx: NodeContext, cfg: FilterConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    schema = lf.collect_schema()
    if cfg.mode == "expression":
        if not cfg.expression.strip():
            raise ValueError("Escreva a expressão do filtro.")
        expression = cfg.expression
        marked = _batches(lf, lambda df: df.with_columns(formula.evaluate_mask(df, expression).alias(_MASK)))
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
    """As fórmulas do modo memória (``formula.evaluate_columns``, o mesmo SQL e a mesma conversão de tipo), lote a
    lote: uma fórmula pode usar as colunas criadas pelas anteriores, como no modo memória."""
    rules = [f.model_dump() for f in cfg.formulas]
    return LazyOutput(
        tables={"out": _batches(ctx.lazy_input(), lambda df: formula.evaluate_columns(df, rules))}
    )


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


def _sample_refuse(cfg: SampleConfig) -> str | None:
    if cfg.mode in ("first", "last"):
        return None
    return "A amostra aleatória sorteia entre todas as linhas: precisa da tabela inteira."


@lazy_of("prep.sample", refuse=_sample_refuse)
def sample_lazy(ctx: NodeContext, cfg: SampleConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    return LazyOutput(tables={"out": lf.head(cfg.n) if cfg.mode == "first" else lf.tail(cfg.n)})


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
