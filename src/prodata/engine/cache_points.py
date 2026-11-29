"""Pontos de cache no fluxo (specs 012 e 017): validade, renovação por prazo e resultado congelado."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from prodata.connectors.api_model import source_api_id
from prodata.connectors.queries import source_query_id
from prodata.domain.execution import AnchorSummary, NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.engine import graph
from prodata.engine.cache import FrozenEntry, NodeEntry, ResultCache
from prodata.errors import NotFoundError
from prodata.ingestion.datasets import DatasetStore
from prodata.nodes import ToolSpec


def expired(snapshot: FrozenEntry, refresh: str) -> bool:
    """Prazo do ponto de cache (spec 017): 'daily' vale até o fim do dia (hora local); 'hourly', por uma hora."""
    if refresh == "changes":
        return False
    frozen_at, now = datetime.fromisoformat(snapshot.frozen_at), datetime.now(UTC)
    if refresh == "hourly":
        return now - frozen_at >= timedelta(hours=1)
    return frozen_at.astimezone().date() != now.astimezone().date()


def sources_signature(datasets: DatasetStore, workflow: Workflow, node_id: str) -> str:
    """Data e tamanho dos arquivos de origem antes do ponto (spec 017): um arquivo atualizado invalida o cache.
    Fontes de banco não aparecem aqui; para elas existe a renovação por prazo."""
    parts = []
    for upstream in sorted(graph.ancestors(workflow, node_id)):
        node = workflow.node(upstream)
        dataset = str(node.config.get("dataset") or "")
        external = (
            source_query_id(dataset) is not None
            or source_api_id(dataset) is not None
            or dataset.startswith("jira:")
        )
        if node.type != "io.input_data" or not dataset or external:
            continue
        try:
            parts.append(f"{dataset}={datasets.signature(dataset)}")
        except NotFoundError:
            parts.append(f"{dataset}=sumiu")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:12]


def valid_cache_points(
    cache: ResultCache, datasets: DatasetStore, workflow: Workflow, order: list[str]
) -> tuple[dict[str, FrozenEntry], dict[str, str]]:
    """Pontos com instantâneo ainda válido e a assinatura atual de todos os pontos."""
    points = [n for n in workflow.nodes if n.cache_point and not n.disabled]
    cache.prune_frozen(workflow.id, {n.id for n in points})
    signatures = {
        n.id: f"{graph.upstream_signature(workflow, n.id)}:{sources_signature(datasets, workflow, n.id)}"
        for n in points
        if n.id in order
    }
    frozen: dict[str, FrozenEntry] = {}
    for node_id, signature in signatures.items():
        snapshot = cache.frozen(workflow.id, node_id)
        if (
            snapshot is not None
            and snapshot.signature == signature
            and not expired(snapshot, workflow.node(node_id).cache_refresh)
        ):
            frozen[node_id] = snapshot
        elif snapshot is not None:
            cache.unfreeze(workflow.id, node_id)  # algo antes do ponto mudou, ou o prazo venceu
    return frozen, signatures


def frozen_result(
    cache: ResultCache,
    summarize: Callable[[NodeEntry], dict[str, AnchorSummary]],
    annotation: str,
    workflow: Workflow,
    node: Node,
    snapshot: FrozenEntry,
    fingerprints: dict[str, str],
) -> NodeResult:
    cache.put(workflow.id, node.id, snapshot.entry, persist=False)
    fingerprints[node.id] = f"frozen:{snapshot.signature}"
    return NodeResult(
        status="cached",
        elapsed_ms=snapshot.entry.elapsed_ms,
        anchors=summarize(snapshot.entry),
        annotation=annotation,
        extra={**snapshot.entry.extra, "cache_point": "frozen", "frozen_at": snapshot.frozen_at},
    )


def maybe_freeze(
    cache: ResultCache, workflow_id: str, node_id: str, result: NodeResult, signatures: dict[str, str]
) -> None:
    """Se a caixa é um ponto de cache e executou bem, grava o instantâneo congelado."""
    if node_id not in signatures or result.status not in ("executed", "cached"):
        return
    entry = cache.get(workflow_id, node_id)
    if entry is None:
        return
    saved = cache.freeze(workflow_id, node_id, entry, signatures[node_id])
    result.extra = {**result.extra, "cache_point": "saved", "frozen_at": saved.frozen_at}


def held_result(
    cache: ResultCache,
    summarize: Callable[[NodeEntry], dict[str, AnchorSummary]],
    annotation: str,
    workflow: Workflow,
    node: Node,
    spec: ToolSpec | None,
) -> NodeResult:
    """Caixa antes de um ponto de cache: não executa. Mostra o último resultado, se houver."""
    del spec
    entry = cache.get(workflow.id, node.id)
    # Se o resultado só existe no disco da sessão anterior, não carrega só para uma caixa pulada pelo ponto de cache.
    if entry is not None and not entry.from_disk:
        return NodeResult(
            status="cached", anchors=summarize(entry), annotation=annotation, extra={"held": True}
        )
    return NodeResult(
        status="skipped",
        annotation=annotation,
        error="Em cache: o ponto de cache adiante já tem o resultado, esta caixa não precisou executar.",
        extra={"held": True},
    )
