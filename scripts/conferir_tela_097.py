"""Conferências da tela da 0.9.7 (specs 051 a 055), com os ajudantes e o servidor do ``conferir_tela.py``.

    uv run --with playwright python scripts/conferir_tela_097.py               # todas da 0.9.7
    uv run --with playwright python scripts/conferir_tela_097.py mapa_sql_fios  # só algumas

Conferências: mapa_sql_fios (spec 055).
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

import conferir_tela as base
from playwright.sync_api import Page

check = base.check

# ---------------------------------------------------------------- spec 055: fios do mapa da aba SQL


def _open_map(pg: Page) -> None:
    pg.locator("#viewSwitch .segment[data-view=sql]").click()
    pg.locator(".sql-view button", has_text="Fluxo completo").wait_for(timeout=30000)
    pg.wait_for_function("() => !document.querySelector('.sql-view .sql-loading')", timeout=30000)
    pg.locator(".sql-view button", has_text="Fluxo completo").click()
    pg.locator(".sql-map:not([hidden]) .sql-map-node").first.wait_for(timeout=10000)
    pg.wait_for_timeout(300)


def _compare(pg: Page) -> dict[str, object]:
    """Para cada fio do mapa, o desenho do canvas para o mesmo fio (mesmas coordenadas do mundo)."""
    return dict(
        pg.evaluate(
            """() => {
              const canvas = new Map([...document.querySelectorAll('#canvas svg g.edge')].map((g) => [g.dataset.edge, g.querySelector('.edge-line')?.getAttribute('d')]));
              const map = [...document.querySelectorAll('.sql-map-stage svg path[data-edge]')];
              const diff = map.filter((p) => canvas.has(p.dataset.edge) && canvas.get(p.dataset.edge) !== p.getAttribute('d')).map((p) => p.dataset.edge);
              const missing = [...canvas.keys()].filter((id) => !map.some((p) => p.dataset.edge === id));
              return { canvas: canvas.size, map: map.length, arrows: document.querySelectorAll('.sql-map-arrow').length, diff, missing };
            }"""
        )
    )


def mapa_sql_fios(pg: Page) -> None:
    """RF-5521..5524: o fluxo completo da aba SQL usa os mesmos fios do canvas, nos dois estilos e com etapa recolhida."""
    pg.evaluate("() => import('/static/js/canvas_wires.js').then((W) => W.setWireMode('routed'))")
    pg.wait_for_timeout(400)
    _open_map(pg)
    got = _compare(pg)
    check("mapa SQL, fios organizados: cada fio igual ao do canvas, com a seta",
          got["map"] == got["canvas"] and got["arrows"] == got["map"] and not got["diff"] and not got["missing"] and got["map"] > 10, got)  # fmt: skip
    shot = Path(tempfile.gettempdir()) / "conferir-mapa-sql-organizado.png"
    pg.screenshot(path=str(shot))
    print(f"      print: {shot}")
    # Trocar o estilo com o mapa aberto redesenha o mapa (RF-5524); o canvas também redesenha, por baixo.
    pg.evaluate("() => import('/static/js/canvas_wires.js').then((W) => W.setWireMode('curved'))")
    pg.wait_for_timeout(500)
    got = _compare(pg)
    curved = pg.evaluate(
        "() => [...document.querySelectorAll('.sql-map-stage svg path[data-edge]')].every((p) => / C /.test(p.getAttribute('d')))"
    )
    check("mapa SQL, fios curvos: redesenhado ao trocar, igual ao canvas",
          curved and not got["diff"] and got["map"] == got["canvas"], got)  # fmt: skip
    pg.evaluate("() => import('/static/js/canvas_wires.js').then((W) => W.setWireMode('routed'))")
    # Etapa recolhida (RF-5522): vira o cartão, e os fios chegam nele como no canvas.
    pg.locator(".sql-map-head button").last.click()
    has_container = pg.evaluate("() => (window.__S.store.workflow.containers || []).length > 0")
    if not has_container:
        pg.evaluate("""() => window.__S.mutate((wf) => { const ns = wf.nodes.slice(1, 3);
          const x = Math.min(...ns.map((n) => n.x)) - 30; const y = Math.min(...ns.map((n) => n.y)) - 50;
          wf.containers = [...(wf.containers || []), { id: 'cx_conf', title: 'Etapa de teste', color: '#3b82f6', x, y,
            width: Math.max(...ns.map((n) => n.x)) - x + 230, height: Math.max(...ns.map((n) => n.y)) - y + 140 }]; })""")
    pg.evaluate(
        "() => import('/static/js/canvas_collapse.js').then((C) => C.setContainersCollapsed([window.__S.store.workflow.containers[0].id], true))"
    )
    pg.wait_for_timeout(600)
    _open_map(pg)
    got = _compare(pg)
    cards = pg.evaluate("() => document.querySelectorAll('.sql-map-card').length")
    hidden = pg.evaluate("""async () => { const C = await import('/static/js/canvas_collapse.js'); const ids = [...C.hiddenNodes().keys()];
      const drawn = new Set([...document.querySelectorAll('.sql-map-node')].map((b) => b.dataset.node));
      return { escondidas: ids.length, desenhadas: ids.filter((id) => drawn.has(id)).length }; }""")
    check("mapa SQL, etapa recolhida: cartão no lugar das caixas, fios iguais aos do canvas",
          cards >= 1 and not got["diff"] and got["map"] == got["canvas"] and hidden["escondidas"] >= 1 and not hidden["desenhadas"], {**got, "cards": cards, **hidden})  # fmt: skip
    shot = Path(tempfile.gettempdir()) / "conferir-mapa-sql-etapa.png"
    pg.screenshot(path=str(shot))
    print(f"      print: {shot}")
    pg.locator(".sql-map-head button").last.click()
    pg.evaluate(
        "() => import('/static/js/canvas_collapse.js').then((C) => C.setContainersCollapsed(C.allContainers(), false))"
    )


# ---------------------------------------------------------------- spec 055: recuperação depois de uma queda

COPIES = "() => fetch('/api/recovery').then((r) => r.json())"


def _wait_copies(pg: Page, count: int, timeout: int = 9000) -> dict[str, Any]:
    """Espera a lista de cópias ter `count` itens (a cópia sai uns 2 s depois da última mudança)."""
    waited = 0
    got: dict[str, Any] = {}
    while waited <= timeout:
        got = dict(pg.evaluate(COPIES))
        if len(got["copies"]) == count:
            return got
        pg.wait_for_timeout(500)
        waited += 500
    return got


def _reopen(pg: Page) -> Page:
    """Outra janela do navegador, sem nada guardado no navegador: como abrir o programa depois de uma queda."""
    assert pg.context.browser is not None
    ctx = pg.context.browser.new_context(viewport={"width": 1500, "height": 950})
    new = ctx.new_page()
    new.on("pageerror", lambda e: check("nenhum erro de JavaScript ao reabrir", False, str(e)))
    base.ready(new, keep_recovery=True)
    return new


def recuperacao(pg: Page) -> None:
    """RF-5531..5540 e CA-06..08: cópia do fluxo não salvo, tela de recuperar, origem que mudou e desligar."""
    check(
        "recuperação vem ligada",
        pg.evaluate("() => import('/static/js/recovery.js').then((R) => R.recoveryOn())"),
    )
    # 1. Fluxo novo, nunca salvo, com 3 caixas: ganha a cópia sozinho.
    base.new_flow(pg)
    pg.evaluate("""() => { const A = window.__A; A.addNode('prep.select', 100, 200); A.addNode('prep.select', 400, 200);
      A.addNode('io.input_data', 100, 420); window.__S.mutate((wf) => { wf.name = 'Fluxo da queda'; }); }""")
    got = _wait_copies(pg, 1)
    copy = got["copies"][0] if got["copies"] else {}
    check(
        "fluxo nunca salvo ganha a cópia em ~2 s",
        copy.get("origin", {}).get("kind") == "new" and copy.get("nodes") == 3,
        got,
    )
    files = list((base.DATA / "recuperacao").glob("*.json"))
    check("a cópia fica na pasta de dados, em recuperacao/", len(files) == 1, files)
    raw = files[0].read_text(encoding="utf-8") if files else ""
    check("a cópia não leva amostra dos dados", '"samples"' not in raw)
    hint = pg.locator("#dirtyBadge").get_attribute("title") or ""
    check("o selo de não salvo diz a hora da cópia", "Cópia de recuperação guardada às" in hint, hint)
    # 2. O programa "cai" e abre de novo: a tela oferece a cópia.
    other = _reopen(pg)
    dlg = other.locator("dialog[open]", has_text="Recuperar o que você estava fazendo")
    dlg.wait_for(timeout=15000)
    card = dlg.locator(".rec-card", has_text="Fluxo da queda")
    card.locator(".rec-changes").wait_for(timeout=10000)
    check("a tela mostra o cartão com a miniatura e 'nunca salvo'",
          card.count() == 1 and card.locator(".rec-thumb svg .ov-node").count() == 3 and "Nunca salvo" in card.inner_text() and "3 caixas" in card.inner_text(), card.inner_text())  # fmt: skip
    for theme in ("light", "dark"):
        other.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        other.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-recuperacao-{theme}.png"
        other.screenshot(path=str(shot))
        print(f"      print: {shot}")
    other.evaluate("() => document.documentElement.removeAttribute('data-theme')")
    card.locator("button", has_text="Recuperar").click()
    other.wait_for_function("() => window.__S.store.workflow.name === 'Fluxo da queda'", timeout=10000)
    state = other.evaluate(
        "() => ({ n: window.__S.store.workflow.nodes.length, dirty: window.__S.isDirty() })"
    )
    check("Recuperar abre o fluxo igual, marcado como não salvo", state == {"n": 3, "dirty": True}, state)
    got = _wait_copies(other, 1)
    old_key = copy.get("key")
    check("a aba recuperada ganha a própria cópia e a antiga sai",
          len(got["copies"]) == 1 and got["copies"][0]["key"] != old_key, got)  # fmt: skip
    # 3. Salvar apaga a cópia.
    base.save_named(other, "Fluxo da queda")
    got = _wait_copies(other, 0)
    check("salvar apaga a cópia", not got["copies"], got)
    # 4. Origem salva depois da cópia: abre como fluxo novo, sem sobrescrever (RF-5537, CA-07).
    other.evaluate("() => window.__A.addNode('prep.select', 700, 200)")
    got = _wait_copies(other, 1)
    wid = other.evaluate("() => window.__S.store.workflow.id")
    other.evaluate(
        """async (id) => { const wf = await fetch(`/api/workflows/${id}`).then((r) => r.json()); wf.name = 'Salvo em outro lugar';
          await fetch(`/api/workflows/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(wf) }); }""",
        wid,
    )
    third = _reopen(other)
    dlg = third.locator("dialog[open]", has_text="Recuperar o que você estava fazendo")
    dlg.wait_for(timeout=15000)
    note = dlg.locator(".rec-note.warn")
    note.wait_for(timeout=10000)
    check(
        "a origem salva depois aparece avisada no cartão",
        "salva depois" in note.inner_text(),
        note.inner_text(),
    )
    dlg.locator(".rec-card button", has_text="Recuperar").click()
    third.wait_for_function(
        "() => window.__S.store.workflow.name.includes('cópia recuperada')", timeout=10000
    )
    saved = third.evaluate(
        "id => fetch(`/api/workflows/${id}`).then((r) => r.json()).then((w) => w.name)", wid
    )
    fresh = third.evaluate(
        "() => ({ id: window.__S.store.workflow.id, n: window.__S.store.workflow.nodes.length })"
    )
    check("abre como fluxo novo e o salvo continua intacto",
          saved == "Salvo em outro lugar" and fresh["id"] != wid and fresh["n"] == 4, {"salvo": saved, **fresh})  # fmt: skip
    # 5. Desligar: aviso, cópias apagadas e nada mais gravado (RF-5538, CA-08).
    _wait_copies(third, 1)
    third.locator(".top-menu", has_text="Arquivo").click()
    third.locator(".menu .menu-item", has_text="Recuperação automática").click()
    warn = third.locator("dialog[open]", has_text="Desligar a recuperação automática?")
    warn.wait_for(timeout=5000)
    check("desligar explica o risco", "faltar energia" in warn.inner_text())
    shot = Path(tempfile.gettempdir()) / "conferir-recuperacao-desligar.png"
    third.screenshot(path=str(shot))
    print(f"      print: {shot}")
    warn.locator("button", has_text="Desligar").click()
    third.wait_for_timeout(600)
    third.evaluate("() => window.__A.addNode('prep.select', 900, 200)")
    third.wait_for_timeout(3500)
    got = dict(third.evaluate(COPIES))
    check("desligada: cópias apagadas e nada novo gravado", not got["copies"], got)
    third.evaluate("() => import('/static/js/recovery.js').then((R) => R.toggleRecovery())")  # liga de novo
    for page in (other, third):
        page.context.close()


CHECKS_097 = {
    "mapa_sql_fios": mapa_sql_fios,
    "recuperacao": recuperacao,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_097)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_097)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
