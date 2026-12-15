"""Conferências da tela da spec 073 (a tabela de PDF sem os valores do mês).

    uv run --with playwright python scripts/conferir_tela_073.py            # todas
    uv run --with playwright python scripts/conferir_tela_073.py trocar     # só uma

sugestao: a tabela de indicadores de julho, marcada como na outra máquina, vem sem "2,01%" e com o fim "Destaques
de"; trocar: a extração salva como ficou lá (começo com "2,01% 2,27%" e fim "TOTAL 289.346") deixa agosto e setembro
para revisar, o cartão avisa e **Trocar** deixa os três aprovados. Rode nas duas marcas (``PRODATA_MARCA``).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import conferir_tela as base
from playwright.sync_api import Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")
SID = "arrecadacao_federal"
JULHO = "arrecadacao_2026-07.pdf"
SUGERIR = """async ([sid, doc]) => {
  const info = await (await fetch(`/api/pdfs/${sid}/docs/words?doc=${encodeURIComponent(doc)}`)).json();
  const on = info.words.filter((w) => w.p === 4);
  const a = on.find((w) => w.t === 'SERVIÇOS'); const b = on.find((w) => w.t === 'DÓLAR');
  const area = [0.15, a.b[1] - 0.004, 0.85, b.b[3] + 0.004];
  const r = await fetch(`/api/pdfs/${sid}/suggest/table`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ doc, page: 4, area, name: 'tabela' }) });
  return (await r.json()).tabela; }"""
RECEITA = """async (sid) => (await (await fetch(`/api/pdfs/${sid}/recipe`)).json())"""
SALVAR = """async ([sid, recipe]) => { const r = await fetch(`/api/pdfs/${sid}/recipe`, { method: 'PUT',
  headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(recipe) }); return r.status; }"""


def _shot(pg: Page, name: str, selector: str) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-073-{BRAND}-{name}-{theme}.png"
        pg.locator(selector).first.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _recipe(pg: Page) -> dict[str, Any]:
    out: dict[str, Any] = pg.evaluate(RECEITA, SID)
    return out.get("recipe", out)


def sugestao(pg: Page) -> None:
    """RF-7302 e RF-7303: o gesto da outra máquina, pela sugestão que a tela pede ao servidor."""
    tabela = pg.evaluate(SUGERIR, [SID, JULHO])
    check("o começo sem os valores do mês", tabela["cabecalho"] == ["VENDAS DE SERVIÇOS (PMS/IBGE)"], tabela["cabecalho"])  # fmt: skip
    check("o fim é a linha logo abaixo", tabela["fim"] == ["Destaques de"], tabela["fim"])


def _docs_marked(pg: Page) -> list[str]:
    return [t.strip() for t in pg.locator(".pe-doc-select option").all_inner_texts()]


def trocar(pg: Page) -> None:
    """RF-7304: a extração salva com os valores de julho; o aviso, o Trocar e os três relatórios aprovados."""
    original = _recipe(pg)
    antiga = pg.evaluate(SUGERIR, [SID, JULHO]) | {
        "cabecalho": [". VENDAS DE SERVIÇOS (PMS/IBGE)", "2,01%", "2,27%"],
        "fim": ["TOTAL 289.346"],
    }
    status = pg.evaluate(SALVAR, [SID, original | {"tabelas": [*original["tabelas"], antiga]}])
    check("a extração da outra máquina foi salva", status == 200, status)
    try:
        pg.click("#viewSwitch .segment[data-view=data]")
        pg.wait_for_timeout(600)
        pg.get_by_text("Arrecadação federal").locator("visible=true").first.click()
        pg.get_by_role("tab", name="Extração").click()
        card = pg.locator('.pe-card-table[data-table="tabela"]')
        pg.wait_for_timeout(1500)
        if not card.is_visible():
            pg.get_by_role("button", name="Campos").click()  # o painel dos cartões, quando a tela é estreita
        card.wait_for(timeout=30000)
        pg.wait_for_function(
            "() => [...document.querySelectorAll('.pe-doc-select option')].filter((o) => o.textContent.trim().startsWith('!')).length === 2",
            timeout=60000,
        )
        check("agosto e setembro para revisar", sum(t.startswith("!") for t in _docs_marked(pg)) == 2, _docs_marked(pg))  # fmt: skip
        hint = card.locator(".pe-suggest[data-valores]")
        text = hint.inner_text()
        check("o cartão avisa os valores", "2,01%" in text and "289.346" in text, text)
        check("o aviso diz onde", "O começo e o fim têm valores que mudam" in text, text)
        hint.scroll_into_view_if_needed()
        _shot(pg, "aviso", '.pe-card-table[data-table="tabela"]')
        hint.get_by_role("button", name="Trocar").click()
        pg.wait_for_function(
            "() => [...document.querySelectorAll('.pe-doc-select option')].every((o) => !o.textContent.trim().startsWith('!'))",
            timeout=60000,
        )
        check("os três aprovados depois de Trocar", not any(t.startswith("!") for t in _docs_marked(pg)), _docs_marked(pg))  # fmt: skip
        check("o aviso some", card.locator(".pe-suggest[data-valores]").count() == 0)
        pg.wait_for_timeout(1500)  # o salvamento automático
        salva = next(t for t in _recipe(pg)["tabelas"] if t["nome"] == "tabela")
        check("salva sem os valores", salva["cabecalho"] == ["VENDAS DE SERVIÇOS (PMS/IBGE)"] and salva["fim"] == ["TOTAL"], salva)  # fmt: skip
        _shot(pg, "trocado", '.pe-card-table[data-table="tabela"]')
    finally:
        pg.evaluate(SALVAR, [SID, _recipe(pg) | {"tabelas": original["tabelas"]}])


CHECKS_073 = {"sugestao": sugestao, "trocar": trocar}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_073)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_073)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
