"""Spec 063: fórmulas que enxergam as de cima, a Multi-Row com várias fórmulas e qualquer distância (RF-6331)."""

from pathlib import Path
from typing import Any

import polars as pl
import pytest
from fastapi.testclient import TestClient

from prodata.api.routes.formula_preview import preview_frame
from prodata.domain.workflow import Node
from prodata.engine import formula, multirow
from prodata.engine.formula_time import FormulaError
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from prodata.nodes.prep_multirow import MultiRowConfig
from test_sql_equivalence import assert_same, run_both

SALES = pl.DataFrame(
    {
        "uf": ["SP", "SP", "RJ", "SP", "RJ", "RJ", "SP"],
        "mes": [1, 2, 1, 3, 2, 3, 4],
        "valor": [100.0, 120.0, 50.0, None, 65.0, 60.0, 90.0],
        "custo": [60.0, 70.0, 30.0, 10.0, 40.0, 35.0, 50.0],
    }
)


def _formula(target: str, expression: str, **extra: Any) -> dict[str, Any]:
    return {
        "target": "new",
        "column": target,
        "existing": "",
        "type": "Auto",
        "expression": expression,
        **extra,
    }


def _run(tool: str, df: pl.DataFrame, tmp_path: Path, store: DatasetStore, **config: Any) -> Any:
    spec = REGISTRY[tool]
    return spec.run(NodeContext({"in": df}, {}, store, tmp_path), spec.config.model_validate(config))


# ---------------------------------------------------------------- Formula


def test_formula_uses_the_column_created_above() -> None:
    out = formula.evaluate_columns(
        SALES, [_formula("margem", "[valor] - [custo]"), _formula("dobro", "[margem] * 2")]
    )
    assert out["dobro"].to_list()[:2] == [80.0, 100.0]


def test_formula_citing_a_column_created_below_says_how_to_fix() -> None:
    rules = [_formula("dobro", "[margem] * 2"), _formula("x", "1"), _formula("margem", "[valor] - [custo]")]
    with pytest.raises(FormulaError, match=r"\[margem\] só existe a partir da fórmula 3: suba esta fórmula"):
        formula.evaluate_columns(SALES, rules)


def test_formula_changing_a_column_created_below_says_how_to_fix() -> None:
    rules = [{**_formula("", "1"), "target": "existing", "existing": "margem"}, _formula("margem", "[valor]")]
    with pytest.raises(FormulaError, match=r"\[margem\] só existe a partir da fórmula 2"):
        formula.evaluate_columns(SALES, rules)


def test_later_columns_lists_only_what_the_formulas_below_create() -> None:
    rules = [_formula("a", "1"), _formula("b", "[a]"), _formula("valor", "2"), _formula("c", "")]
    assert formula.later_columns(rules, SALES.columns) == [{"b": 2}, {}, {}, {}]


def test_formula_sql_gives_the_same_error_for_a_column_below(store: DatasetStore, tmp_path: Path) -> None:
    rules = [_formula("dobro", "[margem] * 2"), _formula("margem", "[valor] - [custo]")]
    with pytest.raises(Exception, match="só existe a partir da fórmula 2"):
        run_both("prep.formula", {"in": SALES}, store, tmp_path, formulas=rules)


@pytest.mark.parametrize(
    ("expression", "kind"),
    [
        ("[mes] * 2", "Int64"),
        ("[valor] / 3", "Float64"),
        ("Concat([uf], '!')", "String"),
        ("[valor] > 10", "Boolean"),
        ("ToDate('2026-03-01')", "Date"),
        ("ToTime('14h30')", "Time"),
        ("ToDuration(90, 'minuto')", "Duration"),
    ],
)
def test_validation_says_the_type_of_the_result(expression: str, kind: str) -> None:
    columns = [
        {"name": "mes", "type": "Int64"},
        {"name": "valor", "type": "Float64"},
        {"name": "uf", "type": "String"},
    ]
    result = formula.validate(expression, columns)
    assert (result["valid"], result["type"]) == (True, kind), result


def test_invalid_formula_has_no_type() -> None:
    assert formula.validate("[nada] + 1", [])["type"] is None


# ---------------------------------------------------------------- Multi-Row: várias fórmulas


def _box(*items: dict[str, Any], **box: Any) -> dict[str, Any]:
    return {"formulas": list(items), "order_by": [{"column": "mes"}], "group_by": ["uf"], **box}


