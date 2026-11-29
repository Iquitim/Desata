"""Métricas de cada caixa (spec 051, RF-5101..5105): tempo, CPU, linhas, tamanho e lugar do resultado, pico."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest

from prodata.domain.workflow import Workflow
from prodata.engine.cache import ResultCache
from prodata.engine.metrics import MemorySampler, process_memory
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore


def flow(rows: int = 2000) -> Workflow:
    table = {"columns": ["a", "b"], "rows": [[str(i), str(i % 7)] for i in range(rows)]}
    return Workflow.model_validate({
        "id": "metricas", "name": "Métricas", "nodes": [
            {"id": "t", "type": "io.text_input", "config": {"table": table}},
            {"id": "f", "type": "prep.formula", "config": {"formulas": [{"column": "c", "expression": "[a] + [b]", "type": "String"}]}},
            {"id": "s", "type": "transform.summarize", "config": {"group_by": ["b"], "aggregations": [{"column": "a", "agg": "count", "alias": "n"}]}},
        ], "edges": [
            {"id": "e1", "source": "t", "sourceHandle": "out", "target": "f", "targetHandle": "in"},
            {"id": "e2", "source": "f", "sourceHandle": "out", "target": "s", "targetHandle": "in"},
        ],
    })  # fmt: skip


def test_process_memory_is_known() -> None:
    assert process_memory() > 10 * 2**20  # um processo Python com Polars ocupa bem mais que 10 MB


def test_sampler_sees_a_big_allocation() -> None:
    with MemorySampler() as sampler:
        sampler.start()
        block = np.ones(80 * 2**20 // 8)  # 80 MB
        time.sleep(0.15)
        reading = sampler.stop()
        del block
    assert reading.peak_delta > 40 * 2**20
    assert reading.wall_s >= 0.15 and reading.cpu_s >= 0


def test_sampler_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRODATA_METRICAS", "0")
    with MemorySampler() as sampler:
        sampler.start()
        assert sampler.stop().peak_bytes == 0


def test_metrics_in_the_report(runner: WorkflowRunner) -> None:
    """RF-5101: linhas que entram e saem, tamanho exato, onde está, origem; pico aproximado (RF-5102)."""
    report = runner.run(flow())
    t, f, s = (report.node_results[k].metrics for k in ("t", "f", "s"))
    assert t is not None and f is not None and s is not None
    assert f.input_rows == 2000 and f.ports["out"].rows == 2000 and f.ports["out"].cols == 3
    assert s.input_rows == 2000 and s.ports["out"].rows == 7
    assert f.ports["out"].bytes > 0 and f.ports["out"].in_memory and f.ports["out"].on_disk
    assert f.origin == "executed" and not f.peak_exact
    assert f.cpu_ms >= 0 and f.peak_bytes > 0


def test_cached_run_has_origin_and_no_sampling(runner: WorkflowRunner) -> None:
    runner.run(flow())
    again = runner.run(flow())
    m = again.node_results["f"].metrics
    assert again.node_results["f"].status == "cached"
    assert m is not None and m.origin == "cache" and m.ports["out"].rows == 2000


def test_result_that_went_to_disk_is_marked(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5144: com pouca memória para os resultados, os mais antigos saem da memória e a caixa diz."""
    exports = tmp_path / "exports"
    exports.mkdir()
    small = WorkflowRunner(ResultCache(tmp_path / "cache", memory_bytes=1), store, exports)
    report = small.run(flow(20000))
    t = report.node_results["t"].metrics
    assert t is not None and t.spilled and not t.ports["out"].in_memory and t.ports["out"].on_disk
    assert t.ports["out"].bytes > 0  # o tamanho medido ao guardar continua certo


def test_metrics_cost_per_box_is_tiny() -> None:
    """RF-5105: abrir e fechar a medição de uma caixa custa microssegundos. O melhor de 3 rodadas, abaixo de 1 ms:
    com a suíte em paralelo, uma rodada só oscila com a carga do computador."""
    best = float("inf")
    with MemorySampler() as sampler:
        for _ in range(3):
            started = time.perf_counter()
            for _ in range(200):
                sampler.start()
                sampler.stop()
            best = min(best, (time.perf_counter() - started) / 200)
    assert best < 0.001, best


def test_old_reports_without_metrics_still_load() -> None:
    from prodata.domain.execution import NodeResult

    assert NodeResult.model_validate({"status": "executed"}).metrics is None
