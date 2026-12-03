"""CNPJ alfanumérico em todo o programa e leitura que não perde valor em silêncio (spec 058)."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import openpyxl
import polars as pl
import pytest

from prodata.catalog import cnpj as receita
from prodata.domain.documents import cnpj_check_digits, valid_cnpj
from prodata.domain.workflow import Workflow
from prodata.engine import formula
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore, readers
from prodata.ingestion.options import ReadOptions
from prodata.nodes.regex_pieces import PIECES
from prodata.nodes.textual import mask_cnpj

CASES = json.loads((Path(__file__).parent / "cnpj_casos.json").read_text(encoding="utf-8"))
ALFA = "12ABC34501DE35"  # o exemplo publicado pela Receita


# ------------------------------------------------------------------ a regra


@pytest.mark.parametrize("text", CASES["validos"])
def test_valid_cnpjs(text: str) -> None:
    assert valid_cnpj(text)


@pytest.mark.parametrize("text", CASES["invalidos"])
def test_invalid_cnpjs(text: str) -> None:
    assert not valid_cnpj(text)


def test_check_digits_follow_the_receita_rule() -> None:
    """A letra vale o código ASCII menos 48 (A = 17): o exemplo da Receita dá 35; o numérico continua igual."""
    assert cnpj_check_digits("12ABC34501DE") == "35"
    assert cnpj_check_digits("112223330001") == "81"


# ------------------------------------------------------------------ leitura (RF-5801..5804)


def _runner(tmp: Path, name: str, content: bytes) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**31)
    store.save(name, io.BytesIO(content))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache"), store, tmp / "exp")


def _read(runner: WorkflowRunner, name: str, mode: str) -> tuple[pl.DataFrame, list[str]]:
    flow = Workflow.model_validate({
        "id": f"ler_{mode}", "name": "ler", "execution": {"mode": mode},
        "nodes": [{"id": "ler", "type": "io.input_data", "config": {"dataset": name}}], "edges": [],
    })  # fmt: skip
    result = runner.run(flow).node_results["ler"]
    assert result.status == "executed", result.error
    table = runner.cache.table(flow.id, "ler", "out")
    assert table is not None
    return table, list(result.extra.get("warnings", [])) + list(result.extra.get("notes", []))


def _csv_late_alfa() -> bytes:
    numbers = "".join(f"{11222333000181 + i};{i};{i}.5\n" for i in range(20_000))
    return ("cnpj;n;valor\n" + numbers + f"{ALFA};ABC;N/A\n").encode()


@pytest.mark.parametrize("mode", ["memory", "large"])
def test_a_late_alphanumeric_cnpj_reads_as_text_with_a_note(tmp_path: Path, mode: str) -> None:
    """CA-01 e CA-02: 20 mil CNPJs só com números e um com letras no fim: a coluna é texto, nada vira vazio, a nota
    diz qual coluna; o inteiro com "ABC" e o decimal com "N/A" também (RF-5802, RF-5803)."""
    table, said = _read(_runner(tmp_path, "cnpjs.csv", _csv_late_alfa()), "cnpjs.csv", mode)
    assert (
        table.schema["cnpj"] == pl.String
        and table["cnpj"][-1] == ALFA
        and table["cnpj"][0] == "11222333000181"
    )
    assert table.schema["n"] == pl.String and table["n"][-1] == "ABC" and table["n"].null_count() == 0
    assert table.schema["valor"] == pl.String and table["valor"][-1] == "N/A"
    assert any(
        "cnpj (ex.: 12ABC34501DE35)" in s and "n (ex.: ABC)" in s and "valor (ex.: N/A)" in s for s in said
    )


def test_both_modes_give_the_same_table(tmp_path: Path) -> None:
    runner = _runner(tmp_path, "cnpjs.csv", _csv_late_alfa())
    memory, _ = _read(runner, "cnpjs.csv", "memory")
    large, _ = _read(runner, "cnpjs.csv", "large")
    assert memory.equals(large)


def test_plain_integers_still_become_numbers(tmp_path: Path) -> None:
    """Sem valor de outro tipo, nada muda: inteiro continua inteiro, sem nota."""
    content = ("n;v\n" + "".join(f"{i};{i}.5\n" for i in range(20_000))).encode()
    for mode in ("memory", "large"):
        table, said = _read(_runner(tmp_path / mode, "n.csv", content), "n.csv", mode)
        assert table.schema["n"] == pl.Int64 and table.schema["v"] == pl.Float64
        assert not any("outro tipo" in s for s in said)


def test_the_type_sample_does_not_read_the_whole_file(tmp_path: Path) -> None:
    """RF-5801: a leitura não quebra num valor de depois das 10 mil linhas da amostra (o read_csv com n_rows lia
    além e falhava com "could not parse")."""
    path = tmp_path / "x.csv"
    path.write_bytes(_csv_late_alfa())
    df, notes = readers.read_table_noted(path, ReadOptions(delimiter=";"))
    assert df.height == 20_001 and notes


def _excel(path: Path, values: list[Any]) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["cnpj"])
    for value in values:
        sheet.append([value])
    book.save(path)


def test_excel_numbers_and_text_in_one_column_read_as_text(tmp_path: Path) -> None:
    """CA-03: números na planilha e um CNPJ em texto depois das primeiras 1.000 linhas: texto, sem .0, sem vazio."""
    path = tmp_path / "cnpjs.xlsx"
    _excel(path, [11222333000181 + i for i in range(3000)] + [ALFA])
    df, notes = readers.read_table_noted(path, ReadOptions(format="excel"))
    assert df.schema["cnpj"] == pl.String and df["cnpj"].null_count() == 0
    assert df["cnpj"][0] == "11222333000181" and df["cnpj"][-1] == ALFA
    assert any("cnpj (ex.: 12ABC34501DE35)" in n for n in notes)


def test_excel_with_only_numbers_keeps_numbers(tmp_path: Path) -> None:
    path = tmp_path / "n.xlsx"
    _excel(path, list(range(3000)))
    df, notes = readers.read_table_noted(path, ReadOptions(format="excel"))
    assert df.schema["cnpj"].is_numeric() and not notes


# ------------------------------------------------------------------ ferramentas (RF-5811..5815)


def test_data_quality_accepts_alphanumeric_and_lowercase(tmp_path: Path) -> None:
    """CA-04: o exemplo da Receita e em minúsculas passam; o dígito errado falha."""
    rows = [["12.ABC.345/01DE-35"], ["12abc34501de35"], ["12.ABC.345/01DE-36"], ["11.222.333/0001-81"]]
    runner = _runner(tmp_path, "x.csv", b"x\n1\n")
    flow = Workflow.model_validate({
        "id": "dq", "name": "dq",
        "nodes": [
            {"id": "t", "type": "io.text_input", "config": {"table": {"columns": ["cnpj"], "rows": rows}}},
            {"id": "q", "type": "prep.data_quality", "config": {"rules": [{"kind": "cnpj", "column": "cnpj"}]}},
        ],
        "edges": [{"id": "e", "source": "t", "sourceHandle": "out", "target": "q", "targetHandle": "in"}],
    })  # fmt: skip
    report = runner.run(flow)
    assert report.node_results["q"].status == "executed", report.node_results["q"].error
    passed = runner.cache.table("dq", "q", "P")
    failed = runner.cache.table("dq", "q", "F")
    assert passed is not None and failed is not None
    assert passed["cnpj"].to_list() == ["12.ABC.345/01DE-35", "12abc34501de35", "11.222.333/0001-81"]
    assert failed["cnpj"].to_list() == ["12.ABC.345/01DE-36"]


@pytest.mark.parametrize("text", ["12.ABC.345/01DE-35", ALFA, "12abc34501de35", "11.222.333/0001-81"])
def test_the_regex_piece_finds_both_cnpjs(text: str) -> None:
    assert re.fullmatch(PIECES["cnpj"]["base"], text)


@pytest.mark.parametrize("text", ["12.ABC.345/01DE-3A", "12.ABC.345/01DE", "12.ABC.345/01DE-355"])
def test_the_regex_piece_wants_two_final_digits(text: str) -> None:
    assert not re.fullmatch(PIECES["cnpj"]["base"], text)


def test_the_regex_piece_example_is_alphanumeric() -> None:
    assert PIECES["cnpj"]["example"] == "12.ABC.345/01DE-35"


def test_mask_shows_uppercase() -> None:
    assert mask_cnpj("12abc34501de35") == "**.ABC.345/****-**"


def test_alnum_only_keeps_letters_in_uppercase() -> None:
    df = pl.DataFrame({"c": ["12.abc.345/01de-35", "11.222.333/0001-81", None]})
    out = formula.evaluate_columns(df, [{"column": "r", "expression": "AlnumOnly([c])"}])
    assert out["r"].to_list() == [ALFA, "11222333000181", None]
    assert any(f["name"] == "AlnumOnly" for f in formula.function_catalog())


# A fórmula que a Formatação de dados cria em "transformar em coluna" para a máscara CNPJ numa coluna de texto
# (web/js/col_format_ui.js, textFormula): a conferência de tela confere que a tela gera exatamente esta.
CNPJ_TEXT_FORMULA = (
    "IF RegexMatch(AlnumOnly([c]), '^([A-Z0-9]{2})([A-Z0-9]{3})([A-Z0-9]{3})([A-Z0-9]{4})([0-9]{2})$') "
    "THEN RegexReplace(AlnumOnly([c]), '^([A-Z0-9]{2})([A-Z0-9]{3})([A-Z0-9]{3})([A-Z0-9]{4})([0-9]{2})$', "
    "'\\1.\\2.\\3/\\4-\\5') ELSE ToString([c]) ENDIF"
)


def test_the_display_format_formula_keeps_the_letters() -> None:
    """CA-05: a coluna de texto com a máscara CNPJ, transformada em coluna, sai como na tela."""
    df = pl.DataFrame({"c": ["12abc34501de35", "11222333000181", "curto"]})
    out = formula.evaluate_columns(df, [{"column": "r", "expression": CNPJ_TEXT_FORMULA}])
    assert out["r"].to_list() == ["12.ABC.345/01DE-35", "11.222.333/0001-81", "curto"]


# ------------------------------------------------------------------ CNPJ da Receita (RF-5821, RF-5822)


def test_the_receita_list_accepts_alphanumeric() -> None:
    """CA-06: o estabelecimento alfanumérico (em minúsculas também) e a raiz; o dígito errado fica de fora."""
    got = receita.read_cnpj_list("12.ABC.345/01DE-35\n12abc345\n12.ABC.345/01DE-36\n191")
    assert [v["valor"] for v in got["validos"]] == [ALFA, "12ABC345", "00000000000191"]
    assert [v["entrada"] for v in got["invalidos"]] == ["12.ABC.345/01DE-36"]


def test_the_receita_filter_keeps_letters_and_finds_the_row() -> None:
    receita.check_filter("receita.cnpj/estabelecimentos", {"cnpj": [ALFA, "12ABC345"]}, "")
    with pytest.raises(ValueError, match="14 caracteres"):
        receita.check_filter("receita.cnpj/estabelecimentos", {"cnpj": ["12abc34501de35"]}, "")
    rows = pl.LazyFrame({
        "cnpj_basico": ["12ABC345", "11222333"], "cnpj_ordem": ["01DE", "0001"], "cnpj_dv": ["35", "81"],
    })  # fmt: skip
    found = receita._apply(rows, "estabelecimentos", {"cnpj": [ALFA]}, None).collect()
    assert found["cnpj_basico"].to_list() == ["12ABC345"]


def test_the_column_dictionary_mentions_letters() -> None:
    texts = [c.descricao for c in receita.LAYOUTS["estabelecimentos"] if c.nome.startswith("cnpj_")]
    assert any("letras" in t for t in texts)
