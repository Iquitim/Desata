"""Métricas de cada caixa no relatório (spec 051, RF-5101..5104): o que a tela, o histórico e os avisos leem."""

from __future__ import annotations

from typing import TYPE_CHECKING

from prodata.domain.execution import NodeMetrics, NodeResult, Origin, PortMetrics
from prodata.domain.workflow import Node, Workflow
from prodata.engine.metrics import Reading

if TYPE_CHECKING:
    from prodata.engine.cache import ResultCache


def input_rows(workflow: Workflow, node: Node, results: dict[str, NodeResult]) -> int:
    """Linhas que chegaram na caixa: a soma das portas de saída ligadas nela."""
    total = 0
    for edge in workflow.edges:
        if edge.target != node.id:
            continue
        anchor = results.get(edge.source, NodeResult(status="skipped")).anchors.get(edge.source_handle)
        if anchor is not None and anchor.kind == "data":
            total += anchor.row_count
    return total


def origin_of(result: NodeResult) -> Origin:
    if result.status == "executed":
        return "executed"
    if result.extra.get("cache_point") == "frozen" or (
        result.extra.get("frozen_at") and result.status == "cached"
    ):
        return "frozen"
    if result.extra.get("held"):
        return "held"
    if result.extra.get("from_disk"):
        return "disk"
    return "cache"


def mark_spilled(results: dict[str, NodeResult], cache: ResultCache, workflow_id: str) -> None:
    """No fim da execução: caixas cujo resultado saiu da memória (aviso RF-5144) e o lugar dele agora."""
    for node_id in cache.take_spilled(workflow_id) & results.keys():
        m = results[node_id].metrics
        if m is None:
            continue
        m.spilled = True
        for port, where in cache.placement(workflow_id, node_id).items():
            if port in m.ports:
                m.ports[port].in_memory, m.ports[port].on_disk = where["in_memory"], where["on_disk"]


def ensure(
    result: NodeResult, cache: ResultCache, workflow: Workflow, node: Node, results: dict[str, NodeResult]
) -> None:
    """Resultado que não passou pela execução da caixa (ponto de cache, ramo pulado): métricas sem amostrar."""
    if result.metrics is None and result.status == "cached":
        result.metrics = build(None, result, cache, workflow, node, results)


def build(
    reading: Reading | None,
    result: NodeResult,
    cache: ResultCache,
    workflow: Workflow,
    node: Node,
    results: dict[str, NodeResult],
    *,
    exact: bool = False,
) -> NodeMetrics:
    """As métricas da caixa. ``reading``: o amostrador durante a execução (None para o que veio do cache)."""
    ports = {
        port: PortMetrics(
            rows=anchor.row_count,
            cols=anchor.col_count,
            **cache.placement(workflow.id, node.id).get(port, {}),
        )
        for port, anchor in result.anchors.items()
        if anchor.kind == "data"
    }
    alone = (
        result.extra.get("isolada") if result.status == "executed" else None
    )  # processo separado (spec 052)
    return NodeMetrics(
        cpu_ms=round(reading.cpu_s * 1000, 1) if reading else 0.0,
        peak_bytes=int(alone["pico"]) if alone else reading.peak_bytes if reading else 0,
        peak_delta=int(alone["subida"]) if alone else reading.peak_delta if reading else 0,
        peak_exact=exact or bool(alone),
        input_rows=input_rows(workflow, node, results),
        ports=ports,
        origin=origin_of(result) if result.status in ("executed", "cached") else "executed",
    )
