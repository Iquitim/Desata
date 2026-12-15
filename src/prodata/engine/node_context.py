"""O contexto que uma caixa recebe para executar: o mesmo no modo memória e no grande volume (spec 053)."""

from __future__ import annotations

from typing import Any

import polars as pl

from prodata.connectors import db_session
from prodata.domain.workflow import Node, Workflow
from prodata.engine import constants as constants_engine
from prodata.engine import subflow
from prodata.nodes import NodeContext, formats_for, memory_guard


def build(
    runner: Any,
    workflow: Workflow,
    node: Node,
    tables: dict[str, pl.DataFrame],
    models: dict[str, dict[str, Any]],
    fingerprints: dict[str, str],
    hold: bool,
    resolution: constants_engine.Resolution | None,
    progress: dict[str, Any] | None,
    *,
    lazy_inputs: dict[str, pl.LazyFrame] | None = None,
) -> NodeContext:
    ctx = NodeContext(
        tables,
        models,
        runner.datasets,
        runner.exports_dir,
        runner.connections,
        runner.queries,
        runner.apis,
        constants=resolution.values.get(node.id, {}) if resolution else {},
        jira=runner.jira,
        fabric=getattr(runner, "fabric", None),
        workflow_id=workflow.id,
        node_id=node.id,
        state_root=runner.state_dir,
        hold=hold,
        input_fingerprints=fingerprints,
        injected=runner.injected,
        secret_key=runner.secret_key,
        samples=workflow.samples,  # spec 040: só valem quando a fonte não está neste computador
        catalog_root=runner.catalog_root,
        team_holidays=runner.team_holidays,
        memory_ok=node.id in runner.memory_ok,
        memory_budget=memory_guard.budget(runner.cache),
        previous_bytes=memory_guard.previous_bytes(runner.cache, workflow.id, node.id),
        large_mode=progress is not None and progress.get("mode") == "large",
        estimates=_estimates(progress, node.id),
        column_formats=formats_for(workflow, node.id),
        lazy_inputs=lazy_inputs or {},
        keep_alive=progress.setdefault("keep_alive", []) if progress is not None else [],
        input_labels=input_labels(workflow, node.id),
    )
    if node.type == "io.input_data" and str(node.config.get("dataset") or "").startswith("fabric:"):
        from prodata.engine import fabric_pushdown

        ctx.fabric_pushdown = lambda schema: fabric_pushdown.plan(runner, workflow, node, schema)
    ctx.run_subflow = lambda child: subflow.run(runner, workflow, node, child, ctx)
    ctx.subflow_signature = lambda child: subflow.signature(runner, child)
    # Spec 070, RF-7033/7034: a leitura de banco desta caixa entra na fila da conexão e para quando pedirem.
    db_session.enter(
        db_session.Run(
            workflow.id,
            lambda text: ctx.report(text),
            lambda: bool(progress is not None and progress.get("cancel")),
        )
    )
    if progress is not None:
        ctx.report = lambda text: progress.__setitem__("detail", text)
        ctx.report_progress = lambda done, total, unit: progress.__setitem__(
            "andamento_caixa", {"done": done, "total": total, "unit": unit}
        )
    return ctx


def input_labels(workflow: Workflow, node_id: str) -> dict[str, str]:
    """O nome de cada caixa ligada nas entradas desta (spec 060): o rótulo, ou o nome da ferramenta."""
    from prodata.nodes import REGISTRY

    out: dict[str, str] = {}
    for edge in workflow.edges:
        if edge.target != node_id:
            continue
        try:
            source = workflow.node(edge.source)
        except KeyError:
            continue
        spec = REGISTRY.get(source.type)
        out[edge.target_handle] = source.label or (spec.name if spec else source.type)
    return out


def _estimates(progress: dict[str, Any] | None, node_id: str) -> dict[str, Any] | None:
    """As estimativas das fontes guardadas nesta execução; dentro dos laços, a fonte muda a cada volta."""
    if progress is None or node_id in progress.get("fora_do_plano", ()):
        return None
    estimates: dict[str, Any] = progress.setdefault("estimativas", {})
    return estimates
