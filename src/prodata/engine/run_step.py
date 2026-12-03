"""Uma caixa da execução (o corpo do laço do runner, spec 054): Parar, limites, ponto de cache, laço, formato
perigoso, a caixa em si, as métricas, o transbordo e o Log. Várias podem rodar ao mesmo tempo (``scheduler``): o que
é da execução fica em ``RunState``, e o relatório, o Log e os widgets são montados na ordem do fluxo no fim."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

from prodata.domain.execution import LogEntry, NodeResult
from prodata.domain.workflow import Workflow
from prodata.engine import cache_points, large_mode, limits, loops, node_metrics, run_progress, spill
from prodata.engine import schema_drift as drift
from prodata.engine.run_log import log_entry
from prodata.nodes import REGISTRY


@dataclass
class RunState:
    workflow: Workflow
    progress: dict[str, Any]
    hold_exports: bool
    resolution: Any
    found: loops.Found
    looper: Any
    unattended: bool
    needed: set[str]
    frozen: dict[str, Any]
    signatures: dict[str, str]
    summarize: Any
    results: dict[str, NodeResult] = field(default_factory=dict)
    fingerprints: dict[str, str] = field(default_factory=dict)
    chunks: dict[str, list[LogEntry]] = field(
        default_factory=dict
    )  # o Log de cada caixa (o laço traz o do corpo)
    widgets: dict[str, dict[str, Any]] = field(default_factory=dict)
    stop_reason: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def ordered_logs(self, order: list[str]) -> list[LogEntry]:
        return [entry for node_id in order for entry in self.chunks.get(node_id, [])]

    def ordered_widgets(self, order: list[str]) -> list[dict[str, Any]]:
        return [self.widgets[n] for n in order if n in self.widgets]

    def ordered_results(self, order: list[str]) -> dict[str, NodeResult]:
        """Na ordem do fluxo (RF-5406); o que não está em ``order`` (nada, em geral) vai para o fim."""
        out = {n: self.results[n] for n in order if n in self.results}
        out.update({n: r for n, r in self.results.items() if n not in out})
        return out


def step(runner: Any, st: RunState, node_id: str) -> None:
    workflow, progress, found = st.workflow, st.progress, st.found
    node = workflow.node(node_id)
    spec = REGISTRY.get(node.type)
    name = node.label or (spec.name if spec else node.type)
    waiting = runner._waiting_export(node) if st.hold_exports else None
    chunk: list[LogEntry] = []
    started = time.perf_counter()
    run_progress.begin_node(progress, node_id, name, interruptible=node_id in found.loops)
    if progress.get("cancel") or st.stop_reason:  # Parar (spec 041) ou formato perigoso (spec 046)
        result = runner._halted(st.stop_reason)
    elif (expired := limits.check_before_node(workflow, node, progress)) is not None:
        st.stop_reason = expired.message
        result = limits.as_node_result(expired)
    elif node_id not in st.needed:
        result = cache_points.held_result(
            runner.cache, st.summarize, runner._annotation(node, spec), workflow, node, spec
        )
    elif waiting:
        result = NodeResult(
            status="skipped",
            annotation="Arquivo já existe: clique em Executar",
            error=f"{waiting} já existe. Clique em Executar para escolher entre substituir ou criar outro.",
            extra={"export_waiting": waiting},
        )
    elif node_id in st.frozen:
        result = cache_points.frozen_result(
            runner.cache, st.summarize, runner._annotation(node, spec), workflow, node, st.frozen[node_id],
            st.fingerprints,
        )  # fmt: skip
    elif node_id in found.loops:
        result, body = st.looper.run(workflow, found.loops[node_id], st.results, st.fingerprints)
        runner._record_body(workflow, found, body, st.results, progress, chunk)
    elif node_id in found.problems:
        result = NodeResult(status="error", error=found.problems[node_id])
    else:
        # "Parar se o formato da saída mudar" (spec 046, RF-4608): o Output nem executa
        result = runner._output_check(workflow, node, st.results) or runner._run_node(
            workflow, node, spec, st.results, st.fingerprints, st.hold_exports, progress, st.resolution
        )
        if node.type in drift.SOURCE_TYPES | drift.OUTPUT_TYPES:
            reason = runner._schema_result(workflow, node, spec, result, st.results, st.unattended)
            with st.lock:
                st.stop_reason = st.stop_reason or reason
        cache_points.maybe_freeze(runner.cache, workflow.id, node_id, result, st.signatures)
    node_metrics.ensure(result, runner.cache, workflow, node, st.results)  # ponto de cache e ramo pulado
    if result.metrics is not None:  # para as faixas da linha do tempo (spec 054, RF-5404)
        flow_started = float(progress.get("flow_started") or started)
        result.metrics.started_ms = round((started - flow_started) * 1000, 1)
    with st.lock:
        st.stop_reason = st.stop_reason or limits.workflow_time_stop(result)
    st.results[node_id] = spill.after(
        runner, workflow, node_id, large_mode.fit_hint(result, progress), progress
    )
    progress["done"][node_id] = result.status
    run_progress.end_node(progress, node_id)
    if result.status in ("executed", "cached"):
        runner._ran.setdefault(workflow.id, {})[node_id] = runner._freshness(workflow, node_id)
    else:
        runner._ran.get(workflow.id, {}).pop(node_id, None)
    if node_id in found.warnings:
        result.extra = {
            **result.extra,
            "warnings": [*result.extra.get("warnings", []), *found.warnings[node_id]],
        }
    chunk.append(log_entry(workflow, node_id, result))
    st.chunks[node_id] = chunk
    if widget := result.extra.get("bi_widget"):
        st.widgets[node_id] = {**widget, "node_id": node_id, "node_label": name}
