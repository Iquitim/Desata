"""Retomar execução do disco e Continuar de onde parou (spec 052, RF-5241..5243)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import polars as pl

from prodata.connectors.api_model import source_api_id
from prodata.connectors.queries import source_query_id
from prodata.domain.execution import AnchorSummary, LogEntry, NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.engine import cache_index, cache_points, graph
from prodata.engine.cache import NodeEntry, ResultCache
from prodata.errors import NotFoundError, ProdataError
from prodata.ingestion.datasets import DatasetStore
from prodata.nodes import ToolSpec

log = logging.getLogger(__name__)


def _local_dataset(node: Node) -> str | None:
    """Nome do arquivo local lido por um Input Data (None para banco, API, Jira ou outras caixas)."""
    if node.type != "io.input_data":
        return None
    dataset = str(node.config.get("dataset") or "")
    if (
        not dataset
        or source_query_id(dataset) is not None
        or source_api_id(dataset) is not None
        or dataset.startswith("jira:")
    ):
        return None
    return dataset


def _file_signature(datasets: DatasetStore, dataset: str) -> str:
    try:
        return datasets.signature(dataset)
    except NotFoundError:
        return "sumiu"


def node_resume_signature(datasets: DatasetStore, workflow: Workflow, node_id: str) -> str:
    """Impressão para Continuar de onde parou (RF-5241/5242): configuração + fontes (ancestrais e própria caixa)."""
    own = _local_dataset(workflow.node(node_id))
    own_sig = f"{own}={_file_signature(datasets, own)}" if own else ""
    anc_sig = cache_points.sources_signature(datasets, workflow, node_id)
    return f"{graph.upstream_signature(workflow, node_id)}:{anc_sig}:{own_sig}"


def snapshot_sources(datasets: DatasetStore, workflow: Workflow, node_ids: Any) -> dict[str, tuple[str, str]]:
    """Mapa ``node_id -> (dataset, assinatura)`` dos arquivos locais lidos na execução."""
    out: dict[str, tuple[str, str]] = {}
    for nid in node_ids:
        dataset = _local_dataset(workflow.node(nid))
        if dataset:
            out[nid] = (dataset, _file_signature(datasets, dataset))
    return out


def reusable_on_resume(
    workflow: Workflow,
    order: list[str],
    last_status: dict[str, str],
    last_configs: dict[str, str],
    last_sources: dict[str, tuple[str, str]],
    datasets: DatasetStore,
    cache: ResultCache,
) -> tuple[set[str], list[LogEntry]]:
    """Caixas que já concluíram antes da falha/parada e não foram alteradas (RF-5242).

    A impressão inclui a assinatura das fontes (RF-5241): se um arquivo de origem mudou desde a parada,
    a fonte e tudo o que vem depois dela voltam a executar e o Log explica o motivo.
    """
    must_run: set[str] = set()
    changed_logs: list[LogEntry] = []
    if last_status:
        for nid in order:
            node = workflow.node(nid)
            dataset = _local_dataset(node)
            if dataset and nid in last_sources:
                prev_name, prev_sig = last_sources[nid]
                if prev_name == dataset and prev_sig != _file_signature(datasets, dataset):
                    must_run.add(nid)
                    changed_logs.append(
                        LogEntry(
                            node_id=nid,
                            node_name=node.label or "Input Data",
                            status="skipped",
                            elapsed_ms=0.0,
                            message=f"{dataset} mudou desde a parada; refeito a partir daqui",
                        )
                    )
                    continue
            if last_status.get(nid) not in ("executed", "cached") or last_configs.get(
                nid
            ) != node_resume_signature(datasets, workflow, nid):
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
    reusable = {nid for nid in order if nid not in dirty and cache.get(workflow.id, nid) is not None}
    return reusable, changed_logs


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
        # Output Data e fontes de arquivo local só reaproveitam se o fingerprint (incluindo o arquivo) continuar igual.
        if (spec.side_effect or _local_dataset(node) is not None) and cached.fingerprint != fp:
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


class ResumeState:
    """Guarda por fluxo o estado da última execução para Continuar de onde parou (RF-5242)."""

    def __init__(self) -> None:
        self._status: dict[str, dict[str, str]] = {}
        self._configs: dict[str, dict[str, str]] = {}
        self._sources: dict[str, dict[str, tuple[str, str]]] = {}

    def prepare(
        self,
        workflow: Workflow,
        order: list[str],
        datasets: DatasetStore,
        cache: ResultCache,
        enabled: bool,
    ) -> tuple[set[str], list[LogEntry]]:
        if not enabled:
            return set(), []
        return reusable_on_resume(
            workflow,
            order,
            self._status.get(workflow.id, {}),
            self._configs.get(workflow.id, {}),
            self._sources.get(workflow.id, {}),
            datasets,
            cache,
        )

    def record(self, workflow: Workflow, results: dict[str, NodeResult], datasets: DatasetStore) -> None:
        self._status[workflow.id] = {nid: r.status for nid, r in results.items()}
        self._configs[workflow.id] = {nid: node_resume_signature(datasets, workflow, nid) for nid in results}
        self._sources[workflow.id] = snapshot_sources(datasets, workflow, results)
