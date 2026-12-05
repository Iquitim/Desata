"""Spec 060 (RF-6051..6057): o Multiple Join, nos três modos de execução, com o mesmo resultado de Joins em corrente."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest
import sqlglot
from fastapi.testclient import TestClient
from polars.testing import assert_frame_equal

from prodata.engine.sql.fragment import SQL_REGISTRY, SqlContext, SqlInput, kind_of
from prodata.engine.sql.macros import install_all
from prodata.nodes import REGISTRY, NodeContext, join_multi
from prodata.nodes.join_multi import MultiJoinConfig, plan_names, short_prefix

CLIENTES = pl.DataFrame(
    {"id": [1, 2, 3, 4], "nome": ["Ana", "Bia", "Caio", "Davi"], "uf": ["SP", "RJ", "MG", "SP"]}
)
VENDAS = pl.DataFrame(
    {"cliente": [1, 2, 2, 5], "valor": [10.0, 20.0, 5.0, 7.0], "uf": ["SP", "RJ", "RJ", "BA"]}
)
METAS = pl.DataFrame({"id": [1, 2, 3, 6], "meta": [100, 200, 300, 600]})
LABELS = {"in1": "Clientes", "in2": "Vendas do mês", "in3": "Metas"}
KEY = [{"columns": ["id", "cliente", "id"]}]


def _ctx(tables: dict[str, pl.DataFrame], lazy: bool = False) -> NodeContext:
    if lazy:
        return NodeContext(
            {}, {}, None, Path(), lazy_inputs={p: t.lazy() for p, t in tables.items()}, input_labels=LABELS
        )  # type: ignore[arg-type]
    return NodeContext(tables, {}, None, Path(), input_labels=LABELS)  # type: ignore[arg-type]


def _run(tables: dict[str, pl.DataFrame], **config: Any) -> tuple[pl.DataFrame, dict[str, Any]]:
    spec = REGISTRY["transform.join_multi"]
    out = spec.run(_ctx(tables), spec.config.model_validate({"keys": KEY, **config}))
    return out.tables["out"], out.extra


def _lazy(tables: dict[str, pl.DataFrame], **config: Any) -> tuple[pl.DataFrame, dict[str, Any]]:
    spec = REGISTRY["transform.join_multi"]
    assert spec.lazy is not None
    out = spec.lazy(_ctx(tables, lazy=True), spec.config.model_validate({"keys": KEY, **config}))
    return out.tables["out"].collect(engine="streaming"), out.extra


def _sql(tables: dict[str, pl.DataFrame], **config: Any) -> pl.DataFrame:
    spec = REGISTRY["transform.join_multi"]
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
        cfg = spec.config.model_validate({"keys": KEY, **config})
        return con.sql(
            SQL_REGISTRY["transform.join_multi"](SqlContext(inputs, labels=LABELS), cfg)["out"].sql
        ).pl()
    finally:
        con.close()


THREE = {"in1": CLIENTES, "in2": VENDAS, "in3": METAS}


def _chained(how: str) -> pl.DataFrame:
    """Joins em corrente feitos à mão, com os mesmos nomes do Multiple Join."""
    v = VENDAS.rename({"cliente": "id", "uf": "vendas_do_me_uf"})
    out = CLIENTES.join(v, on="id", how=how, coalesce=True, maintain_order="left_right")  # type: ignore[arg-type]
    return out.join(METAS, on="id", how=how, coalesce=True, maintain_order="left_right")  # type: ignore[arg-type]


def test_catalog_one_point_up_to_ten_next_to_join() -> None:
    spec = REGISTRY["transform.join_multi"].describe()
    assert len(spec["inputs"]) == 10 and {p["group"] for p in spec["inputs"]} == {"in"}
    assert [p["id"] for p in spec["outputs"]] == ["out"]
    keys = list(REGISTRY)
    assert keys[keys.index("transform.join") + 1] == "transform.join_multi"


@pytest.mark.parametrize(
    ("label", "prefix"), [("Vendas do mês", "vendas_do_me_"), ("Ç!", "c_"), ("%%", "t3_")]
)
def test_short_prefix(label: str, prefix: str) -> None:
    assert short_prefix(label, 3) == prefix


def test_plan_names_keys_prefixes_and_order() -> None:
    cfg = MultiJoinConfig.model_validate({"keys": KEY})
    plan = plan_names([CLIENTES.columns, VENDAS.columns, METAS.columns], list(LABELS.values()), cfg)
    assert plan.keys == [["id"], ["cliente"], ["id"]]
    assert plan.renames[1] == {"cliente": "id", "valor": "valor", "uf": "vendas_do_me_uf"}
    assert plan.output([CLIENTES.columns, VENDAS.columns, METAS.columns]) == [
        "id",
        "nome",
        "uf",
        "valor",
        "vendas_do_me_uf",
        "meta",
    ]


def test_plan_names_custom_prefix_same_prefix_and_column_named_like_the_key() -> None:
    cfg = MultiJoinConfig.model_validate(
        {"keys": [{"columns": ["id", "cod", "cod"]}], "prefixes": ["", "x_", "x_"]}
    )
    plan = plan_names([["id", "v"], ["cod", "v", "id"], ["cod", "v"]], ["A", "B", "C"], cfg)
    assert plan.renames[1] == {
        "cod": "id",
        "v": "x_v",
        "id": "x_id",
    }  # a coluna "id" de B não briga com a chave
    assert plan.renames[2] == {"cod": "id", "v": "x3_v"}  # mesmo prefixo: ganha o número da entrada


def test_plan_names_errors() -> None:
    with pytest.raises(ValueError, match="Escolha a chave"):
        plan_names([["a"], ["a"]], ["A", "B"], MultiJoinConfig())
    with pytest.raises(ValueError, match=r"A chave \[cliente\] não existe na entrada #3 \(Metas\)"):
        plan_names([["id"], ["cliente"], ["id"]], ["Clientes", "Vendas", "Metas"],
                   MultiJoinConfig.model_validate({"keys": [{"columns": ["id", "cliente", "cliente"]}]}))  # fmt: skip


@pytest.mark.parametrize(("keep", "how"), [("all", "inner"), ("base", "left"), ("any", "full")])
def test_same_as_chained_joins(keep: str, how: str) -> None:
    out, _ = _run(THREE, keep=keep)
    assert_frame_equal(out, _chained(how))


@pytest.mark.parametrize("keep", ["all", "base", "any"])
def test_same_in_memory_large_and_sql(keep: str) -> None:
    eager, extra = _run(THREE, keep=keep)
    lazy, lazy_extra = _lazy(THREE, keep=keep)
    assert_frame_equal(lazy, eager)
    assert lazy_extra["multi_join"]["entries"] == extra["multi_join"]["entries"]
    sql = _sql(THREE, keep=keep)
    assert sql.columns == eager.columns
    key = lambda r: tuple("" if v is None else str(v) for v in r)  # noqa: E731
    assert sorted(sql.rows(), key=key) == sorted(eager.rows(), key=key)


def test_full_keeps_the_key_once_filled_by_the_first_that_has_it() -> None:
    out, _ = _run(THREE, keep="any")
    assert out.columns.count("id") == 1
    assert sorted(out["id"].to_list()) == [1, 2, 2, 3, 4, 5, 6]


def test_stats_matched_nulls_and_multiplication_warning() -> None:
    vendas = VENDAS.vstack(
        pl.DataFrame({"cliente": [None], "valor": [1.0], "uf": ["SP"]}, schema=VENDAS.schema)
    )
    _, extra = _run({"in1": CLIENTES, "in2": vendas, "in3": METAS})
    entries = extra["multi_join"]["entries"]
    assert [(e["k"], e["rows"], e["matched"], e["null_keys"]) for e in entries] == [
        (1, 4, 2, 0),
        (2, 5, 3, 1),
        (3, 4, 2, 0),
    ]
    assert entries[1]["multiplied"]["repeated_keys"] == 1
    # 2 clientes casaram com Vendas (1 e 2) e viraram 3 linhas, também quando ficam as linhas sem par.
    for keep in ("all", "base", "any"):
        stats = _run({"in1": CLIENTES, "in2": vendas, "in3": METAS}, keep=keep)[1]["multi_join"]["entries"][1]
        assert (stats["multiplied"]["left_rows"], stats["multiplied"]["joined_rows"]) == (2, 3), keep
    warnings = " | ".join(extra["warnings"])
    assert "A chave repete em #2 (Vendas do mês)" in warnings
    assert "1 linha(s) de #2 (Vendas do mês) com a chave vazia" in warnings
    _, quiet = _run({"in1": CLIENTES, "in2": vendas, "in3": METAS}, allow_multiply=True)
    assert "A chave repete" not in " | ".join(quiet.get("warnings", []))


def test_entry_without_any_common_key_is_named() -> None:
    _, extra = _run({"in1": CLIENTES, "in2": VENDAS, "in3": METAS.with_columns(pl.col("id") + 100)})
    assert any("#3 (Metas) não tem nenhuma chave em comum" in w for w in extra["warnings"])


def test_composite_key_with_other_names() -> None:
    a = pl.DataFrame({"loja": [1, 1, 2], "mes": ["01", "02", "01"], "venda": [10, 20, 30]})
    b = pl.DataFrame({"filial": [1, 2], "competencia": ["02", "01"], "meta": [25, 35]})
    c = pl.DataFrame({"loja": [1, 2], "mes": ["02", "01"], "custo": [5, 6]})
    keys = [{"columns": ["loja", "filial", ""]}, {"columns": ["mes", "competencia", ""]}]
    spec = REGISTRY["transform.join_multi"]
    out = spec.run(_ctx({"in1": a, "in2": b, "in3": c}), spec.config.model_validate({"keys": keys})).tables[
        "out"
    ]
    assert out.rows() == [(1, "02", 20, 25, 5), (2, "01", 30, 35, 6)]


def test_key_types_number_widths_join_text_and_number_stop() -> None:
    small = METAS.with_columns(pl.col("id").cast(pl.Int32))
    out, _ = _run(
        {"in1": CLIENTES, "in2": VENDAS.with_columns(pl.col("cliente").cast(pl.Float64)), "in3": small}
    )
    assert out["id"].dtype == pl.Float64 and out.height == 3
    with pytest.raises(
        ValueError, match=r"A chave \[id\] é número em #1 \(Clientes\) e \[id\] é texto em #3 \(Metas\)"
    ):
        _run({"in1": CLIENTES, "in2": VENDAS, "in3": METAS.with_columns(pl.col("id").cast(pl.String))})


def test_needs_two_tables_and_select_applies() -> None:
    with pytest.raises(ValueError, match="ao menos duas tabelas"):
        _run({"in1": CLIENTES})
    out, extra = _run(THREE, fields=[{"name": "nome", "keep": False}, {"name": "meta", "rename": "alvo"}])
    assert "nome" not in out.columns and "alvo" in out.columns
    assert extra["multi_join"]["columns"] == ["id", "nome", "uf", "valor", "vendas_do_me_uf", "meta"]


def test_prefix_follows_the_box_name_and_changes_the_fingerprint() -> None:
    spec = REGISTRY["transform.join_multi"]
    assert spec.fingerprint is not None
    cfg = spec.config.model_validate({"keys": KEY})
    other = NodeContext(THREE, {}, None, Path(), input_labels={**LABELS, "in2": "Pedidos"})  # type: ignore[arg-type]
    assert spec.fingerprint(_ctx(THREE), cfg) != spec.fingerprint(other, cfg)
    assert "pedidos_uf" in spec.run(other, cfg).tables["out"].columns


def _text(tables: dict[str, pl.DataFrame], **config: Any) -> str:
    """O SQL do Multiple Join, sem executar."""
    inputs = {p: SqlInput(f"t_{p}", t.columns, dict.fromkeys(t.columns, "número")) for p, t in tables.items()}
    cfg = REGISTRY["transform.join_multi"].config.model_validate({"keys": KEY, **config})
    return SQL_REGISTRY["transform.join_multi"](SqlContext(inputs, labels=LABELS), cfg)["out"].sql


@pytest.mark.parametrize("keep", ["all", "base", "any"])
def test_sql_uses_on_so_it_runs_in_the_fabric(keep: str) -> None:
    """ON em vez de USING: o T-SQL do Warehouse do Fabric não tem USING."""
    sql = _text(THREE, keep=keep)
    assert "USING" not in sql and sql.count(" ON ") == 2
    assert ("COALESCE" in sql) == (keep == "any")
    for dialect in ("tsql", "spark"):
        assert "USING" not in ";".join(sqlglot.transpile(sql, read="duckdb", write=dialect))


@pytest.mark.parametrize("keep", ["all", "base", "any"])
def test_composite_key_same_in_memory_and_sql(keep: str) -> None:
    """Chave de duas partes com nomes diferentes: o SQL com ON dá o mesmo que a memória, nos três modos."""
    a = pl.DataFrame({"loja": [1, 1, 2, None], "mes": ["01", "02", "01", "03"], "venda": [10, 20, 30, 40]})
    b = pl.DataFrame({"filial": [1, 2, 3], "competencia": ["02", "01", "05"], "meta": [25, 35, 45]})
    c = pl.DataFrame({"loja": [1, 4], "mes": ["02", "09"], "custo": [5, 6]})
    tables = {"in1": a, "in2": b, "in3": c}
    keys = [{"columns": ["loja", "filial", ""]}, {"columns": ["mes", "competencia", ""]}]
    spec = REGISTRY["transform.join_multi"]
    eager = spec.run(_ctx(tables), spec.config.model_validate({"keys": keys, "keep": keep})).tables["out"]
    sql = _sql(tables, keys=keys, keep=keep)
    assert sql.columns == eager.columns
    key = lambda r: tuple("" if v is None else str(v) for v in r)  # noqa: E731
    assert sorted(sql.rows(), key=key) == sorted(eager.rows(), key=key)


REPEATS = {
    "in1": pl.DataFrame({"id": [1, 1, 2, None, 7], "a": [1, 2, 3, 4, 5]}),
    "in2": pl.DataFrame({"cliente": [1, 1, 1, 3, None], "b": [1, 2, 3, 4, 5]}),
    "in3": pl.DataFrame({"id": [1, 2, 2, 9], "c": [1, 2, 3, 4]}),
}


@pytest.mark.parametrize("tables", [THREE, REPEATS], ids=["sem_repeticao", "com_repeticao_e_vazios"])
@pytest.mark.parametrize("keep", ["all", "base", "any"])
def test_estimate_matches_the_real_rows_at_each_step(tables: dict[str, pl.DataFrame], keep: str) -> None:
    """RF-6059: a conta pela repetição da chave bate com as linhas reais, em cada passo e nos três modos."""
    spec = REGISTRY["transform.join_multi"]
    labels = [LABELS[p] for p in tables]
    got = join_multi.estimate(
        list(tables.values()), labels, spec.config.model_validate({"keys": KEY, "keep": keep})
    )
    for n in range(2, len(tables) + 1):
        part = dict(list(tables.items())[:n])
        out, _ = _run(part, keep=keep)
        assert got["steps"][n - 1] == out.height, (n, got["steps"])
    assert got["rows"] == got["steps"][-1]


def test_estimate_names_the_entry_that_multiplies() -> None:
    """A #2 repete a chave 1 três vezes e a #3 repete a 1 de novo: quem multiplica é dita com o antes e o depois."""
    spec = REGISTRY["transform.join_multi"]
    many = {
        "in1": pl.DataFrame({"id": [1, 2, 3, 4]}),
        "in2": pl.DataFrame({"cliente": [1] * 5 + [2, 3, 4]}),
        "in3": pl.DataFrame({"id": [1, 2, 3, 4]}),
    }
    got = join_multi.estimate(
        list(many.values()), list(LABELS.values()), spec.config.model_validate({"keys": KEY})
    )
    assert got["rows"] == 8 and got["multiplied"] is False  # 8 não passa de 2× a maior entrada (8)
    many["in3"] = pl.DataFrame({"id": [1] * 6 + [2]})
    got = join_multi.estimate(
        list(many.values()), list(LABELS.values()), spec.config.model_validate({"keys": KEY})
    )
    assert got["rows"] == 31 and got["multiplied"] is True  # 5 × 6 + 1
    assert got["culprit"] == {"k": 3, "before": 8, "after": 31}


