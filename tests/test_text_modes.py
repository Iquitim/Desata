"""Input Data com texto fora do comum (spec 065, T07: RF-6535, RF-6541..6546)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient

from prodata.errors import InvalidInputError
from prodata.ingestion import detect, text_modes, xml_read
from prodata.ingestion.options import FixedCut, ReadOptions
from prodata.ingestion.readers import inspect_file, read_table
from prodata.ingestion.scan import scan_table

FIXED = (
    "00012345678JOSE DA SILVA       1.234,5601/02/2026\r\n"
    "00098765432MARIA SOUZA            12,0015/03/2026\r\n"
    "\r\n"
    "00011122233ANA PAULA           9.999,9930/12/2025\r\n"
)
CUTS = [
    FixedCut(nome="cpf", inicio=1, tamanho=11),
    FixedCut(nome="nome", inicio=12, tamanho=20),
    FixedCut(nome="valor", inicio=32, tamanho=8, tipo="numero"),
    FixedCut(nome="data", inicio=40, tamanho=10, tipo="data"),
]


def _file(tmp_path: Path, name: str, text: str, encoding: str = "utf-8") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


# ---------------------------------------------------------------------- uma linha por registro


def test_lines_skip_blank_first_and_comments(tmp_path: Path) -> None:
    path = _file(
        tmp_path, "ponto.log", "Relatório\n# comentário\nJosé 08:00\n\n   # outro\nAna 09:10\n", "cp1252"
    )
    opts = ReadOptions(format="lines", skip_rows=1, lines_ignore="#", lines_number=True)
    df = read_table(path, opts)
    assert df.to_dicts() == [{"numero": 3, "linha": "José 08:00"}, {"numero": 6, "linha": "Ana 09:10"}]
    keep = read_table(path, ReadOptions(format="lines", lines_blank=False))
    assert keep.height == 6 and keep["linha"][3] == ""


# ---------------------------------------------------------------------- largura fixa


def test_fixed_width_with_types(tmp_path: Path) -> None:
    path = _file(tmp_path, "folha.dat", FIXED, "cp1252")
    df = read_table(path, ReadOptions(format="fixed", fixed_cuts=CUTS))
    assert df.columns == ["cpf", "nome", "valor", "data"]
    assert df["cpf"].to_list() == ["00012345678", "00098765432", "00011122233"]  # zeros à esquerda ficam
    assert df["nome"][0] == "JOSE DA SILVA"
    assert df["valor"].to_list() == [1234.56, 12.0, 9999.99]  # número brasileiro (spec 038)
    assert df["data"][0] == date(2026, 2, 1)


def test_fixed_width_suggested_cuts() -> None:
    lines = ["0001  ANA     12,50", "0002  BRUNO    3,00", "0010  CARLA   99,90"]
    cuts = text_modes.suggest_cuts(lines)
    assert [(c.inicio, c.tipo) for c in cuts] == [(1, "numero"), (7, "texto"), (15, "numero")]


def test_pasted_layout_counts_from_zero_or_one() -> None:
    one = text_modes.parse_layout("Campo, Início, Tamanho\ncpf, 1, 11\nnome completo; 12; 20\n")
    assert [(c.nome, c.inicio, c.tamanho) for c in one] == [("cpf", 1, 11), ("nome completo", 12, 20)]
    zero = text_modes.parse_layout("cpf\t0\t11\nnome\t11\t20")
    assert [(c.nome, c.inicio) for c in zero] == [("cpf", 1), ("nome", 12)]
    with pytest.raises(InvalidInputError, match="Linha 2"):
        text_modes.parse_layout("cpf, 1, 11\nnome, doze, 20")


def test_fixed_width_refuses_repeated_names(tmp_path: Path) -> None:
    path = _file(tmp_path, "f.dat", FIXED)
    twice = [FixedCut(nome="a", inicio=1, tamanho=2), FixedCut(nome="a", inicio=3, tamanho=2)]
    with pytest.raises(InvalidInputError, match="mesmo nome"):
        read_table(path, ReadOptions(format="fixed", fixed_cuts=twice))


def test_lines_and_fixed_read_in_parts_like_memory(tmp_path: Path) -> None:
    path = _file(tmp_path, "folha.dat", FIXED, "cp1252")
    for opts in (
        ReadOptions(format="fixed", fixed_cuts=CUTS),
        ReadOptions(format="lines", lines_number=True),
    ):
        keep: list[object] = []
        scanned = scan_table(path, opts, keep)
        assert scanned is not None
        assert scanned[0].collect().equals(read_table(path, opts))
        for item in keep:
            item.close()  # type: ignore[attr-defined]


# ---------------------------------------------------------------------- blocos e texto bruto


def test_blocks_by_blank_line_with_repeated_keys(tmp_path: Path) -> None:
    text = "Nome: José\nTelefone: 1111\nTelefone: 2222\nobservação solta\n\nNome: Ana\nCargo = gerente\n"
    df = read_table(_file(tmp_path, "c.txt", text), ReadOptions(format="blocks"))
    assert df.to_dicts() == [
        {
            "Nome": "José",
            "Telefone": "1111",
            "Telefone_2": "2222",
            "outras_linhas": "observação solta",
            "Cargo": None,
        },
        {"Nome": "Ana", "Telefone": None, "Telefone_2": None, "outras_linhas": None, "Cargo": "gerente"},
    ]


def test_blocks_starting_with_text(tmp_path: Path) -> None:
    text = "REGISTRO 1\nvalor = 10\nREGISTRO 2\nvalor = 20\nobs = ok\n"
    opts = ReadOptions(format="blocks", block_split="starts", block_start="REGISTRO", block_key="=")
    df = read_table(_file(tmp_path, "r.txt", text), opts)
    assert df["valor"].to_list() == ["10", "20"] and df["outras_linhas"].to_list() == [
        "REGISTRO 1",
        "REGISTRO 2",
    ]


def test_raw_text_for_python(tmp_path: Path) -> None:
    path = _file(tmp_path, "cartao.prn", "linha 1\r\nlinha 2", "cp1252")
    assert read_table(path, ReadOptions(format="raw")).to_dicts() == [
        {"arquivo": "cartao.prn", "conteudo": "linha 1\nlinha 2"}
    ]


# ---------------------------------------------------------------------- XML


XML = """<?xml version="1.0" encoding="UTF-8"?>
<notas xmlns="http://exemplo/nfe">
  <nota numero="1" serie="A"><cliente>José</cliente><item>caneta</item><item>lápis</item>
    <total moeda="BRL">10,50</total></nota>
  <nota numero="2" serie="A"><cliente>Ana</cliente><item>papel</item></nota>
