"""Conferências da tela da spec 074 (restaurar o exemplo de PDF e a janela do fluxo de exemplo).

    uv run --with playwright python scripts/conferir_tela_074.py            # todas
    uv run --with playwright python scripts/conferir_tela_074.py janela     # só uma

restaurar: a extração do exemplo com a tabela da outra máquina mostra o aviso, o Restaurar pede confirmação citando a
tabela, e depois os três relatórios ficam aprovados e o item do menu fica desligado; janela: a primeira abertura
mostra a janela, reabrir não, o Experimentar mostra, Novo fluxo abre um fluxo novo e Não mostrar de novo desliga.
Rode nas duas marcas (``PRODATA_MARCA``).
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
SUGERIR = """async ([sid, doc]) => {
  const info = await (await fetch(`/api/pdfs/${sid}/docs/words?doc=${encodeURIComponent(doc)}`)).json();
  const on = info.words.filter((w) => w.p === 4);
  const a = on.find((w) => w.t === 'SERVIÇOS'); const b = on.find((w) => w.t === 'DÓLAR');
  const r = await fetch(`/api/pdfs/${sid}/suggest/table`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ doc, page: 4, area: [0.15, a.b[1] - 0.004, 0.85, b.b[3] + 0.004], name: 'tabela' }) });
  return (await r.json()).tabela; }"""
RECEITA = "async (sid) => (await (await fetch(`/api/pdfs/${sid}/recipe`)).json())"
SALVAR = """async ([sid, recipe]) => { const r = await fetch(`/api/pdfs/${sid}/recipe`, { method: 'PUT',
  headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(recipe) }); return r.status; }"""
DIALOG = "dialog[open].ex-dialog"


def _shot(pg: Page, name: str, selector: str) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-074-{BRAND}-{name}-{theme}.png"
        pg.locator(selector).first.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _docs(pg: Page) -> list[str]:
    return [t.strip() for t in pg.locator(".pe-doc-select option").all_inner_texts()]


def _open_extraction(pg: Page) -> None:
    pg.click("#viewSwitch .segment[data-view=data]")
    pg.wait_for_timeout(600)
    # com muitas fontes, a lista pode não mostrar o exemplo
    pg.get_by_label("Buscar fontes").fill("Arrecadação federal")
    pg.wait_for_timeout(500)
    pg.get_by_text("Arrecadação federal").locator("visible=true").first.click()
    pg.get_by_role("tab", name="Extração").click()
    pg.wait_for_selector(".pe-card", state="attached", timeout=30000)
    pg.wait_for_timeout(1500)
    if not pg.locator(".pe-card").first.is_visible():
        pg.get_by_role("button", name="Campos").click()


def _menu_item(pg: Page) -> Any:
    pg.locator(".pe-recipe-btn").click()
    item = pg.locator(".menu .menu-item", has_text="Restaurar o exemplo")
    item.wait_for(timeout=5000)
    return item


def restaurar(pg: Page) -> None:
    """RF-7401 a RF-7403: aviso, confirmação, a de fábrica de volta e os três aprovados."""
    original: dict[str, Any] = pg.evaluate(RECEITA, SID)["recipe"]
    tabela = pg.evaluate(SUGERIR, [SID, "arrecadacao_2026-07.pdf"]) | {
        "cabecalho": [". VENDAS DE SERVIÇOS (PMS/IBGE)", "2,01%", "2,27%"],
        "fim": ["TOTAL 289.346"],
    }
    check("a extração da outra máquina foi salva", pg.evaluate(SALVAR, [SID, original | {"tabelas": [*original["tabelas"], tabela]}]) == 200)  # fmt: skip
    _open_extraction(pg)
    notice = pg.locator(".pe-example")
    notice.wait_for(timeout=10000)
    text = notice.inner_text()
    check("o aviso de mudanças no exemplo", "extração do exemplo, com mudanças suas" in text and "“tabela”" in text, text)  # fmt: skip
    _shot(pg, "aviso", ".pe-example")
    item = _menu_item(pg)
    check("o item do menu ligado", item.get_attribute("aria-disabled") != "true" and not item.is_disabled())
    pg.keyboard.press("Escape")
    notice.get_by_role("button", name="Restaurar exemplo").click()
    confirm = pg.locator("dialog[open]")
    confirm.wait_for(timeout=5000)
    message = confirm.inner_text()
    check("a confirmação diz o que sai", "“tabela”" in message, message)
    check("a confirmação diz onde fica a de antes", "antes de restaurar" in message and "Extrações salvas" in message, message)  # fmt: skip
    _shot(pg, "confirmacao", "dialog[open]")
    confirm.get_by_role("button", name="Restaurar exemplo").click()
    pg.wait_for_function("() => !document.querySelector('.pe-example')", timeout=30000)
    pg.wait_for_function(
        "() => { const o = [...document.querySelectorAll('.pe-doc-select option')]; return o.length === 3 && o.every((x) => x.textContent.trim().startsWith('✓')); }",
        timeout=60000,
    )
    check("os três aprovados depois de restaurar", all(t.startswith("✓") for t in _docs(pg)), _docs(pg))
    cards = pg.locator(".pe-card-table").count()
    check("só a tabela de fábrica", cards == 1, cards)
    item = _menu_item(pg)
    check("o item do menu desligado", item.get_attribute("aria-disabled") == "true" or item.is_disabled())
    pg.keyboard.press("Escape")
    names = [r["nome"] for r in pg.evaluate("async () => (await (await fetch('/api/pdfs/recipes')).json())")]
    check("a de antes em Extrações salvas", any("antes de restaurar" in n for n in names), names)


def _intro(pg: Page, workflow_js: str) -> None:
    pg.evaluate(f"async () => {{ const m = await import('/static/js/example_intro.js'); m.introduceExample({workflow_js}, true); }}")  # fmt: skip


def janela(pg: Page) -> None:
    """RF-7405 e RF-7406: quando a janela aparece, o que ela diz e os botões."""
    pg.context.add_init_script("window.__exemploAviso = true")
    pg.evaluate("() => { localStorage.removeItem('prodata.exemplo.silenciar'); localStorage.removeItem('prodata.exemplo.vistos'); localStorage.removeItem('prodata.tabs'); }")  # fmt: skip
    pg.reload()
    dialog = pg.locator(DIALOG)
    dialog.wait_for(timeout=60000)
    text = dialog.inner_text()
    check("a primeira abertura mostra a janela", "Fluxo de exemplo" in text, text[:80])
    check(
        "o nome do exemplo e o que ele é",
        "Pipeline 360° de clientes" in text and "funcionalidades" in text,
        text,
    )
    check(
        "o esquema em três partes",
        all(t in text for t in ("De onde vêm", "O que é feito", "O que sai")),
        text,
    )
    check("não grava sozinho e não altera os seus fluxos", "não é gravado sozinho" in text and "altera os seus fluxos" in text)  # fmt: skip
    _shot(pg, "janela", DIALOG)
    dialog.get_by_role("button", name="Explorar o exemplo").click()
    pg.wait_for_timeout(400)
    check("Explorar fecha a janela", pg.locator(DIALOG).count() == 0)
    base.ready(pg, keep_recovery=True)
    pg.wait_for_timeout(1500)
    check("ao reabrir o programa, não volta", pg.locator(DIALOG).count() == 0)
    tabs = pg.locator(".wf-tab").count()
    pg.evaluate(
        "async () => { const m = await import('/static/js/manual.js'); await m.tryExample('juntar'); }"
    )
    dialog.wait_for(timeout=15000)
    check("o Experimentar mostra a janela", "Exemplo" in dialog.inner_text())
    dialog.get_by_role("button", name="Novo fluxo").click()
    pg.wait_for_timeout(1200)
    check("Novo fluxo abre um fluxo novo", pg.locator(".wf-tab").count() >= tabs + 1, pg.locator(".wf-tab").count())  # fmt: skip
    check("e fecha a janela", pg.locator(DIALOG).count() == 0)
    _intro(pg, "{ id: 'licao_filtro', name: 'Lição', nodes: [] }")
    pg.wait_for_timeout(400)
    check("a lição não mostra a janela", pg.locator(DIALOG).count() == 0)
    _intro(
        pg,
        "window.__S.store.workflow.id ? { id: 'exemplo_juntar', name: 'Exemplo: juntar', nodes: [] } : null",
    )
    dialog.wait_for(timeout=5000)
    dialog.locator(".ex-mute input").check()
    dialog.get_by_role("button", name="Explorar o exemplo").click()
    pg.wait_for_timeout(300)
    _intro(pg, "{ id: 'demo_pipeline_360', name: 'Pipeline 360° de clientes', nodes: [] }")
    pg.wait_for_timeout(500)
    check("Não mostrar de novo desliga a janela", pg.locator(DIALOG).count() == 0)


CHECKS_074 = {"restaurar": restaurar, "janela": janela}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_074)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_074)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
