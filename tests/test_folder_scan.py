"""Spec 060 (RF-6011..6014): o que tem numa pasta, para escolher o padrão com um clique."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata.errors import InvalidInputError, NotFoundError
from prodata.ingestion import folder_scan
from prodata.ingestion.folder_scan import name_prefix, scan_folder


def _touch(folder: Path, *names: str) -> None:
    for name in names:
        (folder / name).write_text("a,b\n1,2\n", encoding="utf-8")


@pytest.fixture
def mixed(tmp_path: Path) -> Path:
    folder = tmp_path / "Fechamento"
    folder.mkdir()
    _touch(
        folder,
        "vendas_filial_01.csv",
        "vendas_filial_02.csv",
        "vendas_filial_03.csv",
        "vendas_filial_04.csv",
        "metas.csv",
        "cadastro_2026.xlsx",
        "cadastro_2025.xlsx",
        "~$cadastro_2026.xlsx",
        "leia-me.docx",
        "sem_extensao",
    )
    (folder / "antigos").mkdir()
    (folder / "rascunhos").mkdir()
    return folder


@pytest.mark.parametrize(
    ("stem", "prefix"),
    [
        ("vendas_2026_01", "vendas_2026_"),
        ("vendas01", "vendas"),
        ("relatorio", "relatorio"),
        ("2026", ""),
        ("Base Mensal 03", "Base Mensal "),
    ],
)
def test_name_prefix(stem: str, prefix: str) -> None:
    assert name_prefix(stem) == prefix


def test_types_groups_and_others(mixed: Path) -> None:
    out = scan_folder(str(mixed))
    assert out["total"] == 7 and out["name"] == "Fechamento"
    assert [(t["extension"], t["count"], t["pattern"], t["label"]) for t in out["types"]] == [
        (".csv", 5, "*.csv", "CSV e texto"),
        (".xlsx", 2, "*.xlsx", "Excel"),
    ]
    # a família com todos os xlsx é o próprio tipo e não se repete; a das filiais é parte dos CSVs
    assert out["groups"] == [
        {
            "pattern": "vendas_filial_*.csv",
            "count": 4,
            "sample": [f"vendas_filial_0{i}.csv" for i in range(1, 5)],
        }
    ]
    assert out["others"] == [
        {"name": "leia-me.docx", "reason": "tipo que o programa não lê (.docx)"},
        {"name": "sem_extensao", "reason": "tipo que o programa não lê (sem extensão)"},
        {"name": "~$cadastro_2026.xlsx", "reason": "arquivo temporário do Excel aberto"},
    ]
    assert out["others_total"] == 3 and out["subfolders"] == 2 and not out["truncated"]
    assert out["suggested"] == "*.csv"


def test_matching_counts_the_current_pattern(mixed: Path) -> None:
    assert scan_folder(str(mixed), "*.xlsx")["matching"] == 2
    assert scan_folder(str(mixed), "VENDAS_*")["matching"] == 4  # o padrão não liga para maiúsculas
    assert scan_folder(str(mixed), "*.json")["matching"] == 0
    assert scan_folder(str(mixed))["matching"] == 7


def test_longest_family_wins_and_nested_families_stay(tmp_path: Path) -> None:
    _touch(
        tmp_path,
        "vendas_2026_01.csv",
        "vendas_2026_02.csv",
        "vendas_2025_01.csv",
        "vendas_2025_02.csv",
        "x.csv",
    )
    patterns = [(g["pattern"], g["count"]) for g in scan_folder(str(tmp_path))["groups"]]
    assert patterns == [("vendas_*.csv", 4), ("vendas_2025_*.csv", 2), ("vendas_2026_*.csv", 2)]


def test_family_keeps_the_written_case(tmp_path: Path) -> None:
    _touch(tmp_path, "Base Mensal 01.csv", "Base Mensal 02.csv", "outro.csv")
    assert scan_folder(str(tmp_path))["groups"][0]["pattern"] == "Base Mensal *.csv"


def test_empty_folder(tmp_path: Path) -> None:
    out = scan_folder(str(tmp_path))
    assert out["total"] == 0 and out["types"] == [] and out["suggested"] == "" and out["others_total"] == 0


def test_stops_at_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(folder_scan, "MAX_ITEMS", 5)
    _touch(tmp_path, *[f"a_{i:02}.csv" for i in range(8)])
    out = scan_folder(str(tmp_path))
    assert out["truncated"] and out["total"] == 5


def test_others_list_is_capped_but_counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(folder_scan, "MAX_OTHERS", 2)
    _touch(tmp_path, "a.doc", "b.doc", "c.doc")
    out = scan_folder(str(tmp_path))
    assert len(out["others"]) == 2 and out["others_total"] == 3


def test_reads_nothing_inside_the_files(mixed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Só nomes: abrir um arquivo da pasta seria um erro (RF-6014)."""
    original = Path.open

    def refuse(self: Path, *args: object, **kwargs: object) -> object:
        if self.parent == mixed:
            raise AssertionError(f"abriu {self.name}")
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "open", refuse)
    before = sorted(p.name for p in mixed.iterdir())
    assert scan_folder(str(mixed))["total"] == 7
    assert sorted(p.name for p in mixed.iterdir()) == before


def test_bad_paths(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError, match="Escolha a pasta"):
        scan_folder("  ")
    with pytest.raises(InvalidInputError, match="caminho completo"):
        scan_folder("pasta/relativa")
    with pytest.raises(NotFoundError, match="não existe"):
        scan_folder(str(tmp_path / "sumiu"))


def test_route(client: TestClient, mixed: Path, tmp_path: Path) -> None:
    out = client.post("/api/folders/scan", json={"folder": str(mixed), "pattern": "*.xlsx"}).json()
    assert out["total"] == 7 and out["matching"] == 2 and out["error"] == "" and not out["missing"]
    gone = client.post("/api/folders/scan", json={"folder": str(tmp_path / "sumiu")}).json()
    assert gone["missing"] and "não existe" in gone["error"] and gone["total"] == 0
    rel = client.post("/api/folders/scan", json={"folder": "relativa"}).json()
    assert not rel["missing"] and "caminho completo" in rel["error"]
