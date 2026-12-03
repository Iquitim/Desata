"""Plano único em partes no modo grande volume (spec 053, RF-5312, RF-5314, RF-5315), com execuções de verdade.

Cada teste roda o mesmo fluxo no modo memória e no grande volume e compara os resultados guardados (e o arquivo que
o Output Data grava).
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from prodata.domain.workflow import Workflow
from prodata.engine import large_mode
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore

ROWS = 60_000


def _csv(rows: int = ROWS) -> bytes:
    lines = ["id;uf;valor;codigo"]
    lines += [f"{i};{('SP', 'RJ', 'MG', 'BA')[i % 4]};{i * 1.5:.1f};{i % 1000:05d}" for i in range(rows)]
    return "\n".join(lines).encode("utf-8")


def _runner(tmp: Path, memory_bytes: int = 0) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**31)
    store.save("vendas.csv", io.BytesIO(_csv()))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache", memory_bytes=memory_bytes), store, tmp / "exp")


def _flow(nodes: list[dict[str, Any]], edges: list[tuple[str, str, str, str]], mode: str) -> Workflow:
    return Workflow.model_validate(
        {
            "id": f"gv_{mode}",
            "name": "Grande volume",
            "nodes": nodes,
            "edges": [
                {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": th}
                for i, (s, sh, t, th) in enumerate(edges)
            ],
            "execution": {"mode": mode},
        }
    )


SOURCE = {"id": "fonte", "type": "io.input_data", "config": {"dataset": "vendas.csv"}}
FORMULA = {"id": "calc", "type": "prep.formula",
           "config": {"formulas": [{"column": "dobro", "expression": "[valor] * 2"}]}}  # fmt: skip
SUMMARY = {"id": "resumo", "type": "transform.summarize",
           "config": {"group_by": ["uf"], "aggregations": [{"column": "dobro", "agg": "sum", "alias": "total"},
                                                          {"agg": "count_all"}]}}  # fmt: skip


def test_single_plan_runs_once_at_the_output_and_matches_memory(tmp_path: Path) -> None:
    """RF-5312: fonte → Formula → Summarize → Output viram um plano só, que roda de uma vez ao gravar. As caixas do
    meio são "parte do mesmo plano" (nada guardado); o arquivo gravado é o mesmo do modo memória."""
    output = {"id": "saida", "type": "io.output_data",
              "config": {"filename": "resumo", "format": "parquet", "if_exists": "replace"}}  # fmt: skip
    edges = [
        ("fonte", "out", "calc", "in"),
        ("calc", "out", "resumo", "in"),
        ("resumo", "out", "saida", "in"),
    ]
    files = {}
    for mode in ("memory", "large"):
        runner = _runner(tmp_path / mode)
        report = runner.run(_flow([SOURCE, FORMULA, SUMMARY, output], edges, mode))
        assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
        files[mode] = pl.read_parquet(tmp_path / mode / "exp" / "resumo.parquet")
        if mode == "large":
            for node_id in ("fonte", "calc", "resumo"):
                assert report.node_results[node_id].extra.get("plano") is True, node_id
                assert runner.cache.get("gv_large", node_id) is None  # nada guardado no meio do plano
    assert_frame_equal(files["large"], files["memory"], check_exact=False, rel_tol=1e-12, abs_tol=0)


def test_branch_goes_to_disk_once_and_each_side_reads_from_there(tmp_path: Path) -> None:
    """RF-5315: a saída ligada em duas caixas vai para o disco uma vez; cada ramo lê de lá. Resultados iguais aos do
    modo memória, e o que foi para o disco tem o resumo (linhas e colunas) sem ser lido para a memória."""
    sort = {
        "id": "ordem",
        "type": "prep.sort",
        "config": {"sorts": [{"column": "valor", "descending": True}]},
    }
    edges = [("fonte", "out", "calc", "in"), ("calc", "out", "ordem", "in"), ("calc", "out", "resumo", "in")]
    results = {}
    for mode in ("memory", "large"):
        runner = _runner(tmp_path / mode)
        report = runner.run(_flow([SOURCE, FORMULA, sort, SUMMARY], edges, mode))
        assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
        if mode == "large":
            assert (
                report.node_results["calc"].extra.get("plano") is None
            )  # o ramo que divide terminou um plano
            assert runner.cache.table_path("gv_large", "calc", "out").is_file()
            anchor = report.node_results["calc"].anchors["out"]
            assert anchor.row_count == ROWS and anchor.col_count == 5
            entry = runner.cache.get("gv_large", "calc")
            assert entry is not None and entry.tables.in_memory() == 0  # no disco, não na memória
        results[mode] = {n: runner.cache.table(f"gv_{mode}", n, "out") for n in ("calc", "ordem", "resumo")}
    for node_id in ("calc", "ordem"):
        assert_frame_equal(results["large"][node_id], results["memory"][node_id], check_exact=True)
    assert_frame_equal(
        results["large"]["resumo"], results["memory"]["resumo"], check_exact=False, rel_tol=1e-12, abs_tol=0
    )


MULTIROW = {"id": "mr", "type": "prep.multirow", "label": "Variação do valor",
            "config": {"recipe": "diff", "base": "valor", "column": "variacao"}}  # fmt: skip


def test_whole_table_box_stops_before_when_it_does_not_fit(tmp_path: Path) -> None:
    """RF-5314, CA-03: sem filtro, a caixa que precisa da tabela inteira para antes de carregar, dizendo o nome e o
    que fazer; com um filtro que reduz a ~1% antes dela, roda."""
    runner = _runner(tmp_path, memory_bytes=512 * 1024)
    report = runner.run(_flow([SOURCE, MULTIROW], [("fonte", "out", "mr", "in")], "large"))
    stopped = report.node_results["mr"]
    assert stopped.status == "error" and "Variação do valor" in (stopped.error or "")
    assert "precisa da tabela inteira" in (stopped.error or "") and "Filtre ou resuma antes" in (
        stopped.error or ""
    )
    assert stopped.extra["tabela_inteira"]["linhas"] == ROWS
    assert "60.000 linhas" in (stopped.error or "") and "desta caixa, para ela" in (stopped.error or "")
    assert "memória. Esta ferramenta ainda não lê em partes. A entrada" in (stopped.error or "")
    assert runner.cache.get("gv_large", "mr") is None  # não carregou nem executou

    small = {
        "id": "filtro",
        "type": "prep.filter",
        "config": {"column": "id", "operator": "<", "value": "600"},
    }
    edges = [("fonte", "out", "filtro", "in"), ("filtro", "T", "mr", "in")]
    report = runner.run(_flow([SOURCE, small, MULTIROW], edges, "large"))
    assert report.node_results["mr"].status == "executed", report.node_results["mr"].error
    assert report.node_results["mr"].anchors["out"].row_count == 600


def test_check_lists_the_whole_table_boxes_before_running() -> None:
    """RF-5314: antes de executar, a lista das caixas que vão trabalhar com a tabela inteira, com o motivo."""
    sample = {"id": "amostra", "type": "prep.sample", "config": {"mode": "random", "n": 10}}
    wf = _flow([SOURCE, FORMULA, MULTIROW, sample],
               [("fonte", "out", "calc", "in"), ("calc", "out", "mr", "in"), ("calc", "out", "amostra", "in")],
               "large")  # fmt: skip
    found = {item["node_id"]: item for item in large_mode.check(wf, ["fonte", "calc", "mr", "amostra"])}
    assert set(found) == {"mr", "amostra"}
    assert found["mr"] == {
        "node_id": "mr",
        "name": "Variação do valor",
        "reason": "Esta ferramenta ainda não lê em partes.",
    }
    assert "sorteia" in found["amostra"]["reason"]


def test_temporaries_are_gone_when_the_run_ends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """O CSV fora do UTF-8 vira um temporário durante o plano; ao terminar, nada fica para trás."""
    own_temp = tmp_path / "temp"  # só deste teste: os outros, rodando ao mesmo tempo, usam a pasta do sistema
    own_temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(own_temp))
    store = DatasetStore(tmp_path / "ds", max_bytes=2**31)
    store.save(
        "latin.csv", io.BytesIO(_csv(5000).decode("utf-8").replace("SP", "São Paulo").encode("cp1252"))
    )
    (tmp_path / "exp").mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, tmp_path / "exp")
    before = set(Path(tempfile.gettempdir()).glob("prodata-*"))
    source = {"id": "fonte", "type": "io.input_data", "config": {"dataset": "latin.csv"}}
    report = runner.run(_flow([source, FORMULA], [("fonte", "out", "calc", "in")], "large"))
    assert report.node_results["calc"].status == "executed", report.node_results["calc"].error
    assert set(Path(tempfile.gettempdir()).glob("prodata-*")) == before
    table = runner.cache.table("gv_large", "calc", "out")
    assert table is not None and "São Paulo" in table["uf"].to_list()


def test_second_run_reuses_what_went_to_disk(tmp_path: Path) -> None:
    """A saída que foi para o disco é reaproveitada na execução seguinte (mesma impressão digital)."""
    runner = _runner(tmp_path)
    wf = _flow([SOURCE, FORMULA], [("fonte", "out", "calc", "in")], "large")
    assert runner.run(wf).node_results["calc"].status == "executed"
    again = runner.run(wf).node_results["calc"]
    assert again.status == "cached" and again.anchors["out"].row_count == ROWS


def test_memory_mode_is_untouched(tmp_path: Path) -> None:
    """Sem o grande volume, nada muda: nenhuma caixa vira parte de plano."""
    runner = _runner(tmp_path)
    report = runner.run(_flow([SOURCE, FORMULA, SUMMARY],
                              [("fonte", "out", "calc", "in"), ("calc", "out", "resumo", "in")], "memory"))  # fmt: skip
    assert not any(r.extra.get("plano") for r in report.node_results.values())
    assert runner.cache.get("gv_memory", "calc") is not None


@pytest.mark.lento
def test_example_flow_runs_the_same_in_big_volume(
    tmp_path: Path, store: DatasetStore, demo: Workflow
) -> None:
    """O fluxo de exemplo inteiro (laço, Join, modelos, gráficos, APIs) no grande volume: nenhuma caixa falha, e as
    contagens de linhas batem com o modo memória onde as duas execuções guardam o resultado."""
    exports = tmp_path / "exp"
    exports.mkdir()
    memory = WorkflowRunner(ResultCache(tmp_path / "c1"), store, exports).run(demo)
    big = demo.model_copy(update={"execution": demo.execution.model_copy(update={"mode": "large"})})
    large = WorkflowRunner(ResultCache(tmp_path / "c2"), store, exports).run(big)
    for node_id, expected in memory.node_results.items():
        got = large.node_results[node_id]
        assert got.status == expected.status, (node_id, got.error)
        for port, anchor in got.anchors.items():
            if port in expected.anchors:
                assert anchor.row_count == expected.anchors[port].row_count, (node_id, port)
    assert any(r.extra.get("plano") for r in large.node_results.values())  # houve plano de verdade
