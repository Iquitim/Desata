"""Ferramentas de combinação: Join, Summarize, Union e SQL (DuckDB)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

import duckdb
import polars as pl
from pydantic import BaseModel, Field

from prodata.engine import sandbox
from prodata.engine.profiling import simple_type
from prodata.engine.sql.fragment import (
    ROW_POSITION,
    Fragment,
    NoTranslationError,
    SqlContext,
    join_list,
    numbered,
    q,
    single_select,
    sql_for,
)
from prodata.forms import ui
from prodata.nodes.base import NodeContext, NodeOutput, Port, ToolConfig, tool
from prodata.nodes.prep import SelectField, apply_select
from prodata.nodes.prep_sql import ORDER_NOTE, select_items

# ------------------------------------------------------------------ Join


class JoinKey(BaseModel):
    left: str = Field("", title="Esquerda [L]", json_schema_extra=ui(widget="column", port="L"))
    right: str = Field("", title="Direita [R]", json_schema_extra=ui(widget="column", port="R"))


STACK_LABELS = {
    "none": "Não empilhar",
    "LJR": "L + J + R: tudo (como um full outer join)",
    "LJ": "L + J: toda a esquerda (como um left join)",
    "JR": "J + R: toda a direita (como um right join)",
    "LR": "L + R: só o que não casou",
}
STACK_ON = ["LJR", "LJ", "JR", "LR"]


class JoinConfig(ToolConfig):
    keys: list[JoinKey] = Field(default_factory=lambda: [JoinKey()], title="Chaves de junção")
    # Data anterior mais próxima (spec 049, receita da PTAX): cotações e índices só existem em dias úteis.
    match: Literal["exact", "previous"] = Field(
        "exact",
        title="Como casar",
        description="Na data anterior mais próxima, a última chave pega o valor da direita do mesmo dia ou, sem ele, "
        "do dia anterior mais próximo (como a cotação do último dia útil). As outras chaves continuam iguais.",
        json_schema_extra=ui(
            labels={"exact": "Valores iguais", "previous": "Última chave: a data anterior mais próxima"}
        ),
    )
    keys_mode: Literal["both", "left", "right"] = Field(
        "both",
        title="Colunas da chave no J",
        json_schema_extra=ui(
            labels={
                "both": "As duas (esquerda e direita)",
                "left": "Só da esquerda",
                "right": "Só da direita",
            }
        ),
    )
    # Select embutido no J (spec 019), como no Alteryx: manter, renomear, converter e ordenar.
    fields: list[SelectField] = Field(
        default_factory=list,
        title="Colunas do J",
        description="Colunas não listadas são mantidas como estão.",
        json_schema_extra=ui(widget="select_columns", source="join"),
    )
    order: list[str] = Field(default_factory=list, title="Ordem", json_schema_extra=ui(widget="hidden"))
    right_prefix: str = Field(
        "r_", title="Prefixo para colunas repetidas da direita", json_schema_extra=ui(group="Avançado")
    )
    # Saída U (spec 042): as saídas escolhidas empilhadas pelo nome, como um Union logo depois do Join.
    stack: Literal["none", "LJR", "LJ", "JR", "LR"] = Field(
        "none",
        title="Empilhar saídas na U",
        description="Junta numa saída extra, U, as saídas escolhidas. Colunas com o mesmo nome ficam juntas; "
        "a que falta num lado fica vazia.",
        json_schema_extra=ui(labels=STACK_LABELS),
    )
    stack_column: str = Field(
        "saida",
        title="Coluna com a saída de origem",
        description="Grava L, J ou R em cada linha da U. Vazio = sem a coluna.",
        json_schema_extra=ui(show_if={"stack": ["LJR", "LJ", "JR", "LR"]}),
    )
    allow_multiply: bool = Field(
        False,
        title="Repetição da chave é esperada",
        description="Sem isso, o Join avisa quando a chave repete em [R] e as linhas de [L] se multiplicam no J.",
        json_schema_extra=ui(group="Avançado"),
    )


def _count(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def multiplication(
    left: pl.LazyFrame,
    right: pl.LazyFrame,
    left_on: list[str],
    right_on: list[str],
    joined_rows: Callable[[], int],
) -> dict[str, int] | None:
    """Quantas linhas de [L] viraram quantas no J, quando a chave repete em [R] (spec 033). Sobre planos: o modo
    memória e o grande volume (spec 053) usam a mesma conta, e o tamanho do J só é contado quando a chave repete."""
    count = lambda lf: int(lf.select(pl.len()).collect(engine="streaming").item())  # noqa: E731
    right_keys = right.select(right_on).drop_nulls()
    repeated = right_keys.filter(pl.struct(right_on).is_duplicated()).unique(maintain_order=True)
    repeated_keys = count(repeated)
    if not repeated_keys:
        return None
    matched = count(left.join(right_keys.unique(), left_on=left_on, right_on=right_on, how="semi"))
    rows = joined_rows()
    if rows <= matched:
        return None
    hit = count(left.join(repeated, left_on=left_on, right_on=right_on, how="semi"))
    left_keys = left.select(left_on).drop_nulls()
    both = count(
        left_keys.filter(pl.struct(left_on).is_duplicated())
        .unique()
        .join(repeated, left_on=left_on, right_on=right_on, how="semi")
    )
    return {
        "left_rows": matched,
        "joined_rows": rows,
        "left_hit": hit,
        "repeated_keys": repeated_keys,
        "both_sides": both,
    }


def multiplication_warning(stats: dict[str, int]) -> str:
    text = (
        f"A chave repete em [R] ({_count(stats['repeated_keys'])} valor(es)): "
        f"{_count(stats['left_rows'])} linhas de [L] viraram {_count(stats['joined_rows'])} no J. "
    )
    if stats["both_sides"]:
        return text + (
            f"Em {_count(stats['both_sides'])} valor(es) ela repete dos dois lados, e somas feitas depois "
            "contam em dobro. Resuma um dos lados antes, com Summarize ou Unique."
        )
    return text + (
        "Se [R] é um cadastro, use Unique antes: somas de colunas de [L] feitas depois contam em dobro. "
        "Se a repetição é esperada, marque isso em Avançado."
    )


@tool(
    type="transform.join",
    name="Join",
    category="transform",
    icon="join",
    description="Junta [L] e [R] pelas chaves. Saídas: [L] só na esquerda, [J] combinados, [R] só na direita.",
    config=JoinConfig,
    explainer="join",
    inputs=[Port("L", "L", "Esquerda"), Port("R", "R", "Direita")],
    outputs=[
        Port("L", "L", "Só na esquerda"),
        Port("J", "J", "Combinados"),
        Port("R", "R", "Só na direita"),
        Port("U", "U", "Saídas empilhadas", when={"stack": STACK_ON}),
    ],
    annotate=lambda c: (
        " · ".join(
            f"{k.left} {'≥' if c.match == 'previous' and k is c.keys[-1] else '='} {k.right}"
            for k in c.keys
            if k.left
        )
        + (f" · U = {'+'.join(c.stack)}" if c.stack != "none" else "")
    ),
)
def join(ctx: NodeContext, cfg: JoinConfig) -> NodeOutput:
    left, right = ctx.input("L"), ctx.input("R")
    keys = [k for k in cfg.keys if k.left and k.right]
    if not keys:
        raise ValueError("Defina ao menos um par de chaves.")
    left_on = [k.left for k in keys]
    right_on = [k.right for k in keys]
    if missing := [c for c in left_on if c not in left.columns]:
        raise ValueError(f"Chave(s) inexistente(s) em [L]: {', '.join(missing)}")
    if missing := [c for c in right_on if c not in right.columns]:
        raise ValueError(f"Chave(s) inexistente(s) em [R]: {', '.join(missing)}")

    # Colunas da direita com nome repetido (chaves inclusive) ganham o prefixo. Por padrão o J mantém as
    # chaves dos dois lados (spec 018): uma coluna calculada usada como chave na direita não pode sumir.
    clashes = {c: f"{cfg.right_prefix}{c}" for c in right.columns if c in left.columns}
    renamed_right_keys = [clashes.get(k, k) for k in right_on]
    if cfg.match == "previous":
        return _join_previous(left, right, cfg, left_on, right_on, clashes, renamed_right_keys)
    joined = left.join(
        right.rename(clashes),
        left_on=left_on,
        right_on=renamed_right_keys,
        how="inner",
        nulls_equal=False,
        coalesce=False,
        maintain_order="left_right",  # a mesma ordem nos dois modos (spec 053)
    )
    only_left = left.join(right, left_on=left_on, right_on=right_on, how="anti", maintain_order="left")
    only_right = right.join(left, left_on=right_on, right_on=left_on, how="anti", maintain_order="left")
    return join_finish(left, right, cfg, joined, only_left, only_right)


def join_finish(
    left: pl.DataFrame,
    right: pl.DataFrame,
    cfg: JoinConfig,
    joined: pl.DataFrame,
    only_left: pl.DataFrame,
    only_right: pl.DataFrame,
) -> NodeOutput:
    """O que vem depois da junção, o mesmo no Polars e no DuckDB (spec 054): as chaves no J, o Select, o aviso da
    multiplicação e o empilhamento."""
    keys = [k for k in cfg.keys if k.left and k.right]
    left_on = [k.left for k in keys]
    right_on = [k.right for k in keys]
    clashes = {c: f"{cfg.right_prefix}{c}" for c in right.columns if c in left.columns}
    renamed_right_keys = [clashes.get(k, k) for k in right_on]
    stats = multiplication(left.lazy(), right.lazy(), left_on, right_on, lambda: joined.height)
    joined = _keep_key_side(joined, joined.columns, cfg.keys_mode, left_on, right_on, renamed_right_keys)
    joined, warnings = apply_select(joined, cfg.fields, cfg.order)
    extra: dict[str, object] = {}
    if stats:
        extra["join_multiplied"] = stats
        if not cfg.allow_multiply:
            warnings = [multiplication_warning(stats), *warnings]
    if warnings:
        extra["warnings"] = warnings
    tables = {"L": only_left, "J": joined, "R": only_right}
    if cfg.stack != "none":
        tables["U"] = stack_outputs(tables, cfg.stack, cfg.stack_column.strip())
    return NodeOutput(tables=tables, extra=extra)


def _join_previous(
    left: pl.DataFrame,
    right: pl.DataFrame,
    cfg: JoinConfig,
    left_on: list[str],
    right_on: list[str],
    clashes: dict[str, str],
    renamed: list[str],
) -> NodeOutput:
    """Junta pela data anterior mais próxima (a última chave): o mesmo dia ou, sem ele, o anterior mais próximo.
    Nunca multiplica linhas; o aviso diz quantas usaram uma data anterior (spec 049, RF-4961)."""
    lk, rk = left_on[-1], right_on[-1]
    lt, rt = left.schema[lk], right.schema[rk]
    if lt != rt:
        if lt.is_temporal() and rt.is_temporal():
            right = right.with_columns(
                pl.col(rk).cast(lt)
            )  # a esquerda fica como veio; a direita segue o tipo dela
        elif not (lt.is_numeric() and rt.is_numeric()):
            raise ValueError(
                f"Na data anterior mais próxima, {lk} e {rk} precisam ser do mesmo tipo (data ou número)."
            )
    elif not (lt.is_temporal() or lt.is_numeric()):
        raise ValueError(f"Na data anterior mais próxima, a última chave ({lk}) precisa ser data ou número.")
    row, used = "__pd_linha", "__pd_direita"
    base = left.with_row_index(row)
    sides = right.with_row_index(used).rename(clashes)
    # O Polars descarta a chave de igualdade da direita nesta junção: uma cópia temporária faz o papel dela.
    copies = [f"__pd_igual_{i}" for i in range(len(renamed) - 1)]
    sides = sides.with_columns(pl.col(c).alias(a) for c, a in zip(renamed[:-1], copies, strict=True))
    joined = (
        base.filter(pl.col(lk).is_not_null()).sort(lk)
        .join_asof(sides.filter(pl.col(renamed[-1]).is_not_null()).sort(renamed[-1]), left_on=lk, right_on=renamed[-1],
                   by_left=left_on[:-1] or None, by_right=copies or None, strategy="backward", check_sortedness=False)
        .sort(row)
        .drop(copies, strict=False)  # o Polars já tira as cópias; o strict=False só garante
    )  # fmt: skip
    matched = joined.filter(pl.col(used).is_not_null())
    earlier = matched.filter(pl.col(lk) != pl.col(renamed[-1])).height
    picked = matched[used].unique().to_list()
    kept = matched.drop(row, used)
    joined_out = _keep_key_side(kept, kept.columns, cfg.keys_mode, left_on, right_on, renamed)
    joined_out, warnings = apply_select(joined_out, cfg.fields, cfg.order)
    if earlier:
        warnings = [f"{_count(earlier)} linha(s) sem valor na própria data usaram a data anterior mais próxima de {rk}.",
                    *warnings]  # fmt: skip
    tables = {
        "L": base.join(matched.select(row), on=row, how="anti").drop(row),
        "J": joined_out,
        "R": right.with_row_index(used).filter(~pl.col(used).is_in(picked)).drop(used),
    }
    if cfg.stack != "none":
        tables["U"] = stack_outputs(tables, cfg.stack, cfg.stack_column.strip())
    extra: dict[str, object] = {"warnings": warnings} if warnings else {}
    return NodeOutput(tables=tables, extra=extra)


def stack_outputs(tables: dict[str, pl.DataFrame], parts: str, column: str) -> pl.DataFrame:
    """Saída U: as saídas escolhidas, empilhadas pelo nome das colunas (a que falta num lado fica vazia)."""
    frames = [tables[p].with_columns(pl.lit(p).alias(column)) if column else tables[p] for p in parts]
    return pl.concat(frames, how="diagonal_relaxed")


def _keep_key_side[FrameT: (pl.DataFrame, pl.LazyFrame)](
    joined: FrameT, names: list[str], mode: str, left_on: list[str], right_on: list[str], renamed: list[str]
) -> FrameT:
    """Chaves no J (spec 019): as duas, só a da esquerda (como até a 0.3.8) ou só a da direita.
    Sobrando um lado só, a chave da direita volta ao nome original. Vale para tabela e para plano (spec 053)."""
    if mode == "left":
        return joined.drop(list(dict.fromkeys(renamed)))
    if mode == "right":
        joined = joined.drop(list(dict.fromkeys(left_on)))
        remaining = [c for c in names if c not in left_on]
        back = {r: o for r, o in zip(renamed, right_on, strict=True) if r != o and o not in remaining}
        return joined.rename(back)
    return joined


# ------------------------------------------------------------------ Summarize

AggOp = Literal[
    "sum",
    "mean",
    "median",
    "mode",
    "std",
    "min",
    "max",
    "count",
    "count_all",
    "n_unique",
    "first",
    "last",
    "concat",
]
_AGG_LABELS = {
    "sum": "Soma",
    "mean": "Média",
    "median": "Mediana",
    "mode": "Moda (mais frequente)",
    "std": "Desvio padrão",
    "min": "Mínimo",
    "max": "Máximo",
    "count": "Contagem (não nulos)",
    "count_all": "Contagem (linhas)",
    "n_unique": "Valores distintos",
    "first": "Primeiro",
    "last": "Último",
    "concat": "Concatenar texto",
}


_ANY_TYPE = ["count", "count_all", "n_unique", "first", "last", "mode"]
# O que faz sentido para cada tipo de coluna (spec 026). Número aceita tudo.
AGG_BY_TYPE: dict[str, list[str]] = {
    "String": [*_ANY_TYPE, "concat", "min", "max"],
    "Date": [*_ANY_TYPE, "min", "max"],
    "Datetime": [*_ANY_TYPE, "min", "max"],
    "Boolean": [*_ANY_TYPE, "sum", "mean"],
}


class Aggregation(BaseModel):
    column: str = Field("", title="Coluna", json_schema_extra=ui(widget="column"))
    agg: AggOp = Field(
        "sum",
        title="Operação",
        json_schema_extra=ui(labels=_AGG_LABELS, options_by_type=AGG_BY_TYPE, source="column"),
    )
    alias: str = Field("", title="Nome da saída", json_schema_extra=ui(placeholder="automático"))


class SummarizeConfig(ToolConfig):
    group_by: list[str] = Field(
        default_factory=list,
        title="Agrupar por",
        description="Opcional. Vazio = calcula sobre a tabela inteira (ex.: a soma total de uma coluna).",
        json_schema_extra=ui(widget="columns"),
    )
    aggregations: list[Aggregation] = Field(default_factory=lambda: [Aggregation()], title="Agregações")


def _check_operation(item: Aggregation, schema: pl.Schema) -> None:
    """Só recusa o que o motor não calcula, com uma mensagem clara no lugar do erro técnico."""
    if item.agg == "count_all":
        return
    kind = simple_type(schema[item.column])
    impossible = {
        "String": ("sum", "mean", "median", "std"),
        "Date": ("sum", "std"),
        "Datetime": ("sum", "std"),
    }.get(kind, ())
    if item.agg in impossible:
        name = {"String": "texto", "Date": "data", "Datetime": "data e hora"}[kind]
        raise ValueError(
            f'"{_AGG_LABELS[item.agg]}" não se aplica à coluna [{item.column}], que é de {name}. '
            f"Escolha outra operação, como Contagem ou Valores distintos, ou converta a coluna com um Select."
        )


def _agg_expr(item: Aggregation) -> pl.Expr:
    col = pl.col(item.column)
    alias = item.alias.strip() or f"{item.agg}_{item.column}"
    match item.agg:
        case "sum":
            expr = col.sum()
        case "mean":
            expr = col.mean()
        case "median":
            expr = col.median()
        case "mode":
            # Valor mais frequente; empate → o menor, para o resultado não variar entre execuções.
            expr = col.drop_nulls().mode().sort().first()
        case "std":
            expr = col.std()  # amostral (n - 1), como DESVPAD.A do Excel
        case "min":
            expr = col.min()
        case "max":
            expr = col.max()
        case "count":
            expr = col.count()
        case "count_all":
            expr = pl.len()
        case "n_unique":
            expr = col.n_unique()
        case "first":
            expr = col.first()
        case "last":
            expr = col.last()
        case "concat":
            expr = col.cast(pl.String).drop_nulls().unique(maintain_order=True).str.join(", ")
    return expr.alias(alias)


@tool(
    type="transform.summarize",
    name="Summarize",
    category="transform",
    icon="sigma",
    description="Agrupa e agrega: soma, média, mediana, moda, desvio padrão, mínimo, máximo, contagens e concatenação.",
    config=SummarizeConfig,
    explainer="summarize",
    annotate=lambda c: ("Por " + ", ".join(c.group_by)) if c.group_by else "Total geral",
)
def summarize(ctx: NodeContext, cfg: SummarizeConfig) -> NodeOutput:
    df = ctx.input()
    if missing := [c for c in cfg.group_by if c not in df.columns]:
        raise ValueError(f"Coluna(s) de agrupamento inexistente(s): {', '.join(missing)}")
    items = [a for a in cfg.aggregations if a.column or a.agg == "count_all"]
    if missing := [a.column for a in items if a.agg != "count_all" and a.column not in df.columns]:
        raise ValueError(f"Coluna(s) de agregação inexistente(s): {', '.join(missing)}")
    for a in items:
        _check_operation(a, df.schema)
    exprs = [_agg_expr(a) for a in items] or [pl.len().alias("linhas")]
    out = df.group_by(cfg.group_by, maintain_order=True).agg(exprs) if cfg.group_by else df.select(exprs)
    return NodeOutput(tables={"out": out})


# ------------------------------------------------------------------ Union


class UnionConfig(ToolConfig):
    mode: Literal["by_name", "by_position"] = Field(
        "by_name",
        title="Alinhar colunas",
        json_schema_extra=ui(labels={"by_name": "Pelo nome", "by_position": "Pela posição"}),
    )
    source_column: str = Field(
        "",
        title="Coluna de origem",
        description="Opcional: grava 1 ou 2 indicando de qual entrada veio a linha.",
    )


@tool(
    type="transform.union",
    name="Union",
    category="transform",
    icon="stack",
    description="Empilha as entradas verticalmente, alinhando colunas pelo nome ou pela posição.",
    config=UnionConfig,
    explainer="union",
    inputs=[Port("in1", "1", "Entrada 1"), Port("in2", "2", "Entrada 2", required=False)],
    annotate=lambda c: "Pelo nome" if c.mode == "by_name" else "Pela posição",
)
def union(ctx: NodeContext, cfg: UnionConfig) -> NodeOutput:
    frames = [ctx.inputs[p] for p in ("in1", "in2") if p in ctx.inputs]
    if cfg.source_column:
        frames = [f.with_columns(pl.lit(i + 1).alias(cfg.source_column)) for i, f in enumerate(frames)]
    if cfg.mode == "by_position":
        width = frames[0].width
        if any(f.width != width for f in frames):
            raise ValueError("Para alinhar pela posição as entradas precisam ter o mesmo número de colunas.")
        frames = [
            frames[0],
            *(f.rename(dict(zip(f.columns, frames[0].columns, strict=True))) for f in frames[1:]),
        ]
        return NodeOutput(tables={"out": pl.concat(frames, how="vertical_relaxed")})
    return NodeOutput(tables={"out": pl.concat(frames, how="diagonal_relaxed")})


# ------------------------------------------------------------------ DuckDB SQL


class SqlConfig(ToolConfig):
    sql: str = Field(
        "SELECT *\nFROM input_1\nLIMIT 100",
        title="Consulta",
        description="As entradas estão disponíveis como as tabelas input_1 e input_2.",
        json_schema_extra=ui(widget="sql"),
    )


@tool(
    type="transform.sql_query",
    name="SQL (DuckDB)",
    category="transform",
    icon="terminal",
    description="Uma consulta SELECT em memória sobre as entradas, usando DuckDB.",
    config=SqlConfig,
    inputs=[Port("in", "1", "input_1"), Port("in2", "2", "input_2", required=False)],
    annotate=lambda c: " ".join(c.sql.split())[:40],
)
def sql_query(ctx: NodeContext, cfg: SqlConfig) -> NodeOutput:
    with sandbox.sandboxed_connection() as con:
        # Um fluxo recebido de outra pessoa executa ao abrir: esta caixa consulta, nunca grava.
        if not single_select(con, cfg.sql.strip().rstrip(";")):
            raise ValueError(
                "A caixa SQL aceita só uma consulta SELECT, sem comandos que gravem ou alterem dados."
            )
        con.register("input_1", ctx.input("in"))
        if "in2" in ctx.inputs:
            con.register("input_2", ctx.inputs["in2"])
        sandbox.lock(con)
        try:
            return NodeOutput(tables={"out": con.sql(cfg.sql).pl()})
        except duckdb.Error as exc:
            if sandbox.is_blocked(exc):
                raise ValueError(sandbox.BLOCKED_MESSAGE) from exc
            raise ValueError(str(exc).split("\n\nLINE")[0]) from exc


# ------------------------------------------------------------------ tradução para SQL (spec 020)


@sql_for("transform.join")
def join_sql(ctx: SqlContext, cfg: JoinConfig) -> dict[str, Fragment]:
    left, right = ctx.input("L"), ctx.input("R")
    keys = [k for k in cfg.keys if k.left and k.right]
    if not keys:
        raise ValueError("Defina ao menos um par de chaves.")
    if missing := [k.left for k in keys if k.left not in left.columns]:
        raise ValueError(f"Chave(s) inexistente(s) em [L]: {', '.join(missing)}")
    if missing := [k.right for k in keys if k.right not in right.columns]:
        raise ValueError(f"Chave(s) inexistente(s) em [R]: {', '.join(missing)}")

    condition = " AND ".join(f"l.{q(k.left)} = r.{q(k.right)}" for k in keys)
    renamed = {c: f"{cfg.right_prefix}{c}" if c in left.columns else c for c in right.columns}
    left_keys = {k.left for k in keys}
    right_keys = {k.right for k in keys}
    # (nome como sai do Join, expressão, família), na mesma ordem do motor; o lado das chaves vem depois.
    columns = [
        (c, f"l.{q(c)}", left.kinds[c])
        for c in left.columns
        if not (cfg.keys_mode == "right" and c in left_keys)
    ]
    taken = {c[0] for c in columns}
    for c in right.columns:
        name = renamed[c]
        if c in right_keys:
            if cfg.keys_mode == "left":
                continue
            if cfg.keys_mode == "right" and c not in taken:
                name = c  # sobrou um lado só: a chave volta ao nome original
        columns.append((name, f"r.{q(c)}", right.kinds[c]))
    items, what = select_items(columns, cfg.fields, cfg.order)
    if not items:
        raise ValueError("Todas as colunas do J foram descartadas: sobrou uma tabela sem colunas.")
    label = ", ".join(k.left if k.left == k.right else f"{k.left} = {k.right}" for k in keys)
    sides = f"FROM {q(left.block)} AS l\nINNER JOIN {q(right.block)} AS r\n  ON {condition}"
    only = "SELECT l.*\nFROM {a} AS l\nWHERE NOT EXISTS (\n  SELECT 1 FROM {b} AS r WHERE {c}\n)"
    only_right = "SELECT r.*\nFROM {b} AS r\nWHERE NOT EXISTS (\n  SELECT 1 FROM {a} AS l WHERE {c}\n)"
    names = {"a": q(left.block), "b": q(right.block), "c": condition}
    explain = f"Junta por {label} e mantém as linhas que casaram" + (f"; {', '.join(what)}" if what else "")
    if cfg.match == "previous":  # data anterior mais próxima (spec 049): ASOF JOIN do DuckDB
        sides, only_right, names = _previous_sql(left.block, right.block, keys)
        explain = f"Junta pela data anterior mais próxima ({label})" + (
            f"; {', '.join(what)}" if what else ""
        )
    out = {
        "L": Fragment(only.format(**names), f"Linhas da esquerda sem par em {label}"),
        "J": Fragment(f"SELECT\n  {join_list(items)}\n{sides}", explain),
        "R": Fragment(only_right.format(**names), f"Linhas da direita sem par em {label}"),
    }
    if cfg.stack != "none":
        out["U"] = stack_sql(out, cfg.stack, cfg.stack_column.strip())
    return out


def _previous_sql(left: str, right: str, keys: list[JoinKey]) -> tuple[str, str, dict[str, str]]:
    """A junção pela data anterior mais próxima em SQL: o J com ASOF JOIN; o L, quem não tem data anterior; o R,
    as linhas da direita que nenhuma da esquerda escolheu."""
    same = [f"l.{q(k.left)} = r.{q(k.right)}" for k in keys[:-1]]
    last = keys[-1]
    condition = " AND ".join([*same, f"r.{q(last.right)} <= l.{q(last.left)}"])
    newer = " AND ".join([*(f"r2.{q(k.right)} = r.{q(k.right)}" for k in keys[:-1]),
                          f"r2.{q(last.right)} > r.{q(last.right)}", f"r2.{q(last.right)} <= l.{q(last.left)}"])  # fmt: skip
    on = " AND ".join([*same, f"l.{q(last.left)} >= r.{q(last.right)}"])
    sides = f"FROM {q(left)} AS l\nASOF JOIN {q(right)} AS r\n  ON {on}"
    only_right = (
        "SELECT r.*\nFROM {b} AS r\nWHERE NOT EXISTS (\n  SELECT 1 FROM {a} AS l WHERE {c}\n"
        "    AND NOT EXISTS (SELECT 1 FROM {b} AS r2 WHERE "
        + newer.replace("{", "{{").replace("}", "}}")
        + ")\n)"
    )
    return sides, only_right, {"a": q(left), "b": q(right), "c": condition}


def stack_sql(parts: dict[str, Fragment], chosen: str, column: str) -> Fragment:
    """Saída U em SQL: cada saída escolhida vira uma consulta, empilhadas com UNION ALL BY NAME."""
    tag = (lambda p: f", '{p}' AS {q(column)}") if column else (lambda p: "")
    pieces = [f"SELECT *{tag(p)}\nFROM (\n{_indent(parts[p].sql)}\n)" for p in chosen]
    return Fragment(
        "\nUNION ALL BY NAME\n".join(pieces), f"Empilha as saídas {' + '.join(chosen)} pelo nome das colunas"
    )


def _agg_sql(item: Aggregation) -> str:
    col = q(item.column) if item.column else ""
    positioned = f"ORDER BY {ROW_POSITION}"
    return {
        # Soma de um grupo só com vazios dá 0 no motor, e NULL no SQL puro.
        "sum": f"COALESCE(sum({col}), 0)",
        "mean": f"avg({col})",
        "median": f"median({col})",
        "mode": f"pd_moda(histogram({col}))",
        "std": f"stddev_samp({col})",
        "min": f"min({col})",
        "max": f"max({col})",
        "count": f"count({col})",
        "count_all": "count(*)",
        # O motor conta o vazio como um valor distinto; COUNT(DISTINCT) não.
        "n_unique": f"count(DISTINCT {col}) + CASE WHEN count(*) > count({col}) THEN 1 ELSE 0 END",
        "first": f"first({col} {positioned})",
        "last": f"last({col} {positioned})",
        "concat": f"COALESCE(array_to_string(pd_distintos(list(CAST({col} AS VARCHAR) {positioned}) FILTER (WHERE {col} IS NOT NULL)), ', '), '')",
    }[item.agg]


_AGG_WORDS = {"sum": "Soma", "mean": "Média", "median": "Mediana", "mode": "Moda", "std": "Desvio padrão", "min": "Mínimo", "max": "Máximo",
              "count": "Conta", "count_all": "Conta as linhas", "n_unique": "Distintos", "first": "Primeiro", "last": "Último", "concat": "Junta"}  # fmt: skip


@sql_for("transform.summarize")
def summarize_sql(ctx: SqlContext, cfg: SummarizeConfig) -> dict[str, Fragment]:
    source = ctx.input()
    if missing := [c for c in cfg.group_by if c not in source.columns]:
        raise ValueError(f"Coluna(s) de agrupamento inexistente(s): {', '.join(missing)}")
    items = [a for a in cfg.aggregations if a.column or a.agg == "count_all"]
    if missing := [a.column for a in items if a.agg != "count_all" and a.column not in source.columns]:
        raise ValueError(f"Coluna(s) de agregação inexistente(s): {', '.join(missing)}")
    aggs = [f"{_agg_sql(a)} AS {q(a.alias.strip() or f'{a.agg}_{a.column}')}" for a in items] or [
        "count(*) AS linhas"
    ]
    ordered = any(a.agg in ("first", "last", "concat") for a in items)
    origin = numbered(source.block) if ordered else q(source.block)
    groups = ", ".join(q(c) for c in cfg.group_by)
    sql = f"SELECT\n  {join_list([*[q(c) for c in cfg.group_by], *aggs])}\nFROM {origin}"
    if groups:
        sql += f"\nGROUP BY {groups}"
    words = [f"{_AGG_WORDS[a.agg]} {a.column}".strip() for a in items] or ["Conta as linhas"]
    explain = ", ".join(words) + (
        f", por {', '.join(cfg.group_by)}" if cfg.group_by else ", na tabela inteira"
    )
    return {"out": Fragment(sql, explain, [ORDER_NOTE] if ordered else [])}


@sql_for("transform.union")
def union_sql(ctx: SqlContext, cfg: UnionConfig) -> dict[str, Fragment]:
    frames = [ctx.inputs[p] for p in ("in1", "in2") if p in ctx.inputs]
    if not frames:
        raise ValueError("Conecte ao menos uma entrada.")
    if cfg.mode == "by_position" and any(len(f.columns) != len(frames[0].columns) for f in frames):
        raise ValueError("Para alinhar pela posição as entradas precisam ter o mesmo número de colunas.")
    extra = f", {{i}} AS {q(cfg.source_column)}" if cfg.source_column else ""
    selects = [f"SELECT *{extra.format(i=i + 1)} FROM {q(f.block)}" for i, f in enumerate(frames)]
    glue = "\nUNION ALL\n" if cfg.mode == "by_position" else "\nUNION ALL BY NAME\n"
    how = "pela posição das colunas" if cfg.mode == "by_position" else "pelo nome das colunas"
    return {"out": Fragment(glue.join(selects), f"Empilha {len(frames)} tabelas {how}")}


@sql_for("transform.sql_query")
def sql_query_sql(ctx: SqlContext, cfg: SqlConfig) -> dict[str, Fragment]:
    """A consulta do usuário entra como está, desde que seja um único SELECT (RF-2032)."""
    source = cfg.sql.strip().rstrip(";").strip()
    if not source:
        raise ValueError("Escreva a consulta.")
    with duckdb.connect(":memory:") as con:
        try:
            statements = con.extract_statements(source)
        except duckdb.Error as exc:
            raise ValueError(str(exc).split("\n")[0]) from exc
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise NoTranslationError("Só uma consulta SELECT pode entrar no código gerado.")
    names = {"in": "input_1", "in2": "input_2"}
    aliases = [
        f"{alias} AS (SELECT * FROM {q(ctx.inputs[port].block)})"
        for port, alias in names.items()
        if port in ctx.inputs
    ]
    head = "WITH " + ",\n".join(aliases) + "\n" if aliases else ""
    return {
        "out": Fragment(
            f"{head}SELECT * FROM (\n{source}\n)",
            "Consulta SQL escrita no fluxo",
            ["A consulta foi escrita à mão: revise se ela depende de algo do DuckDB."],
        )
    }


def _indent(sql: str) -> str:
    return "\n".join(f"  {line}" for line in sql.splitlines())
