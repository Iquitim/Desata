"""Spec 060 (RF-6041..6045): o Union com várias entradas num ponto só, nos três modos de execução."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest
import sqlglot
from polars.testing import assert_frame_equal

from prodata.domain.workflow import Workflow
from prodata.engine.node_context import input_labels
from prodata.engine.runner import WorkflowRunner
from prodata.engine.sql.fragment import SQL_REGISTRY, SqlContext, SqlInput, kind_of
from prodata.engine.sql.macros import install_all
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from prodata.nodes.base import in_group
from prodata.nodes.transform import MAX_UNION_INPUTS

A = pl.DataFrame({"id": [1, 2], "uf": ["SP", "RJ"]})
B = pl.DataFrame({"id": [3], "valor": [9.5]})
C = pl.DataFrame({"uf": ["MG", "BA"], "id": [4, 5]})
D = pl.DataFrame({"id": [6], "uf": ["PE"]})


def _run(
    tables: dict[str, pl.DataFrame], labels: dict[str, str] | None = None, **config: Any
) -> pl.DataFrame:
    spec = REGISTRY["transform.union"]
    ctx = NodeContext(tables, {}, None, Path(), input_labels=labels or {})  # type: ignore[arg-type]
    return spec.run(ctx, spec.config.model_validate(config)).tables["out"]


def _lazy(
    tables: dict[str, pl.DataFrame], labels: dict[str, str] | None = None, **config: Any
) -> pl.DataFrame:
    spec = REGISTRY["transform.union"]
    assert spec.lazy is not None
    ctx = NodeContext(
        {}, {}, None, Path(), lazy_inputs={p: t.lazy() for p, t in tables.items()}, input_labels=labels or {}
    )  # type: ignore[arg-type]
    return spec.lazy(ctx, spec.config.model_validate(config)).tables["out"].collect(engine="streaming")


def _sql(
    tables: dict[str, pl.DataFrame], labels: dict[str, str] | None = None, **config: Any
) -> pl.DataFrame:
    spec = REGISTRY["transform.union"]
    con = duckdb.connect(":memory:")
    install_all(con)
    try:
        inputs = {}
        for port, table in tables.items():
            con.register(f"t_{port}", table)
            rows = con.execute(f'DESCRIBE "t_{port}"').fetchall()
            inputs[port] = SqlInput(
                f"t_{port}", [str(r[0]) for r in rows], {str(r[0]): kind_of(str(r[1])) for r in rows}
            )
        ctx = SqlContext(inputs, labels=labels or {})
        return con.sql(
            SQL_REGISTRY["transform.union"](ctx, spec.config.model_validate(config))["out"].sql
        ).pl()
    finally:
        con.close()


def test_one_point_with_up_to_32_inputs_in_the_catalog() -> None:
    inputs = REGISTRY["transform.union"].describe()["inputs"]
    assert len(inputs) == MAX_UNION_INPUTS == 32
    assert {p["group"] for p in inputs} == {"in"}
    assert [p["id"] for p in inputs[:3]] == ["in1", "in2", "in3"]
    assert [p["required"] for p in inputs[:2]] == [True, False]


def test_in_group_orders_by_number() -> None:
    assert in_group(["in10", "in2", "x", "in1", "inx", "L"], "in") == ["in1", "in2", "in10"]


def test_stacks_all_inputs_in_order_by_name() -> None:
    out = _run({"in3": C, "in1": A, "in2": B})
    assert out["id"].to_list() == [1, 2, 3, 4, 5]
    assert out.columns == ["id", "uf", "valor"]
    assert out["valor"].to_list() == [None, None, 9.5, None, None]


def test_gap_and_ten_keep_the_number_order() -> None:
    assert _run({"in10": D, "in2": B, "in1": A})["id"].to_list() == [1, 2, 3, 6]
    assert _run({"in1": A, "in3": D})["id"].to_list() == [1, 2, 6]


def test_old_flow_with_two_inputs_is_the_same() -> None:
    old = pl.concat([A, B], how="diagonal_relaxed")
    assert_frame_equal(_run({"in1": A, "in2": B}), old)


def test_source_column_number_and_label() -> None:
    out = _run({"in1": A, "in2": B, "in3": C}, source_column="origem")
    assert out["origem"].to_list() == [1, 1, 2, 3, 3]
    labels = {"in1": "Vendas SP", "in2": "Vendas RJ", "in3": "Vendas MG"}
    out = _run({"in1": A, "in2": B, "in3": C}, labels, source_column="origem", source_values="label")
    assert out["origem"].to_list() == ["Vendas SP", "Vendas SP", "Vendas RJ", "Vendas MG", "Vendas MG"]


def test_by_position_names_the_entry_that_differs() -> None:
    out = _run({"in1": A, "in2": D, "in3": D.rename({"uf": "estado"})}, mode="by_position")
    assert out.columns == ["id", "uf"] and out.height == 4
    with pytest.raises(ValueError, match=r"A entrada #3 tem 3 coluna\(s\) e a #1 tem 2"):
        _run({"in1": A, "in2": D, "in3": A.with_columns(x=pl.lit(1))}, mode="by_position")


def test_type_clash_names_the_entries() -> None:
    text = pl.DataFrame({"id": [["a"]], "uf": ["X"]})
    with pytest.raises(ValueError, match=r"A coluna \[id\] é .* em #1 e .* em #3"):
        _run({"in1": A, "in2": D, "in3": text})


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"source_column": "origem"},
        {"source_column": "origem", "source_values": "label"},
        {"mode": "by_position"},
    ],
    ids=["nome", "numero", "rotulo", "posicao"],
)
def test_same_in_memory_large_and_sql(config: dict[str, Any]) -> None:
    tables = {"in1": A, "in2": D, "in3": A, "in10": D}
    if config.get("mode") != "by_position":
        tables["in2"] = B
    labels = {"in1": "Um", "in2": "O'Dois", "in3": "Três", "in10": "Dez"}
    eager = _run(tables, labels, **config)
    assert_frame_equal(_lazy(tables, labels, **config), eager)
    sql = _sql(tables, labels, **config)
    assert sql.height == eager.height and sql.columns == eager.columns
    assert sql.rows() == eager.rows()


def _flow(label: str = "Vendas SP", **config: Any) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "empilhar",
            "nodes": [
                {"id": "a", "type": "io.input_data", "label": label, "config": {"dataset": "a.csv"}},
                {"id": "b", "type": "io.input_data", "config": {"dataset": "b.csv"}},
                {"id": "c", "type": "io.input_data", "label": "Vendas MG", "config": {"dataset": "c.csv"}},
                {"id": "u", "type": "transform.union", "config": config},
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "u", "targetHandle": "in1"},
                {"id": "e2", "source": "b", "target": "u", "targetHandle": "in2"},
                {"id": "e3", "source": "c", "target": "u", "targetHandle": "in3"},
            ],
        }
    )


def test_labels_come_from_the_boxes_wired_in() -> None:
    assert input_labels(_flow(), "u") == {"in1": "Vendas SP", "in2": "Input Data", "in3": "Vendas MG"}


def test_runner_stacks_three_and_renaming_the_box_reruns_with_label(
    runner: WorkflowRunner, store: DatasetStore
) -> None:
    for name, table in {"a.csv": A, "b.csv": D, "c.csv": C}.items():
        store.save(name, io.BytesIO(table.write_csv().encode()), overwrite=True)
    report = runner.run(_flow(source_column="origem", source_values="label"))
    assert report.node_results["u"].status == "executed"
    out = runner.cache.get("empilhar", "u").tables["out"]
    assert out["origem"].to_list() == ["Vendas SP", "Vendas SP", "Input Data", "Vendas MG", "Vendas MG"]
    again = runner.run(_flow("Filial SP", source_column="origem", source_values="label"))
    assert again.node_results["u"].status == "executed"  # o nome mudou: o resultado muda
    assert runner.cache.get("empilhar", "u").tables["out"]["origem"][0] == "Filial SP"
    same = runner.run(_flow("Filial SP", source_column="origem", source_values="label"))
    assert same.node_results["u"].status == "cached"


def _text(tables: dict[str, pl.DataFrame], **config: Any) -> str:
    """O SQL do Union, sem executar: as colunas de cada entrada vêm do esquema da tabela."""
    inputs = {p: SqlInput(f"t_{p}", t.columns, dict.fromkeys(t.columns, "texto")) for p, t in tables.items()}
    cfg = REGISTRY["transform.union"].config.model_validate(config)
    return SQL_REGISTRY["transform.union"](SqlContext(inputs, labels={}), cfg)["out"].sql


@pytest.mark.parametrize("config", [{}, {"source_column": "origem"}], ids=["nome", "origem"])
def test_sql_by_name_is_portable_to_fabric(config: dict[str, Any]) -> None:
    """Pelo nome, o SQL escreve as colunas (a que falta vira NULL): o UNION ALL BY NAME só existe no DuckDB."""
    sql = _text({"in1": A, "in2": B, "in3": D}, **config)
    assert "BY NAME" not in sql and sql.count("UNION ALL") == 2 and "NULL AS" in sql
    for dialect in ("tsql", "spark"):
        assert "BY NAME" not in ";".join(sqlglot.transpile(sql, read="duckdb", write=dialect))
