"""Caixas ao mesmo tempo (spec 054, T01: RF-5401, RF-5406)."""

from __future__ import annotations

import dataclasses
import io
import itertools
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from prodata.domain.workflow import Workflow
from prodata.engine import scheduler
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY

SLOW_S = 0.4


def _flow(nodes: list[dict[str, Any]], edges: list[tuple[str, str, str, str]], **extra: Any) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "paralelo",
            "name": "Paralelo",
            "nodes": nodes,
            "edges": [
                {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": th}
                for i, (s, sh, t, th) in enumerate(edges)
            ],
            **extra,
        }
    )


def _text(node_id: str) -> dict[str, Any]:
    return {"id": node_id, "type": "io.text_input", "config": {"columns": ["x"], "rows": [["1"], ["2"]]}}


def _select(node_id: str, **config: Any) -> dict[str, Any]:
    return {"id": node_id, "type": "prep.select", "config": config}


@pytest.fixture
def slow_select(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, float, float]]:
    """O Select fica lento e anota quando cada caixa começou e terminou."""
    spans: list[tuple[str, float, float]] = []
    spec = REGISTRY["prep.select"]

    def run(ctx: Any, cfg: Any) -> Any:
        started = time.perf_counter()
        time.sleep(SLOW_S)
        out = spec.run(ctx, cfg)
        spans.append((ctx.node_id, started, time.perf_counter()))
        return out

    monkeypatch.setitem(REGISTRY, "prep.select", dataclasses.replace(spec, run=run))
    monkeypatch.setattr(scheduler, "default_parallel", lambda: 4)
    return spans


def _runner(tmp: Path) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**30)
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache"), store, tmp / "exp")


def _overlap(a: tuple[str, float, float], b: tuple[str, float, float]) -> bool:
    return a[1] < b[2] and b[1] < a[2]


BRANCHES = (
    [_text("a"), _text("b"), _select("sa"), _select("sb"), _select("depois")],
    [("a", "out", "sa", "in"), ("b", "out", "sb", "in"), ("sa", "out", "depois", "in")],
)


def test_independent_branches_run_at_the_same_time(tmp_path: Path, slow_select: list[Any]) -> None:
    """RF-5401: os dois ramos rodam juntos; a caixa depois de um ramo espera só ele."""
    started = time.perf_counter()
    report = _runner(tmp_path).run(_flow(*BRANCHES))
    elapsed = time.perf_counter() - started
    assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
    spans = {s[0]: s for s in slow_select}
    assert _overlap(spans["sa"], spans["sb"])
    assert spans["depois"][1] >= spans["sa"][2]  # começou depois do ramo dele
    assert elapsed < 3 * SLOW_S  # em sequência seriam 3 × 0,4 s, mais o resto


def test_report_and_log_follow_the_flow_order(tmp_path: Path, slow_select: list[Any]) -> None:
    """RF-5406: relatório e Log na ordem do fluxo, não na ordem em que terminaram."""
    report = _runner(tmp_path).run(_flow(*BRANCHES))
    order = list(report.node_results)
    assert [log.node_id for log in report.logs if log.node_id in order] == order
    assert order.index("sa") < order.index("depois")


def _slow(
    monkeypatch: pytest.MonkeyPatch, tools: tuple[str, ...], longer: tuple[str, ...] = ()
) -> dict[str, tuple[float, float]]:
    """As ferramentas ficam lentas (0,3 s; 0,8 s nas caixas de ``longer``) e anotam quando cada caixa rodou."""
    spans: dict[str, tuple[float, float]] = {}
    for tool in tools:
        spec = REGISTRY[tool]

        def run(ctx: Any, cfg: Any, spec: Any = spec) -> Any:
            started = time.perf_counter()
            time.sleep(0.8 if ctx.node_id in longer else 0.3)
            out = spec.run(ctx, cfg)
            spans[ctx.node_id] = (started, time.perf_counter())
            return out

        monkeypatch.setitem(REGISTRY, tool, dataclasses.replace(spec, run=run))
    monkeypatch.setattr(scheduler, "default_parallel", lambda: 4)
    return spans


