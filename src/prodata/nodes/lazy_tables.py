"""Versões em partes do Select, do Summarize e do Join (spec 053, RF-5313).

A mesma lógica do modo memória: o Select usa ``apply_select_lazy`` (as conversões decididas pela coluna inteira numa
passada em partes), o Summarize as mesmas agregações (``_agg_expr``) e o Join as mesmas junções, com a mesma ordem
das linhas (``maintain_order``) e a mesma conta da multiplicação de linhas (``multiplication``).
"""

from __future__ import annotations

import polars as pl

from prodata.nodes import join_keys
from prodata.nodes.base import LazyOutput, NodeContext, lazy_of
from prodata.nodes.combine import multiplication, multiplication_warning
from prodata.nodes.prep import SelectConfig, apply_select_lazy
from prodata.nodes.transform import (
    JoinConfig,
    SummarizeConfig,
    _agg_expr,
    _check_operation,
    _keep_key_side,
)


@lazy_of("prep.select")
def select_lazy(ctx: NodeContext, cfg: SelectConfig) -> LazyOutput:
    out, warnings = apply_select_lazy(ctx.lazy_input(), cfg.fields, cfg.order, cfg.number_format)
    return LazyOutput(tables={"out": out}, extra={"warnings": warnings} if warnings else {})


@lazy_of("transform.summarize")
def summarize_lazy(ctx: NodeContext, cfg: SummarizeConfig) -> LazyOutput:
    lf = ctx.lazy_input()
    schema = lf.collect_schema()
    if missing := [c for c in cfg.group_by if c not in schema]:
        raise ValueError(f"Coluna(s) de agrupamento inexistente(s): {', '.join(missing)}")
    items = [a for a in cfg.aggregations if a.column or a.agg == "count_all"]
    if missing := [a.column for a in items if a.agg != "count_all" and a.column not in schema]:
        raise ValueError(f"Coluna(s) de agregação inexistente(s): {', '.join(missing)}")
    for a in items:
        _check_operation(a, schema)
    exprs = [_agg_expr(a) for a in items] or [pl.len().alias("linhas")]
    out = lf.group_by(cfg.group_by, maintain_order=True).agg(exprs) if cfg.group_by else lf.select(exprs)
    return LazyOutput(tables={"out": out})


def _join_refuse(cfg: JoinConfig) -> str | None:
    if cfg.match == "previous":
        return "A junção pela data anterior mais próxima ordena as duas tabelas inteiras antes de juntar."
    return None


@lazy_of("transform.join", refuse=_join_refuse)
def join_lazy(ctx: NodeContext, cfg: JoinConfig) -> LazyOutput:
    left, right = ctx.lazy_input("L"), ctx.lazy_input("R")
    left_names, right_names = list(left.collect_schema()), list(right.collect_schema())
    keys = [k for k in cfg.keys if k.left and k.right]
    if not keys:
        raise ValueError("Defina ao menos um par de chaves.")
    left_on = [k.left for k in keys]
    right_on = [k.right for k in keys]
    if missing := [c for c in left_on if c not in left_names]:
        raise ValueError(f"Chave(s) inexistente(s) em [L]: {', '.join(missing)}")
    if missing := [c for c in right_on if c not in right_names]:
        raise ValueError(f"Chave(s) inexistente(s) em [R]: {', '.join(missing)}")
    clashes = {c: f"{cfg.right_prefix}{c}" for c in right_names if c in left_names}
    renamed = [clashes.get(k, k) for k in right_on]
    lx, rx, lon, ron = join_keys.prepare(left, right, keys, left.collect_schema(), right.collect_schema())
    joined = lx.join(
        rx.rename(clashes),
        left_on=lon,
        right_on=[clashes.get(k, k) for k in ron],
        how="inner",
        nulls_equal=False,
        coalesce=False,
        maintain_order="left_right",
    ).pipe(join_keys.without_helpers)

    def joined_rows() -> int:  # só quando a chave repete em [R]: conta o J numa passada em partes
        return int(joined.select(pl.len()).collect(engine="streaming").item())

    stats = multiplication(lx, rx, lon, ron, joined_rows)
    names = list(joined.collect_schema())
    joined = _keep_key_side(joined, names, cfg.keys_mode, left_on, right_on, renamed)
    joined, warnings = apply_select_lazy(joined, cfg.fields, cfg.order)
    extra: dict[str, object] = {}
    if stats:
        extra["join_multiplied"] = stats
        if not cfg.allow_multiply:
            warnings = [multiplication_warning(stats), *warnings]
    if warnings:
        extra["warnings"] = warnings
    tables = {
        "L": join_keys.without_helpers(
            lx.join(rx, left_on=lon, right_on=ron, how="anti", maintain_order="left")
        ),
        "J": joined,
        "R": join_keys.without_helpers(
            rx.join(lx, left_on=ron, right_on=lon, how="anti", maintain_order="left")
        ),
    }
    if cfg.stack != "none":
        column = cfg.stack_column.strip()
        frames = [tables[p].with_columns(pl.lit(p).alias(column)) if column else tables[p] for p in cfg.stack]
        tables["U"] = pl.concat(frames, how="diagonal_relaxed")
    return LazyOutput(tables=tables, extra=extra)
