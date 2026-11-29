"""Percepção do título acima da tabela (spec 057, RF-5732..5734)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
from fastapi.testclient import TestClient

from prodata.ingestion import ReadOptions
from prodata.ingestion.header_guess import guess_header

HEADER = ["Número", "Jogo", "Status", "Nota", "Rejogável"]
ROWS = [[1, "Divinity", "Finalizado", 9, "Sim"], [2, "Watch Dogs", "Finalizado", 7, "Não"]]


def xlsx(path: Path, sheets: dict[str, list[list[Any]]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return path


def test_title_row_above_the_table(tmp_path: Path) -> None:
    path = xlsx(tmp_path / "jogos.xlsx", {"PC": [["Lista de jogos PC"], HEADER, *ROWS]})
    guess = guess_header(path, ReadOptions(format="excel", sheet="PC"))
    assert guess is not None and guess.skip_rows == 1 and guess.title == "Lista de jogos PC"


def test_title_and_note_with_blank_line(tmp_path: Path) -> None:
    path = xlsx(
        tmp_path / "t.xlsx", {"A": [["Relatório"], ["Gerado em 01/11", None, "pág. 1"], [], HEADER, *ROWS]}
    )
    guess = guess_header(path, ReadOptions(format="excel", sheet="A"))
    assert guess is not None and guess.skip_rows == 3


def test_table_from_first_row_suggests_nothing(tmp_path: Path) -> None:
    path = xlsx(tmp_path / "ok.xlsx", {"A": [HEADER, *ROWS]})
    assert guess_header(path, ReadOptions(format="excel", sheet="A")) is None


def test_already_skipped_or_small_table_suggests_nothing(tmp_path: Path) -> None:
    path = xlsx(
        tmp_path / "t.xlsx", {"A": [["Título"], HEADER, *ROWS], "B": [["Título"], ["a", "b"], [1, 2]]}
    )
    assert guess_header(path, ReadOptions(format="excel", sheet="A", skip_rows=1)) is None
    assert guess_header(path, ReadOptions(format="excel", sheet="B")) is None  # 2 colunas: sem palpite


def test_numeric_row_is_not_a_header(tmp_path: Path) -> None:
    path = xlsx(tmp_path / "n.xlsx", {"A": [["Título"], [1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]})
    assert guess_header(path, ReadOptions(format="excel", sheet="A")) is None


def test_each_sheet_has_its_own_guess(tmp_path: Path) -> None:
    """RF-5734: a sugestão é por aba."""
    path = xlsx(tmp_path / "abas.xlsx", {"PC": [["Lista PC"], HEADER, *ROWS], "PS4": [HEADER, *ROWS]})
    assert guess_header(path, ReadOptions(format="excel", sheet="PC")) is not None
    assert guess_header(path, ReadOptions(format="excel", sheet="PS4")) is None


def test_csv_with_title(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    path.write_text("Vendas de outubro;;;\nloja;produto;valor;data\nA;x;1;2026-10-01\n", encoding="utf-8")
    guess = guess_header(path, ReadOptions(format="csv", delimiter=";"))
    assert guess is not None and guess.skip_rows == 1 and guess.title == "Vendas de outubro"


def test_preview_returns_the_guess(client: TestClient, tmp_path: Path) -> None:
    path = xlsx(tmp_path / "jogos.xlsx", {"PC": [["Lista de jogos PC"], HEADER, *ROWS]})
    with path.open("rb") as fh:
        assert (
            client.post(
                "/api/datasets", files={"file": ("jogos.xlsx", fh)}, data={"overwrite": "true"}
            ).status_code
            == 201
        )
    got = client.post("/api/datasets/jogos.xlsx/preview", json={"format": "excel", "sheet": "PC"}).json()
    assert got["header_guess"] == {"skip_rows": 1, "title": "Lista de jogos PC"}
    fixed = client.post(
        "/api/datasets/jogos.xlsx/preview", json={"format": "excel", "sheet": "PC", "skip_rows": 1}
    ).json()
    assert fixed["header_guess"] is None and [c["name"] for c in fixed["columns"]][:2] == ["Número", "Jogo"]
