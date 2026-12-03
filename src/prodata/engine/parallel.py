"""Quais caixas podem rodar juntas e quantas ao mesmo tempo (spec 054, RF-5401..5403), para o ``scheduler``."""

from __future__ import annotations

from typing import Any

from prodata.domain.workflow import Workflow
from prodata.engine import isolated, loops, scheduler
from prodata.engine import schema_drift as drift
from prodata.engine.metrics import MemorySampler
from prodata.nodes import REGISTRY

ALONE_TYPES = ("flow.subflow",)  # o subfluxo executa outro fluxo pelo mesmo motor


def plan_for(
    runner: Any,
    workflow: Workflow,
    order: list[str],
    inside: set[str],
    found: loops.Found,
    progress: dict[str, Any],
    unattended: bool,
) -> scheduler.Plan:
    sources = {n for n in order if workflow.node(n).type in drift.SOURCE_TYPES} if unattended else set()
    alone = set(found.loops) | {n.id for n in workflow.nodes if n.type in ALONE_TYPES}
    # o limite de memória da caixa no processo principal mede o programa inteiro (spec 052): ela roda sozinha; a que
    # pode ser isolada roda num processo separado, com a medida exata, e não precisa
    alone |= {
        n.id
        for n in workflow.nodes
        if int(n.config.get("limit_memory_mb") or 0) > 0
        and (spec := REGISTRY.get(n.type)) is not None
        and not isolated.can_isolate(spec)
    }
    plan = scheduler.Plan(
        order=order,
        deps=scheduler.dependencies(workflow, order, inside, sources),
        alone=alone,
        max_parallel=max_parallel(workflow, progress),
    )
    progress["parallel"] = plan.max_parallel
    progress["alone"] = alone
    return plan


def max_parallel(workflow: Workflow, progress: dict[str, Any]) -> int:
    """Quantas ao mesmo tempo. Em sequência: no grande volume (o plano único) e com limite de memória no fluxo."""
    if progress.get("mode") == "large" or workflow.execution.limit_memory_mb > 0:
        return 1
    return scheduler.default_parallel()


def sampler_for(runner: Any, node_id: str, progress: dict[str, Any] | None) -> MemorySampler:
    """O amostrador do runner quando a caixa roda sozinha; um próprio quando roda junto com outras."""
    if progress is None or int(progress.get("parallel") or 1) <= 1 or node_id in progress.get("alone", ()):
        sampler: MemorySampler = runner.sampler
        return sampler
    return MemorySampler()