def test_a_box_with_a_memory_limit_in_the_main_process_runs_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O limite de memória medido no processo principal soma o programa inteiro: essa caixa roda sozinha (a fonte
    não pode ser isolada). As outras fontes rodam juntas entre si."""
    spans = _slow(monkeypatch, ("io.text_input",))
    limited = {**_text("a"), "config": {**_text("a")["config"], "limit_memory_mb": 4096}}
    report = _runner(tmp_path).run(_flow([limited, _text("b"), _text("c")], []))
    assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
    a = ("a", *spans["a"])
    assert not any(_overlap(a, (name, *span)) for name, span in spans.items() if name != "a")
    assert _overlap(("b", *spans["b"]), ("c", *spans["c"]))


def test_flow_memory_limit_and_big_volume_run_in_sequence(tmp_path: Path, slow_select: list[Any]) -> None:
    for extra in ({"execution": {"limit_memory_mb": 4096}}, {"execution": {"mode": "large"}}):
        slow_select.clear()
        _runner(tmp_path).run(_flow(*BRANCHES, **extra))
        spans = sorted(slow_select, key=lambda s: s[1])
        assert all(not _overlap(x, y) for x, y in itertools.pairwise(spans)), extra


def test_unattended_waits_for_every_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem ninguém olhando, nenhuma caixa começa antes de todas as fontes (Input Data, pasta, banco) terminarem: a
    parada pelo formato da 046 vem antes de tudo."""
    spans = _slow(monkeypatch, ("io.input_data", "prep.select"), longer=("b",))  # a outra fonte demora mais
    runner = _runner(tmp_path)
    for name in ("a.csv", "b.csv"):
        runner.datasets.save(name, io.BytesIO(b"x\n1\n2\n"))
    source = lambda node_id: {"id": node_id, "type": "io.input_data", "config": {"dataset": f"{node_id}.csv"}}  # noqa: E731
    nodes = [source("a"), _select("sa"), source("b")]
    report = runner.run(_flow(nodes, [("a", "out", "sa", "in")]), unattended=True)
    assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
    assert spans["sa"][0] >= max(spans["a"][1], spans["b"][1])
    spans.clear()
    runner.cache.clear_all()
    runner.run(
        _flow(nodes, [("a", "out", "sa", "in")])
    )  # com alguém olhando, o Select não espera a outra fonte
    assert spans["sa"][0] < spans["b"][1]


def test_example_flow_gives_the_same_result_in_parallel_and_in_sequence(
    runner: WorkflowRunner, demo: Workflow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scheduler, "default_parallel", lambda: 4)
    together = runner.run(demo)
    runner.cache.clear_all()
    monkeypatch.setattr(scheduler, "default_parallel", lambda: 1)
    alone = runner.run(demo)
    assert list(together.node_results) == list(alone.node_results)
    for node_id, result in alone.node_results.items():
        other = together.node_results[node_id]
        assert other.status == result.status, (node_id, other.error)
        assert {p: a.row_count for p, a in other.anchors.items()} == {
            p: a.row_count for p, a in result.anchors.items()
        }


def test_stop_halts_what_has_not_started(tmp_path: Path, slow_select: list[Any]) -> None:
    """Parar com caixas em curso: elas terminam e nenhuma nova começa."""
    runner = _runner(tmp_path)
    flow = _flow(*BRANCHES)

    def stop_soon() -> None:
        time.sleep(SLOW_S / 2)
        runner.cancel(flow.id)

    threading.Thread(target=stop_soon).start()
    report = runner.run(flow)
    assert report.node_results["depois"].status != "executed"
    assert report.node_results["sa"].status == "executed" and report.node_results["sb"].status == "executed"


def test_scheduler_picks_the_first_ready_and_keeps_order_with_one() -> None:
    seen: list[str] = []
    plan = scheduler.Plan(order=["a", "b", "c"], deps={"a": set(), "b": {"a"}, "c": set()}, max_parallel=1)
    scheduler.run(plan, seen.append)
    assert seen == ["a", "b", "c"]


def test_report_order_is_the_flow_order_even_when_a_fast_branch_ends_first(
    tmp_path: Path, slow_select: list[Any]
) -> None:
    from prodata.engine import graph

    fast = {
        "id": "rapida",
        "type": "prep.formula",
        "config": {"formulas": [{"column": "y", "expression": "[x]"}]},
    }
    flow = _flow(
        [_text("a"), _select("lenta"), _text("b"), fast],
        [("a", "out", "lenta", "in"), ("b", "out", "rapida", "in")],
    )
    order = graph.topological_order(flow)
    assert order.index("lenta") < order.index("rapida")  # no fluxo, a lenta vem antes
    report = _runner(tmp_path).run(flow)
    assert list(report.node_results) == order
    assert [log.node_id for log in report.logs] == order
