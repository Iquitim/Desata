"""Aviso das colunas lidas sem uso (spec 053, T08: RF-5341)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.domain.workflow import Workflow
from prodata.engine import unused_columns
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore

WIDE = pl.DataFrame({f"c{i}": [f"texto longo {i} {r}" for r in range(2000)] for i in range(10)}).with_columns(
    pl.Series("uf", [("SP", "RJ")[r % 2] for r in range(2000)]),
    pl.Series("valor", [r * 1.5 for r in range(2000)]),
)


def _runner(tmp: Path) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**31)
    buf = io.BytesIO()
    WIDE.write_csv(buf, separator=";")
    store.save("largo.csv", io.BytesIO(buf.getvalue()))
    store.save("ufs.csv", io.BytesIO(b"uf;regiao\nSP;Sudeste\nRJ;Sudeste\n"))
    xlsx = io.BytesIO()
    WIDE.write_excel(xlsx)
    store.save("largo.xlsx", io.BytesIO(xlsx.getvalue()))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache"), store, tmp / "exp")


def _flow(
    nodes: list[dict[str, Any]], edges: list[tuple[str, str, str, str]], mode: str = "memory"
) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "colunas",
            "name": "Colunas",
            "nodes": nodes,
            "edges": [
                {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": th}
                for i, (s, sh, t, th) in enumerate(edges)
            ],
            "execution": {"mode": mode},
        }
    )


SOURCE = {"id": "fonte", "type": "io.input_data", "label": "Vendas", "config": {"dataset": "largo.csv"}}
FORMULA = {"id": "calc", "type": "prep.formula",
           "config": {"formulas": [{"column": "dobro", "expression": "[valor] * 2"}]}}  # fmt: skip
SUMMARY = {"id": "resumo", "type": "transform.summarize",
           "config": {"group_by": ["uf"], "aggregations": [{"column": "dobro", "agg": "sum", "alias": "total"}]}}  # fmt: skip


def _used(tmp: Path, nodes: list[dict[str, Any]], edges: list[tuple[str, str, str, str]]) -> set[str]:
    runner = _runner(tmp)
    wf = _flow([SOURCE, *nodes], edges)
    report = runner.run(wf)
    assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
    return unused_columns.used_columns(runner, wf, wf.node("fonte"), WIDE.schema)


def test_formula_then_summary_uses_only_what_they_read(tmp_path: Path) -> None:
    edges = [("fonte", "out", "calc", "in"), ("calc", "out", "resumo", "in")]
    assert _used(tmp_path, [FORMULA, SUMMARY], edges) == {"uf", "valor"}


def test_a_box_that_needs_the_whole_table_uses_every_column_that_reaches_it(tmp_path: Path) -> None:
    pick = {"id": "sel", "type": "prep.select",
            "config": {"fields": [{"name": c, "keep": c in ("uf", "valor", "c3")} for c in WIDE.columns]}}  # fmt: skip
    multirow = {
        "id": "mr",
        "type": "prep.multirow",
        "config": {"recipe": "diff", "base": "valor", "column": "d"},
    }
    edges = [("fonte", "out", "sel", "in"), ("sel", "out", "mr", "in")]
    assert _used(tmp_path, [pick, multirow], edges) == {"uf", "valor", "c3"}


def test_a_box_without_a_next_box_shows_all_its_columns(tmp_path: Path) -> None:
    assert _used(tmp_path, [FORMULA], [("fonte", "out", "calc", "in")]) == set(WIDE.columns)


def test_join_with_another_source_counts_the_key(tmp_path: Path) -> None:
    other = {"id": "ufs", "type": "io.input_data", "config": {"dataset": "ufs.csv"}}
    join = {"id": "junta", "type": "transform.join", "config": {"keys": [{"left": "uf", "right": "uf"}]}}
    after = {"id": "conta", "type": "transform.summarize",
             "config": {"group_by": ["regiao"], "aggregations": [{"column": "valor", "agg": "sum", "alias": "t"}]}}  # fmt: skip
    edges = [("fonte", "out", "junta", "L"), ("ufs", "out", "junta", "R"), ("junta", "J", "conta", "in")]
    # [L] e [R] do Join não têm caixa depois: a pessoa vê todas as colunas deles
    assert _used(tmp_path, [other, join, after], edges) == set(WIDE.columns)


def test_the_warning_after_a_run_in_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RF-5341: no modo memória, a fonte grande que lê colunas sem uso ganha o aviso com a economia."""
    monkeypatch.setattr(unused_columns, "MIN_BYTES", 1)
    runner = _runner(tmp_path)
    edges = [("fonte", "out", "calc", "in"), ("calc", "out", "resumo", "in")]
    report = runner.run(_flow([SOURCE, FORMULA, SUMMARY], edges))
    found = [w for w in report.perf_warnings if w.kind == "colunas"]
    assert len(found) == 1 and found[0].node_id == "fonte"
    assert found[0].text.startswith(
        "Vendas lê 12 colunas, o fluxo usa 2: no modo grande volume só as 2 seriam lidas"
    )
    assert found[0].numbers["economia"] > 0.5 * sum(runner.cache.get("colunas", "fonte").port_bytes.values())  # type: ignore[union-attr]
    assert "grande volume" in found[0].hint


def test_no_warning_in_big_volume_nor_for_excel_nor_small_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edges = [("fonte", "out", "calc", "in"), ("calc", "out", "resumo", "in")]
    runner = _runner(tmp_path)
    small = runner.run(
        _flow([SOURCE, FORMULA, SUMMARY], edges)
    )  # 100 MB de verdade: a fonte do teste é pequena
    assert not [w for w in small.perf_warnings if w.kind == "colunas"]
    monkeypatch.setattr(unused_columns, "MIN_BYTES", 1)
    large = runner.run(_flow([SOURCE, FORMULA, SUMMARY], edges, mode="large"))
    assert not [w for w in large.perf_warnings if w.kind == "colunas"]
    excel = {**SOURCE, "config": {"dataset": "largo.xlsx"}}
    report = runner.run(_flow([excel, FORMULA, SUMMARY], edges))
    assert not [w for w in report.perf_warnings if w.kind == "colunas"]  # o Excel lê tudo também em partes
