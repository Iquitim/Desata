"""Join, Summarize, Sort e Unique no DuckDB, com transbordo para o disco (spec 054, RF-5421..5423).

Quando: perfil Alta performance, ou a caixa não cabe (as entradas passam do que cabe para os resultados), com mais de
1 mi de linhas. O resultado é o mesmo do Polars: a mesma ordem (o número da linha desempata), os mesmos nulos e os
mesmos tipos (o resultado é convertido para o esquema que o Polars daria). O que o DuckDB não faz igual fica no Polars.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from prodata.engine import limits
from prodata.engine.duck_frame import to_duck, to_polars
from prodata.nodes.base import NodeContext, NodeOutput

MIN_ROWS = 1_000_000
ROW = "__pd_linha"
TOOLS = ("transform.join", "transform.summarize", "prep.sort", "prep.unique")
NUMERIC_AGGS = {"sum", "mean", "median", "std"}
AGGS = {"sum", "mean", "median", "std", "min", "max", "count", "count_all", "n_unique", "first", "last"}


def wanted(node_type: str, inputs: dict[str, pl.DataFrame], profile: str, budget: int) -> bool:
    """Alta performance, ou a caixa não cabe; e mais de 1 mi de linhas."""
    if node_type not in TOOLS or not inputs:
        return False
    rows = max(df.height for df in inputs.values())
    size = sum(int(df.estimated_size()) for df in inputs.values())
    return rows > MIN_ROWS and (profile == "high" or size > budget)


def _plain(df: pl.DataFrame) -> bool:
    """Tipos que vão e voltam do DuckDB iguais."""
    odd = (pl.List, pl.Array, pl.Struct, pl.Categorical, pl.Enum, pl.Duration, pl.Object, pl.Null)
    return not any(isinstance(dtype, odd) or dtype in odd for dtype in df.schema.values())


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class Engine:
    """Uma conexão por caixa, com o limite de memória e a pasta para transbordar; mede o disco usado."""

    def __init__(self, temp_dir: Path, memory_mb: int) -> None:
        self.temp_dir = temp_dir
        self.memory_mb = max(256, memory_mb)
        self.disk_peak = 0
        temp_dir.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(
            config={"memory_limit": f"{self.memory_mb}MB", "temp_directory": str(temp_dir)}
        )

    def run(self, sql: str, **tables: pl.DataFrame) -> pl.DataFrame:
        for name, df in tables.items():
            self.con.register(name, to_duck(df))
        done = threading.Event()
        watcher = threading.Thread(target=self._watch, args=(done,), daemon=True)
        watcher.start()
        try:
            out = to_polars(self.con.sql(sql))
        finally:
            done.set()
            watcher.join()
            for name in tables:
                self.con.unregister(name)
        return out

    def _watch(self, done: threading.Event) -> None:
        while not done.wait(0.1):
            used = sum(f.stat().st_size for f in self.temp_dir.rglob("*") if f.is_file())
            self.disk_peak = max(self.disk_peak, used)

    def close(self) -> None:
        self.con.close()


def run(node_type: str, ctx: NodeContext, cfg: Any, polars_run: Callable[[NodeContext, Any], NodeOutput],
        temp_dir: Path, memory_mb: int) -> NodeOutput | None:  # fmt: skip
    """A caixa no DuckDB, ou ``None``: a configuração fica no Polars."""
    if not all(_plain(df) for df in ctx.inputs.values()):
        return None
    engine = Engine(temp_dir, memory_mb)
    try:
        out = _dispatch(engine, node_type, ctx, cfg)
    except duckdb.OutOfMemoryException as exc:  # nem transbordando coube: a mensagem do limite (spec 052)
        raise limits.memory_error(engine.memory_mb) from exc
    finally:
        engine.close()
    if out is None:
        return None
    return _typed(out, ctx, cfg, polars_run, engine)


def _dispatch(engine: Engine, node_type: str, ctx: NodeContext, cfg: Any) -> NodeOutput | None:
    match node_type:
        case "prep.sort":
            return _sort(engine, ctx, cfg)
        case "prep.unique":
            return _unique(engine, ctx, cfg)
        case "transform.summarize":
            return _summarize(engine, ctx, cfg)
        case "transform.join":
            return _join(engine, ctx, cfg)
    return None


def _typed(
    out: NodeOutput,
    ctx: NodeContext,
    cfg: Any,
    polars_run: Callable[[NodeContext, Any], NodeOutput],
    engine: Engine,
) -> NodeOutput:
    """Os tipos que o Polars daria: a mesma caixa numa tabela vazia."""
    empty = NodeContext({p: df.head(0) for p, df in ctx.inputs.items()}, {}, ctx.datasets, ctx.exports_dir)
    shapes = polars_run(empty, cfg).tables
    tables = {p: df.select(shapes[p].columns).cast(shapes[p].schema) if p in shapes else df
              for p, df in out.tables.items()}  # fmt: skip
    motor = {"nome": "DuckDB", "memoria_mb": engine.memory_mb, "disco": engine.disk_peak}
    return NodeOutput(tables=tables, extra={**out.extra, "motor": motor})


def _indexed(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_row_index(ROW)


def _sort(engine: Engine, ctx: NodeContext, cfg: Any) -> NodeOutput | None:
    df = ctx.input()
    items = [s for s in cfg.sorts if s.column]
    if not items or any(s.column not in df.columns for s in items):
        return None  # o Polars dá a mensagem de sempre
    order = ", ".join(f"{_q(s.column)} {'DESC' if s.descending else 'ASC'} NULLS LAST" for s in items)
    cols = ", ".join(_q(c) for c in df.columns)
    out = engine.run(f"SELECT {cols} FROM t ORDER BY {order}, {ROW}", t=_indexed(df))
    return NodeOutput(tables={"out": out})


def _unique(engine: Engine, ctx: NodeContext, cfg: Any) -> NodeOutput | None:
    df = ctx.input()
    if any(k not in df.columns for k in cfg.keys):
        return None
    keys = ", ".join(_q(k) for k in (cfg.keys or df.columns))
    cols = ", ".join(_q(c) for c in df.columns)
    marked = f"SELECT *, ROW_NUMBER() OVER (PARTITION BY {keys} ORDER BY {ROW}) = 1 AS __pd_primeira FROM t"
    both = engine.run(f"SELECT {cols}, __pd_primeira FROM ({marked}) ORDER BY {ROW}", t=_indexed(df))
    first = both["__pd_primeira"]
    data = both.drop("__pd_primeira")
    return NodeOutput(tables={"U": data.filter(first), "D": data.filter(~first)})


def _agg_sql(item: Any, schema: pl.Schema) -> str | None:
    col = _q(item.column) if item.column else ""
    alias = _q(item.alias.strip() or f"{item.agg}_{item.column}")
    if item.agg not in AGGS:
        return None
    if item.agg == "count_all":
        return f"COUNT(*) AS {alias}"
    dtype = schema[item.column]
    if item.agg in NUMERIC_AGGS and not dtype.is_numeric():
        return None  # data e texto: o Polars recusa ou calcula de outro jeito
    match item.agg:
        case "sum":
            return f"COALESCE(SUM({col}), 0) AS {alias}"
        case "mean":
            return f"AVG({col}) AS {alias}"
        case "median":
            return f"MEDIAN({col}) AS {alias}"
        case "std":
            return f"STDDEV_SAMP({col}) AS {alias}"
        case "min" | "max":
            return f"{item.agg.upper()}({col}) AS {alias}"
        case "count":
            return f"COUNT({col}) AS {alias}"
        case "n_unique":  # o vazio conta como um valor, como no Polars
            return f"(COUNT(DISTINCT {col}) + CASE WHEN COUNT(*) > COUNT({col}) THEN 1 ELSE 0 END) AS {alias}"
        case "first":
            return f"FIRST({col} ORDER BY {ROW}) AS {alias}"
        case "last":
            return f"LAST({col} ORDER BY {ROW}) AS {alias}"
    return None


def _summarize(engine: Engine, ctx: NodeContext, cfg: Any) -> NodeOutput | None:
    df = ctx.input()
    items = [a for a in cfg.aggregations if a.column or a.agg == "count_all"]
    if any(c not in df.columns for c in cfg.group_by) or any(
        a.agg != "count_all" and a.column not in df.columns for a in items
    ):
        return None
    parts = [_agg_sql(a, df.schema) for a in items] or ["COUNT(*) AS linhas"]
    if any(p is None for p in parts):
        return None
    aggs = ", ".join(str(p) for p in parts)
    if not cfg.group_by:
        return NodeOutput(tables={"out": engine.run(f"SELECT {aggs} FROM t", t=_indexed(df))})
    groups = ", ".join(_q(c) for c in cfg.group_by)
    sql = f"SELECT {groups}, {aggs} FROM t GROUP BY {groups} ORDER BY MIN({ROW})"  # grupos na ordem em que aparecem
    return NodeOutput(tables={"out": engine.run(sql, t=_indexed(df))})


def _join(engine: Engine, ctx: NodeContext, cfg: Any) -> NodeOutput | None:
    from prodata.nodes import transform

    if cfg.match != "exact":
        return None
    left, right = ctx.input("L"), ctx.input("R")
    keys = [k for k in cfg.keys if k.left and k.right]
    if not keys or any(k.left not in left.columns or k.right not in right.columns for k in keys):
        return None
    if any(left.schema[k.left] != right.schema[k.right] or k.day_match for k in keys):
        return None  # o Polars dá o erro claro, ou junta pelo dia (spec 062)
    clashes = {c: f"{cfg.right_prefix}{c}" for c in right.columns if c in left.columns}
    on = " AND ".join(f"l.{_q(k.left)} = r.{_q(clashes.get(k.right, k.right))}" for k in keys)
    lcols = ", ".join(f"l.{_q(c)}" for c in left.columns)
    rnamed = right.rename(clashes)
    rcols = ", ".join(f"r.{_q(c)}" for c in rnamed.columns)
    lt, rt = _indexed(left), _indexed(rnamed)
    joined = engine.run(
        f"SELECT {lcols}, {rcols} FROM l JOIN r ON {on} ORDER BY l.{ROW}, r.{ROW}", l=lt, r=rt
    )
    only_left = engine.run(
        f"SELECT {lcols} FROM l WHERE NOT EXISTS (SELECT 1 FROM r WHERE {on}) ORDER BY l.{ROW}", l=lt, r=rt
    )
    only_right = engine.run(
        f"SELECT {', '.join(f'r.{_q(c)}' for c in rnamed.columns)} FROM r "
        f"WHERE NOT EXISTS (SELECT 1 FROM l WHERE {on}) ORDER BY r.{ROW}",
        l=lt,
        r=rt,
    ).rename({v: k for k, v in clashes.items()})
    return transform.join_finish(left, right, cfg, joined, only_left, only_right)