</notas>
"""


def test_xml_repeated_element_becomes_rows(tmp_path: Path) -> None:
    path = _file(tmp_path, "notas.xml", XML)
    df = read_table(path, ReadOptions())  # .xml: o formato e o elemento são sugeridos
    assert df.columns == ["numero", "serie", "cliente", "item", "total"]
    assert df["cliente"].to_list() == ["José", "Ana"]
    assert df["item"].to_list() == ['["caneta", "lápis"]', "papel"]
    assert df["total"][0] == '{"moeda": "BRL", "texto": "10,50"}'
    tree = xml_read.tree(path)
    assert tree["sugerido"] == "nota"
    assert [(n["caminho"], n["vezes"]) for n in tree["niveis"]][:4] == [
        ("notas", 1),
        ("notas/nota", 2),
        ("notas/nota/cliente", 2),
        ("notas/nota/item", 3),
    ]


def test_xml_with_entities_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bomb = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "xxxxxxxx">]><a><b>&x;</b><b>&x;</b></a>'
    with pytest.raises(InvalidInputError, match="DOCTYPE ou ENTITY"):
        xml_read.read_xml(_file(tmp_path, "bomba.xml", bomb))
    monkeypatch.setattr(xml_read, "CHUNK", 7)  # a declaração dividida entre dois pedaços
    late = "<a>" + "<b>1</b>" * 3 + "<!DOCTYPE z>" + "</a>"
    with pytest.raises(InvalidInputError, match="DOCTYPE ou ENTITY"):
        xml_read.read_xml(_file(tmp_path, "tarde.xml", late), "b")


def test_xml_errors_are_clear(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError, match="não é um XML válido"):
        xml_read.read_xml(_file(tmp_path, "ruim.xml", "<a><b></a>"), "b")
    with pytest.raises(InvalidInputError, match="não aparece"):
        xml_read.read_xml(_file(tmp_path, "ok.xml", "<a><b>1</b></a>"), "c")


# ---------------------------------------------------------------------- sugestão e extensões


def test_suggested_mode_by_content() -> None:
    assert text_modes.suggest_mode(["<?xml version='1.0'?>", "<a/>"]) == "xml"
    assert text_modes.suggest_mode(["a;b;c", "1;2;3", "4;5;6"]) == "csv"
    assert text_modes.suggest_mode(["Nome: José", "Cargo: x", "", "Nome: Ana", "Cargo: y"]) == "blocks"
    assert text_modes.suggest_mode(FIXED.replace("\r", "").split("\n")) == "fixed"
    assert text_modes.suggest_mode(["Erro grave ao abrir", "Usuário entrou no sistema", "fim"]) == "lines"


def test_unknown_extension_is_text_when_it_looks_like_text(tmp_path: Path) -> None:
    text = _file(tmp_path, "relogio.ret", FIXED)
    binary = tmp_path / "programa.bin"
    binary.write_bytes(b"MZ\x00\x01\x02" * 100)
    assert detect.accepted(text) and not detect.accepted(binary)
    assert not detect.accepted(_file(tmp_path, "rodar.bat", "echo oi"))
    assert detect.detect_format(text) == "fixed"
    assert detect.detect_format(_file(tmp_path, "a.xml", XML)) == "xml"


def test_link_and_folder_accept_text_files(tmp_path: Path, store: object) -> None:
    from prodata.ingestion.folders import folder_files

    folder = tmp_path / "pasta"
    folder.mkdir()
    _file(folder, "jan.ret", FIXED)
    (folder / "lixo.ret").write_bytes(b"\x00\x01" * 50)
    assert [p.name for p in folder_files(str(folder), "*.ret")] == ["jan.ret"]
    info = store.link(str(folder / "jan.ret"))  # type: ignore[attr-defined]
    assert info.format == "lines"
    with pytest.raises(InvalidInputError, match="não é de texto"):  # e um .bat nunca, mesmo sendo texto
        store.link(str(folder / "lixo.ret"))  # type: ignore[attr-defined]


def test_inspect_shows_ruler_and_tree(tmp_path: Path) -> None:
    info = inspect_file(_file(tmp_path, "folha.dat", FIXED), ReadOptions())
    assert info["options"]["format"] == "fixed" and info["text"]["modo"] == "fixed"
    assert info["text"]["linhas"][0].startswith("00012345678") and info["text"]["cortes"]
    assert info["row_count"] == 3
    xml = inspect_file(_file(tmp_path, "n.xml", XML), ReadOptions())
    assert xml["xml_tree"]["sugerido"] == "nota" and len(xml["rows"]) == 2


def test_blocks_and_xml_do_not_read_in_parts(tmp_path: Path) -> None:
    assert scan_table(_file(tmp_path, "n.xml", XML), ReadOptions(), []) is None
    assert scan_table(_file(tmp_path, "b.txt", "a: 1\n\na: 2\n"), ReadOptions(format="blocks"), []) is None
    assert isinstance(
        read_table(_file(tmp_path, "c.txt", "a: 1"), ReadOptions(format="blocks")), pl.DataFrame
    )


def test_paste_layout_route(client: TestClient) -> None:
    got = client.post(
        "/api/datasets/leiaute", json={"texto": "campo\tinicio\ttamanho\ncpf\t0\t11\nnome\t11\t20"}
    )
    assert got.json() == [
        {"nome": "cpf", "inicio": 1, "tamanho": 11, "tipo": "texto"},
        {"nome": "nome", "inicio": 12, "tamanho": 20, "tipo": "texto"},
    ]
    bad = client.post("/api/datasets/leiaute", json={"texto": "cpf, 1, 0"})
    assert bad.status_code == 400 and "tamanho 0" in bad.json()["detail"]
