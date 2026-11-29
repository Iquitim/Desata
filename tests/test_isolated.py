"""Caixa isolada (spec 052, RF-5211..5215, RF-5221): processo separado, mesmo resultado, pico exato, Parar no meio."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import polars as pl
import pytest

from prodata.domain.workflow import Workflow
from prodata.engine import isolated
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY

pytestmark = pytest.mark.lento  # cada teste abre um processo separado


@pytest.fixture
def iso_runner(tmp_path: Path, store: DatasetStore) -> WorkflowRunner:
    exports = tmp_path / "exports"
    exports.mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, exports)
    yield runner
    worker = getattr(runner, "_isolated", None)
    if worker is not None:
        worker.close()


def _table(n: int = 3000) -> dict:
    return {
        "columns": ["chave", "grupo", "valor"],
        "rows": [[str(i % 500), str(i % 7), str(i)] for i in range(n)],
    }


def _flow(node: dict, two_inputs: bool = False) -> Workflow:
    nodes = [{"id": "a", "type": "io.text_input", "config": {"table": _table()}}, node]
    edges = [
        {
            "id": "e1",
            "source": "a",
            "sourceHandle": "out",
            "target": node["id"],
            "targetHandle": "L" if two_inputs else "in",
        }
    ]
    if two_inputs:
        nodes.append({"id": "b", "type": "io.text_input", "config": {"table": _table(800)}})
        edges.append(
            {"id": "e2", "source": "b", "sourceHandle": "out", "target": node["id"], "targetHandle": "R"}
        )
    return Workflow.model_validate({"id": "iso", "name": "Isolada", "nodes": nodes, "edges": edges})


CASES = [
    ({"id": "x", "type": "prep.sort", "config": {"sorts": [{"column": "valor", "descending": True}]}}, False),
    ({"id": "x", "type": "transform.summarize", "config": {"group_by": ["grupo"], "aggregations": [{"column": "valor", "agg": "count", "alias": "n"}]}}, False),
    ({"id": "x", "type": "prep.unique", "config": {"keys": ["chave"]}}, False),
    ({"id": "x", "type": "transform.join", "config": {"keys": [{"left": "chave", "right": "chave"}]}}, True),
    ({"id": "x", "type": "transform.sql_query", "config": {"sql": "SELECT grupo, COUNT(*) AS n FROM input_1 GROUP BY grupo ORDER BY grupo"}}, False),
]  # fmt: skip


def test_rules_for_isolating() -> None:
    """RF-5211 (revisado): marcada, pesada que levou mais de 10 s, ou memória estimada acima da metade da livre."""
    small = {"in": pl.DataFrame({"a": range(10)})}
    sort, formula = REGISTRY["prep.sort"], REGISTRY["prep.formula"]
    gb = 2**30
    assert not isolated.should_isolate(
        "prep.sort", sort, small, False, free_bytes=8 * gb
    )  # pequena e rápida: fica
    assert isolated.should_isolate("prep.sort", sort, small, False, force=True)  # marcada
    assert isolated.should_isolate(
        "prep.sort", sort, small, False, last_ms=12_000, free_bytes=8 * gb
    )  # pesada e demorada
    assert not isolated.should_isolate(
        "prep.formula", formula, small, False, last_ms=12_000, free_bytes=8 * gb
    )  # só pesadas
    assert not isolated.should_isolate(
        "prep.sort", sort, small, True, force=True
    )  # modelos: fica no programa
    assert not isolated.should_isolate("prep.sort", sort, {}, False, force=True)  # sem entrada: fica
    out = REGISTRY["io.output_data"]
    assert not isolated.should_isolate(
        "io.output_data", out, small, False, force=True
    )  # grava fora do programa
    df = pl.DataFrame({"a": [b"x" * 70_000] * 1000})  # ~70 MB: Sort estima 3× = 210 MB; Formula 2× = 140 MB
    assert isolated.should_isolate("prep.sort", sort, {"in": df}, False, free_bytes=400 * 2**20)  # 210 > 200
    assert not isolated.should_isolate(
        "prep.formula", formula, {"in": df}, False, free_bytes=400 * 2**20
    )  # 140 < 200
    assert not isolated.should_isolate(
        "prep.sort", sort, {"in": df}, False, free_bytes=8 * gb
    )  # sobra memória


@pytest.mark.parametrize(("node", "two"), CASES, ids=[c[0]["type"] for c in CASES])
def test_same_result_isolated_or_not(
    iso_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch, node: dict, two: bool
) -> None:
    """CA-07: caixa isolada e caixa no processo principal dão a mesma tabela."""
    wf = _flow(node, two)
    here = iso_runner.run(wf)
    assert here.node_results["x"].status == "executed", here.node_results["x"].error
    expected = {p: df.clone() for p, df in iso_runner.cache.get("iso", "x").tables.items()}
    iso_runner.cache.clear_workflow("iso")
    monkeypatch.setattr(isolated, "FREE_SHARE", 0)  # força isolar: qualquer estimativa passa de 0
    far = iso_runner.run(wf)
    result = far.node_results["x"]
    assert result.status == "executed", result.error
    assert "isolada" in result.extra and result.metrics is not None and result.metrics.peak_exact
    got = iso_runner.cache.get("iso", "x").tables
    assert set(got) == set(expected)
    for port, df in expected.items():
        assert got[port].equals(df), port


def test_error_text_is_the_same(iso_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    wf = _flow({"id": "x", "type": "prep.sort", "config": {"sorts": [{"column": "nao_existe"}]}})
    here = iso_runner.run(wf).node_results["x"]
    monkeypatch.setattr(isolated, "FREE_SHARE", 0)
    iso_runner.cache.clear_workflow("iso")
    far = iso_runner.run(wf).node_results["x"]
    assert here.status == far.status == "error"
    assert far.error == here.error


def _start_slow(
    iso_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch, *, with_downstream: bool = False
) -> tuple[threading.Thread, list]:
    monkeypatch.setattr(isolated, "FREE_SHARE", 0)
    slow = "SELECT COUNT(*) AS n FROM range(4000000000) t(i) WHERE i % 7 = 3"  # minutos no DuckDB
    wf = _flow({"id": "x", "type": "transform.sql_query", "config": {"sql": slow}})
    if with_downstream:
        wf = Workflow.model_validate(
            {
                **wf.model_dump(by_alias=True),
                "nodes": [
                    *[n.model_dump(by_alias=True) for n in wf.nodes],
                    {"id": "depois", "type": "prep.select", "config": {}},
                ],
                "edges": [
                    *[e.model_dump(by_alias=True) for e in wf.edges],
                    {
                        "id": "e_dep",
                        "source": "x",
                        "sourceHandle": "out",
                        "target": "depois",
                        "targetHandle": "in",
                    },
                ],
            }
        )
    out: list = []
    t = threading.Thread(target=lambda: out.append(iso_runner.run(wf)), daemon=True)
    t.start()
    for _ in range(1200):  # até 60 s: com a suíte inteira em paralelo, o computador fica carregado
        worker = getattr(iso_runner, "_isolated", None)
        if worker is not None and worker._busy:
            return t, out
        time.sleep(0.05)
    raise AssertionError("a caixa não chegou ao processo separado")


def _assert_stopped(t: threading.Thread, out: list, asked: float) -> None:
    t.join(15)
    assert not t.is_alive(), "a execução não parou"
    assert time.perf_counter() - asked < 5  # Parar + o processo encerrar (folga para computador carregado)
    result = out[0].node_results["x"]
    assert result.status == "error" and "parada no meio" in (result.error or ""), result.error


def test_stop_while_the_process_opens(iso_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    """Parar logo que a caixa entra na vez, com o processo ainda abrindo: a caixa não começa."""
    t, out = _start_slow(iso_runner, monkeypatch)
    asked = time.perf_counter()
    assert iso_runner.cancel("iso")
    _assert_stopped(t, out, asked)


def test_stop_ends_the_isolated_box_at_once(
    iso_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5221, CA-02: Parar encerra o processo na hora, marca as caixas seguintes como paradas e permite reexecutar."""
    t, out = _start_slow(iso_runner, monkeypatch, with_downstream=True)
    worker = iso_runner._isolated  # type: ignore[attr-defined]
    for _ in range(1200):  # espera o processo abrir e a caixa começar
        if worker._lock.locked() and worker._proc is not None and worker._conn is not None:
            break
        time.sleep(0.05)
    time.sleep(1.0)
    assert not iso_runner.cancel("outro_fluxo")  # outro fluxo não derruba esta caixa isolada
    assert worker._busy and worker._proc is not None and worker._proc.is_alive()
    asked = time.perf_counter()
    assert iso_runner.cancel("iso")
    _assert_stopped(t, out, asked)
    downstream = out[0].node_results["depois"]
    assert downstream.status == "skipped" and downstream.extra.get("stopped") is True
    # Depois de parar, o worker reabre limpo na execução seguinte.
    fast = _flow({"id": "x", "type": "prep.sort", "config": {"sorts": [{"column": "valor"}]}})
    again = iso_runner.run(fast)
    assert again.node_results["x"].status == "executed" and "isolada" in again.node_results["x"].extra


def test_memory_ceiling(tmp_path: Path) -> None:
    """RF-5213: passou do teto, o processo é encerrado e a caixa diz o limite; o programa continua."""
    worker = isolated.IsolatedWorker(tmp_path / "cache", tmp_path / "dados", tmp_path / "exp", memory_mb=350)
    (tmp_path / "dados").mkdir()
    try:
        big = {"in": pl.DataFrame({"a": range(10)})}
        sql = "SELECT * FROM range(400000000) t(i) ORDER BY random()"  # muito mais que 350 MB
        with pytest.raises((isolated.IsolatedError, Exception)) as info:
            worker.run("transform.sql_query", {"sql": sql}, {"in": big["in"]}, ("w", "n"))
        assert (
            "memória" in str(info.value)
            or "memory" in str(info.value).lower()
            or "Out of Memory" in str(info.value)
        )
    finally:
        worker.close()
