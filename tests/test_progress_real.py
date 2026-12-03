"""Progresso de verdade (spec 053, T07: RF-5331..5333)."""

from __future__ import annotations

import io
import threading
import time
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow as pa
import pytest

from prodata.connectors import sql
from prodata.connectors.models import Connection
from prodata.domain.workflow import Workflow
from prodata.engine import meter, run_progress
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore


def test_the_status_text() -> None:
    """RF-5331 e RF-5333: as linhas sobre o total, a porcentagem e, depois de 10% e de 5 s, o que falta."""
    early = meter.describe(500_000, 10_000_000, "linhas", False, elapsed=30)
    assert early["text"] == "lendo 500 mil de 10,0 mi linhas (5%)" and early["eta_s"] is None  # antes de 10%
    soon = meter.describe(3_200_000, 10_000_000, "linhas", False, elapsed=3)
    assert soon["eta_s"] is None  # antes de 5 s
    later = meter.describe(3_200_000, 10_000_000, "linhas", True, elapsed=20)
    assert (
        later["text"] == "lendo 3,2 mi de ~10,0 mi linhas (32%) · faltam ~42 s" and later["fraction"] == 0.32
    )
    over = meter.describe(11_000_000, 10_000_000, "linhas", True, elapsed=20)
    assert over["fraction"] == 0.99  # estimado: 100% só quando acabar de verdade
    unknown = meter.describe(1234, None, "linhas", False, elapsed=1)
    assert unknown["text"] == "lidas 1.234 linhas" and unknown["fraction"] is None


def test_what_a_box_reports_shows_in_the_progress() -> None:
    started = time.perf_counter()
    current = {"order": ["a"], "running": "a", "done": {}, "node_started": started,
               "andamento_caixa": {"done": 50_000, "total": 200_000, "unit": "linhas"}}  # fmt: skip
    snap = run_progress.snapshot(current, run_progress.RunQueue(), "f")  # type: ignore[attr-defined]
    assert snap["andamento"]["fraction"] == 0.25 and snap["detail"] == "lendo 50 mil de 200 mil linhas (25%)"


def _flow(dataset: str) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "progresso",
            "name": "Progresso",
            "nodes": [
                {"id": "fonte", "type": "io.input_data", "config": {"dataset": dataset, "limit": 0}},
                {"id": "colunas", "type": "prep.select", "config": {}},
                {"id": "resumo", "type": "transform.summarize",
                 "config": {"group_by": ["uf"], "aggregations": [{"agg": "count_all"}]}},
            ],
            "edges": [
                {"id": "e1", "source": "fonte", "sourceHandle": "out", "target": "colunas", "targetHandle": "in"},
                {"id": "e2", "source": "colunas", "sourceHandle": "out", "target": "resumo", "targetHandle": "in"},
            ],
            "execution": {"mode": "large"},
        }
    )  # fmt: skip


def _runner(tmp: Path, name: str, data: bytes) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**33)
    store.save(name, io.BytesIO(data))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache"), store, tmp / "exp")


def _watch(runner: WorkflowRunner, workflow: Workflow) -> tuple[Any, list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []
    stop = threading.Event()

    def poll() -> None:
        while not stop.is_set():
            snap = runner.progress(workflow.id)
            if snap.get("andamento"):
                seen.append(snap)
            time.sleep(0.01)

    thread = threading.Thread(target=poll)
    thread.start()
    try:
        report = runner.run(workflow)
    finally:
        stop.set()
        thread.join()
    return report, seen


def _csv(rows: int) -> bytes:
    frame = (
        pl.LazyFrame()
        .select(pl.int_range(0, rows).alias("id"))
        .with_columns(pl.format("U{}", pl.col("id") % 27).alias("uf"), (pl.col("id") * 1.5).alias("valor"))
    )
    return frame.collect().write_csv(separator=";").encode()


@pytest.mark.lento
def test_reading_a_big_csv_shows_the_percentage_going_up(tmp_path: Path) -> None:
    """CA-04: no grande volume, a porcentagem da leitura só sobe, com o total estimado, e as três caixas do plano juntas (um plano só: o Select tem uma saída)."""
    runner = _runner(tmp_path, "grande.csv", _csv(4_000_000))
    report, seen = _watch(runner, _flow("grande.csv"))
    assert report.node_results["resumo"].status == "executed", report.node_results["resumo"].error
    fractions = [s["andamento"]["fraction"] for s in seen]
    assert seen and fractions == sorted(fractions) and fractions[-1] <= 0.99  # nunca desce; ~: até 99%
    assert all(s["plan_nodes"] == ["colunas", "fonte", "resumo"] and s["running"] == "resumo" for s in seen)
    assert "linhas (" in seen[-1]["detail"] and "de ~" in seen[-1]["detail"]  # total estimado pela amostra
    assert report.node_results["colunas"].extra["plano"] is True
    assert report.node_results["resumo"].extra["plano_com"] == ["colunas", "fonte"]


def test_parquet_shows_the_count_without_percentage(tmp_path: Path) -> None:
    """RF-5333: o Parquet pula grupos de linhas pelo filtro; a contagem aparece, sem porcentagem."""
    buf = io.BytesIO()
    pl.read_csv(io.BytesIO(_csv(600_000)), separator=";").write_parquet(buf, row_group_size=50_000)
    runner = _runner(tmp_path, "grande.parquet", buf.getvalue())
    report, seen = _watch(runner, _flow("grande.parquet"))
    assert report.node_results["resumo"].status == "executed", report.node_results["resumo"].error
    assert seen and all(s["andamento"]["fraction"] is None and s["detail"].startswith("lidas ") for s in seen)


def test_database_batches_report_the_rows_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """O banco gravando em lotes informa as linhas gravadas até ali."""
    batches = [pa.record_batch({"x": list(range(i * 10, i * 10 + 10))}) for i in range(4)]
    reader = pa.RecordBatchReader.from_batches(batches[0].schema, batches)
    monkeypatch.setattr(sql, "_execute_stream", lambda *_a: reader)
    monkeypatch.setattr(sql, "ensure_reachable", lambda _c: None)
    conn = Connection(id="c", name="Postgres", kind="postgres", host="h", database="d", user="u")
    seen: list[int] = []
    assert sql.read_sql_to_file(conn, "", "SELECT * FROM t", tmp_path / "t.arrow", seen.append)
    assert seen == [10, 20, 30, 40]


def test_the_counter_moves_in_many_real_steps(tmp_path: Path) -> None:
    """A leitura de um CSV chega ao contador em muitos passos, e a soma é o número exato de linhas: a porcentagem anda
    com a leitura (nesta máquina, 4 mi de linhas leem em centésimos de segundo; num computador lento, a barra aparece)."""
    path = tmp_path / "a.csv"
    path.write_bytes(_csv(2_000_000))
    steps: list[int] = []
    counter = meter.Meter(2_000_000)
    original = counter.add

    def add(rows: int) -> None:
        steps.append(rows)
        original(rows)

    counter.add = add  # type: ignore[method-assign]
    meter.tap(pl.scan_csv(path, separator=";"), counter).group_by("uf").agg(pl.len()).collect(
        engine="streaming"
    )
    assert len(steps) >= 10 and counter.done == 2_000_000