def test_estimate_with_a_composite_key_and_number_widths() -> None:
    a = pl.DataFrame({"loja": [1, 1, 2], "mes": ["01", "01", "02"]})
    b = pl.DataFrame({"filial": [1.0, 1.0, 2.0], "competencia": ["01", "01", "02"]})
    keys = [{"columns": ["loja", "filial"]}, {"columns": ["mes", "competencia"]}]
    cfg = REGISTRY["transform.join_multi"].config.model_validate({"keys": keys})
    assert join_multi.estimate([a, b], ["A", "B"], cfg)["steps"] == [3, 5]


def _estimate_flow(keep: str = "all") -> dict[str, Any]:
    def text(i: str, label: str, column: str, keys: list[str]) -> dict[str, Any]:
        table = {"columns": [column], "rows": [[k] for k in keys]}
        return {"id": i, "type": "io.text_input", "label": label, "config": {"table": table}}

    return {
        "id": "conta_mj", "name": "Conta",
        "nodes": [
            text("a", "Clientes", "id", ["1", "2", "3"]),
            text("b", "Vendas", "cliente", ["1", "1", "1", "2"]),
            text("c", "Metas", "id", ["1", "1", "9"]),
            {"id": "m", "type": "transform.join_multi", "config": {"keys": KEY, "keep": keep}},
        ],
        "edges": [{"id": f"e{k}", "source": s, "sourceHandle": "out", "target": "m", "targetHandle": f"in{k}"}
                  for k, s in ((1, "a"), (2, "b"), (3, "c"))],
    }  # fmt: skip


def test_estimate_route_with_the_entries_executed(client: TestClient) -> None:
    """RF-6059: depois de executar as entradas, a conta do Multiple Join chega antes de executá-lo, e bate."""
    wf = _estimate_flow()
    route = "/api/join-multi/estimate"
    assert client.post(route, json={"workflow": wf, "node_id": "m"}).json() == {"ready": False}
    for source in ("a", "b", "c"):
        client.post("/api/execute", json={"workflow": wf, "target_node_id": source})
    got = client.post(route, json={"workflow": wf, "node_id": "m"}).json()
    assert got["ready"] is True and got["steps"] == [3, 4, 6] and got["rows"] == 6  # 1: 1 × 3 × 2
    assert got["culprit"] is None and got["multiplied"] is False  # 6 não passa de 2× a maior entrada (4)
    report = client.post("/api/execute", json={"workflow": wf}).json()
    assert report["node_results"]["m"]["anchors"]["out"]["row_count"] == got["rows"]
    wrong = client.post(route, json={"workflow": wf, "node_id": "a"})
    assert wrong.status_code == 400
