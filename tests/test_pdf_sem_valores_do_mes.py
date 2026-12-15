"""Spec 073: a tabela de PDF sem os valores do mês. Curingas no começo, no fim e nas linhas excluídas; a sugestão
não guarda número, porcentagem, data, mês nem ano; o fim sugerido é o que vem primeiro; e a tela troca os valores
de uma extração já salva por curingas (pdf_format.js no Node). Os casos reais são os relatórios da Receita."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from prodata.documents import reader
from prodata.documents.extract import extract
from prodata.documents.layout import (
    Line,
    group_lines,
    line_matches,
    line_starts_with,
    stable_phrase,
    stable_start,
    wildcard_of,
)
from prodata.documents.recipe import Recipe, TableSpec
from prodata.documents.suggest import suggest_table
from prodata.samples.pdfs import FOLDER, RECIPE

JS = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node não instalado")
MESES = ("07", "08", "09")


@pytest.fixture(scope="module")
def relatorios() -> dict[str, dict[str, Any]]:
    return {m: reader.inspect(str(FOLDER / f"arrecadacao_2026-{m}.pdf")) for m in MESES}


def _linha(texto: str) -> Line:
    palavras = [
        {"t": t, "p": 0, "b": [0.1 * i, 0.1, 0.1 * i + 0.08, 0.12]} for i, t in enumerate(texto.split())
    ]
    return Line(0, 1.0, palavras)


def _tabela(info: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    recipe = Recipe(id="x", nome="x", tabelas=[TableSpec.model_validate(spec)])
    return dict(extract(recipe, info).as_dict()["tabelas"][0])


def _indicadores(info: dict[str, Any]) -> dict[str, Any]:
    """O gesto da outra máquina: marcar, na página 5, de ". VENDAS DE SERVIÇOS" até ". VALOR EM DÓLAR"."""
    lines = [ln for ln in group_lines(info["words"], info["pages"]) if ln.page == 4]
    a = next(ln for ln in lines if "SERVIÇOS" in ln.text)
    b = next(ln for ln in lines if "DÓLAR" in ln.text)
    area = (a.box[0] - 0.01, a.box[1] - 0.003, b.box[2] + 0.01, b.box[3] + 0.003)
    return dict(suggest_table(info, 4, area, "tabela")["tabela"])


# ------------------------------------------------------------------ o texto estável


@pytest.mark.parametrize(
    ("palavra", "curinga"),
    [
        ("2,01%", "[número]"),
        ("289.346", "[número]"),
        ("[1]", "[número]"),
        ("2026", "[ano]"),
        ("julho", "[mês]"),
        ("JUN/26", "[data]"),
        ("DEZ/25-JUN/26", "[data]"),
        ("31/12/2026", "[data]"),
        ("[número]", "[número]"),
        ("TOTAL", None),
        ("(PMS/IBGE)", None),
        ("Q1", None),
        ("[A]", None),
    ],
)
def test_o_que_muda_de_um_pdf_para_outro(palavra: str, curinga: str | None) -> None:
    assert wildcard_of(palavra) == curinga


def test_texto_estavel() -> None:
    assert stable_phrase(". VENDAS DE SERVIÇOS (PMS/IBGE) 2,01% 2,27%") == "VENDAS DE SERVIÇOS (PMS/IBGE)"
    assert stable_phrase("2,01%") == ""
    assert stable_phrase("Receita de julho de 2026 acumulada") == "Receita de [mês] de [ano] acumulada"
    assert stable_phrase("VAR.") == "VAR."
    assert stable_start("TOTAL 289.346 254.221 13,82") == "TOTAL"
    assert stable_start("TOTAL GERAL 1.234") == "TOTAL GERAL"
    assert stable_start("Destaques de Julho de 2026") == "Destaques de"
    assert stable_start("2025 Fonte: RFB") == "[ano] Fonte:"  # o começo continua ancorado
    assert stable_start("SUBTOTAL [A]") == "SUBTOTAL [A]"
    assert stable_start("1.234 5.678") == "[número] [número]"


def test_curingas_no_comeco_no_fim_e_nas_exclusoes() -> None:
    """RF-7301 e CA-3."""
    assert line_starts_with(_linha("TOTAL 235.566 208.791 12,82"), ["TOTAL [número]"])
    assert not line_starts_with(_linha("TOTAL GERAL 235.566"), ["TOTAL [número]"])
    assert line_matches(_linha("Arrecadação de julho 2026 em milhões"), ["[mês] [ano]"])
    assert not line_matches(_linha("Arrecadação de julho em milhões"), ["[mês] [ano]"])
    # sem curinga, a comparação de sempre (CA-4)
    assert line_matches(_linha("RECEITAS VAR. (%) PARTICIPAÇÃO"), ["VAR.", "PARTICIPAÇÃO"])
    assert line_starts_with(_linha("SUBTOTAL [A] 10"), ["SUBTOTAL [A]"])
    assert not line_starts_with(_linha("TOTAL 289.346"), ["TOTAL 235.566"])


# ------------------------------------------------------------------ os relatórios da Receita


def test_a_sugestao_nao_guarda_o_mes_e_le_os_tres_relatorios(relatorios: dict[str, dict[str, Any]]) -> None:
    """CA-1 (RF-7302, RF-7303): sem "2,01%" no começo, fim "Destaques de" e o mesmo número de linhas nos três."""
    spec = _indicadores(relatorios["07"])
    assert spec["cabecalho"] == ["VENDAS DE SERVIÇOS (PMS/IBGE)"]
    assert spec["fim"] == ["Destaques de"]
    lidas = {m: _tabela(info, spec) for m, info in relatorios.items()}
    assert all(not t.get("problema") for t in lidas.values())
    assert len({len(t["linhas"]) for t in lidas.values()}) == 1
    assert all(len(t["linhas"]) < 5 for t in lidas.values())  # não engole o texto das páginas 5 a 7


def test_a_extracao_da_outra_maquina_falhava(relatorios: dict[str, dict[str, Any]]) -> None:
    """CA-2, primeira metade: como ficou salva lá, acha em julho e não acha em agosto nem em setembro."""
    antiga = _indicadores(relatorios["07"]) | {
        "cabecalho": [". VENDAS DE SERVIÇOS (PMS/IBGE)", "2,01%", "2,27%"],
        "fim": ["TOTAL 289.346"],
    }
    problemas = {m: _tabela(info, antiga).get("problema") for m, info in relatorios.items()}
    assert not problemas["07"] and problemas["08"] and problemas["09"]


def test_o_exemplo_da_receita_nao_muda(relatorios: dict[str, dict[str, Any]]) -> None:
    """CA-5: a extração pronta do exemplo, nos três relatórios."""
    recipe = Recipe.model_validate(RECIPE)
    for m, info in relatorios.items():
        out = extract(recipe, info).as_dict()
        assert out["estado"] == "aprovado"
        assert out["campos"][0]["valor"] == f"2026-{m}-01"
        assert len(out["tabelas"][0]["linhas"]) == 35


def test_fim_ignora_o_rodape_e_usa_o_total_da_pagina_seguinte() -> None:
    """RF-7303: com a tabela até o fim da página, o número da página não é o fim; o total da página 2 é."""
    from prodata.documents.suggest import _end_hint

    def ln(page: int, y: float, texto: str) -> Line:
        return Line(page, 1.0, [{"t": t, "p": page, "b": [0.1 * i, y, 0.1 * i + 0.08, y + 0.02]} for i, t in enumerate(texto.split())])  # fmt: skip

    ultima = ln(0, 0.80, "Curitiba 10 20")
    linhas = [ln(0, 0.70, "Rio 1 2"), ultima, ln(0, 0.95, "Página 1"), ln(1, 0.10, "Recife 3 4"), ln(1, 0.20, "Total geral 99")]  # fmt: skip
    assert _end_hint(linhas, ultima) == ["Total geral"]
    nota = [*linhas[:2], ln(0, 0.85, "Fonte: RFB"), *linhas[2:]]
    assert _end_hint(nota, ultima) == ["Fonte: RFB"]
    total = [*linhas[:2], ln(0, 0.85, "TOTAL 289.346 254.221"), *linhas[2:]]
    assert _end_hint(total, ultima) == ["TOTAL"]  # o total logo abaixo, sem o valor do mês


# ------------------------------------------------------------------ a tela (pdf_format.js)


def _node(tmp_path: Path, calls: list[tuple[str, list[Any]]]) -> list[Any]:
    script = tmp_path / "rodar.mjs"
    script.write_text(
        f"import * as f from {json.dumps((JS / 'pdf_format.js').as_uri())};\n"
        f"const calls = {json.dumps(calls)};\n"
        "console.log(JSON.stringify(calls.map(([name, args]) => f[name](...args))));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return list(json.loads(out.stdout))


AMOSTRAS = [
    ". VENDAS DE SERVIÇOS (PMS/IBGE) 2,01% 2,27%",
    "TOTAL 289.346 254.221",
    "Receita de julho de 2026 acumulada",
    "INDICADOR JUN/26 DEZ/25-JUN/26",
    "SUBTOTAL [A]",
    "2,01%",
    "VAR.",
    "Destaques de Julho de 2026",
    "RFB [1] total",
]


@needs_node
def test_tela_e_servidor_tiram_os_mesmos_valores(tmp_path: Path) -> None:
    out = _node(
        tmp_path, [("stablePhrase", [t]) for t in AMOSTRAS] + [("stableStart", [t, 2]) for t in AMOSTRAS]
    )
    assert out == [stable_phrase(t) for t in AMOSTRAS] + [stable_start(t) for t in AMOSTRAS]


@needs_node
def test_trocar_por_curingas_conserta_a_extracao_salva(
    tmp_path: Path, relatorios: dict[str, dict[str, Any]]
) -> None:
    """CA-2, segunda metade (RF-7304): o botão Trocar deixa a extração da outra máquina valendo nos três."""
    antiga = _indicadores(relatorios["07"]) | {
        "cabecalho": [". VENDAS DE SERVIÇOS (PMS/IBGE)", "2,01%", "2,27%"],
        "fim": ["TOTAL 289.346"],
        "excluir": ["SUBTOTAL [A]", "TOTAL 12"],
    }
    limpa = {
        **antiga,
        "cabecalho": ["VAR.", "PARTICIPAÇÃO"],
        "fim": ["TOTAL GERAL", "TOTAL [número]"],  # o curinga já escrito não é valor do mês
        "excluir": ["SUBTOTAL [A]"],
    }
    troca, nada, valores = _node(
        tmp_path,
        [("tableWithoutValues", [antiga]), ("tableWithoutValues", [limpa]), ("valuesIn", [antiga["fim"]])],
    )
    assert nada is None and valores == ["289.346"]
    assert troca["values"] == ["2,01%", "2,27%", "289.346", "12"]
    assert troca["cabecalho"] == ["VENDAS DE SERVIÇOS (PMS/IBGE)"]
    assert troca["fim"] == ["TOTAL"] and troca["excluir"] == ["SUBTOTAL [A]", "TOTAL"]
    consertada = antiga | {k: troca[k] for k in ("cabecalho", "fim", "excluir")}
    assert all(not _tabela(info, consertada).get("problema") for info in relatorios.values())
