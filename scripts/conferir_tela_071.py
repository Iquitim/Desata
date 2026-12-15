"""Conferências da tela da spec 071 (as bibliotecas do Python à vista).

    uv run --with playwright python scripts/conferir_tela_071.py            # todas
    uv run --with playwright python scripts/conferir_tela_071.py painel     # só uma

painel: a seção Bibliotecas da caixa Python, com o estado de cada uma e Instalar na que falta, acompanhando o código;
busca: Ctrl+K acha Bibliotecas do Python… e Códigos Python aprovados…; menu: o nome novo em Arquivo. Rode nas duas
marcas (``PRODATA_MARCA``). Nada é instalado: o Instalar só abre a janela com o nome preenchido.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")
CODE = "import polars as pl\nimport pyjokes\n\nsaida[1] = entrada[1]\n"
BUILD = """async ({ code }) => {
  const A = window.__A;
  const t = A.addNode('io.text_input', 120, 200, { table: { columns: ['nome'], rows: [['ana']] } }).id;
  const py = A.addNode('code.python', 420, 200, { codigo: code }).id;
  A.connect(t, 'out', py, 'in1');
  return { t, py };
}"""


def _shot(pg: Page, name: str, selector: str) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-071-{BRAND}-{name}-{theme}.png"
        pg.locator(selector).first.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _close(pg: Page) -> None:
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)


def painel(pg: Page) -> None:
    """RF-7101/7102: a seção mostra cada biblioteca com o estado, Instalar na que falta, e acompanha o código."""
    base.new_flow(pg)
    ids = pg.evaluate(BUILD, {"code": CODE})
    pg.wait_for_timeout(800)
    base.configure(pg, ids["py"])
    section = pg.locator(".py-libs-block")
    section.locator(".py-lib").first.wait_for(timeout=10000)
    polars = section.locator(".py-lib", has_text="polars")
    check("polars: vem com o programa", "vem com o programa" in polars.inner_text(), polars.inner_text())
    jokes = section.locator(".py-lib", has_text="pyjokes")
    check("pyjokes: falta", "falta" in jokes.inner_text(), jokes.inner_text())
    check("a que falta tem Instalar", jokes.get_by_role("button", name="Instalar").count() == 1)
    check("a do programa não tem Instalar", polars.locator("button").count() == 0)
    bundled = section.locator(".py-libs-bundled").inner_text()
    check("diz as que vêm com o programa", "pandas" in bundled and "numpy" in bundled, bundled)
    _shot(pg, "secao", ".py-libs-block")
    _shot(pg, "painel", "#leftPanel")

    jokes.get_by_role("button", name="Instalar").click()
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".py-window-body").wait_for(timeout=10000)
    tab = dialog.locator("[role='tab'][aria-selected='true']").inner_text()
    check("Instalar abre a janela na aba Bibliotecas", "Bibliotecas" in tab, tab)
    filled = dialog.locator("input").evaluate_all("els => els.map((e) => e.value)")
    check("com o nome preenchido", "pyjokes" in filled, filled)
    _close(pg)

    area = pg.locator(".py-area")
    area.click()
    pg.keyboard.press("Control+Home")
    pg.keyboard.type("import numpy as np\n")
    pg.wait_for_timeout(1800)
    names = section.locator(".py-lib b").all_inner_texts()
    check("a lista acompanha o código", "numpy" in names, names)

    pg.locator(".py-toolbar button", has_text="Bibliotecas").click()
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".py-window-body").wait_for(timeout=10000)
    check("o botão Bibliotecas da barra abre a janela", "Bibliotecas" in dialog.locator("[role='tab'][aria-selected='true']").inner_text())  # fmt: skip
    _close(pg)
    section.get_by_role("button", name="Gerenciar bibliotecas…").click()
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".py-window-body").wait_for(timeout=10000)
    check("Gerenciar bibliotecas… também", dialog.count() == 1)
    _close(pg)


def busca(pg: Page) -> None:
    """RF-7103: a busca acha pelas palavras de quem procura."""
    for word, name, tab in (
        ("pip", "Bibliotecas do Python…", "Bibliotecas"),
        ("instalar biblioteca", "Bibliotecas do Python…", "Bibliotecas"),
        ("revogar", "Códigos Python aprovados…", "Códigos aprovados"),
    ):
        pg.keyboard.press("Control+k")
        pg.locator(".cmd-input").fill(word)
        pg.wait_for_timeout(250)
        first = pg.locator(".cmd-row").first.inner_text()
        check(f"“{word}” acha {name}", name in first, first)
        pg.locator(".cmd-input").press("Enter")
        dialog = pg.locator("dialog[open]").last
        dialog.locator(".py-window-body").wait_for(timeout=10000)
        current = dialog.locator("[role='tab'][aria-selected='true']").inner_text()
        check(f"e abre na aba {tab}", tab in current, current)
        _close(pg)


def menu(pg: Page) -> None:
    """RF-7104: o item do menu Arquivo diz o que tem dentro."""
    pg.locator(".top-menu", has_text="Arquivo").click()
    item = pg.locator(".menu .menu-item", has_text="Python: bibliotecas e códigos aprovados…")
    check("Arquivo tem Python: bibliotecas e códigos aprovados…", item.count() == 1)
    _shot(pg, "menu", ".menu")
    item.click()
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".py-window-body").wait_for(timeout=10000)
    check("e abre a janela", dialog.count() == 1)
    _close(pg)


CHECKS_071 = {"painel": painel, "busca": busca, "menu": menu}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_071)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_071)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
