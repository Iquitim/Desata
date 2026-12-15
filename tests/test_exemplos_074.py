"""Spec 074: Restaurar o exemplo de PDF (a extração de fábrica, com a de antes guardada) e a janela do fluxo de
exemplo (os textos e as regras de quando aparece ficam na tela; aqui, o que o servidor e os arquivos garantem)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from prodata.samples.pdfs import RECIPE, SOURCE_ID

WEB = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web"
TABELA_DA_OUTRA_MAQUINA = {
    "nome": "tabela",
    "cabecalho": [". VENDAS DE SERVIÇOS (PMS/IBGE)", "2,01%", "2,27%"],
    "linhas_cabecalho": 2,
    "colunas": [
        {"nome": "a", "tipo": "texto"},
        {"nome": "b", "tipo": "texto"},
        {"nome": "c", "tipo": "texto"},
    ],
    "guias": [0.5048, 0.6928],
    "limites": [0.1729, 0.8041],
    "fim": ["TOTAL 289.346"],
}


def _recipe(client: TestClient) -> dict[str, Any]:
    res = client.get(f"/api/pdfs/{SOURCE_ID}/recipe")
    assert res.status_code == 200
    return dict(res.json())


def _estados(client: TestClient, recipe: dict[str, Any]) -> list[str]:
    out = client.post(
        f"/api/pdfs/{SOURCE_ID}/evaluate", json={"recipe": recipe, "docs": [], "limit": 12}
    ).json()
    return sorted(r["estado"] for r in out["results"].values() if not r.get("exemplo"))


def test_de_fabrica_nao_tem_o_que_restaurar(client: TestClient) -> None:
    """CA-3: igual à de fábrica, e a tela recebe a de fábrica para comparar a cada mudança."""
    exemplo = _recipe(client)["exemplo"]
    assert exemplo["igual"] is True and exemplo["saem"] == []
    assert [t["nome"] for t in exemplo["fabrica"]["tabelas"]] == ["acumulado_no_ano"]
    assert [c["nome"] for c in exemplo["fabrica"]["campos"]] == [c["nome"] for c in RECIPE["campos"]]


def test_restaurar_volta_a_de_fabrica_e_guarda_a_de_antes(client: TestClient) -> None:
    """CA-1 e CA-2: a tabela marcada na outra máquina sai, os três relatórios ficam aprovados, a revisão sobe e a
    extração de antes fica em Extrações salvas, com a tabela."""
    atual = _recipe(client)["recipe"]
    mexida = atual | {"tabelas": [*atual["tabelas"], TABELA_DA_OUTRA_MAQUINA]}
    salva = client.put(f"/api/pdfs/{SOURCE_ID}/recipe", json=mexida).json()["recipe"]
    assert _estados(client, salva) == ["aprovado", "revisar", "revisar"]
    exemplo = _recipe(client)["exemplo"]
    assert exemplo["igual"] is False and exemplo["saem"] == ["tabela"]

    out = client.post(f"/api/pdfs/{SOURCE_ID}/recipe/example")
    assert out.status_code == 200
    body = out.json()
    assert body["copia"] == f"{salva['nome']} (revisão {salva['revisao']}, antes de restaurar)"
    restaurada = body["recipe"]
    assert restaurada["id"] == salva["id"] and restaurada["revisao"] == salva["revisao"] + 1
    assert [t["nome"] for t in restaurada["tabelas"]] == ["acumulado_no_ano"]
    assert _recipe(client)["exemplo"]["igual"] is True
    assert _estados(client, restaurada) == ["aprovado", "aprovado", "aprovado"]

    biblioteca = client.get("/api/pdfs/recipes").json()
    copia = next(r for r in biblioteca if r["nome"] == body["copia"])
    copia_inteira = client.get(f"/api/pdfs/recipes/{copia['id']}/export").json()["extracao"]
    assert "tabela" in [t["nome"] for t in copia_inteira["tabelas"]]
    # e volta pela troca de extração
    assert client.post(f"/api/pdfs/{SOURCE_ID}/recipe/use", json={"recipe": copia["id"]}).status_code == 200
    assert "tabela" in [t["nome"] for t in _recipe(client)["recipe"]["tabelas"]]


def test_restaurar_de_fabrica_nao_cria_copia(client: TestClient) -> None:
    body = client.post(f"/api/pdfs/{SOURCE_ID}/recipe/example").json()
    assert body["copia"] is None
    assert not any("antes de restaurar" in r["nome"] for r in client.get("/api/pdfs/recipes").json())


def test_outra_fonte_nao_restaura(client: TestClient) -> None:
    """CA-4 (RF-7404): só a fonte do exemplo tem o Restaurar."""
    outra = client.post("/api/pdfs/example").json()["id"]
    assert outra != SOURCE_ID
    assert _recipe_of(client, outra)["exemplo"] is None
    res = client.post(f"/api/pdfs/{outra}/recipe/example")
    assert res.status_code == 400


def _recipe_of(client: TestClient, sid: str) -> dict[str, Any]:
    return dict(client.get(f"/api/pdfs/{sid}/recipe").json())


def test_a_tela_carrega_os_dois_estilos_e_liga_a_janela() -> None:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for css in ("pdf_example.css", "example_intro.css"):
        assert f'href="/static/css/{css}"' in html and (WEB / "css" / css).is_file()
    tabs = (WEB / "js" / "tabs.js").read_text(encoding="utf-8")
    assert "introduceExample(workflow, intro)" in tabs
    main = (WEB / "js" / "main.js").read_text(encoding="utf-8")
    # ao reabrir as abas da sessão, só se o exemplo ainda não foi apresentado (RF-7406)
    assert re.search(
        r"api\.workflow\(item\.id\), \{ autorun: false, intro: saved \? 'retorno' : true \}", main
    )
    assert "'prodata:novo-fluxo'" in main
    intro = (WEB / "js" / "example_intro.js").read_text(encoding="utf-8")
    assert "Não mostrar de novo" in intro and "startsWith('exemplo_')" in intro and "licao_" not in intro.split("isExample")[1].split("\n")[0]  # fmt: skip
