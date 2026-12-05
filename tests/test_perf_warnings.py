"""Avisos de desempenho (spec 051, RF-5141..5146): cada critério no limite e logo abaixo dele."""

from __future__ import annotations

from prodata.domain.execution import AnchorSummary, ExecutionReport, NodeMetrics, NodeResult, PortMetrics
from prodata.domain.workflow import Workflow
from prodata.engine import perf_warnings as pw

FLOW = Workflow.model_validate({
    "id": "w", "name": "W", "nodes": [
        {"id": "a", "type": "io.text_input", "label": "Vendas"},
        {"id": "b", "type": "io.text_input", "label": "Clientes"},
        {"id": "j", "type": "transform.join", "label": "Junção"},
    ], "edges": [
        {"id": "e1", "source": "a", "sourceHandle": "out", "target": "j", "targetHandle": "L"},
        {"id": "e2", "source": "b", "sourceHandle": "out", "target": "j", "targetHandle": "R"},
    ],
})  # fmt: skip


def result(rows: int, ms: float = 10, peak: int = 0, spilled: bool = False, port: str = "out") -> NodeResult:
    return NodeResult(
        status="executed", elapsed_ms=ms,
        anchors={port: AnchorSummary(kind="data", row_count=rows, col_count=2)},
        metrics=NodeMetrics(peak_bytes=peak, spilled=spilled, ports={port: PortMetrics(rows=rows, bytes=5 * 2**20)}),
    )  # fmt: skip


def report(
    join_rows: int,
    *,
    a: int = 100_000,
    j_ms: float = 10,
    total: float = 1000,
    peak: int = 0,
    spilled: bool = False,
) -> ExecutionReport:
    return ExecutionReport(
        workflow_id="w", total_elapsed_ms=total, edge_telemetry={}, bi_widgets=[], logs=[],
        node_results={"a": result(a), "b": result(50), "j": result(join_rows, ms=j_ms, peak=peak, spilled=spilled, port="J")},
    )  # fmt: skip


def kinds(warnings: list) -> list[str]:
    return [w.kind for w in warnings]


def test_rows_multiplied() -> None:
    """RF-5141: mais de 2× a maior entrada e 100 mil linhas a mais."""
    got = pw.check(report(300_000), FLOW, 0)
    assert kinds(got) == ["multiplicou"] and got[0].node_id == "j"
    assert "100.000 → 300.000" in got[0].text and "3,0×" in got[0].text
    assert pw.check(report(200_000), FLOW, 0) == []  # exatamente 2×: não
    assert pw.check(report(30_000, a=10_000), FLOW, 0) == []  # 3×, mas só 20 mil a mais


def test_dominant_box() -> None:
    """RF-5142: mais de 50% do tempo e mais de 2 s."""
    assert kinds(pw.check(report(100, j_ms=3000, total=5000), FLOW, 0)) == ["dominante"]
    assert pw.check(report(100, j_ms=1900, total=3000), FLOW, 0) == []  # 63%, mas menos de 2 s
    assert pw.check(report(100, j_ms=2500, total=6000), FLOW, 0) == []  # mais de 2 s, mas 42%


def test_memory_near_the_limit() -> None:
    """RF-5143: pico acima de 80% do limite."""
    limit = 1000 * 2**20
    assert kinds(pw.check(report(100, peak=int(0.81 * limit)), FLOW, limit)) == ["memoria"]
    assert pw.check(report(100, peak=int(0.79 * limit)), FLOW, limit) == []


def test_result_went_to_disk() -> None:
    got = pw.check(report(100, spilled=True), FLOW, 0)
    assert kinds(got) == ["disco"] and "5 MB" in got[0].text


