"""Ferramentas de preparação: Select, Filter, Formula, Cleansing, Unique, Sort, Sample."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import polars as pl
from pydantic import BaseModel, Field

from prodata.engine import formula, multirow
from prodata.engine.convert import (
    DurationUnit,
    NumberFormat,
    convert,
    convert_expr,
    lost_expr,
    needs_number_format,
    number_votes,
    text_expr,
    time_dropped_expr,
)
from prodata.engine.dates import date_or_error, moment_or_error
from prodata.forms import ui
from prodata.nodes import filter_time
from prodata.nodes.base import NodeContext, NodeOutput, Port, ToolConfig, tool

CastType = Literal["", "Int64", "Float64", "String", "Boolean", "Date", "Datetime", "Time", "Duration"]
_POLARS_TYPES: dict[str, type[pl.DataType]] = {
    "Int64": pl.Int64,
    "Float64": pl.Float64,
    "String": pl.String,
    "Boolean": pl.Boolean,
    "Date": pl.Date,
    "Datetime": pl.Datetime,  # spec 062
    "Time": pl.Time,
    "Duration": pl.Duration,
}
_TYPE_LABELS = {
    "": "Manter",
    "Int64": "Inteiro",
    "Float64": "Decimal",
    "String": "Texto",
    "Boolean": "Booleano",
    "Date": "Data",
    "Datetime": "Data e hora",
    "Time": "Hora",
    "Duration": "Duração",
}
DURATION_UNITS = {"seconds": "segundos", "minutes": "minutos", "hours": "horas", "days": "dias"}

# ------------------------------------------------------------------ Select


class SelectField(BaseModel):
    name: str = ""
    keep: bool = True
    rename: str = ""
    cast: CastType = ""
    # Número → duração (spec 062, RF-6205): em que unidade está o número ("90" minutos, "1,5" horas).
    duration_unit: DurationUnit = "seconds"


class SelectConfig(ToolConfig):
    fields: list[SelectField] = Field(
        default_factory=list,
        title="Colunas",
        description="Colunas não listadas são mantidas como estão.",
        json_schema_extra=ui(widget="select_columns"),
    )
    # Ordem das colunas na saída (spec 018), editada arrastando as linhas da tabela acima.
    # Vazio = ordem de entrada; colunas que não estão na lista vão para o fim, na ordem de entrada.
    order: list[str] = Field(default_factory=list, title="Ordem", json_schema_extra=ui(widget="hidden"))
    # Número em texto (spec 048, RF-4836): o formato é decidido pela coluna; o ambíguo ("1.200") fica brasileiro.
    number_format: Literal["auto", "br", "us"] = Field(
        "auto",
        title="Números no texto",
        description="Ao trocar texto por número. Automático reconhece dados de fora pela coluna; o que for ambíguo fica brasileiro.",
        json_schema_extra=ui(
            labels={"auto": "Automático", "br": "Brasileiro: 1.234,56", "us": "Americano: 1,234.56"}
        ),
    )


@tool(
    type="prep.select",
    name="Select",
    category="prep",
    icon="columns",
    description="Escolhe, renomeia e converte o tipo das colunas.",
    config=SelectConfig,
    annotate=lambda c: f"{sum(not f.keep for f in c.fields)} removida(s)" if c.fields else "Todas as colunas",
)
def select(ctx: NodeContext, cfg: SelectConfig) -> NodeOutput:
    out, warnings = apply_select(ctx.input(), cfg.fields, cfg.order, cfg.number_format)
    return NodeOutput(tables={"out": out}, extra={"warnings": warnings} if warnings else {})


def apply_select(
    df: pl.DataFrame, fields: list[SelectField], order: list[str], number_format: NumberFormat = "auto"
) -> tuple[pl.DataFrame, list[str]]:
    """Manter, renomear, converter e ordenar colunas. Usado pelo Select e pelo Join (spec 019)."""
    if not fields and not order:
        return df, []
    by_name = {f.name: f for f in fields}
    rank = {name: i for i, name in enumerate(order)}
    columns = sorted(df.columns, key=lambda c: (rank.get(c, len(rank)), df.columns.index(c)))
    out: list[pl.Series] = []
    warnings: list[str] = []
    for col in columns:
        rule = by_name.get(col)
        if rule is not None and not rule.keep:
            continue
        series = df[col]
        if rule is not None and rule.cast:
            # Conversão tolerante (spec 018): entende padrão brasileiro, datas em texto e do Excel,
            # e avisa o que não converteu em vez de perder em silêncio.
            result = convert(series, _POLARS_TYPES[rule.cast], number_format, rule.duration_unit)
            series = result.series
            warnings += cast_warnings(
                col, rule.cast, number_format, result.number_format, result.failed, result.examples
            )
            warnings += time_warning(col, result.time_dropped)
        out.append(series.alias((rule.rename.strip() if rule else "") or col))
    return (pl.DataFrame(out) if out else df.clear().select([])), warnings


def time_warning(col: str, dropped: int) -> list[str]:
    """RF-6206: data e hora → data descarta a hora; o aviso diz quantas linhas tinham hora."""
    if not dropped:
        return []
    return [
        f"[{col}] → Data: a hora foi descartada em {dropped} linha(s) que tinham hora diferente de 00:00."
    ]


def cast_warnings(
    col: str, cast: str, number_format: str, decided: str, failed: int, examples: list[str]
) -> list[str]:
    """Os avisos da conversão, os mesmos nos dois modos."""
    warnings = []
    if number_format == "auto" and decided == "us":  # o automático reconheceu dado de fora
        warnings.append(
            f"[{col}] lido no formato americano (1,234.56), como a maioria dos valores da coluna."
        )
    if failed:
        warnings.append(
            f"[{col}] → {_TYPE_LABELS[cast]}: {failed} valor(es) não converteram e ficaram vazios "
            f"(ex.: {', '.join(repr(v) for v in examples)})."
        )
    return warnings


def apply_select_lazy(
    lf: pl.LazyFrame, fields: list[SelectField], order: list[str], number_format: NumberFormat = "auto"
) -> tuple[pl.LazyFrame, list[str]]:
    """``apply_select`` em partes (spec 053, RF-5313). As conversões olham a coluna inteira numa passada só, em
    partes: os votos do formato do número e o que se perderia em cada formato. Os exemplos do que não converteu só
    são buscados quando algo se perdeu."""
    if not fields and not order:
        return lf, []
    schema = lf.collect_schema()
    names = list(schema)
    by_name = {f.name: f for f in fields}
    rank = {name: i for i, name in enumerate(order)}
    columns = sorted(names, key=lambda c: (rank.get(c, len(rank)), names.index(c)))
    kept = [c for c in columns if not (c in by_name and not by_name[c].keep)]
    casts = {c: by_name[c].cast for c in kept if c in by_name and by_name[c].cast}
    key = {c: i for i, c in enumerate(casts)}  # nomes das contagens: a coluna pode ter qualquer nome
    aggs: list[pl.Expr] = []
    for c, cast in casts.items():
        target, source = _POLARS_TYPES[cast], schema[c]
        unit = by_name[c].duration_unit
        if needs_number_format(source, target) and number_format == "auto":
            us, br = number_votes(text_expr(pl.col(c)))
            aggs += [us.alias(f"__pd{key[c]}_us"), br.alias(f"__pd{key[c]}_br")]
            for fmt in ("br", "us"):
                lost = lost_expr(pl.col(c), convert_expr(pl.col(c), source, target, fmt, unit), source)
                aggs.append(lost.sum().alias(f"__pd{key[c]}_lost_{fmt}"))
        else:
            fmt = number_format if number_format != "auto" else "br"
            lost = lost_expr(pl.col(c), convert_expr(pl.col(c), source, target, fmt, unit), source)
            aggs.append(lost.sum().alias(f"__pd{key[c]}_lost_{fmt}"))
        if (dropped := time_dropped_expr(pl.col(c), source, target)) is not None:
            aggs.append(dropped.alias(f"__pd{key[c]}_hora"))
    stats = lf.select(aggs).collect(engine="streaming").row(0, named=True) if aggs else {}
    exprs: list[pl.Expr] = []
    warnings: list[str] = []
    for c in kept:
        rule = by_name.get(c)
        name = (rule.rename.strip() if rule else "") or c
        if c not in casts:
            exprs.append(pl.col(c).alias(name))
            continue
        target, source = _POLARS_TYPES[casts[c]], schema[c]
        decided = ""
        fmt = number_format if number_format != "auto" else "br"
        if needs_number_format(source, target):
            if number_format == "auto":
                fmt = (
                    "us"
                    if int(stats[f"__pd{key[c]}_us"] or 0) > int(stats[f"__pd{key[c]}_br"] or 0)
                    else "br"
                )
            decided = fmt
        converted = convert_expr(pl.col(c), source, target, fmt, by_name[c].duration_unit)  # type: ignore[arg-type]
        failed = int(stats.get(f"__pd{key[c]}_lost_{fmt}") or 0)
        examples: list[str] = []
        if failed:
            rows = lf.filter(lost_expr(pl.col(c), converted, source)).select(pl.col(c))
            examples = [
                str(v) for v in rows.unique(maintain_order=True).head(3).collect(engine="streaming")[c]
            ]
        warnings += cast_warnings(c, casts[c], number_format, decided, failed, examples)
        warnings += time_warning(c, int(stats.get(f"__pd{key[c]}_hora") or 0))
        exprs.append(converted.alias(name))
    if not exprs:
        return lf.select([]).head(0), warnings
    return lf.select(exprs), warnings


# ------------------------------------------------------------------ Filter

Operator = Literal[
    "==",
    "!=",
    ">",
    ">=",
    "<",
    "<=",
    "contains",
    "starts_with",
    "is_null",
    "is_not_null",
    "is_empty",
    "is_not_empty",
    # spec 062: datas, horas e durações (filter_time.py)
    "between",
    "last_n",
    "today",
    "yesterday",
    "this_month",
    "time_between",
]
_NO_VALUE = ("is_null", "is_not_null", "is_empty", "is_not_empty", *filter_time.NO_VALUE)


class FilterConfig(ToolConfig):
    mode: Literal["simple", "expression"] = Field(
        "simple", title="Modo", json_schema_extra=ui(labels={"simple": "Básico", "expression": "Expressão"})
    )
    column: str = Field(
        "", title="Coluna", json_schema_extra=ui(widget="column", show_if={"mode": ["simple"]})
    )
    operator: Operator = Field(
        "==",
        title="Operador",
        json_schema_extra=ui(
            show_if={"mode": ["simple"]},
            labels=filter_time.OPERATOR_LABELS,
            options_by_type=filter_time.OPERATORS_BY_TYPE,
            source="column",
        ),
    )
    value: str = Field(
        "",
        title="Valor",
        json_schema_extra=ui(
            widget="filter_value",  # spec 040: calendário quando a coluna é data
            source="column",  # trocar a coluna redesenha o campo (texto ou calendário)
            show_if={
                "mode": ["simple"],
                "operator": [
                    "==",
                    "!=",
                    ">",
                    ">=",
                    "<",
                    "<=",
                    "contains",
                    "starts_with",
                    "between",
                    "last_n",
                    "time_between",
                ],
            },
        ),
    )
    value2: str = Field(
        "",
        title="Até",
        json_schema_extra=ui(
            widget="filter_value",
            source="column",
            show_if={"mode": ["simple"], "operator": ["between", "time_between"]},
        ),
    )
    unit: Literal["hours", "days", "months"] = Field(
        "days",
        title="Unidade",
        json_schema_extra=ui(labels=filter_time.UNITS, show_if={"operator": ["last_n"]}),
    )
    expression: str = Field(
        "",
        title="Expressão",
        description="Linhas que satisfazem a expressão saem em [T]; as demais em [F].",
        json_schema_extra=ui(
            widget="expression",
            show_if={"mode": ["expression"]},
            placeholder="[status] == 'ATIVO' AND [mrr_mensal] >= 1000",
        ),
    )


def simple_condition(schema: pl.Schema, cfg: FilterConfig) -> pl.Expr:
    """A condição do modo Básico como expressão: a mesma no modo memória e no grande volume (spec 053)."""
    if cfg.column not in schema:
        raise ValueError(
            f"Coluna '{cfg.column}' não existe na entrada." if cfg.column else "Escolha a coluna."
        )
    s = pl.col(cfg.column)
    dtype = schema[cfg.column]
    kind = filter_time.family(dtype)
    if cfg.operator in filter_time.TIME_OPERATORS:  # spec 062
        return filter_time.time_expr(s, kind, cfg)
    if kind in ("Time", "Duration") and cfg.operator in ("==", "!=", ">", ">=", "<", "<="):
        return filter_time.compare_expr(s, kind, cfg.operator, cfg.value, cfg.column)
    if cfg.operator == "is_null":
        return s.is_null()
    if cfg.operator == "is_not_null":
        return s.is_not_null()
    if cfg.operator in ("is_empty", "is_not_empty"):
        empty = (s.cast(pl.String).str.strip_chars(" ") == "").fill_null(True)
        return empty if cfg.operator == "is_empty" else ~empty
    if cfg.operator in ("contains", "starts_with"):
        text = s.cast(pl.String).str.to_lowercase()
        needle = cfg.value.lower()
        mask = (
            text.str.contains(needle, literal=True)
            if cfg.operator == "contains"
            else text.str.starts_with(needle)
        )
        return mask.fill_null(False)

    value: object = cfg.value
    if dtype.is_numeric():
        try:
            value = float(cfg.value.replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"'{cfg.value}' não é um número válido para a coluna '{cfg.column}'.") from exc
    elif dtype == pl.Boolean:
        value = cfg.value.strip().lower() in ("true", "1", "sim", "verdadeiro")
    elif dtype == pl.Date or isinstance(dtype, pl.Datetime):
        # spec 040: data compara como data, nunca como texto ("07/08/2026" contra "2026-08-07")
        value = (
            moment_or_error(cfg.value, cfg.column)
            if isinstance(dtype, pl.Datetime)
            else date_or_error(cfg.value, cfg.column)
        )
        if isinstance(dtype, pl.Datetime) and not isinstance(value, datetime):
            s = s.dt.date()  # só a data: compara o dia, não o instante
    else:
        s = s.cast(pl.String)
    ops = {
        "==": s.__eq__,
        "!=": s.__ne__,
        ">": s.__gt__,
        ">=": s.__ge__,
        "<": s.__lt__,
        "<=": s.__le__,
    }
    return ops[cfg.operator](pl.lit(value)).fill_null(False)


def _filter_annotation(c: FilterConfig) -> str:
    if c.mode == "expression":
        return c.expression
    if c.operator in filter_time.TIME_OPERATORS:
        return filter_time.annotation(c.column, c.operator, c.value, c.value2, c.unit)
    if c.operator in _NO_VALUE:
        return f"[{c.column}] {c.operator.replace('_', ' ')}"
    return f"[{c.column}] {c.operator} {c.value}"


@tool(
    type="prep.filter",
    name="Filter",
    category="prep",
    icon="filter",
    description="Divide os registros: os que atendem à condição saem em [T], os demais em [F].",
    config=FilterConfig,
    outputs=[Port("T", "T", "Verdadeiro"), Port("F", "F", "Falso")],
    annotate=_filter_annotation,
)
def filter_rows(ctx: NodeContext, cfg: FilterConfig) -> NodeOutput:
    df = ctx.input()
    if cfg.mode == "expression":
        if not cfg.expression.strip():
            raise ValueError("Escreva a expressão do filtro.")
        mask = formula.evaluate_mask(df, cfg.expression)
    else:
        mask = df.select(simple_condition(df.schema, cfg)).to_series()
    return NodeOutput(tables={"T": df.filter(mask), "F": df.filter(~mask)})


# ------------------------------------------------------------------ Formula


# Tipo do resultado da Formula e da Multi-Row (spec 062, RF-6225: data e hora, hora e duração também).
ResultType = Literal["Auto", "Float64", "Int64", "String", "Boolean", "Date", "Datetime", "Time", "Duration"]


class FormulaItem(BaseModel):
    target: Literal["new", "existing"] = Field(
        "new",
        title="Resultado em",
        json_schema_extra=ui(
            labels={"new": "Uma coluna nova", "existing": "Uma coluna existente (troca os valores)"}
        ),
    )
    column: str = Field(
        "nova_coluna", title="Nome da coluna nova", json_schema_extra=ui(show_if={"target": ["new"]})
    )
    existing: str = Field(
        "", title="Coluna a alterar", json_schema_extra=ui(widget="column", show_if={"target": ["existing"]})
    )
    type: ResultType = Field(
        "Auto",
        title="Tipo",
        json_schema_extra=ui(labels={"Auto": "Automático", **{k: v for k, v in _TYPE_LABELS.items() if k}}),
    )
    expression: str = Field("", title="Expressão", json_schema_extra=ui(widget="expression"))


class FormulaConfig(ToolConfig):
    formulas: list[FormulaItem] = Field(
        default_factory=lambda: [FormulaItem()],
        title="Fórmulas",
        description="Aplicadas em ordem; uma fórmula pode usar colunas criadas pelas anteriores.",
    )


@tool(
    type="prep.formula",
    name="Formula",
    category="prep",
    icon="function",
    description="Cria ou atualiza colunas com expressões (IF/THEN/ELSE, IIF, funções de texto e matemática).",
    config=FormulaConfig,
    annotate=lambda c: ", ".join(f.existing if f.target == "existing" else f.column for f in c.formulas),
)
def formula_columns(ctx: NodeContext, cfg: FormulaConfig) -> NodeOutput:
    rules = [f.model_dump() for f in cfg.formulas]
    return NodeOutput(tables={"out": formula.evaluate_columns(ctx.input(), rules)})


# ------------------------------------------------------------------ Multi-Row Formula


class SortItem(BaseModel):
    column: str = Field("", title="Coluna", json_schema_extra=ui(widget="column"))
    descending: bool = Field(False, title="Decrescente")


_GUIDED_RECIPES = ["fill", "diff", "pct", "prev", "next", "changed", "mavg", "msum"]
_WINDOW_RECIPES = ["mavg", "msum"]  # média e soma móvel (spec 044)
MAX_WINDOW = 24


class MultiRowConfig(ToolConfig):
    # A receita só escreve a fórmula, na tela: o motor e o SQL leem ``expression``. Fluxos antigos abrem em "custom".
    recipe: Literal["custom", "fill", "diff", "pct", "prev", "next", "changed", "mavg", "msum"] = Field(
        "custom", title="O que você quer fazer?", json_schema_extra=ui(widget="recipe_cards")
    )
    base: str = Field(
        "",
        title="Coluna",
        json_schema_extra=ui(widget="column", show_if={"recipe": _GUIDED_RECIPES}),
    )
    distance: int = Field(
        1,
        ge=1,
        le=multirow.MAX_OFFSET,
        title="Quantas linhas de distância",
        description="1 é a linha vizinha. Em dados mensais, 12 compara com o mesmo mês do ano anterior.",
        json_schema_extra=ui(show_if={"recipe": ["diff", "pct", "prev", "next", "changed"]}),
    )
    window: int = Field(
        3,
        ge=2,
        le=MAX_WINDOW,
        title="Quantas linhas na janela",
        description="A linha atual e as anteriores. Em dados mensais, 3 é a média dos últimos 3 meses.",
        json_schema_extra=ui(show_if={"recipe": _WINDOW_RECIPES}),
    )
    order_by: list[SortItem] = Field(
        default_factory=list,
        title="Ordenar por",
        description='Em que ordem olhar as linhas: "a anterior" depende disso. Vazio = a ordem em que chegam.',
    )
    group_by: list[str] = Field(
        default_factory=list,
        title="Agrupar por",
        description="Opcional: as referências não atravessam grupos. Vazio = a tabela inteira é um grupo só.",
        json_schema_extra=ui(widget="columns"),
    )
    target: Literal["new", "existing"] = Field(
        "new",
        title="Resultado em",
        json_schema_extra=ui(
            labels={"new": "Uma coluna nova", "existing": "Uma coluna existente (troca os valores)"}
        ),
    )
    column: str = Field(
        "nova_coluna", title="Nome da coluna nova", json_schema_extra=ui(show_if={"target": ["new"]})
    )
    existing: str = Field(
        "", title="Coluna a alterar", json_schema_extra=ui(widget="column", show_if={"target": ["existing"]})
    )
    type: ResultType = Field(
        "Auto",
        title="Tipo",
        json_schema_extra=ui(labels={"Auto": "Automático", **{k: v for k, v in _TYPE_LABELS.items() if k}}),
    )
    expression: str = Field(
        "",
        title="Expressão",
        description=(
            "Use [Row-1:coluna] para a linha anterior e [Row+1:coluna] para a seguinte. Na própria coluna, "
            "[Row-1:…] usa o valor já calculado. Ex.: IF IsNull([uf]) THEN [Row-1:uf] ELSE [uf] ENDIF."
        ),
        json_schema_extra=ui(widget="expression", multirow=True, show_if={"recipe": ["custom"]}),
    )
    missing: Literal["null", "empty"] = Field(
        "null",
        title="Linha que não existe vale",
        description="Antes da primeira ou depois da última linha.",
        # Média e soma móvel: com 0 no lugar da linha que falta, a conta sairia errada; a receita fixa "vazio".
        json_schema_extra=ui(
            labels={"null": "Vazio (nulo)", "empty": "0 ou texto vazio"},
            show_if={"recipe": ["custom", *(r for r in _GUIDED_RECIPES if r not in _WINDOW_RECIPES)]},
        ),
    )


@tool(
    type="prep.multirow",
    name="Multi-Row Formula",
    category="prep",
    icon="function",
    description=(
        "Olha outras linhas: preencher para baixo, diferença e variação para a anterior, o que mudou, "
        "média e soma móvel (LAG, LEAD e janelas)."
    ),
    config=MultiRowConfig,
    explainer="multirow",
    annotate=lambda c: c.existing if c.target == "existing" else c.column,
)
def multirow_formula(ctx: NodeContext, cfg: MultiRowConfig) -> NodeOutput:
    df = ctx.input()
    order = [i for i in cfg.order_by if i.column]
    if missing := [i.column for i in order if i.column not in df.columns]:
        raise ValueError(f"Coluna(s) de ordenação inexistente(s): {', '.join(missing)}")
    if order:
        df = df.sort(
            [i.column for i in order],
            descending=[i.descending for i in order],
            nulls_last=True,
            maintain_order=True,
        )
    return NodeOutput(tables={"out": multirow.evaluate(df, cfg.model_dump(), cfg.group_by, cfg.missing)})


# ------------------------------------------------------------------ Data Cleansing


class CleanseConfig(ToolConfig):
    columns: list[str] = Field(
        default_factory=list,
        title="Colunas",
        description="Vazio = todas as colunas.",
        json_schema_extra=ui(widget="columns"),
    )
    trim_whitespace: bool = Field(True, title="Remover espaços nas pontas")
    collapse_whitespace: bool = Field(False, title="Reduzir espaços repetidos")
    empty_as_null: bool = Field(True, title="Texto vazio vira nulo")
    case_mode: Literal["none", "upper", "lower", "title"] = Field(
        "none",
        title="Maiúsculas/minúsculas",
        json_schema_extra=ui(
            labels={
                "none": "Manter",
                "upper": "MAIÚSCULAS",
                "lower": "minúsculas",
                "title": "Primeira Maiúscula",
            }
        ),
    )
    replace_null_string: bool = Field(False, title="Substituir nulos em texto")
    string_default: str = Field(
        "Não informado", title="Texto padrão", json_schema_extra=ui(show_if={"replace_null_string": [True]})
    )
    replace_null_numeric: bool = Field(False, title="Substituir nulos numéricos")
    numeric_default: float = Field(
        0, title="Número padrão", json_schema_extra=ui(show_if={"replace_null_numeric": [True]})
    )


@tool(
    type="prep.cleanse",
    name="Data Cleansing",
    category="prep",
    icon="sparkles",
    description="Limpeza comum em um passo: espaços, texto vazio, caixa e substituição de nulos.",
    config=CleanseConfig,
    annotate=lambda c: ", ".join(c.columns) if c.columns else "Todas as colunas",
)
def cleanse(ctx: NodeContext, cfg: CleanseConfig) -> NodeOutput:
    df = ctx.input()
    exprs = cleanse_exprs(df.schema, cfg)
    return NodeOutput(tables={"out": df.with_columns(exprs) if exprs else df})


def cleanse_exprs(schema: pl.Schema, cfg: CleanseConfig) -> list[pl.Expr]:
    """As expressões da limpeza: as mesmas no modo memória e no grande volume (spec 053)."""
    targets = [c for c in (cfg.columns or list(schema)) if c in schema]
    exprs: list[pl.Expr] = []
    for name in targets:
        dtype = schema[name]
        expr = pl.col(name)
        if dtype == pl.String:
            if cfg.trim_whitespace:
                expr = expr.str.strip_chars()
            if cfg.collapse_whitespace:
                expr = expr.str.replace_all(r"\s+", " ")
            if cfg.case_mode == "upper":
                expr = expr.str.to_uppercase()
            elif cfg.case_mode == "lower":
                expr = expr.str.to_lowercase()
            elif cfg.case_mode == "title":
                expr = expr.str.to_titlecase()
            if cfg.empty_as_null:
                expr = pl.when(expr == "").then(None).otherwise(expr)
            if cfg.replace_null_string:
                expr = expr.fill_null(cfg.string_default)
        elif dtype.is_numeric() and cfg.replace_null_numeric:
            fill = int(cfg.numeric_default) if dtype.is_integer() else cfg.numeric_default
            expr = expr.fill_null(fill)
        else:
            continue
        exprs.append(expr.alias(name))
    return exprs


# ------------------------------------------------------------------ Unique


class UniqueConfig(ToolConfig):
    keys: list[str] = Field(
        default_factory=list,
        title="Colunas-chave",
        description="Vazio = a linha inteira.",
        json_schema_extra=ui(widget="columns"),
    )


@tool(
    type="prep.unique",
    name="Unique",
    category="prep",
    icon="fingerprint",
    description="Primeira ocorrência de cada chave sai em [U]; as repetições saem em [D].",
    config=UniqueConfig,
    outputs=[Port("U", "U", "Únicos"), Port("D", "D", "Duplicados")],
    annotate=lambda c: "Chave: " + (", ".join(c.keys) or "linha inteira"),
)
def unique(ctx: NodeContext, cfg: UniqueConfig) -> NodeOutput:
    df = ctx.input()
    missing = [k for k in cfg.keys if k not in df.columns]
    if missing:
        raise ValueError(f"Coluna(s)-chave inexistente(s): {', '.join(missing)}")
    keys = cfg.keys or df.columns
    first = df.select(pl.struct(keys).is_first_distinct()).to_series()
    return NodeOutput(tables={"U": df.filter(first), "D": df.filter(~first)})


# ------------------------------------------------------------------ Sort


class SortConfig(ToolConfig):
    sorts: list[SortItem] = Field(default_factory=lambda: [SortItem()], title="Ordenar por")


@tool(
    type="prep.sort",
    name="Sort",
    category="prep",
    icon="sort",
    description="Ordena por uma ou mais colunas (order by), crescente ou decrescente.",
    config=SortConfig,
    annotate=lambda c: ", ".join(f"{s.column} {'↓' if s.descending else '↑'}" for s in c.sorts if s.column),
)
def sort(ctx: NodeContext, cfg: SortConfig) -> NodeOutput:
    df = ctx.input()
    items = [s for s in cfg.sorts if s.column]
    missing = [s.column for s in items if s.column not in df.columns]
    if missing:
        raise ValueError(f"Coluna(s) inexistente(s): {', '.join(missing)}")
    if not items:
        return NodeOutput(tables={"out": df})
    columns, descending = sort_keys(items)
    out = df.sort(columns, descending=descending, nulls_last=True, maintain_order=True)
    return NodeOutput(tables={"out": out})


def sort_keys(items: list[SortItem]) -> tuple[list[str], list[bool]]:
    """Colunas e direções, as mesmas nos dois modos (spec 053). Os dois ordenam com ``maintain_order=True``: empate
    mantém a ordem de chegada (sem isso, linhas empatadas podiam sair numa ordem diferente a cada execução)."""
    return [s.column for s in items], [s.descending for s in items]


# ------------------------------------------------------------------ Sample


class SampleConfig(ToolConfig):
    mode: Literal["first", "last", "random", "percent"] = Field(
        "first",
        title="Modo",
        json_schema_extra=ui(
            labels={
                "first": "Primeiras N linhas",
                "last": "Últimas N linhas",
                "random": "N linhas aleatórias",
                "percent": "Percentual aleatório",
            }
        ),
    )
    n: int = Field(100, ge=0, title="N", json_schema_extra=ui(show_if={"mode": ["first", "last", "random"]}))
    percent: float = Field(
        10, gt=0, le=100, title="Percentual", json_schema_extra=ui(show_if={"mode": ["percent"]})
    )
    seed: int = Field(42, title="Semente", json_schema_extra=ui(show_if={"mode": ["random", "percent"]}))


@tool(
    type="prep.sample",
    name="Sample",
    category="prep",
    icon="dice",
    description="Amostra de linhas: primeiras, últimas, aleatórias ou um percentual.",
    config=SampleConfig,
    annotate=lambda c: f"{c.percent:g}%" if c.mode == "percent" else f"{c.mode} {c.n}",
)
def sample(ctx: NodeContext, cfg: SampleConfig) -> NodeOutput:
    df = ctx.input()
    match cfg.mode:
        case "last":
            out = df.tail(cfg.n)
        case "random":
            out = df.sample(n=min(cfg.n, df.height), seed=cfg.seed)
        case "percent":
            out = df.sample(fraction=cfg.percent / 100, seed=cfg.seed)
        case _:
            out = df.head(cfg.n)
    return NodeOutput(tables={"out": out})


# ------------------------------------------------------------------ tradução para SQL (spec 020)
