"""Quais caixas podem rodar juntas e quantas ao mesmo tempo (spec 054, RF-5401..5403), para o ``scheduler``."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from prodata.connectors.api_model import source_api_id
from prodata.connectors.jira_model import source_jira_id
from prodata.connectors.queries import source_query_id
from prodata.domain.workflow import Workflow
from prodata.engine import isolated, loops, profiles, scheduler
from prodata.engine import schema_drift as drift
from prodata.engine.metrics import MemorySampler
from prodata.errors import ProdataError
from prodata.nodes import REGISTRY, memory_guard
from prodata.nodes.io import OutputDataConfig, export_path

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
        keys={n: keys for n in order if (keys := resource_keys(runner, workflow, n))},
        max_parallel=max_parallel(workflow, progress),
        cost_of=lambda node_id: cost_of(runner, workflow, node_id, progress),
        budget=lambda: memory_guard.budget(runner.cache),
        on_wait=lambda ids: progress.__setitem__("waiting_memory", list(ids)),
    )
    progress["parallel"] = plan.max_parallel
    progress["alone"] = alone
    return plan


def cost_of(runner: Any, workflow: Workflow, node_id: str, progress: dict[str, Any]) -> int:
    """Quanto a caixa deve ocupar (RF-5402): o tamanho das entradas, que já estão no cache (a saída costuma ter o
    tamanho delas); numa fonte, a estimativa da 053 guardada nesta execução (o modo Automático estima antes)."""
    sources = {e.source for e in workflow.edges if e.target == node_id}
    if not sources:
        found = (progress.get("estimativas") or {}).get(node_id)
        return int(found.bytes) if found is not None else 0
    total = 0
    for source in sources:
        entry = runner.cache.get(workflow.id, source)
        total += sum(entry.port_bytes.values()) if entry is not None else 0
    return total


def resource_keys(runner: Any, workflow: Workflow, node_id: str) -> set[str]:
    """O que a caixa usa fora do programa e não pode ser usado por duas ao mesmo tempo (RF-5403)."""
    node = workflow.node(node_id)
    config = node.config
    try:
        if node.type == "io.output_data":
            cfg = OutputDataConfig.model_validate(config)
            return {"arquivo:" + str(export_path(runner.exports_dir, cfg)).lower()}
        if node.type == "io.api_loop" and config.get("source"):
            return {f"api:{config['source']}"}
        if node.type == "io.database_input" and config.get("connection"):
            return {f"db:{config['connection']}"}
        if node.type == "io.input_data":
            dataset = str(config.get("dataset") or "")
            if (api_id := source_api_id(dataset)) is not None:
                return {f"api:{api_id}"}
            if source_jira_id(dataset) is not None:
                return {"jira"}
            if (query_id := source_query_id(dataset)) is not None and runner.queries is not None:
                return {f"db:{runner.queries.get(query_id).connection}"}
            if dataset:  # a mesma fonte uma de cada vez: a segunda aproveita a leitura da primeira (RF-5411)
                return {f"fonte:{dataset}"}
    except ProdataError, ValidationError, ValueError, KeyError:  # a caixa dá o erro dela ao executar
        return set()
    return set()


def max_parallel(workflow: Workflow, progress: dict[str, Any]) -> int:
    """Quantas ao mesmo tempo. Em sequência: no grande volume (o plano único) e com limite de memória no fluxo."""
    if progress.get("mode") == "large" or workflow.execution.limit_memory_mb > 0:
        return 1
    profile = workflow.execution.profile  # spec 054, RF-5431
    return (
        scheduler.default_parallel() if profile in ("balanced", "program") else profiles.max_parallel(profile)
    )


def sampler_for(runner: Any, node_id: str, progress: dict[str, Any] | None) -> MemorySampler:
    """O amostrador do runner quando a caixa roda sozinha; um próprio quando roda junto com outras."""
    if progress is None or int(progress.get("parallel") or 1) <= 1 or node_id in progress.get("alone", ()):
        sampler: MemorySampler = runner.sampler
        return sampler
    return MemorySampler()