def test_slower_than_usual() -> None:
    """RF-5145: mais de 2× a mediana das últimas 5 e mais de 5 s a mais."""
    assert kinds(pw.check(report(100, total=20_000), FLOW, 0, [6000, 7000, 8000])) == ["mais_lenta"]
    # 2,25× a mediana, mas exatamente 5 s a mais: precisa passar de 5 s
    assert pw.check(report(100, total=9000), FLOW, 0, [3000, 4000, 4000]) == []
    assert pw.check(report(100, total=20_000), FLOW, 0, [9000]) == []  # uma execução só não é "de costume"
    assert pw.check(report(100, total=13_000), FLOW, 0, [7000, 7000, 7000]) == []  # menos de 2×


def test_warnings_reach_the_report(runner) -> None:  # type: ignore[no-untyped-def]
    """O relatório leva os avisos (vazio num fluxo pequeno)."""
    wf = Workflow.model_validate({"id": "p", "name": "P", "nodes": [
        {"id": "t", "type": "io.text_input", "config": {"table": {"columns": ["a"], "rows": [["1"]]}}}], "edges": []})  # fmt: skip
    rep = runner.run(wf)
    assert rep.perf_warnings == []
    assert "perf_warnings" in rep.model_dump()


def _many(node_type: str, inputs: list[int], outputs: dict[str, int]) -> tuple[ExecutionReport, Workflow]:
    """Uma caixa com várias entradas no mesmo ponto (Union, Multiple Join) ou com as saídas empilhadas (Join U)."""
    names = [f"s{k}" for k in range(len(inputs))]
    handles = ["L", "R"] if node_type == "transform.join" else [f"in{k + 1}" for k in range(len(inputs))]
    flow = Workflow.model_validate({
        "id": "w", "name": "W",
        "nodes": [*({"id": n, "type": "io.text_input"} for n in names), {"id": "m", "type": node_type, "label": "Caixa"}],
        "edges": [{"id": f"e{k}", "source": n, "sourceHandle": "out", "target": "m", "targetHandle": handles[k]}
                  for k, n in enumerate(names)],
    })  # fmt: skip
    out = NodeResult(
        status="executed", elapsed_ms=10,
        anchors={p: AnchorSummary(kind="data", row_count=r, col_count=2) for p, r in outputs.items()},
        metrics=NodeMetrics(ports={p: PortMetrics(rows=r, bytes=2**20) for p, r in outputs.items()}),
    )  # fmt: skip
    results = {n: result(r) for n, r in zip(names, inputs, strict=True)} | {"m": out}
    rep = ExecutionReport(
        workflow_id="w",
        total_elapsed_ms=1000,
        edge_telemetry={},
        bi_widgets=[],
        logs=[],
        node_results=results,
    )
    return rep, flow


def test_union_stacking_is_not_multiplying() -> None:
    """Spec 060: o Union empilha; três entradas de 200 mil dão 600 mil, e isso não é multiplicar."""
    rep, flow = _many("transform.union", [200_000, 200_000, 200_000], {"out": 600_000})
    assert pw.check(rep, flow, 0) == []
    rep, flow = _many(
        "transform.union", [200_000, 200_000, 200_000], {"out": 1_300_000}
    )  # mais que a soma: estranho
    assert kinds(pw.check(rep, flow, 0)) == ["multiplicou"]


def test_multiple_join_compares_with_the_biggest_entry() -> None:
    """Spec 060: no Multiple Join a chave repetida multiplica; a referência é a maior entrada, como no Join."""
    rep, flow = _many("transform.join_multi", [200_000, 150_000, 100_000], {"out": 700_000})
    got = pw.check(rep, flow, 0)
    assert kinds(got) == ["multiplicou"] and "200.000 → 700.000" in got[0].text
    rep, flow = _many("transform.join_multi", [200_000, 150_000, 100_000], {"out": 200_000})
    assert pw.check(rep, flow, 0) == []


def test_join_stacked_output_is_not_counted_twice() -> None:
    """A saída U repete L, J e R empilhadas: somar as portas contava as linhas duas vezes."""
    rep, flow = _many(
        "transform.join", [200_000, 200_000], {"L": 100_000, "J": 100_000, "R": 100_000, "U": 300_000}
    )
    assert pw.check(rep, flow, 0) == []
