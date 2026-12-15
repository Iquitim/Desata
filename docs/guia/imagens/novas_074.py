"""Capturas da spec 074 (restaurar o exemplo de PDF e a janela do fluxo de exemplo), para o guia.

- ``pdf-restaurar``: o topo dos cartões da extração do exemplo, com o aviso de mudanças e o Restaurar exemplo;
- ``exemplo-janela``: a janela que apresenta o fluxo de exemplo, com o esquema do que ele faz.

A extração do exemplo ganha a tabela marcada em julho (como na outra máquina) só para o print e volta à de fábrica
no fim.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Shot = Callable[..., None]
SID = "arrecadacao_federal"
SUGERIR = """async ([sid, doc]) => {
  const info = await (await fetch(`/api/pdfs/${sid}/docs/words?doc=${encodeURIComponent(doc)}`)).json();
  const on = info.words.filter((w) => w.p === 4);
  const a = on.find((w) => w.t === 'SERVIÇOS'); const b = on.find((w) => w.t === 'DÓLAR');
  const r = await fetch(`/api/pdfs/${sid}/suggest/table`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ doc, page: 4, area: [0.15, a.b[1] - 0.004, 0.85, b.b[3] + 0.004], name: 'tabela' }) });
  return (await r.json()).tabela; }"""
MEXER = """async ([sid, tabela]) => {
  const rec = (await (await fetch(`/api/pdfs/${sid}/recipe`)).json()).recipe;
  rec.tabelas.push({ ...tabela, nome: 'indicadores' });
  const r = await fetch(`/api/pdfs/${sid}/recipe`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(rec) });
  if (!r.ok) throw new Error(await r.text()); }"""


def _restore(pg: Any) -> None:
    pg.evaluate(f"() => fetch('/api/pdfs/{SID}/recipe/example', {{ method: 'POST' }})")


def part_074(pg: Any, shot: Shot) -> None:
    # a janela do exemplo, sobre o fluxo de demonstração aberto (nos prints automáticos ela só abre quando pedida)
    pg.evaluate("""async () => { window.__exemploAviso = true; localStorage.removeItem('prodata.exemplo.silenciar');
      const m = await import('/static/js/example_intro.js'); m.introduceExample(window.__S.store.workflow, true); }""")
    dialog = pg.locator("dialog[open].ex-dialog")
    dialog.wait_for(timeout=10000)
    pg.wait_for_timeout(400)
    shot(dialog, "exemplo-janela")
    dialog.get_by_role("button", name="Explorar o exemplo").click()
    pg.wait_for_timeout(300)
    # o exemplo de PDF com uma tabela a mais: o aviso e o Restaurar exemplo
    tabela = pg.evaluate(SUGERIR, [SID, "arrecadacao_2026-07.pdf"])
    pg.evaluate(MEXER, [SID, tabela])
    try:
        pg.click("#viewSwitch .segment[data-view=data]")
        pg.wait_for_timeout(600)
        pg.get_by_label("Buscar fontes").fill("Arrecadação federal")  # com muitas fontes, a lista pode não mostrar
        pg.wait_for_timeout(500)
        pg.get_by_text("Arrecadação federal").locator("visible=true").first.click()
        pg.get_by_role("tab", name="Extração").click()
        notice = pg.locator(".pe-example")
        pg.wait_for_selector(".pe-card", state="attached", timeout=30000)
        pg.wait_for_timeout(1200)
        if not notice.is_visible():
            pg.get_by_role("button", name="Campos").click()
        notice.wait_for(timeout=10000)
        pg.wait_for_timeout(800)
        box = notice.bounding_box()
        pane = pg.locator(".pe-fields").bounding_box()
        top = pane["y"]
        shot(pg, "pdf-restaurar", clip={"x": pane["x"], "y": top, "width": pane["width"], "height": box["y"] + box["height"] + 140 - top})  # fmt: skip
    finally:
        _restore(pg)