def test_two_multirow_formulas_equal_two_boxes_in_a_row(store: DatasetStore, tmp_path: Path) -> None:
    first = _formula("anterior", "[Row-2:valor]")
    second = _formula("delta", "[valor] - [anterior]")
    together = _run("prep.multirow", SALES, tmp_path, store, **_box(first, second)).tables["out"]
    one = _run("prep.multirow", SALES, tmp_path, store, **_box(first)).tables["out"]
    two = _run("prep.multirow", one, tmp_path, store, **_box(second)).tables["out"]
    assert together.equals(two)
    sp = together.filter(pl.col("uf") == "SP")
    assert sp["anterior"].to_list() == [None, None, 100.0, 120.0]
    assert sp["delta"].to_list() == [None, None, None, -30.0]


def test_second_formula_looks_at_neighbors_of_the_first(store: DatasetStore, tmp_path: Path) -> None:
    box = _box(_formula("margem", "[valor] - [custo]"), _formula("margem_ant", "[Row-1:margem]"))
    out = _run("prep.multirow", SALES, tmp_path, store, **box).tables["out"]
    assert out.filter(pl.col("uf") == "RJ")["margem_ant"].to_list() == [None, 20.0, 25.0]


def test_minus_two_and_plus_three_respect_groups(store: DatasetStore, tmp_path: Path) -> None:
    box = _box(_formula("dois_acima", "[Row-2:mes]"), _formula("tres_abaixo", "[Row+3:mes]"))
    out = _run("prep.multirow", SALES, tmp_path, store, **box).tables["out"]
    sp = out.filter(pl.col("uf") == "SP")
    assert sp["dois_acima"].to_list() == [None, None, 1, 2]
    assert sp["tres_abaixo"].to_list() == [4, None, None, None]
    assert out.filter(pl.col("uf") == "RJ")["tres_abaixo"].to_list() == [None, None, None]


def test_own_column_chain_still_uses_the_value_just_calculated(store: DatasetStore, tmp_path: Path) -> None:
    fill = _formula("cheio", "IF IsNull([valor]) THEN [Row-1:cheio] ELSE [valor] ENDIF")
    box = _box(_formula("x", "[mes] * 10"), fill)
    out = _run("prep.multirow", SALES, tmp_path, store, **box).tables["out"]
    assert out.filter(pl.col("uf") == "SP")["cheio"].to_list() == [100.0, 120.0, 120.0, 90.0]


def test_multirow_citing_a_column_created_below_says_how_to_fix(store: DatasetStore, tmp_path: Path) -> None:
    box = _box(_formula("a", "[Row-1:b]"), _formula("b", "[valor]"))
    with pytest.raises(FormulaError, match=r"\[b\] só existe a partir da fórmula 2"):
        _run("prep.multirow", SALES, tmp_path, store, **box)


def test_back_side_counts_rows_without_the_neighbor(store: DatasetStore, tmp_path: Path) -> None:
    box = _box(
        _formula("dois_acima", "[Row-2:mes]"), _formula("dobro", "[mes] * 2"), _formula("viz", "[Row+1:mes]")
    )
    out = _run("prep.multirow", SALES, tmp_path, store, **box)
    assert out.extra["multirow"] == [
        {"coluna": "dois_acima", "sem_vizinha": 4},  # 2 primeiras de SP e de RJ
        {"coluna": "dobro", "sem_vizinha": 0},
        {"coluna": "viz", "sem_vizinha": 2},  # a última de cada grupo
    ]


def test_moving_average_always_treats_the_missing_row_as_empty(store: DatasetStore, tmp_path: Path) -> None:
    mavg = _formula(
        "mm", "IF IsNull([Row-1:valor]) THEN Null ELSE ([valor] + [Row-1:valor]) / 2 ENDIF", recipe="mavg"
    )
    prev = _formula("ant", "[Row-1:custo]")
    box = _box(mavg, prev, missing="empty")
    out = _run("prep.multirow", SALES, tmp_path, store, **box).tables["out"]
    rj = out.filter(pl.col("uf") == "RJ")
    assert rj["mm"].to_list() == [None, 57.5, 62.5]  # sem o 0 no lugar da linha que falta
    assert rj["ant"].to_list() == [0.0, 30.0, 40.0]  # as outras seguem a caixa


def test_old_single_formula_flow_gives_the_same_result(store: DatasetStore, tmp_path: Path) -> None:
    old = {"order_by": [{"column": "mes"}], "group_by": ["uf"], "recipe": "diff", "base": "valor", "distance": 1,
           "column": "valor_diferenca", "expression": "[valor] - [Row-1:valor]"}  # fmt: skip
    node = Node(id="m1", type="prep.multirow", config=old)
    assert node.config["formulas"] == [
        {
            "recipe": "diff",
            "base": "valor",
            "distance": 1,
            "column": "valor_diferenca",
            "expression": "[valor] - [Row-1:valor]",
        }
    ]
    assert node.config["order_by"] == [{"column": "mes"}]
    before = _run("prep.multirow", SALES, tmp_path, store, **old).tables["out"]
    after = _run("prep.multirow", SALES, tmp_path, store, **node.config).tables["out"]
    assert before.equals(after)
    assert after.filter(pl.col("uf") == "SP")["valor_diferenca"].to_list() == [None, 20.0, None, None]


