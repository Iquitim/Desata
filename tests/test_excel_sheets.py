"""Abas do Excel como tabelas (spec 056): resumo, escolhas, abas empilhadas, aba que sumiu e uso por aba."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import polars as pl
import pytest
from fastapi.testclient import TestClient

from prodata.errors import InvalidInputError
from prodata.ingestion import ReadOptions, read_table
from prodata.ingestion.readers import count_rows, read_table_noted
from prodata.ingestion.sheets import SheetChoices, default_choice, sheet_summary, valid_sheet


def workbook(path: Path, sheets: dict[str, list[list[Any]]], hidden: tuple[str, ...] = ()) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
        if name in hidden:
            ws.sheet_state = "hidden"
    wb.save(path)
    return path


MESES = {
    "Jan": [["loja", "valor"], ["A", 10], ["B", 20]],
    "Fev": [["loja", "valor", "desconto"], ["A", 11.5], ["C", 7, 1]],
    "Vazia": [],
    "Mar": [["loja", "valor"], ["B", "sem venda"]],
}


@pytest.fixture
def xlsx(tmp_path: Path) -> Path:
    return workbook(tmp_path / "vendas.xlsx", {**MESES, "Notas": [["x"], ["y"]]}, hidden=("Notas",))


def test_summary_rows_columns_empty_and_hidden(xlsx: Path) -> None:
    got = {s.name: s for s in sheet_summary(xlsx)}
    assert list(got) == ["Jan", "Fev", "Vazia", "Mar", "Notas"]
    assert (got["Jan"].rows, got["Jan"].columns, got["Jan"].empty) == (2, 2, False)
    assert got["Fev"].columns == 3
    assert got["Vazia"].empty and got["Vazia"].rows == 0
    assert got["Notas"].hidden and not got["Jan"].hidden


def test_default_choice_skips_empty_and_hidden(xlsx: Path) -> None:
    """RF-5602/5603: sem escolha feita, ficam as abas visíveis com dados."""
    assert default_choice(sheet_summary(xlsx)) == ["Jan", "Fev", "Mar"]


@pytest.mark.parametrize("bad", ["", "a" * 32, "a/b", "x[1]", "a:b", "q?", "*"])
def test_invalid_sheet_names(bad: str) -> None:
    with pytest.raises(InvalidInputError, match="31 caracteres"):
        valid_sheet(bad)


def test_choices_saved_and_forgotten(tmp_path: Path) -> None:
    store = SheetChoices(tmp_path / "datasets_abas.json")
    assert store.get("vendas.xlsx") == (None, False)
    store.set("vendas.xlsx", ["Fev", "Jan", "Fev"])
    assert store.get("vendas.xlsx") == (["Fev", "Jan"], True)
    with pytest.raises(InvalidInputError):
        store.set("vendas.xlsx", [])
    store.forget("vendas.xlsx")
    assert store.get("vendas.xlsx") == (None, False)


def test_stacked_by_name_with_sheet_column_and_notes(xlsx: Path) -> None:
    """RF-5631/5632: casadas pelo nome, coluna `aba`, o que falta fica vazio, tipos diferentes no tipo comum."""
    df, notes = read_table_noted(xlsx, ReadOptions(format="excel", sheets=["Jan", "Fev", "Mar"]))
    assert df.columns == ["aba", "loja", "valor", "desconto"]
    assert df["aba"].to_list() == ["Jan", "Jan", "Fev", "Fev", "Mar"]
    assert df.filter(pl.col("aba") == "Jan")["desconto"].is_null().all()
    assert df.schema["valor"] == pl.String  # número em Jan e Fev, texto em Mar: o tipo comum é texto
    assert any("desconto" in n and "Jan" in n for n in notes)
    assert any("valor" in n and "tipos diferentes" in n for n in notes)
    assert count_rows(xlsx, ReadOptions(format="excel", sheets=["Jan", "Fev", "Mar"])) == 5


def test_stacked_equals_union_by_name(xlsx: Path) -> None:
    """RF-5634: o mesmo resultado da caixa Union por nome sobre uma caixa por aba."""
    stacked = read_table(xlsx, ReadOptions(format="excel", sheets=["Jan", "Fev"], sheet_column="mes"))
    frames = [
        read_table(xlsx, ReadOptions(format="excel", sheet=s)).with_columns(pl.lit(s).alias("mes"))
        for s in ("Jan", "Fev")
    ]
    union = pl.concat(frames, how="diagonal_relaxed")
    assert stacked.select(sorted(stacked.columns)).equals(union.select(sorted(union.columns)))


def test_stacked_refuses_existing_column_name(xlsx: Path) -> None:
    with pytest.raises(InvalidInputError, match="já tem uma coluna chamada 'loja'"):
        read_table(xlsx, ReadOptions(format="excel", sheets=["Jan"], sheet_column="loja"))


def test_missing_sheet_is_named_with_existing_ones(xlsx: Path) -> None:
    """RF-5641: aba que sumiu, dita pelo nome, com as abas do arquivo."""
    with pytest.raises(
        InvalidInputError, match=r"A aba Abr não existe mais em vendas.xlsx\. Abas do arquivo: Jan, Fev"
    ):
        read_table(xlsx, ReadOptions(format="excel", sheet="Abr"))
    with pytest.raises(InvalidInputError, match="As abas Abr, Mai não existem mais"):
        read_table(xlsx, ReadOptions(format="excel", sheets=["Jan", "Abr", "Mai"]))


def _upload(client: TestClient, path: Path) -> None:
    with path.open("rb") as fh:
        r = client.post("/api/datasets", files={"file": (path.name, fh)}, data={"overwrite": "true"})
    assert r.status_code == 201, r.text


def test_api_lists_sheets_and_saves_choice(client: TestClient, xlsx: Path) -> None:
    _upload(client, xlsx)
    info = next(d for d in client.get("/api/datasets").json() if d["name"] == "vendas.xlsx")
    assert info["sheets"] == ["Jan", "Fev", "Vazia", "Mar", "Notas"]
    assert info["chosen"] == ["Jan", "Fev", "Mar"] and info["decided"] is False
    assert info["sheet_sizes"]["Jan"] == [2, 2] and info["missing_sheets"] == []
    detail = client.get("/api/datasets/vendas.xlsx/sheets").json()
    jan = next(s for s in detail["sheets"] if s["name"] == "Jan")
    assert jan["head"][0] == {"loja": "A", "valor": 10} and jan["used_by"] == []
    r = client.put("/api/datasets/vendas.xlsx/sheets", json={"chosen": ["Fev", "Jan"]})
    assert r.status_code == 200, r.text
    assert r.json()["chosen"] == ["Fev", "Jan"] and r.json()["decided"] is True
    assert client.put("/api/datasets/vendas.xlsx/sheets", json={"chosen": ["Abr"]}).status_code == 400
    assert client.put("/api/datasets/vendas.xlsx/sheets", json={"chosen": []}).status_code == 422
    client.delete("/api/datasets/vendas.xlsx")
    _upload(client, xlsx)
    again = next(d for d in client.get("/api/datasets").json() if d["name"] == "vendas.xlsx")
    assert again["decided"] is False  # apagar a fonte esquece a escolha


def test_csv_has_no_sheets(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "x.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    _upload(client, path)
    info = next(d for d in client.get("/api/datasets").json() if d["name"] == "x.csv")
    assert info["sheets"] is None and info["chosen"] is None


def test_used_sheet_cannot_be_dropped_and_usage_by_sheet(client: TestClient, xlsx: Path) -> None:
    """RF-5606: aba usada em fluxo continua na lista; o uso é por aba."""
    _upload(client, xlsx)
    flow = {"id": "fluxo_abas", "name": "Fluxo das abas", "nodes": [
        {"id": "a", "type": "io.input_data", "x": 0, "y": 0, "config": {"dataset": "vendas.xlsx", "sheet": "Fev"}},
        {"id": "b", "type": "io.input_data", "x": 0, "y": 200, "config": {"dataset": "vendas.xlsx", "sheets": ["Jan", "Mar"]}},
    ], "edges": []}  # fmt: skip
    assert client.put("/api/workflows/fluxo_abas", json=flow).status_code == 200
    detail = {s["name"]: s for s in client.get("/api/datasets/vendas.xlsx/sheets").json()["sheets"]}
    assert detail["Fev"]["used_by"] == ["Fluxo das abas"] and detail["Jan"]["used_by"] == ["Fluxo das abas"]
    assert detail["Vazia"]["used_by"] == []
    r = client.put("/api/datasets/vendas.xlsx/sheets", json={"chosen": ["Jan", "Mar"]})
    assert r.status_code == 400 and "Fev" in r.json()["detail"]
    readers = client.get("/api/usage").json()["vendas.xlsx"][0]["readers"]
    assert {tuple(r["sheets"]) for r in readers} == {("Fev",), ("Jan", "Mar")}


def test_box_caption_shows_sheet(client: TestClient, xlsx: Path) -> None:
    """RF-5623: a caixa diz a aba que lê."""
    from prodata.nodes.io import InputDataConfig, _source_annotation

    assert _source_annotation(InputDataConfig(dataset="vendas.xlsx", sheet="Fev")) == "vendas.xlsx · aba Fev"
    assert (
        _source_annotation(InputDataConfig(dataset="vendas.xlsx", sheets=["Jan", "Fev"]))
        == "vendas.xlsx · 2 abas empilhadas"
    )
    assert _source_annotation(InputDataConfig(dataset="vendas.xlsx")) == "vendas.xlsx"


def test_chosen_sheet_missing_from_file_is_reported(client: TestClient, tmp_path: Path) -> None:
    """RF-5642: aba escolhida que sumiu do arquivo aparece na lista de faltantes."""
    path = workbook(tmp_path / "metas.xlsx", {"Jan": [["a"], [1]], "Fev": [["a"], [2]]})
    _upload(client, path)
    assert client.put("/api/datasets/metas.xlsx/sheets", json={"chosen": ["Jan", "Fev"]}).status_code == 200
    workbook(path, {"Jan": [["a"], [1]], "Março": [["a"], [3]]})
    _upload(client, path)
    info = next(d for d in client.get("/api/datasets").json() if d["name"] == "metas.xlsx")
    assert info["chosen"] == ["Jan"] and info["missing_sheets"] == ["Fev"]
