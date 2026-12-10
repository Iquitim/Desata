"""Multi-Row Formula (specs 021, 026, 044 e 063): fórmulas que olham outras linhas.

Spec 063: a caixa tem várias fórmulas, em ordem. A ordenação, o agrupamento e o valor da linha que não existe ficam na
caixa e valem para todas. A receita só escreve a fórmula, na tela: o motor e o SQL leem ``expression``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from prodata.domain.config_upgrades import multirow_formulas
from prodata.engine import multirow
from prodata.forms import ui
from prodata.nodes.base import NodeContext, NodeOutput, ToolConfig, tool
from prodata.nodes.prep import _TYPE_LABELS, ResultType, SortItem

_GUIDED_RECIPES = ["fill", "diff", "pct", "prev", "next", "changed", "mavg", "msum"]
_WINDOW_RECIPES = list(multirow.WINDOW_RECIPES)  # média e soma móvel (spec 044)
_DIRECTED_RECIPES = ["diff", "pct", "prev", "changed"]  # spec 063, RF-6324: também a linha de baixo
MAX_WINDOW = 24


class MultiRowItem(BaseModel):
    recipe: Literal["custom", "fill", "diff", "pct", "prev", "next", "changed", "mavg", "msum"] = Field(
        "custom", title="O que você quer fazer?", json_schema_extra=ui(widget="recipe_cards")
    )
    base: str = Field(
        "",
        title="Coluna",
        json_schema_extra=ui(widget="column", show_if={"recipe": _GUIDED_RECIPES}),
    )
    direction: Literal["above", "below"] = Field(
        "above",
        title="Comparar com",
        json_schema_extra=ui(
            labels={"above": "Linhas de cima", "below": "Linhas de baixo"},
            show_if={"recipe": _DIRECTED_RECIPES},
        ),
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
    target: Literal["new", "existing"] = Field(
        "new",
        title="Resultado em",
        json_schema_extra=ui(
            labels={"new": "Uma coluna nova", "existing": "Uma coluna existente (troca os valores)"}
        ),
    )
    column: str = Field(
        "nova_coluna",
        title="Nome da coluna nova",
        json_schema_extra=ui(widget="new_column", show_if={"target": ["new"]}),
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
            "Use [Row-1:coluna] para a linha de cima e [Row+1:coluna] para a de baixo; [Row-2:…] olha duas acima. "
            "Na própria coluna, [Row-1:…] usa o valor já calculado. "
            "Ex.: IF IsNull([uf]) THEN [Row-1:uf] ELSE [uf] ENDIF."
        ),
        json_schema_extra=ui(widget="expression", multirow=True, show_if={"recipe": ["custom"]}),
    )


class MultiRowConfig(ToolConfig):
    formulas: list[MultiRowItem] = Field(
        default_factory=lambda: [MultiRowItem()],
        title="Fórmulas",
        description="Aplicadas em ordem; uma fórmula pode usar, nesta linha e nas vizinhas, as colunas das de cima.",
        json_schema_extra=ui(widget="multirow_formulas", chain=True),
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
    missing: Literal["null", "empty"] = Field(
        "null",
        title="Linha que não existe vale",
        description="Antes da primeira ou depois da última linha. A média e a soma móvel sempre usam vazio.",
        json_schema_extra=ui(labels={"null": "Vazio (nulo)", "empty": "0 ou texto vazio"}),
    )

    @model_validator(mode="before")
    @classmethod
    def _one_formula(cls, data: Any) -> Any:
        """Fluxo da 0.9.8 ou anterior: a fórmula solta na caixa vira uma lista de uma (RF-6315)."""
        return multirow_formulas(data) if isinstance(data, dict) else data


def _targets(cfg: MultiRowConfig) -> str:
    return ", ".join(f.existing if f.target == "existing" else f.column for f in cfg.formulas)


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
    annotate=_targets,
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
    rules = [f.model_dump() for f in cfg.formulas]
    out, facts = multirow.evaluate_many(df, rules, cfg.group_by, cfg.missing)
    return NodeOutput(tables={"out": out}, extra={"multirow": facts})