def test_new_box_starts_with_one_empty_formula() -> None:
    (item,) = MultiRowConfig().formulas
    assert (item.recipe, item.direction, item.column) == ("custom", "above", "nova_coluna")


def test_other_node_types_are_not_touched() -> None:
    config = {"column": "a", "expression": "1"}
    assert Node(id="f1", type="prep.formula", config=config).config == config


# ---------------------------------------------------------------- distância


@pytest.mark.parametrize("ref", ["[Row-0:valor]", "[Row+101:valor]"])
def test_distance_out_of_range_is_caught_before_running(ref: str) -> None:
    with pytest.raises(ValueError, match="entre 1 e 100 linhas"):
        multirow.for_validation(f"{ref} + 1")


def test_validation_keeps_row_refs_inside_texts() -> None:
    assert multirow.for_validation("'[Row-0:x]' + [Row-2:valor]") == "'[Row-0:x]' + [valor]"


def test_referenced_columns_include_row_refs() -> None:
    assert multirow.referenced("[Row-2:valor] - [custo] + '[nada]'") == ["valor", "custo"]


# ---------------------------------------------------------------- SQL (RF-6316)

SQL_BOXES: list[tuple[str, dict[str, Any]]] = [
    ("encadeadas", _box(_formula("anterior", "[Row-2:valor]"), _formula("delta", "[valor] - [anterior]"))),
    ("vizinha_da_criada", _box(_formula("margem", "[valor] - [custo]"), _formula("ma", "[Row-1:margem]"))),
    ("menos_dois_mais_tres", _box(_formula("a", "[Row-2:mes]"), _formula("b", "[Row+3:custo]"))),
    (
        "propria_coluna_depois",
        _box(
            _formula("x", "[mes] * 10"),
            _formula("cheio", "IF IsNull([valor]) THEN [Row-1:cheio] ELSE [valor] ENDIF"),
        ),
    ),
    (
        "altera_e_usa",
        _box(
            {**_formula("", "[valor] * 2"), "target": "existing", "existing": "valor"},
            _formula("v", "[Row-1:valor]"),
        ),
    ),
    (
        "sem_grupo_vazio_zero",
        {
            **_box(_formula("ant", "[Row-1:custo]"), _formula("s", "[custo] + [ant]")),
            "group_by": [],
            "missing": "empty",
        },
    ),
    (
        "janela_com_zero_na_caixa",
        _box(
            _formula(
                "mm",
                "IF IsNull([Row-1:valor]) THEN Null ELSE ([valor] + [Row-1:valor]) / 2 ENDIF",
                recipe="mavg",
            ),
            _formula("ant", "[Row-1:custo]"),
            missing="empty",
        ),
    ),
    ("sem_vizinha", _box(_formula("dobro", "[mes] * 2"))),
]


@pytest.mark.parametrize(("name", "box"), SQL_BOXES, ids=[n for n, _ in SQL_BOXES])
def test_multirow_sql_matches_the_engine(
    name: str, box: dict[str, Any], store: DatasetStore, tmp_path: Path
) -> None:
    assert_same(run_both("prep.multirow", {"in": SALES}, store, tmp_path, **box))


def test_multirow_sql_on_an_empty_table(store: DatasetStore, tmp_path: Path) -> None:
    box = _box(_formula("anterior", "[Row-2:valor]"), _formula("delta", "[valor] - [anterior]"))
    assert_same(run_both("prep.multirow", {"in": SALES.clear()}, store, tmp_path, **box))


# ---------------------------------------------------------------- prévia por fórmula (RF-6305)


def test_preview_of_the_second_formula_shows_the_first_one_applied() -> None:
    config = {"formulas": [_formula("margem", "[valor] - [custo]"), _formula("dobro", "[margem] * 2")]}
    got = preview_frame(SALES, "prep.formula", config, 1)
    assert got["columns"] == ["margem", "dobro"] and got["target"] == "dobro"
    assert [r["dobro"] for r in got["rows"]] == [80.0, 100.0, 40.0, None, 50.0]


