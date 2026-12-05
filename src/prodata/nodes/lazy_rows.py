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
from prodata.nodes.combine import check_positions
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
from prodata.nodes.transform import UnionConfig, union_origin

_MASK = "__pd_condicao"


def _over(lf: pl.LazyFrame, needed: list[str], apply: Callable[[pl.DataFrame], pl.DataFrame]) -> pl.Expr:
    """O código do modo memória aplicado lote a lote, só sobre as colunas que ele cita (spec 053). As funções da
    linguagem de fórmulas trabalham valor a valor (até ``Sum``, ``Average`` e ``Median`` somam colunas da mesma
    linha), então cada lote dá o mesmo que a tabela inteira. É uma expressão sobre uma estrutura com as colunas
    citadas: o Polars sabe do que ela depende, então as outras colunas passam direto (ou nem são lidas, quando
    ninguém as pede). Antes, o código roda uma vez numa tabela vazia: confere a fórmula (o erro aparece ao montar o
    plano, como no modo memória) e diz os tipos do resultado.

    (Um ``map_batches`` sobre a tabela inteira escondia do Polars as colunas usadas: a leitura trazia todas.)"""
    names = lf.collect_schema().names()
    # sem coluna citada (uma constante), qualquer uma dá o tamanho do lote
    cited = [c for c in dict.fromkeys(needed) if c in names] or names[:1]
    probe = apply(lf.select(cited).head(0).collect())
    dtype = pl.Struct(probe.schema)

    def run(series: pl.Series) -> pl.Series:
        return apply(series.struct.unnest()).cast(probe.schema).to_struct(_PACK)

    return pl.struct(cited).map_batches(run, return_dtype=dtype, is_elementwise=True)


_PACK = "__calculado__"


# ------------------------------------------------------------------ Filter


@lazy_of("prep.filter")
def filter_lazy(ctx: NodeContext, cfg: FilterConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    schema = lf.collect_schema()
    if cfg.mode == "expression":
        if not cfg.expression.strip():
            raise ValueError("Escreva a expressão do filtro.")
        expression = cfg.expression
        mask = _over(
            lf,
            formula.referenced_columns(expression),
            lambda df: pl.DataFrame({_MASK: formula.evaluate_mask(df, expression)}),
        )
        marked = lf.with_columns(mask.struct.field(_MASK).alias(_MASK))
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
    lf = ctx.lazy_input()
    written = _written(rules)
    if not written:
        return LazyOutput(tables={"out": lf})
    cited = [c for rule in rules for c in formula.referenced_columns(rule.get("expression") or "")]
    cited += [
        str(rule.get("existing"))
        for rule in rules
        if rule.get("target") == "existing" and rule.get("existing")
    ]
    pack = _over(lf, cited, lambda df: formula.evaluate_columns(df, rules).select(written))
    # as alteradas ficam no lugar delas e as novas vão para o fim, na ordem das fórmulas, como no modo memória
    out = (
        lf.with_columns(pack.alias(_PACK))
        .with_columns(pl.col(_PACK).struct.field(c).alias(c) for c in written)
        .drop(_PACK)
    )
    return LazyOutput(tables={"out": out})


def _written(rules: list[dict[str, Any]]) -> list[str]:
    """As colunas que as fórmulas criam ou alteram, na ordem (uma regra incompleta é pulada, como no modo memória)."""
    out: list[str] = []
    for rule in rules:
        replace = rule.get("target") == "existing"
        column = (rule.get("existing" if replace else "column") or "").strip()
        if column and (rule.get("expression") or "").strip() and column not in out:
            out.append(column)
    return out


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
    entries = ctx.lazy_group("in")
    frames = [f for _, f in entries]
    if cfg.source_column:
        origin = union_origin(ctx, cfg, [p for p, _ in entries])
        frames = [
            f.with_columns(pl.lit(o).alias(cfg.source_column)) for f, o in zip(frames, origin, strict=True)
        ]
    if cfg.mode == "by_position":
        names = [list(f.collect_schema()) for f in frames]
        check_positions([len(n) for n in names])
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
