"""Prévia de cada fórmula (spec 063, RF-6305): algumas linhas da entrada real, com o efeito das fórmulas de cima.

Lê a tabela que chegou na caixa na última execução (o resultado guardado da caixa de cima), roda as fórmulas até a
pedida e devolve poucas linhas, só com as colunas citadas e o resultado. Nada é gravado.
"""

from __future__ import annotations

from typing import Any

import duckdb
import polars as pl
from fastapi import APIRouter
from pydantic import BaseModel, Field, ValidationError

from prodata.api.deps import ServicesDep
from prodata.domain.workflow import ID_PATTERN, Workflow
from prodata.engine import constants as constants_engine
from prodata.engine import formula, multirow
from prodata.engine.formula_time import FormulaError
from prodata.engine.serialize import json_rows
from prodata.errors import InvalidInputError, NotFoundError
from prodata.nodes.prep import FormulaConfig
from prodata.nodes.prep_multirow import MultiRowConfig

router = APIRouter(prefix="/api", tags=["fórmulas"])

PREVIEW_ROWS = 5
SAMPLE_ROWS = 2000  # a prévia calcula sobre o começo da tabela: a Multi-Row precisa das vizinhas
TOOLS = ("prep.formula", "prep.multirow")


def _formula_rows(
    frame: pl.DataFrame, config: dict[str, Any], upto: int
) -> tuple[pl.DataFrame, list[str], dict]:
    rules = [f.model_dump() for f in FormulaConfig.model_validate(config).formulas]
    return formula.evaluate_columns(frame, rules, stop=upto), [], rules[upto]


def _multirow_rows(
    frame: pl.DataFrame, config: dict[str, Any], upto: int
) -> tuple[pl.DataFrame, list[str], dict]:
    cfg = MultiRowConfig.model_validate(config)
    order = [i for i in cfg.order_by if i.column and i.column in frame.columns]
    if order:
        frame = frame.sort(
            [i.column for i in order],
            descending=[i.descending for i in order],
            nulls_last=True,
            maintain_order=True,
        )
    rules = [f.model_dump() for f in cfg.formulas]
    out, _ = multirow.evaluate_many(frame, rules, cfg.group_by, cfg.missing, stop=upto)
    return out, [*cfg.group_by, *(i.column for i in order)], rules[upto]


def preview_frame(frame: pl.DataFrame, node_type: str, config: dict[str, Any], upto: int) -> dict[str, Any]:
    """As linhas da prévia da fórmula ``upto`` (0 é a primeira), ou o erro dela em português."""
    run = _formula_rows if node_type == "prep.formula" else _multirow_rows
    try:
        if not 0 <= upto < len(config.get("formulas") or []):
            return {"ready": True, "empty": True}
        out, lead, rule = run(frame.head(SAMPLE_ROWS), config, upto)
    except (FormulaError, ValueError, ValidationError, duckdb.Error, pl.exceptions.PolarsError) as exc:
        return {"ready": True, "error": str(exc).splitlines()[0] if str(exc) else "Fórmula inválida."}
    target = formula.rule_target(rule)
    expression = (rule.get("expression") or "").strip()
    if not target or not expression:
        return {"ready": True, "empty": True}
    refs = (
        multirow.referenced(expression)
        if node_type == "prep.multirow"
        else formula.referenced_columns(expression)
    )
    columns = list(dict.fromkeys([*lead, *(c for c in refs if c in out.columns and c != target), target]))
    return {
        "ready": True,
        "columns": columns,
        "target": target,
        "rows": json_rows(out.select(columns).head(PREVIEW_ROWS)),
    }


class PreviewRequest(BaseModel):
    workflow: Workflow
    node_id: str = Field(pattern=ID_PATTERN)
    upto: int = Field(0, ge=0, le=500)


@router.post("/formula/preview")
def formula_preview(req: PreviewRequest, services: ServicesDep) -> dict[str, Any]:
    """Sem a execução da caixa de cima, responde ``ready: false``: a tela pede para executar antes."""
    wf = req.workflow
    try:
        node = wf.node(req.node_id)
    except KeyError as exc:
        raise NotFoundError("Caixa não encontrada no fluxo.") from exc
    if node.type not in TOOLS:
        raise InvalidInputError("A prévia por fórmula é da Formula e da Multi-Row.")
    edge = next((e for e in wf.edges if e.target == node.id and e.target_handle == "in"), None)
    lazy = services.cache.frame(wf.id, edge.source, edge.source_handle) if edge else None
    if lazy is None:
        return {"ready": False}
    frame = lazy.head(SAMPLE_ROWS).collect()
    resolved = constants_engine.resolve(wf.model_copy(update={"nodes": [node]}), services.constants.all())
    if problem := resolved.problems.get(node.id):
        return {"ready": True, "error": problem}
    config = {k: v for k, v in resolved.workflow.nodes[0].config.items() if k != constants_engine.USED_KEY}
    return preview_frame(frame, node.type, config, req.upto)