def test_multirow_preview_comes_in_the_box_order_with_the_group() -> None:
    config = _box(_formula("anterior", "[Row-1:valor]"), _formula("delta", "[valor] - [anterior]"))
    got = preview_frame(SALES, "prep.multirow", config, 1)
    assert got["columns"] == ["uf", "mes", "valor", "anterior", "delta"]
    assert [(r["uf"], r["mes"], r["delta"]) for r in got["rows"]][:3] == [
        ("SP", 1, None),
        ("RJ", 1, None),
        ("SP", 2, 20.0),
    ]


def test_preview_tells_the_error_in_portuguese() -> None:
    config = {"formulas": [_formula("dobro", "[margem] * 2"), _formula("margem", "[valor]")]}
    assert "só existe a partir da fórmula 2" in preview_frame(SALES, "prep.formula", config, 0)["error"]


def test_preview_of_an_empty_formula_says_so() -> None:
    assert preview_frame(SALES, "prep.formula", {"formulas": [_formula("x", "")]}, 0) == {
        "ready": True,
        "empty": True,
    }


def _preview_flow(expression: str) -> dict[str, Any]:
    table = {"columns": ["nome"], "rows": [["ana"], ["bia"], ["caio"]]}
    formulas = [_formula("maiusculo", "Uppercase([nome])"), _formula("rotulo", expression)]
    return {
        "id": "previa_063", "name": "Prévia",
        "nodes": [{"id": "t", "type": "io.text_input", "config": {"table": table}},
                  {"id": "f", "type": "prep.formula", "config": {"formulas": formulas}}],
        "edges": [{"id": "e1", "source": "t", "sourceHandle": "out", "target": "f", "targetHandle": "in"}],
    }  # fmt: skip


def test_preview_route_waits_for_the_box_above_and_then_shows_rows(client: TestClient) -> None:
    wf = _preview_flow("Concat([maiusculo], '!')")
    route = "/api/formula/preview"
    assert client.post(route, json={"workflow": wf, "node_id": "f", "upto": 1}).json() == {"ready": False}
    client.post("/api/execute", json={"workflow": wf, "target_node_id": "t"})
    got = client.post(route, json={"workflow": wf, "node_id": "f", "upto": 1}).json()
    assert got["columns"] == ["maiusculo", "rotulo"]
    assert [r["rotulo"] for r in got["rows"]] == ["ANA!", "BIA!", "CAIO!"]
    assert client.post(route, json={"workflow": wf, "node_id": "t"}).status_code == 400


def test_preview_route_fills_the_constants(client: TestClient) -> None:
    wf = {
        **_preview_flow("Concat([maiusculo], [#sufixo])"),
        "constants": [{"name": "sufixo", "type": "text", "value": "?"}],
    }
    client.post("/api/execute", json={"workflow": wf, "target_node_id": "t"})
    got = client.post("/api/formula/preview", json={"workflow": wf, "node_id": "f", "upto": 1}).json()
    assert [r["rotulo"] for r in got["rows"]] == ["ANA?", "BIA?", "CAIO?"]


def test_back_side_counts_a_row_missing_either_neighbor(store: DatasetStore, tmp_path: Path) -> None:
    out = _run("prep.multirow", SALES, tmp_path, store, **_box(_formula("soma", "[Row-1:mes] + [Row+1:mes]")))
    assert out.extra["multirow"] == [
        {"coluna": "soma", "sem_vizinha": 4}
    ]  # a primeira e a última de cada grupo


def test_preview_of_a_formula_ignores_a_broken_formula_below() -> None:
    config = {"formulas": [_formula("margem", "[valor] - [custo]"), _formula("quebrada", "[nada] + 1")]}
    got = preview_frame(SALES, "prep.formula", config, 0)
    assert got["target"] == "margem" and len(got["rows"]) == 5


def test_multirow_preview_ignores_a_broken_formula_below() -> None:
    config = _box(_formula("anterior", "[Row-1:valor]"), _formula("quebrada", "[Row-1:nada]"))
    assert preview_frame(SALES, "prep.multirow", config, 0)["target"] == "anterior"


def test_old_flow_opens_with_the_list_of_formulas(client: TestClient) -> None:
    old = {
        "recipe": "prev",
        "base": "valor",
        "column": "ant",
        "expression": "[Row-1:valor]",
        "group_by": ["uf"],
    }
    wf = {
        "id": "antigo_063",
        "name": "Antigo",
        "nodes": [{"id": "m", "type": "prep.multirow", "config": old}],
        "edges": [],
    }
    assert client.put("/api/workflows/antigo_063", json=wf).status_code == 200
    config = client.get("/api/workflows/antigo_063").json()["nodes"][0]["config"]
    assert config == {
        "group_by": ["uf"],
        "formulas": [{"recipe": "prev", "base": "valor", "column": "ant", "expression": "[Row-1:valor]"}],
    }
