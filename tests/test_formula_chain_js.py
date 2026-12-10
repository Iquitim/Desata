"""Spec 063: as contas da tela (``formula_chain.js``) no Node, conferidas com o motor quando há equivalente."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.domain.config_upgrades import multirow_formulas
from prodata.engine import formula, multirow

JS = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="sem Node")


def _call(tmp_path: Path, jobs: list[tuple[str, list[Any]]], module: str = "formula_chain.js") -> list[Any]:
    script = tmp_path / "chain.mjs"
    script.write_text(
        f"import * as chain from {json.dumps((JS / module).as_uri())};\n"
        f"const jobs = {json.dumps(jobs)};\n"
        "console.log(JSON.stringify(jobs.map(([fn, args]) => chain[fn](...args))));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return list(json.loads(out.stdout))


def _f(column: str, expression: str, **extra: Any) -> dict[str, Any]:
    return {
        "target": "new",
        "column": column,
        "existing": "",
        "type": "Auto",
        "expression": expression,
        **extra,
    }


BASE = [{"name": "valor", "type": "Float64"}, {"name": "custo", "type": "Float64"}]
ITEMS = [
    _f("margem", "[valor] - [custo]", type="Float64"),
    _f("dobro", "[margem] * 2"),
    _f("rotulo", "'[margem]'"),
]


EXPRESSIONS = [
    "[valor] - [custo]",
    "[Row-2:valor] + [Row+3:margem] - [valor]",
    "'[nada]' + [custo] + \"[outro]\"",
    "[#constante] * [valor]",
    "Concat([a b], 'x''[y]', [c])",
]


@pytest.mark.parametrize("expression", EXPRESSIONS)
def test_refs_match_the_engine(expression: str, tmp_path: Path) -> None:
    (got,) = _call(tmp_path, [("refsOf", [expression])])
    engine = [c for c in multirow.referenced(expression) if not c.startswith("#")]
    assert got == engine


def test_rename_touches_refs_and_row_refs_but_not_texts(tmp_path: Path) -> None:
    (got,) = _call(
        tmp_path, [("renameRefs", ["[margem] + [Row-1:margem] + '[margem]' + [margem_x]", "margem", "mb"])]
    )
    assert got == {"text": "[mb] + [Row-1:mb] + '[margem]' + [margem_x]", "count": 2}


def test_each_formula_sees_the_columns_above_and_knows_the_ones_below(tmp_path: Path) -> None:
    first, second, third = _call(tmp_path, [("chainFor", [ITEMS, i, BASE]) for i in range(3)])
    assert first == {"columns": BASE, "later": {"dobro": 2, "rotulo": 3}}
    assert second["columns"][-1] == {"name": "margem", "type": "Float64", "origin": "fórmula 1"}
    assert second["later"] == {"rotulo": 3}
    assert [c["name"] for c in third["columns"]] == ["valor", "custo", "margem", "dobro"]
    assert third["later"] == {}


def test_later_error_matches_the_engine_message(tmp_path: Path) -> None:
    items = [_f("dobro", "[margem] * 2"), _f("x", "1"), _f("margem", "[valor]")]
    (later,) = _call(tmp_path, [("chainFor", [items, 0, BASE])])
    (message,) = _call(tmp_path, [("laterError", ["[margem] * 2", later["later"], ["valor", "custo"]])])
    with pytest.raises(formula.FormulaError) as engine:
        formula.evaluate_columns(pl.DataFrame({"valor": [1.0], "custo": [1.0]}), items)
    assert message == str(engine.value)


def test_changing_a_column_does_not_create_it(tmp_path: Path) -> None:
    items = [_f("a", "1"), {**_f("", "2"), "target": "existing", "existing": "valor", "type": "String"}]
    (made,) = _call(tmp_path, [("createdBy", [items, ["valor"]])])
    assert made == [{"name": "a", "at": 1, "type": "String"}]
    (predicted,) = _call(tmp_path, [("predictedColumns", [BASE, items])])
    assert predicted == [{"name": "valor", "type": "String"}, BASE[1], {"name": "a", "type": "String"}]
    # Alterar uma coluna que não existe não a cria: a validação é que acusa.
    (none,) = _call(
        tmp_path, [("createdBy", [[{**_f("", "1"), "target": "existing", "existing": "nada"}], ["valor"]])]
    )
    assert none == []


def test_users_of_a_column_and_rename_below(tmp_path: Path) -> None:
    items = [*ITEMS, {**_f("", "[valor]"), "target": "existing", "existing": "margem"}]
    users, renamed = _call(tmp_path, [("usersOf", [items, 0]), ("renameBelow", [items, 0, "margem", "mb"])])
    assert users == [2, 4]  # a 3 só tem o nome dentro de um texto
    assert renamed["count"] == 2
    assert renamed["items"][1]["expression"] == "[mb] * 2"
    assert renamed["items"][2]["expression"] == "'[margem]'"
    assert renamed["items"][3]["existing"] == "mb"
    assert renamed["items"][0] == items[0]  # a própria fórmula não muda aqui
    # A fórmula que altera a própria coluna ([margem] = [margem] * 2) não é "usuária" de si mesma.
    own = [{**_f("", "[margem] * 2"), "target": "existing", "existing": "margem"}, _f("x", "[margem]")]
    (users_own,) = _call(tmp_path, [("usersOf", [own, 0])])
    assert users_own == [2]


def test_validated_type_is_used_for_the_columns_below(tmp_path: Path) -> None:
    script = tmp_path / "tipos.mjs"
    script.write_text(
        f"import * as chain from {json.dumps((JS / 'formula_chain.js').as_uri())};\n"
        f"const items = {json.dumps(ITEMS)};\n"
        "const first = chain.rememberType('n1', items[1], 'Float64');\n"
        "const again = chain.rememberType('n1', items[1], 'Float64');\n"
        "const cols = chain.chainFor(items, 2, [], chain.typeFor('n1')).columns;\n"
        "const other = chain.chainFor(items, 2, [], chain.typeFor('n2')).columns;\n"
        "console.log(JSON.stringify([first, again, cols, other]));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    first, again, cols, other = json.loads(out.stdout)
    assert (first, again) == (True, False)
    assert [c["type"] for c in cols] == ["Float64", "Float64"]  # margem: escolhido; dobro: validado
    assert [c["type"] for c in other] == ["Float64", "String"]  # outra caixa não herda


def _module(tmp_path: Path, module: str, jobs: list[tuple[str, list[Any]]]) -> list[Any]:
    script = tmp_path / "mod.mjs"
    script.write_text(
        f"import * as m from {json.dumps((JS / module).as_uri())};\n"
        f"const jobs = {json.dumps(jobs)};\n"
        "console.log(JSON.stringify(jobs.map(([fn, args]) => m[fn](...args))));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return list(json.loads(out.stdout))


def test_row_picker_texts_and_ruler(tmp_path: Path) -> None:
    ref, phrase, near, far_up, far_down, clamped = _module(tmp_path, "row_picker.js", [
        ("rowRef", ["above", 3, "valor"]),
        ("rowPhrase", ["below", 2, "valor"]),
        ("rulerCells", ["above", 2]),
        ("rulerCells", ["above", 12]),
        ("rulerCells", ["below", 7]),
        ("rowRef", ["below", 500, "x"]),
    ])  # fmt: skip
    assert ref == "[Row-3:valor]" and phrase == "o [valor] de 2 linhas abaixo" and clamped == "[Row+100:x]"
    assert [c["label"] for c in near] == ["−3", "−2", "−1", "esta linha", "+1", "+2", "+3"]
    assert [c["kind"] for c in near][1] == "picked" and near[3]["kind"] == "current"
    assert [c["label"] for c in far_up][:3] == ["−12", "…", "−2"]
    assert [c["label"] for c in far_down][-3:] == ["+2", "…", "+7"] and far_down[-1]["kind"] == "picked"


def test_row_tip_and_the_engine_agree_on_the_limit(tmp_path: Path) -> None:
    grouped, whole, zero, too_far, plain = _module(tmp_path, "row_picker.js", [
        ("rowTip", ["[Row-2:valor]", True]),
        ("rowTip", ["[Row+1:valor]", False]),
        ("rowTip", ["[Row-0:valor]"]),
        ("rowTip", ["[Row+101:valor]"]),
        ("rowTip", ["[valor]"]),
    ])  # fmt: skip
    assert grouped == "[valor] de 2 linhas acima, no mesmo grupo"
    assert whole == "[valor] de 1 linha abaixo, na tabela inteira"
    assert zero == too_far == "A distância precisa estar entre 1 e 100 linhas." and plain == ""
    for bad in ("[Row-0:valor]", "[Row+101:valor]"):
        with pytest.raises(ValueError, match="entre 1 e 100 linhas"):
            multirow.for_validation(bad)


def test_recipe_looking_down_writes_row_plus(tmp_path: Path) -> None:
    base = {"recipe": "diff", "base": "valor", "distance": 2, "target": "new", "column": "nova_coluna"}
    down, up, fill, facts = _module(tmp_path, "multirow_recipes.js", [
        ("recipePatch", [{**base, "direction": "below"}, "direction"]),
        ("recipePatch", [{**base, "direction": "above"}, "base"]),
        ("recipePatch", [{"recipe": "fill", "base": "uf", "direction": "below", "target": "existing"}, "base"]),
        ("multirowFacts", [[{"coluna": "a", "sem_vizinha": 4}, {"coluna": "b", "sem_vizinha": 0}, {"coluna": "c", "sem_vizinha": 1}]]),
    ])  # fmt: skip
    assert down["expression"] == "[valor] - [Row+2:valor]"
    assert up["expression"] == "[valor] - [Row-2:valor]" and up["column"] == "valor_diferenca"
    assert (
        fill["expression"] == "IF IsNull([uf]) THEN [Row-1:uf] ELSE [uf] ENDIF"
    )  # preencher só olha para cima
    assert [f["text"] for f in facts] == ["a: 4 linhas sem a vizinha", "c: 1 linha sem a vizinha"]


OLD_CONFIGS: list[dict[str, Any]] = [
    {"recipe": "diff", "base": "valor", "column": "variacao", "order_by": [{"column": "mes"}]},
    {"expression": "[Row-1:valor]", "target": "existing", "existing": "valor", "group_by": ["uf"]},
    {"formulas": [{"recipe": "fill_down", "base": "x"}], "recipe": "solta"},
    {"order_by": [], "missing": "zero"},
    {},
]


def test_config_antiga_da_multirow_vira_lista_igual_ao_servidor(tmp_path: Path) -> None:
    jobs = [("multirowFormulas", [c]) for c in OLD_CONFIGS]
    assert _call(tmp_path, jobs, "config_upgrades.js") == [multirow_formulas(c) for c in OLD_CONFIGS]


def test_config_antiga_ganha_os_campos_do_item_padrao(tmp_path: Path) -> None:
    defaults = {
        "formulas": [{"recipe": "custom", "column": "nova", "distance": 1, "window": 3}],
        "order_by": [],
    }
    old = {"recipe": "diff", "base": "valor", "column": "variacao"}
    out = _call(
        tmp_path,
        [
            ("upgradeConfig", ["prep.multirow", old, defaults]),
            ("upgradeConfig", ["prep.formula", old, defaults]),
        ],
        "config_upgrades.js",
    )
    assert out[0] == {
        "formulas": [{"recipe": "diff", "column": "variacao", "distance": 1, "window": 3, "base": "valor"}]
    }
    assert out[1] == old
