"""Retomar execução do disco e Continuar de onde parou (spec 052, RF-5241..5243)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import polars as pl

from prodata.domain.execution import AnchorSummary, LogEntry, NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.engine import cache_index, graph
from prodata.engine.cache import NodeEntry, ResultCache
from prodata.errors import ProdataError
from prodata.nodes import ToolSpec

log = logging.getLogger(__name__)


def reusable_on_resume(
    workflow: Workflow,
    order: list[str],
    last_status: dict[str, str],
    last_configs: dict[str, str],
    cache: ResultCache,
) -> set[str]:
    """Caixas que já concluíram antes da falha/parada e não foram alteradas (RF-5242).

    Em ``resume=True``, essas caixas são reaproveitadas do cache mesmo quando têm efeito colateral
    (ex.: Output Data que já gravou antes da falha) ou fonte sem cache automático.
    """
    must_run: set[str] = set()
    if last_status:
        for nid in order:
            if last_status.get(nid) not in ("executed", "cached") or last_configs.get(
                nid
            ) != graph.upstream_signature(workflow, nid):
                must_run.add(nid)
    else:
        for nid in order:
            if cache.get(workflow.id, nid) is None:
                must_run.add(nid)
    # Propaga para descendentes: se uma caixa precisa rodar, tudo depois dela também.
    dirty: set[str] = set(must_run)
    for nid in order:
        if nid in dirty:
            continue
        if any(e.source in dirty for e in workflow.edges if e.target == nid):
            dirty.add(nid)
    return {nid for nid in order if nid not in dirty and cache.get(workflow.id, nid) is not None}


def can_reuse_entry(
    node: Node,
    spec: ToolSpec,
    cached: NodeEntry | None,
    fp: str,
    reusable: set[str],
) -> tuple[bool, str]:
    """Diz se ``cached`` pode ser reaproveitado e qual fingerprint propagar adiante."""
    if cached is None:
        return False, fp
    if cached.fingerprint == fp and not spec.side_effect:
        return True, fp
    if node.id in reusable:
        # Output Data / fonte externa já concluída antes da falha: reaproveita mantendo o fingerprint gravado.
        if spec.side_effect and cached.fingerprint != fp:
            return False, fp
        return True, cached.fingerprint
    return False, fp


def try_cached(
    cache: ResultCache,
    summarize: Callable[[NodeEntry], dict[str, AnchorSummary]],
    workflow_id: str,
    node_id: str,
    cached: NodeEntry,
    annotation: str,
    fingerprints: dict[str, str],
    fp: str,
) -> tuple[NodeResult | None, str | None]:
    """Devolve o resultado em cache (validando o Arrow do disco); se estragado, descarta com aviso (RF-5243)."""
    try:
        anchors = summarize(cached)
    except (ProdataError, pl.exceptions.PolarsError, OSError) as exc:
        log.warning("Cache em disco estragado em %s/%s: %s", workflow_id, node_id, exc)
        cache.discard_corrupt(workflow_id, node_id)
        return (
            None,
            "Arquivo de cache desta caixa estava estragado e foi descartado; a caixa foi executada de novo.",
        )
    fingerprints[node_id] = fp
    if cached.from_disk:
        note = cache_index.format_disk_note(cached.saved_at)
        extra: dict[str, Any] = {
            **cached.extra,
            "from_disk": True,
            "disk_at": cached.saved_at,
            "disk_note": note,
        }
        cached.from_disk = False
    else:
        extra = {k: v for k, v in cached.extra.items() if k not in ("from_disk", "disk_at", "disk_note")}
    return (
        NodeResult(
            status="cached",
            elapsed_ms=cached.elapsed_ms,
            anchors=anchors,
            annotation=annotation,
            extra=extra,
        ),
        None,
    )


def cache_warning_logs(workflow_id: str, warnings: list[str]) -> list[LogEntry]:
    """Entradas de Log para avisos de índice de cache descartado (RF-5243)."""
    return [
        LogEntry(node_id=workflow_id, node_name="Cache", status="skipped", elapsed_ms=0.0, message=text)
        for text in warnings
    ]
