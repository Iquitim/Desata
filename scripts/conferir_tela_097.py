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
from playwright.sync_api import Locator, Page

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


# ---------------------------------------------------------------- spec 055: minimapa

VIEW = "() => import('/static/js/canvas.js').then((C) => C.getView())"


def minimapa(pg: Page) -> None:
    """RF-5501..5505 e CA-01: só aparece com caixa longe (ou no modo sempre); navega por clique, arrasto, roda e teclado."""
    pg.evaluate("() => window.__CV.zoomBy(2.5)")
    pg.wait_for_timeout(400)
    mm = pg.locator(".minimap")
    overflow = pg.evaluate("() => import('/static/js/canvas_minimap.js').then((M) => M.flowOverflows())")
    check("fluxo maior que a tela, sem caixa longe: o minimapa não aparece", overflow and mm.is_hidden())
    # Uma caixa longe: aparece sozinho; o × dispensa até outra caixa ficar longe.
    ids = pg.evaluate("() => window.__S.store.workflow.nodes.map((n) => n.id)")
    pg.evaluate(
        "id => window.__S.mutate((wf) => { const n = wf.nodes.find((x) => x.id === id); n.x += 12000; n.y += 4000; })",
        ids[-1],
    )
    pg.wait_for_timeout(500)
    check("com uma caixa longe, o minimapa aparece sozinho", mm.is_visible())
    mm.hover()
    pg.locator(".minimap-hide").click()
    pg.wait_for_timeout(300)
    check("o × esconde o minimapa", mm.is_hidden())
    pg.evaluate(
        "id => window.__S.mutate((wf) => { const n = wf.nodes.find((x) => x.id === id); n.x -= 15000; })",
        ids[-2],
    )
    pg.wait_for_timeout(500)
    check("outra caixa longe: ele volta", mm.is_visible())
    pg.keyboard.press("Control+z")
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(500)
    check("sem caixa longe de novo, some", mm.is_hidden())
    # Modo sempre (Exibir → Minimapa sempre à vista).
    pg.locator(".top-menu", has_text="Exibir").click()
    item = pg.locator(".menu .menu-item", has_text="Minimapa sempre à vista")
    check("o item do Exibir começa desligado", item.get_attribute("aria-checked") in ("false", None))
    item.click()
    pg.wait_for_timeout(400)
    check("modo sempre: aparece com o fluxo maior que a tela", mm.is_visible())
    counts = pg.evaluate("""async () => { const C = await import('/static/js/canvas_collapse.js'); const hid = C.hiddenNodes();
      const M = await import('/static/js/canvas_minimap.js'); const st = M.minimapStats();
      const cv = document.querySelector('.minimap canvas'); const px = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
      let painted = 0; for (let i = 3; i < px.length; i += 4) if (px[i] > 0) painted += 1;
      return { desenho: st.nodes, caixas: window.__S.store.workflow.nodes.filter((n) => !hid.has(n.id)).length,
               etapas: st.areas, pintados: painted, retangulo: !!document.querySelector('.minimap-view') }; }""")
    check("uma marca por caixa visível, as etapas e o retângulo da tela",
          counts["desenho"] == counts["caixas"] and counts["etapas"] >= 1 and counts["pintados"] > 2000 and counts["retangulo"], counts)  # fmt: skip
    # Os fios no estilo de Exibir → Fios (RF-5501, revisado em 2026-12-04): as rotas do canvas, ou a curva.
    wire_js = """async (mode) => { const W = await import('/static/js/canvas_wires.js'); const M = await import('/static/js/canvas_minimap.js');
      if (mode) { W.setWireMode(mode); await new Promise((r) => setTimeout(r, 300)); }
      const routes = W.wireRoutes().size; M.drawMinimapNow(); return { modo: W.wireMode(), rotas: routes, ...M.minimapStats().wires }; }"""
    routed = pg.evaluate(wire_js, None)
    for mode in ("routed", "curved"):  # o minimapa sozinho, nos dois estilos, para olhar os fios
        pg.evaluate(wire_js, mode)
        shot = Path(tempfile.gettempdir()) / f"conferir-minimapa-fios-{mode}.png"
        mm.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate(wire_js, "routed")
    check(
        "fios organizados: o minimapa desenha as mesmas rotas do canvas (nenhuma reta)",
        routed["modo"] == "routed"
        and routed["routed"] >= 3
        and routed["routed"] == routed["rotas"]
        and routed["curved"] == 0,
        routed,
    )
    curved = pg.evaluate(wire_js, "curved")
    check(
        "fios curvos: o minimapa troca para as curvas na hora",
        curved["routed"] == 0 and curved["curved"] == routed["routed"],
        curved,
    )
    pg.evaluate(wire_js, "routed")
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        box = mm.bounding_box()
        assert box is not None
        shot = Path(tempfile.gettempdir()) / f"conferir-minimapa-{theme}.png"
        pg.screenshot(
            path=str(shot),
            clip={
                "x": box["x"] - 260,
                "y": box["y"] - 160,
                "width": box["width"] + 272,
                "height": min(950 - (box["y"] - 160), box["height"] + 230),
            },
        )
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")
    # Clique: o ponto clicado vai para o meio da tela.
    body = pg.locator(".minimap-body").bounding_box()
    assert body is not None
    before = pg.evaluate(VIEW)
    pg.mouse.click(body["x"] + 12, body["y"] + body["height"] - 12)
    pg.wait_for_timeout(300)
    after = pg.evaluate(VIEW)
    check(
        "clicar no minimapa leva a tela até o ponto",
        (after["x"], after["y"]) != (before["x"], before["y"]),
        {"antes": before, "depois": after},
    )
    # Arrastar o retângulo anda pela tela.
    rect = pg.locator(".minimap-view").bounding_box()
    assert rect is not None
    cx, cy = rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2
    before = pg.evaluate(VIEW)
    pg.mouse.move(cx, cy)
    pg.mouse.down()
    pg.mouse.move(cx + 30, cy + 10, steps=6)
    pg.mouse.up()
    pg.wait_for_timeout(300)
    after = pg.evaluate(VIEW)
    check(
        "arrastar o retângulo anda pela tela (para a direita, a tela vai para a esquerda)",
        after["x"] < before["x"],
        {"antes": before, "depois": after},
    )
    # Roda: zoom centrado no ponto.
    z0 = pg.evaluate(VIEW)["zoom"]
    pg.mouse.move(body["x"] + body["width"] / 2, body["y"] + body["height"] / 2)
    pg.mouse.wheel(0, 200)
    pg.wait_for_timeout(300)
    check("a roda sobre o minimapa dá zoom no canvas", pg.evaluate(VIEW)["zoom"] < z0)
    # Teclado.
    pg.evaluate("() => window.__CV.zoomBy(2)")
    pg.wait_for_timeout(300)
    before = pg.evaluate(VIEW)
    pg.locator(".minimap").focus()
    pg.keyboard.press("ArrowRight")
    pg.wait_for_timeout(200)
    after = pg.evaluate(VIEW)
    check(
        "a seta com o minimapa em foco anda pela tela",
        after["x"] < before["x"],
        {"antes": before, "depois": after},
    )
    # No modo sempre, o × desliga o modo.
    mm.hover()
    pg.locator(".minimap-hide").click()
    pg.wait_for_timeout(300)
    off = pg.evaluate("() => import('/static/js/canvas_minimap.js').then((M) => M.minimapOn())")
    check("no modo sempre, o × desliga o modo e o minimapa some", mm.is_hidden() and not off)
    pg.evaluate("() => import('/static/js/canvas_minimap.js').then((M) => M.setMinimap(true))")
    # Desempenho com 300 caixas (RF-5505).
    pg.evaluate("""() => { window.__S.mutate((wf) => { wf.containers = []; wf.edges = []; wf.nodes = [];
      for (let i = 0; i < 300; i++) wf.nodes.push({ id: `p${i}`, type: 'prep.select', x: (i % 20) * 240, y: Math.floor(i / 20) * 120, config: {} });
      for (let i = 1; i < 300; i++) wf.edges.push({ id: `e${i}`, source: `p${i - 1}`, target: `p${i}`, sourceHandle: 'out', targetHandle: 'in' }); }); }""")
    pg.evaluate("() => window.__CV.zoomBy(3)")
    pg.wait_for_timeout(600)
    perf = pg.evaluate("""async () => { const M = await import('/static/js/canvas_minimap.js');
      for (let i = 0; i < 5; i++) M.drawMinimapNow();
      const t0 = performance.now(); for (let i = 0; i < 40; i++) M.drawMinimapNow(); const full = (performance.now() - t0) / 40;
      return { completo: full }; }""")
    check("redesenho do minimapa com 300 caixas abaixo de 2 ms", perf["completo"] < 2.0, perf)


# ---------------------------------------------------------------- spec 055: caixa distante

NODE_POS = (
    "id => { const n = window.__S.store.workflow.nodes.find((x) => x.id === id); return { x: n.x, y: n.y }; }"
)


def _small_flow(pg: Page) -> list[str]:
    """Fluxo de 6 caixas em fila, para medir distâncias sem as etapas do exemplo."""
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A; const ids = [];
      for (let i = 0; i < 6; i++) ids.push(A.addNode('prep.select', 100 + i * 240, 200).id); return ids; }""")
    pg.evaluate("() => window.__CV.fitView()")
    pg.wait_for_timeout(400)
    return list(ids)


def _throw(pg: Page, node_id: str, far_x: float, far_y: float) -> None:
    """Arrasta a caixa e, no meio do gesto, a tela salta para longe: ao soltar, a caixa fica lá (como um arraste sem querer)."""
    box = pg.locator(
        f'.node[data-id="{node_id}"] .node-title, .node[data-id="{node_id}"]'
    ).first.bounding_box()
    assert box is not None
    x, y = box["x"] + 30, box["y"] + 14
    pg.mouse.move(x, y)
    pg.mouse.down()
    pg.mouse.move(x + 20, y + 10, steps=4)
    pg.evaluate(
        "([x, y]) => window.__CV.revealRect({ x1: x, y1: y, x2: x + 188, y2: y + 56 })", [far_x, far_y]
    )
    pg.mouse.move(x + 24, y + 12, steps=2)
    pg.mouse.up()
    pg.wait_for_timeout(400)


def caixa_distante(pg: Page) -> None:
    """RF-5511..5517 e CA-02..04: aviso ao soltar longe, Desfazer, Trazer para perto, selo na borda, Reunir, limite do arraste."""
    ids = _small_flow(pg)
    last = ids[-1]
    start = pg.evaluate(NODE_POS, last)
    _throw(pg, last, 9000, 3000)
    toast = pg.locator(".toast", has_text="ficou longe do resto do fluxo")
    toast.wait_for(timeout=5000)
    moved = pg.evaluate(NODE_POS, last)
    check(
        "soltar longe avisa, com a distância em telas",
        moved["x"] > 6000 and "tela" in toast.inner_text(),
        {"posição": moved, "aviso": toast.inner_text()},
    )
    shot = Path(tempfile.gettempdir()) / "conferir-caixa-distante-aviso.png"
    pg.screenshot(path=str(shot))
    print(f"      print: {shot}")
    toast.locator("button", has_text="Desfazer").click()
    pg.wait_for_timeout(300)
    check(
        "Desfazer volta a caixa para onde estava",
        pg.evaluate(NODE_POS, last) == start,
        pg.evaluate(NODE_POS, last),
    )
    back = pg.locator(f'.node[data-id="{last}"]').bounding_box()
    canvas = pg.locator("#canvas").bounding_box()
    assert canvas is not None
    check("Desfazer também leva a tela de volta até a caixa",
          back is not None and canvas["x"] < back["x"] < canvas["x"] + canvas["width"] and canvas["y"] < back["y"] < canvas["y"] + canvas["height"], back)  # fmt: skip
    # Trazer para perto: espaço livre perto do fluxo, sem cobrir nenhuma caixa; Ctrl+Z desfaz.
    _throw(pg, last, 9000, 3000)
    far = pg.evaluate(NODE_POS, last)
    pg.locator(".toast", has_text="ficou longe").locator("button", has_text="Trazer para perto").click()
    pg.wait_for_timeout(500)
    near = pg.evaluate(NODE_POS, last)
    overlap = pg.evaluate(
        """(id) => { const ns = window.__S.store.workflow.nodes; const me = ns.find((n) => n.id === id);
      return ns.filter((n) => n.id !== id).some((n) => Math.abs(n.x - me.x) < 188 && Math.abs(n.y - me.y) < 56); }""",
        last,
    )
    distant = pg.evaluate(
        "() => import('/static/js/canvas_distant.js').then((D) => D.distantGroups().length)"
    )
    check("Trazer para perto põe a caixa num espaço livre perto do fluxo",
          near["x"] < 3000 and not overlap and distant == 0, {"perto": near, "sobrepõe": overlap})  # fmt: skip
    on_screen = pg.locator(f'.node[data-id="{last}"]').bounding_box()
    check("a tela vai até a caixa trazida", on_screen is not None and 0 < on_screen["x"] < 1500, on_screen)
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check(
        "Ctrl+Z desfaz o Trazer para perto", pg.evaluate(NODE_POS, last) == far, pg.evaluate(NODE_POS, last)
    )
    # Ajustar à tela enquadra o resto, com zoom legível, e o selo da borda aponta para a caixa (CA-04).
    pg.evaluate("() => window.__CV.fitView({ all: true })")
    zoom_all = pg.evaluate(VIEW)["zoom"]
    pg.evaluate("() => window.__CV.fitView()")
    pg.wait_for_timeout(400)
    zoom_main = pg.evaluate(VIEW)["zoom"]
    badge = pg.locator(".distant-badge")
    check(
        "Ajustar à tela enquadra o resto, sem encolher tudo",
        zoom_main > zoom_all * 2 and zoom_main >= 0.5,
        {"tudo": zoom_all, "resto": zoom_main},
    )
    check(
        "o selo na borda diz '1 caixa longe'",
        badge.count() == 1 and "1 caixa longe" in badge.inner_text(),
        badge.all_inner_texts(),
    )
    clash = pg.evaluate("""() => { const b = document.querySelector('.distant-badge').getBoundingClientRect();
      return [...document.querySelectorAll('.minimap:not([hidden]) .minimap-body, #canvasToolbar')].some((el) => { const o = el.getBoundingClientRect();
        return o.width && b.left < o.right && b.right > o.left && b.top < o.bottom && b.bottom > o.top; }); }""")
    check("o selo não fica embaixo do minimapa nem da barra", not clash)
    fit_toast = pg.locator(".toast", has_text="fora do ajuste")
    check(
        "o aviso do ajuste oferece Mostrar tudo e Reunir",
        fit_toast.count() >= 1 and fit_toast.first.locator("button", has_text="Reunir").count() == 1,
    )
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-caixa-distante-selo-{theme}.png"
        pg.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")
    badge.locator(".distant-go").click()
    pg.wait_for_timeout(400)
    seen = pg.locator(f'.node[data-id="{last}"]').bounding_box()
    vp = pg.locator("#canvas").bounding_box()
    assert vp is not None
    check(
        "clicar no selo leva até a caixa",
        seen is not None
        and vp["x"] < seen["x"] < vp["x"] + vp["width"]
        and vp["y"] < seen["y"] < vp["y"] + vp["height"],
        seen,
    )
    # Reunir pelo menu Exibir; depois, sem caixa longe, o item fica indisponível.
    pg.locator(".top-menu", has_text="Exibir").click()
    pg.locator(".menu .menu-item", has_text="Etapas e caixas").hover()
    pg.locator(".menu .menu-item", has_text="Reunir caixas distantes").click()
    pg.wait_for_timeout(400)
    check(
        "Reunir traz a caixa de volta", pg.evaluate(NODE_POS, last)["x"] < 3000, pg.evaluate(NODE_POS, last)
    )
    pg.locator(".top-menu", has_text="Exibir").click()
    pg.locator(".menu .menu-item", has_text="Etapas e caixas").hover()
    item = pg.locator(".menu .menu-item", has_text="Reunir caixas distantes")
    check(
        "sem caixa longe, Reunir fica indisponível com o motivo",
        item.is_disabled() and "nenhuma caixa" in (item.get_attribute("title") or ""),
    )
    pg.keyboard.press("Escape")
    pg.keyboard.press("Escape")
    # Limite do arraste até a borda (CA-02): 10 s na borda levam a tela no máximo 1 tela além do fluxo.
    pg.evaluate("() => window.__CV.fitView()")
    pg.wait_for_timeout(300)
    box = pg.locator(f'.node[data-id="{ids[0]}"]').bounding_box()
    assert box is not None
    pg.mouse.move(box["x"] + 30, box["y"] + 14)
    pg.mouse.down()
    pg.mouse.move(vp["x"] + vp["width"] - 4, box["y"] + 14, steps=12)
    pg.wait_for_timeout(10000)
    held = pg.evaluate(NODE_POS, ids[0])
    pg.mouse.up()
    pg.wait_for_timeout(300)
    others = pg.evaluate(
        "(id) => Math.max(...window.__S.store.workflow.nodes.filter((n) => n.id !== id).map((n) => n.x + 188))",
        ids[0],
    )
    width_world = vp["width"] / pg.evaluate(VIEW)["zoom"]
    check(
        "arrastar até a borda para 1 tela além do fluxo",
        held["x"] <= others + width_world * 2.2,
        {"caixa": held, "fim do fluxo": others, "tela": width_world},
    )
    # A dica sai no começo do arraste e some sozinha em 7 s: confere a marca de "já mostrada" do navegador.
    check(
        "a dica do limite apareceu na primeira vez",
        pg.evaluate("() => localStorage.getItem('prodata.tips.arraste_limite')") == "true",
    )


# ---------------------------------------------------------------- spec 056: abas do Excel

UPLOAD_FILE = """async ([name, b64]) => { const bin = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const D = await import('/static/js/datasets.js');
  window.__up = D.uploadFiles([new File([bin], name, { type: 'application/octet-stream' })], { overwrite: true }); }"""


def _xlsx(path: Path, sheets: dict[str, list[list[Any]]], hidden: tuple[str, ...] = ()) -> str:
    import base64

    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
        if name in hidden:
            ws.sheet_state = "hidden"
    wb.save(path)
    return base64.b64encode(path.read_bytes()).decode()


VENDAS = {
    "Jan": [["loja", "valor"], ["A", 10], ["B", 20]],
    "Fev": [["loja", "valor", "desconto"], ["A", 11], ["C", 7, 1]],
    "Mar": [["loja", "valor"], ["B", 5]],
    "Vazia": [],
    "Notas": [["x"], ["y"]],
}


def _shots(pg: Page, name: str, clip: Any = None) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-{name}-{theme}.png"
        pg.screenshot(path=str(shot), clip=clip) if clip else pg.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def abas_excel(pg: Page) -> None:
    """RF-5601..5642 e CA-01..06: escolher as abas ao subir, abas na vista Dados e no painel, arrastar, empilhar, trocar."""
    folder = Path(tempfile.mkdtemp(prefix="abas-"))
    # CA-02: CSV não pergunta nada.
    pg.evaluate("""async () => { const D = await import('/static/js/datasets.js');
      await D.uploadFiles([new File(['a,b\\n1,2\\n'], 'simples.csv', { type: 'text/csv' })], { overwrite: true }); }""")
    pg.wait_for_timeout(500)
    check("CSV entra sem pergunta", pg.locator("dialog[open]").count() == 0)
    # CA-01: Excel de 5 abas (uma vazia, uma oculta) pergunta, com 3 marcadas.
    pg.evaluate(UPLOAD_FILE, ["vendas.xlsx", _xlsx(folder / "vendas.xlsx", VENDAS, hidden=("Notas",))])
    dlg = pg.locator("dialog[open]", has_text="Quais você quer usar?")
    dlg.wait_for(timeout=15000)
    marked = dlg.locator(".xs-row input:checked").count()
    tags = dlg.inner_text()
    check(
        "Excel com várias abas pergunta, com as abas com dados marcadas",
        marked == 3 and "vazia" in tags and "oculta no Excel" in tags,
        {"marcadas": marked},
    )
    dlg.locator(".xs-row", has_text="Fev").hover()
    check("passar o mouse mostra a prévia da aba", "desconto" in dlg.locator(".xs-preview").inner_text())
    _shots(pg, "abas-escolher")
    dlg.locator(".xs-row", has_text="Mar").locator("input").uncheck()
    dlg.locator("button", has_text="Usar as marcadas").click()
    pg.wait_for_function(
        "() => window.__S.store.datasets.find((d) => d.name === 'vendas.xlsx')?.decided", timeout=10000
    )
    chosen = pg.evaluate("() => window.__S.store.datasets.find((d) => d.name === 'vendas.xlsx').chosen")
    check("a escolha fica guardada", chosen == ["Jan", "Fev"], chosen)
    # Desde a spec 057 (T06), escolher as abas abre a prévia da leitura: fechada aqui, a escolha já está guardada.
    preview = pg.locator("dialog[open]", has=pg.locator("button", has_text="Adicionar ao fluxo"))
    preview.wait_for(timeout=10000)
    preview.locator("button", has_text="Cancelar").click()
    preview.wait_for(state="detached", timeout=5000)
    # Vista Dados: as abas embaixo do arquivo (RF-5611).
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".dv-sheet-item").first.wait_for(timeout=10000)
    items = pg.locator(".dv-sheet-item").all_inner_texts()
    check(
        "na vista Dados, as abas escolhidas aparecem embaixo do arquivo",
        len(items) == 2 and "Jan" in items[0] and "Fev" in items[1],
        items,
    )
    pg.locator(".dv-sheet-item", has_text="Fev").click()
    pg.locator(".dv-head h2", has_text="Fev").wait_for(timeout=10000)
    pg.wait_for_timeout(800)
    check("o detalhe da aba mostra a prévia da aba", "desconto" in pg.locator(".dv-body").inner_text())
    _shots(pg, "abas-dados")
    first_line = pg.locator(".dv-body").inner_text().splitlines()[0]
    check("o detalhe da aba não mostra texto solto", first_line.strip() != "null", first_line)
    pg.locator(".dv-head .link-btn", has_text="vendas.xlsx").click()
    pg.locator(".dv-sheet-row").first.wait_for(timeout=10000)
    head = pg.locator(".dv-head h2").inner_text()
    rows = pg.locator(".dv-sheet-row").count()
    check("o nome do arquivo no detalhe da aba abre o arquivo, com o resumo das abas",
          head.startswith("vendas.xlsx") and rows == 2, {"título": head, "abas": rows})  # fmt: skip
    # Painel Fontes do Designer, + da aba (RF-5613, RF-5621, CA-03).
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    base.new_flow(pg)
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    row = pg.locator(".dataset-item.dataset-sheet", has_text="Fev")
    row.wait_for(timeout=10000)
    check("o painel Fontes mostra as abas recuadas", pg.locator(".dataset-item.dataset-sheet").count() == 2)
    row.hover()
    row.locator("button[title*='Adicionar a aba']").click()
    pg.wait_for_timeout(400)
    made = pg.evaluate(
        "() => { const n = window.__S.store.workflow.nodes.at(-1); return { sheet: n.config.sheet, label: n.label }; }"
    )
    check("o + da aba cria o Input Data lendo a aba", made == {"sheet": "Fev", "label": "Fev"}, made)
    # Arrastar o arquivo: Como trazer as abas (RF-5622) — empilhar.
    pg.evaluate(
        "() => import('/static/js/excel_sheets.js').then((X) => X.dropSource('vendas.xlsx', null, 400, 300))"
    )
    bring = pg.locator("dialog[open]", has_text="Como trazer as abas")
    bring.wait_for(timeout=10000)
    bring.locator(".xb-shape", has_text="Empilhar").click()
    pg.wait_for_timeout(200)
    check("empilhar mostra as colunas e avisa a que falta em alguma aba",
          "desconto" in bring.locator(".xb-result").inner_text() and bring.locator(".xb-chip.warn").count() == 1)  # fmt: skip
    _shots(pg, "abas-trazer")
    bring.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(400)
    stacked = pg.evaluate("() => window.__S.store.workflow.nodes.at(-1).config.sheets")
    check("Empilhar cria uma caixa com as abas", stacked == ["Jan", "Fev"], stacked)
    # Uma caixa por aba, numa etapa com o nome do arquivo (CA-04).
    pg.evaluate(
        "() => import('/static/js/excel_sheets.js').then((X) => X.dropSource('vendas.xlsx', null, 900, 300))"
    )
    bring = pg.locator("dialog[open]", has_text="Como trazer as abas")
    bring.wait_for(timeout=10000)
    bring.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(500)
    stage = pg.evaluate("() => (window.__S.store.workflow.containers || []).map((c) => c.title)")
    check("Uma caixa por aba cria as caixas numa etapa com o nome do arquivo", "vendas.xlsx" in stage, stage)
    # Executar: empilhado com o total de linhas (CA-04) e a caixa diz a aba.
    base.run(pg)
    result = pg.evaluate("""() => { const wf = window.__S.store.workflow; const st = wf.nodes.find((n) => (n.config.sheets || []).length);
      const r = window.__S.store.execution.node_results[st.id]; return { rows: r?.anchors?.out?.row_count, status: r?.status }; }""")
    check("empilhado tem a soma das linhas das abas", result.get("rows") == 4, result)
    caption = pg.locator(".node", has_text="Fev").first.inner_text()
    check("a caixa mostra a aba no subtítulo", "aba Fev" in caption, caption)
    # Trocar a aba pelo botão direito (RF-5624).
    node = pg.evaluate("() => window.__S.store.workflow.nodes.find((n) => n.config.sheet === 'Fev').id")
    pg.locator(f'.node[data-id="{node}"]').click(button="right")
    pg.locator(".menu .menu-item", has_text="Trocar a aba").hover()
    pg.locator(".menu.submenu .menu-item", has_text="Jan").click()
    pg.wait_for_timeout(300)
    swapped = pg.evaluate(
        "id => { const n = window.__S.store.workflow.nodes.find((x) => x.id === id); return [n.config.sheet, n.label]; }",
        node,
    )
    check("Trocar a aba muda a aba e o nome automático", swapped == ["Jan", "Jan"], swapped)
    # Aba que sumiu do arquivo (CA-06).
    pg.evaluate("id => import('/static/js/excel_sheets.js').then((X) => X.setNodeSheet(id, 'Fev'))", node)
    pg.evaluate(
        UPLOAD_FILE,
        ["vendas.xlsx", _xlsx(folder / "vendas2.xlsx", {"Jan": VENDAS["Jan"], "Abr": VENDAS["Mar"]})],
    )
    pg.wait_for_timeout(1500)
    base.run(pg)
    err = pg.evaluate("id => window.__S.store.execution.node_results[id]?.error || ''", node)
    check(
        "aba que sumiu: a caixa diz o nome e as abas do arquivo",
        "A aba Fev não existe mais em vendas.xlsx" in err and "Jan, Abr" in err,
        err,
    )


# ---------------------------------------------------------------- spec 057: arquivo do fluxo e título da planilha

ID_RE = r"\bn_[a-z0-9]{6}\b"


def arquivo_fluxo(pg: Page) -> None:
    """RF-5701..5716, RF-5721..5722: extensão da marca, abrir pelo Windows (?abrir= e janela aberta), sem identificador."""
    import json as _json
    import re
    import urllib.parse

    folder = Path(tempfile.mkdtemp(prefix="fluxo-"))
    ext = pg.evaluate("() => window.__S.store.catalog.flow_ext")
    from prodata.brand import marca

    check("a marca do pacote grava com a extensão dela", ext == marca().flow_ext, ext)
    saved = pg.evaluate(
        """async (path) => { const wf = structuredClone(window.__S.store.workflow); wf.id = 'fluxo_conferencia'; wf.name = 'Fluxo da conferência';
          const r = await fetch('/api/files/workflow/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path, workflow: wf }) });
          return (await r.json()).path; }""",
        str(folder / "Fluxo da conferencia"),
    )
    check("Salvar sem extensão grava com a da marca", saved.endswith(ext), saved)
    # Dois cliques com o programa fechado: a primeira tela abre o fluxo (RF-5712).
    other = pg.context.browser.new_context(viewport={"width": 1500, "height": 950})  # type: ignore[union-attr]
    second = other.new_page()
    second.goto(f"{base.URL}?abrir={urllib.parse.quote(saved)}")
    second.evaluate("() => import('/static/js/store.js').then((S) => { window.__S = S; })")
    second.wait_for_function(
        "() => window.__S.store.workflow && window.__S.store.workflow.name === 'Fluxo da conferência'",
        timeout=60000,
    )
    tabs = second.locator(".wf-tab").all_inner_texts()
    check(
        "?abrir= abre o fluxo numa aba, já em primeiro plano",
        any("Fluxo da conferência" in t for t in tabs),
        tabs,
    )
    check("o endereço some depois de abrir", "abrir=" not in second.url, second.url)
    other.close()
    # Janela aberta: o desktop chama window.prodataOpenPath (RF-5713); um .prodata.json antigo também abre.
    legacy = folder / "antigo.prodata.json"
    data = _json.loads(Path(saved).read_text(encoding="utf-8"))
    data["id"], data["name"] = "fluxo_antigo", "Fluxo antigo"
    legacy.write_text(_json.dumps(data), encoding="utf-8")
    before = pg.locator(".wf-tab").count()
    pg.evaluate("p => window.prodataOpenPath(p)", str(legacy))
    pg.wait_for_function("() => window.__S.store.workflow.name === 'Fluxo antigo'", timeout=30000)
    check(
        "com a janela aberta, o fluxo abre numa aba nova (inclusive o .prodata.json antigo)",
        pg.locator(".wf-tab").count() == before + 1,
    )
    # Sem identificador interno na tela (RF-5721, RF-5722), no fluxo do exemplo (o de fora está protegido).
    pg.locator(".wf-tab").first.click()
    pg.wait_for_timeout(500)
    node = pg.evaluate("() => window.__S.store.workflow.nodes[0]?.id")
    if node:
        pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node)
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(400)
    visible = pg.evaluate("() => document.body.innerText")
    check(
        "nenhum identificador interno (n_xxxxxx) aparece na tela",
        not re.search(ID_RE, visible),
        re.findall(ID_RE, visible)[:3],
    )
    if node:
        pg.locator(f'.node[data-id="{node}"]').click(button="right")
        item = pg.locator(".menu .menu-item", has_text="Copiar o identificador")
        check("o menu da caixa tem Copiar o identificador", item.count() == 1)
        pg.keyboard.press("Escape")
    _shots(pg, "configurar-sem-id")


_DROP_JS = """async ([name, text]) => {
  const dt = new DataTransfer();
  dt.items.add(new File([text], name, { type: 'application/json' }));
  const target = document.querySelector('#canvas');
  const box = target.getBoundingClientRect();
  const at = { clientX: box.left + box.width / 2, clientY: box.top + box.height / 2, bubbles: true, cancelable: true, dataTransfer: dt };
  target.dispatchEvent(new DragEvent('dragover', at));
  target.dispatchEvent(new DragEvent('drop', at));
}"""


def fluxo_json(pg: Page) -> None:
    """Spec 057, RF-5751..5754 e CA-07: salvar e abrir como .json; Salvar como sugere .json para fluxo .json; arrastar
    um .json de dados cria o Input Data e um .json de fluxo não (no navegador, explica como abrir)."""
    import json as _json

    folder = Path(tempfile.mkdtemp(prefix="fluxo-json-"))
    saved = pg.evaluate(
        """async (path) => { const wf = structuredClone(window.__S.store.workflow); wf.id = 'fluxo_json'; wf.name = 'Fluxo em JSON';
          const r = await fetch('/api/files/workflow/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path, workflow: wf }) });
          return (await r.json()).path; }""",
        str(folder / "Fluxo em JSON.json"),
    )
    check("Salvar com .json grava Fluxo em JSON.json", saved.endswith("Fluxo em JSON.json"), saved)
    pg.evaluate("p => window.prodataOpenPath(p)", saved)
    pg.wait_for_function("() => window.__S.store.workflow.name === 'Fluxo em JSON'", timeout=30000)
    path = pg.evaluate("() => window.__S.store.filePath")
    check("o .json abre numa aba e o Salvar grava nele", str(path).endswith(".json"), path)
    pg.keyboard.press("Control+Shift+S")
    field = pg.locator(".dialog input.input.mono").last
    field.wait_for(timeout=5000)
    value = field.input_value()
    help_text = pg.locator(".dialog .field-help").last.inner_text()
    check(
        "Salvar como de um fluxo .json sugere .json",
        value.endswith("Fluxo_em_JSON.json") or value.endswith(".json"),
        value,
    )
    check("o campo do caminho diz que .json salva como JSON", ".json" in help_text, help_text)
    field.fill(
        "D:\\Fluxos\\Fluxo_em_JSON.json"
    )  # o print não mostra a pasta temporária (com o nome do usuário)
    _shots(pg, "salvar-como-json")
    pg.keyboard.press("Escape")
    pg.locator(".wf-tab").first.click()
    pg.wait_for_timeout(400)
    count = lambda: pg.evaluate("() => window.__S.store.workflow.nodes.length")  # noqa: E731
    before = count()
    flow_text = Path(saved).read_text(encoding="utf-8")
    pg.evaluate(_DROP_JS, ["outro_fluxo.json", flow_text])
    pg.wait_for_timeout(1500)
    toasts = " ".join(pg.locator(".toast-title").all_inner_texts())
    check("arrastar um .json de fluxo não cria Input Data", count() == before, count() - before)
    check("no navegador, explica como abrir o fluxo", "Abrir arquivo" in toasts, toasts)
    pg.evaluate(_DROP_JS, ["clientes.json", _json.dumps([{"cliente": "Ana", "valor": 10}])])
    pg.wait_for_function(f"() => window.__S.store.workflow.nodes.length === {before + 1}", timeout=30000)
    added = pg.evaluate("() => window.__S.store.workflow.nodes.at(-1)")
    check(
        "arrastar um .json de dados cria o Input Data",
        added["type"] == "io.input_data" and "clientes" in str(added["config"].get("dataset")),
        added,
    )


TITLE_SHEETS = {
    "PC": [
        ["Lista de jogos PC"],
        ["Número", "Jogo", "Status", "Nota", "Rejogável"],
        [1, "Divinity", "Finalizado", 9, "Sim"],
        [2, "Inside", "Finalizado", 9, "Não"],
    ],
    "Xbox One": [
        ["Lista de jogos Xbox"],
        ["Número", "Jogo", "Status", "Nota", "Rejogável"],
        [1, "Halo", "Finalizado", 8, "Sim"],
    ],
    "Notas": [["Número", "Texto", "Autor", "Data"], [1, "a", "b", "c"]],
}


def titulo_planilha(pg: Page) -> None:
    """RF-5731..5734: prévia com as abas depois de escolher, faixa do título com Usar, no Configurar e na vista Dados."""
    folder = Path(tempfile.mkdtemp(prefix="titulo-"))
    pg.evaluate(UPLOAD_FILE, ["jogos.xlsx", _xlsx(folder / "jogos.xlsx", TITLE_SHEETS)])
    chooser = pg.locator("dialog[open]", has_text="Quais você quer usar?")
    chooser.wait_for(timeout=15000)
    chooser.locator(".xs-row", has_text="Notas").locator("input").uncheck()
    chooser.locator("button", has_text="Usar as marcadas").click()
    prev = pg.locator("dialog[open] .preview-layout")
    prev.wait_for(timeout=15000)
    pg.locator("dialog[open] .header-hint").wait_for(timeout=15000)
    active = pg.locator("dialog[open] .sheet-tab.active").inner_text()
    left_out = pg.locator("dialog[open] .sheet-tab.left-out").all_inner_texts()
    check(
        "depois de escolher as abas, a prévia abre na primeira escolhida, com as guias",
        active == "PC" and left_out == ["Notas"],
        {"ativa": active, "de fora": left_out},
    )
    hint = pg.locator("dialog[open] .header-hint").inner_text()
    check(
        "a faixa cita o título e a linha onde a tabela começa",
        "Lista de jogos PC" in hint and "linha 2" in hint,
        hint,
    )
    _shots(pg, "titulo-previa")
    pg.locator("dialog[open] .header-hint button", has_text="Usar").click()
    pg.wait_for_function(
        "() => [...document.querySelectorAll('dialog[open] .preview-table th .th-name')].some((t) => t.textContent.startsWith('Número'))",
        timeout=15000,
    )
    check("Usar refaz a prévia com o cabeçalho certo", pg.locator("dialog[open] .header-hint").count() == 0)
    # A outra aba tem o mesmo desenho: com a linha já pulada, o cabeçalho sai certo e não há o que sugerir.
    pg.locator("dialog[open] .sheet-tab", has_text="Xbox One").click()
    pg.wait_for_function(
        "() => [...document.querySelectorAll('dialog[open] .preview-table td')].some((t) => t.textContent === 'Halo')",
        timeout=15000,
    )
    check(
        "trocar de aba mantém a linha pulada e não sugere de novo",
        pg.locator("dialog[open] .header-hint").count() == 0,
    )
    pg.locator("dialog[open] button", has_text="Cancelar").click()
    # Configurar: caixa lendo a aba PC sem pular nada mostra a faixa; Usar muda Pular linhas iniciais.
    base.new_flow(pg)
    nid = pg.evaluate(
        "() => window.__A.addNode('io.input_data', 200, 200, { dataset: 'jogos.xlsx', sheet: 'PC' }).id"
    )
    base.run(pg)
    base.configure(pg, nid)
    banner = pg.locator("#leftPanel .header-hint")
    banner.wait_for(timeout=15000)
    _shots(pg, "titulo-configurar")
    banner.locator("button", has_text="Usar").click()
    pg.wait_for_timeout(300)
    check(
        "no Configurar, Usar muda Pular linhas iniciais",
        pg.evaluate("id => window.__S.store.workflow.nodes.find((n) => n.id === id).config.skip_rows", nid)
        == 1,
    )
    # Vista Dados: Usar ao adicionar ao fluxo; a próxima caixa já vem assim.
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".dv-sheet-item", has_text="Xbox One").click()
    dv = pg.locator(".dv-body .header-hint")
    dv.wait_for(timeout=15000)
    _shots(pg, "titulo-dados")
    dv.locator("button", has_text="Usar ao adicionar ao fluxo").click()
    pg.wait_for_timeout(800)
    check(
        "na vista Dados, a prévia passa a mostrar o cabeçalho certo",
        "Número" in pg.locator(".dv-body").inner_text(),
    )
    pg.locator(".dv-head-actions button", has_text="Adicionar ao fluxo").click()
    pg.wait_for_timeout(600)
    made = pg.evaluate(
        "() => { const n = window.__S.store.workflow.nodes.at(-1); return [n.config.sheet, n.config.skip_rows]; }"
    )
    check(
        "a caixa criada da vista Dados já vem com a tabela começando na linha certa",
        made == ["Xbox One", 1],
        made,
    )


def limites(pg: Page) -> None:
    """Spec 052 T04 (RF-5231..5234): Execução do fluxo… (botão Executar e Arquivo), Avançado da caixa e Mudar o limite."""
    base.new_flow(pg)
    nid = pg.evaluate(
        "() => window.__A.addNode('prep.sort', 220, 180, { sorts: [{ column: 'valor', descending: false }] }).id"
    )
    # Menu do botão Executar tem Execução do fluxo…
    pg.locator("#topActions .run-arrow").click()
    menu_item = pg.locator(".menu-item", has_text="Execução do fluxo")
    menu_item.wait_for(timeout=5000)
    menu_item.click()
    dlg = pg.locator("dialog[open]")
    dlg.wait_for(timeout=5000)
    # O Modo chegou na spec 053 (T04) e o Perfil, na 054 (T06).
    dlg_text = dlg.inner_text()
    check(
        "diálogo Execução do fluxo mostra o Modo (053) e o Perfil (054)",
        "modo de execução" in dlg_text.lower() and "perfil" in dlg_text.lower(),
        dlg_text,
    )
    # Escolhe 15 min e 2 GB para conferir visual e resumo nos dois temas.
    dlg.locator(".run-cfg-preset", has_text="15 min").click()
    dlg.locator(".run-cfg-preset", has_text="2 GB").click()
    summary = dlg.locator(".run-cfg-summary").inner_text()
    check(
        "diálogo Execução do fluxo mostra resumo com o modo, o perfil, 15 min e 2 GB",
        "15 min" in summary
        and "2 GB" in summary
        and "modo automático" in summary.lower()
        and "perfil do programa" in summary.lower(),
        summary,
    )
    _shots(pg, "execucao-fluxo")
    dlg.locator("button", has_text="Aplicar").click()
    pg.wait_for_timeout(300)
    saved = pg.evaluate("() => window.__S.store.workflow.execution")
    check(
        "Aplicar guarda execution no fluxo e acende o indicador no botão Executar",
        saved == {"limit_seconds": 900, "limit_memory_mb": 2048, "mode": "auto", "profile": "program"}
        and pg.locator("#topActions .run-split.has-custom").count() == 1,
        saved,
    )
    # Menu Arquivo também tem Execução do fluxo… e Restaurar padrão remove execution.
    pg.locator("#topActions .top-menu", has_text="Arquivo").click()
    pg.locator(".menu-item", has_text="Execução do fluxo").click()
    dlg.wait_for(timeout=5000)
    dlg.locator("button", has_text="Restaurar padrão").click()
    dlg.locator("button", has_text="Aplicar").click()
    pg.wait_for_timeout(200)
    check(
        "Restaurar padrão remove execution do fluxo e apaga o indicador",
        pg.evaluate("() => window.__S.store.workflow.execution === undefined")
        and pg.locator("#topActions .run-split.has-custom").count() == 0,
    )
    # Avançado da caixa tem Tempo máximo, Memória máxima, Rodar isolada e a nota de auto-isolamento.
    base.configure(pg, nid)
    adv = pg.locator("#leftPanel details.form-section", has_text="Avançado")
    adv.locator("summary").click()
    adv_text = adv.inner_text()
    auto_note = adv.locator(".auto-isolate-note")
    check(
        "Avançado da caixa mostra Tempo máximo, Memória máxima e Rodar isolada (sem nota quando limite é 0)",
        "Tempo máximo" in adv_text
        and "Memória máxima" in adv_text
        and "Rodar isolada" in adv_text
        and auto_note.is_hidden(),
        adv_text,
    )
    adv.locator("input[type=number]").first.fill("60")
    adv.locator("input[type=number]").first.dispatch_event("change")
    pg.wait_for_timeout(150)
    check(
        "Com limite próprio na caixa isolável, mostra nota de auto-isolamento abaixo dos limites",
        auto_note.is_visible()
        and auto_note.inner_text().strip()
        == "Com limite próprio, esta caixa roda isolada para o limite valer na hora.",
    )
    adv.locator("input[type=number]").first.fill("0")
    adv.locator("input[type=number]").first.dispatch_event("change")
    pg.wait_for_timeout(150)
    check("Ao zerar o limite próprio, a nota some", auto_note.is_hidden())
    # Caixa não isolável (Output Data) com limite próprio NÃO mostra a nota.
    out_id = pg.evaluate("() => window.__A.addNode('io.output_data', 480, 180, { limit_seconds: 60 }).id")
    base.configure(pg, out_id)
    out_adv = pg.locator("#leftPanel details.form-section", has_text="Avançado")
    out_adv.locator("summary").click()
    check(
        "Caixa não isolável com limite próprio não mostra a nota",
        out_adv.locator(".auto-isolate-note").count() == 0,
    )
    base.configure(pg, nid)
    # Banner de erro de limite mostra sugestão e botão Mudar o limite.
    pg.evaluate(
        """(id) => {
          window.__S.store.execution = {
            workflow_id: window.__S.store.workflow.id,
            total_elapsed_ms: 1200,
            node_results: {
              [id]: {
                status: 'error',
                error: 'Passou do limite de memória de 2 GB (pico ~2,3 GB).',
                annotation: 'Passou do limite de memória',
                elapsed_ms: 1200,
                anchors: {},
                extra: { limit_hit: { kind: 'memory', scope: 'workflow', limit: 2048, peak_bytes: 2469606195, peak_exact: false,
                  hint: 'Filtre linhas ou escolha só as colunas necessárias antes desta caixa, ou aumente o limite.' } },
              },
            },
            edge_telemetry: {}, bi_widgets: [], logs: [], perf_warnings: [],
          };
          window.__S.emit('execution');
        }""",
        nid,
    )
    pg.wait_for_timeout(300)
    btn = pg.locator("#leftPanel .banner-error button", has_text="Mudar o limite")
    check("erro de limite mostra o botão Mudar o limite", btn.count() == 1)
    _shots(pg, "limite-erro")
    btn.click()
    dlg.wait_for(timeout=5000)
    check("Mudar o limite (escopo fluxo) abre Execução do fluxo", dlg.count() == 1)
    dlg.locator("button", has_text="Cancelar").click()


def retomar(pg: Page) -> None:
    """Spec 052 T05 (RF-5241..5244): Continuar de onde parou, banner 'do disco, da execução de HH:MM' e Limpar cache."""
    base.new_flow(pg)
    ids = pg.evaluate(
        """() => {
          const A = window.__A;
          const a = A.addNode('io.text_input', 100, 180, { table: { columns: ['valor'], rows: [['10'], ['20']] }, __label: 'Base' }).id;
          const b = A.addNode('prep.select', 360, 180, { __label: 'Preparar' }).id;
          const c = A.addNode('prep.formula', 620, 180, { formulas: [{ target: 'new', column: 'dobro', type: 'Auto', expression: '[sumiu] * 2' }], __label: 'Calcular' }).id;
          const d = A.addNode('prep.select', 880, 180, { __label: 'Final' }).id;
          A.connect(a, 'out', b, 'in'); A.connect(b, 'out', c, 'in'); A.connect(c, 'out', d, 'in');
          return { a, b, c, d };
        }"""
    )
    base.run(pg)
    base.configure(pg, ids["c"])
    err_resume = pg.locator("#leftPanel .banner-error button", has_text="Continuar de onde parou")
    check("caixa com erro oferece Continuar de onde parou", err_resume.count() == 1)
    # Menu do botão Executar oferece Continuar de onde parou no topo.
    pg.locator("#topActions .run-arrow").click()
    menu_resume = pg.locator(".menu .menu-item", has_text="Continuar de onde parou")
    check("menu do botão Executar oferece Continuar de onde parou", menu_resume.count() == 1)
    _shots(pg, "retomar-menu")
    pg.keyboard.press("Escape")
    # Corrige a caixa c e continua de onde parou pelo botão do banner.
    pg.evaluate(
        """(id) => window.__S.mutate((wf) => {
          wf.nodes.find((n) => n.id === id).config.formulas[0].expression = '[valor] * 2';
        }, { affects: [id] })""",
        ids["c"],
    )
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.locator("#topActions .run-arrow").click()
    pg.locator(".menu .menu-item", has_text="Continuar de onde parou").click()
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=20000
    )
    pg.wait_for_timeout(400)
    statuses = pg.evaluate(
        "ids => ids.map((id) => window.__S.store.execution.node_results[id]?.status)",
        [ids["a"], ids["b"], ids["c"], ids["d"]],
    )
    check(
        "Continuar de onde parou reaproveita a/b e executa c/d",
        statuses == ["cached", "cached", "executed", "executed"],
        statuses,
    )
    # Banner da caixa restaurada do disco mostra 'do disco, da execução de HH:MM'.
    pg.evaluate(
        """(id) => {
          const r = window.__S.store.execution.node_results[id];
          r.status = 'cached';
          r.extra = { ...(r.extra || {}), from_disk: true, disk_note: 'do disco, da execução de 14:32' };
          window.__S.emit('execution');
        }""",
        ids["b"],
    )
    base.configure(pg, ids["b"])
    pg.wait_for_timeout(300)
    banner_text = pg.locator("#leftPanel .banner-success").inner_text()
    check(
        "caixa restaurada do disco mostra 'do disco, da execução de 14:32'",
        "do disco, da execução de 14:32" in banner_text,
        banner_text,
    )
    _shots(pg, "retomar-disco")
    # Limpar o cache deste fluxo pelo menu do botão Executar.
    pg.locator("#topActions .run-arrow").click()
    pg.locator(".menu .menu-item", has_text="Limpar o cache deste fluxo").click()
    pg.locator("#toasts", has_text="Cache deste fluxo limpo").wait_for(timeout=5000)
    check("Limpar o cache deste fluxo confirma com toast", True)


def fila(pg: Page) -> None:
    """Spec 052 T07 (RF-5201..5203, CA-01): fila na aba e na barra, navegar entre abas e Sair da fila."""
    # Aba A: Vendas do mês (SQL lento isolado para segurar a vez enquanto testamos a fila).
    base.new_flow(pg)
    pg.evaluate(
        """() => {
          const A = window.__A;
          window.__S.mutate((wf) => { wf.name = 'Vendas do mês'; });
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['1']] }, __label: 'Base' }).id;
          const q = A.addNode('transform.sql_query', 380, 180, {
            sql: 'SELECT COUNT(*) AS n FROM range(8000000000) t(i) WHERE i % 7 = 3',
            isolate: true, __label: 'Cálculo pesado',
          }).id;
          A.connect(a, 'out', q, 'in');
        }"""
    )
    # Aba B: Relatório (rápido, roda uma vez antes para ter resultado guardado durante a espera).
    pg.locator(".wf-tab-new").click()
    pg.wait_for_timeout(400)
    id_b = pg.evaluate(
        """() => {
          const A = window.__A;
          window.__S.mutate((wf) => { wf.name = 'Relatório'; });
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['10'], ['20']] }, __label: 'Dados' }).id;
          const s = A.addNode('prep.select', 380, 180, { __label: 'Saída' }).id;
          A.connect(a, 'out', s, 'in');
          return s;
        }"""
    )
    base.run(pg)
    # Volta para a aba A (trocar para aba sem execução já dispara a execução; se ainda estiver parado, clica em Executar).
    tab_a = pg.locator(".wf-tab", has_text="Vendas do mês")
    tab_b = pg.locator(".wf-tab", has_text="Relatório")
    tab_a.click()
    pg.wait_for_timeout(300)
    if pg.locator("#topActions .run-main").inner_text().strip() == "Executar":
        pg.locator("#topActions .run-main").click()
    tab_a.locator(".wf-tab-badge.running").wait_for(timeout=8000)
    # RF-5203 / CA-01: troca para a aba B enquanto A roda e confere resultado guardado acessível.
    tab_b.click()
    pg.wait_for_timeout(300)
    check(
        "trocar para a aba B enquanto A executa mantém o resultado guardado visível",
        pg.evaluate("id => window.__S.store.execution?.node_results?.[id]?.status === 'executed'", id_b),
    )
    # Dispara B: entra na fila.
    pg.locator("#topActions .run-main").click()
    tab_b.locator(".wf-tab-badge.queued").wait_for(timeout=10000)
    status_txt = pg.locator("#statusbar .status-left").inner_text()
    btn_txt = pg.locator("#topActions .run-main").inner_text().strip()
    check(
        "aba B mostra selo 'na fila', barra mostra 'Na fila: 1º, depois de Vendas do mês' e botão vira 'Sair da fila'",
        "Na fila: 1º, depois de Vendas do mês" in status_txt
        and btn_txt == "Sair da fila"
        and tab_a.locator(".wf-tab-badge.running").count() == 1,
        {"status": status_txt, "btn": btn_txt},
    )
    _shots(pg, "fila")
    # Sair da fila tira B sem erro.
    pg.locator("#topActions .run-main").click()
    pg.locator("#toasts", has_text="Saiu da fila").wait_for(timeout=8000)
    pg.wait_for_timeout(300)
    check(
        "Sair da fila devolve o botão para Executar",
        pg.locator("#topActions .run-main").inner_text().strip() == "Executar",
    )
    # Coloca B na fila de novo, para A e confirma que B entra e conclui automaticamente.
    pg.locator("#topActions .run-main").click()
    tab_b.locator(".wf-tab-badge.queued").wait_for(timeout=10000)
    tab_a.click()
    pg.wait_for_timeout(200)
    pg.locator("#topActions .run-main").click()  # Parar em A
    tab_b.click()
    pg.wait_for_function("() => !window.__S.store.running", timeout=15000)
    pg.wait_for_timeout(400)
    check(
        "quando A para, B sai da fila e executa até o fim",
        pg.evaluate(
            "id => window.__S.store.execution?.node_results?.[id]?.status in {executed:1, cached:1}", id_b
        ),
    )


def parar_isolada(pg: Page) -> None:
    """Spec 052 T07 (RF-5221, RF-5222, CA-02): Parar encerra caixa isolada rápido e mostra mensagem no processo principal."""
    base.new_flow(pg)
    ids = pg.evaluate(
        """() => {
          const A = window.__A;
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['1']] }, __label: 'Base' }).id;
          const q = A.addNode('transform.sql_query', 380, 180, {
            sql: 'SELECT COUNT(*) AS n FROM range(8000000000) t(i) WHERE i % 7 = 3',
            isolate: true, __label: 'SQL lento',
          }).id;
          const c = A.addNode('prep.select', 640, 180, { __label: 'Final' }).id;
          A.connect(a, 'out', q, 'in'); A.connect(q, 'out', c, 'in');
          return { a, q, c };
        }"""
    )
    pg.locator("#topActions .run-main").click()
    pg.wait_for_function("(id) => window.__S.store.progress?.running === id", arg=ids["q"], timeout=15000)
    t0 = pg.evaluate("() => performance.now()")
    pg.locator("#topActions .run-main").click()  # Parar
    pg.wait_for_function("() => !window.__S.store.running", timeout=10000)
    elapsed_ms = pg.evaluate("(t0) => performance.now() - t0", t0)
    st = pg.evaluate(
        "ids => ids.map((id) => window.__S.store.execution?.node_results?.[id]?.status)",
        [ids["a"], ids["q"], ids["c"]],
    )
    check(
        "Parar encerra caixa isolada rápido e deixa a seguinte como não executada",
        elapsed_ms < 4000 and st[0] in ("executed", "cached") and st[2] == "skipped",
        {"ms": round(elapsed_ms), "status": st},
    )
    # RF-5222: caixa REAL no processo principal (sem isolar) que demora alguns segundos + clique real em Parar.
    pg.evaluate("() => document.querySelectorAll('.run-notice, .toast').forEach((e) => e.remove())")
    base.new_flow(pg)
    ids_main = pg.evaluate(
        """() => {
          const A = window.__A;
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['1']] }, __label: 'Base' }).id;
          const q = A.addNode('transform.sql_query', 380, 180, {
            sql: 'SELECT COUNT(*) AS n FROM range(900000000) t(i) WHERE i % 7 = 3',
            __label: 'Consolidação SQL',
          }).id;
          const c = A.addNode('prep.select', 640, 180, { __label: 'Final' }).id;
          A.connect(a, 'out', q, 'in'); A.connect(q, 'out', c, 'in');
          return { a, q, c };
        }"""
    )
    pg.locator("#topActions .run-main").click()
    pg.wait_for_function(
        "(id) => window.__S.store.progress?.running === id", arg=ids_main["q"], timeout=15000
    )
    pg.locator("#topActions .run-main").click()  # Parar durante a caixa real no processo principal
    pg.locator("#statusbar .status-left", has_text="Parando depois de Consolidação SQL").wait_for(
        timeout=8000
    )
    bar_text = pg.locator("#statusbar .status-left").inner_text()
    btn = pg.locator("#topActions .run-main")
    btn_text = btn.inner_text().strip()
    check(
        "barra mostra mensagem real de RF-5222 ('Parando depois de Consolidação SQL…' com tempo) e botão mostra 'Parando…'",
        "Parando depois de Consolidação SQL (esta caixa não pode ser interrompida no meio) · " in bar_text
        and btn_text == "Parando…"
        and btn.is_disabled(),
        {"bar": bar_text, "btn": btn_text},
    )
    _shots(pg, "parar-msg")
    # Ao terminar a caixa no processo principal, tudo volta ao normal e a caixa seguinte não executa.
    pg.wait_for_function("() => !window.__S.store.running", timeout=30000)
    pg.wait_for_timeout(300)
    st_main = pg.evaluate(
        "ids => ids.map((id) => window.__S.store.execution?.node_results?.[id]?.status)",
        [ids_main["a"], ids_main["q"], ids_main["c"]],
    )
    bar_after = pg.locator("#statusbar .status-left").inner_text()
    check(
        "ao terminar, botão volta para Executar, barra volta ao normal e Final fica não executado",
        pg.locator("#topActions .run-main").inner_text().strip() == "Executar"
        and not pg.locator("#topActions .run-main").is_disabled()
        and "Parando depois de" not in bar_after
        and st_main == ["executed", "executed", "skipped"],
        {"bar_after": bar_after, "status": st_main},
    )


# ---------------------------------------------------------------- spec 053: estimativa antes de ler (T01)

PORT_MEM = 8793


def _big_csv(folder: Path) -> Path:
    csv = folder / "vendas_grandes.csv"
    lines = ["id;cliente;uf;valor;obs"]
    lines += [f"{i};Cliente {i % 997} da Silva;{('SP', 'RJ', 'MG')[i % 3]};{i * 1.37 % 9999:.2f};texto {i}"
              for i in range(120_000)]  # fmt: skip
    csv.write_text("\n".join(lines), encoding="utf-8")
    return csv


def _small_memory_server(page_of: Page, port: int, prefix: str) -> tuple[Any, Page]:
    """Um servidor com 2 MB de memória para os resultados e um CSV de verdade (120 mil linhas) já na lista."""
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    csv = _big_csv(folder)
    server = base.start_server(folder / "dados", port, "ana", {"PRODATA_CACHE_MEMORY_MB": "2"})
    page = page_of.context.new_page()
    resp = page.request.post(  # antes de abrir a tela: a lista de fontes já vem com o arquivo
        f"http://127.0.0.1:{port}/api/datasets",
        multipart={"file": {"name": csv.name, "mimeType": "text/csv", "buffer": csv.read_bytes()}},
    )
    check("o CSV de 120 mil linhas sobe", resp.ok, resp.status)
    base.ready(page, f"http://127.0.0.1:{port}/")
    return server, page


def _open_run_settings(page: Page) -> Locator:
    page.locator("#topActions .run-arrow").click()
    page.locator(".menu-item", has_text="Execução do fluxo").click()
    dlg = page.locator("dialog[open]", has=page.locator(".rm-modes"))
    dlg.wait_for(timeout=5000)
    return dlg


def _run_and_wait_ask(page: Page) -> Locator:
    page.evaluate(  # sem esperar: o Executar só termina depois da resposta à pergunta
        "() => { import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run()); }"
    )
    mem = page.locator("dialog[open]", has=page.locator(".mem-bar"))
    mem.wait_for(timeout=60000)
    return mem


def _wait_run(page: Page) -> dict[str, Any]:
    page.wait_for_function(
        "() => !window.__S.store.running && Object.values(window.__S.store.execution?.node_results || {})"
        ".some((r) => r.status === 'executed')",
        timeout=120000,
    )
    report: dict[str, Any] = page.evaluate("() => window.__S.store.execution")
    return report


def memoria_estimada(pg: Page) -> None:
    """RF-5301..5303, CA-01: no modo Memória (escolhido no diálogo), Executar para antes de ler com a pergunta
    (estimativa, o que cabe, a memória) e os três botões; Usar o modo grande volume executa em partes, só naquela
    execução; Continuar assim mesmo lê e guarda a estimativa."""
    server, page = _small_memory_server(pg, PORT_MEM, "conferir-memoria-")
    try:
        base.new_flow(page)
        page.evaluate(
            "() => window.__A.addNode('io.input_data', 240, 200, { dataset: 'vendas_grandes.csv' })"
        )
        dlg = _open_run_settings(page)
        dlg.locator(".rm-mode[data-mode=memory]").click()
        dlg.locator("button", has_text="Aplicar").click()
        check("o modo Memória fica no fluxo",
              page.evaluate("() => window.__S.store.workflow.execution?.mode") == "memory")  # fmt: skip
        mem = _run_and_wait_ask(page)
        text = mem.inner_text()
        check(
            "a pergunta vem antes de ler, com a estimativa, o que cabe e a memória do computador",
            "pode não caber na memória" in text and "deve ocupar cerca de" in text
            and "Cabe agora" in text and "do computador" in text,
            text,
        )  # fmt: skip
        check(
            "a pergunta tem Parar, Continuar assim mesmo e Usar o modo grande volume (o CSV lê em partes)",
            mem.locator("button", has_text="Parar").count() == 1
            and mem.locator("button", has_text="Continuar assim mesmo").count() == 1
            and mem.locator("button.btn-primary", has_text="Usar o modo grande volume").count() == 1
            and "Vale só para esta execução" in text,
            text,
        )  # fmt: skip
        check(
            "a dica do CNPJ (filtro na fonte) não aparece numa fonte comum",
            "UF, município" not in text,
            text,
        )
        _shots(page, "memoria-pergunta")
        mem.locator("button", has_text="Usar o modo grande volume").click()
        report = _wait_run(page)
        result = next(iter(report["node_results"].values()))
        check(
            "Usar o modo grande volume executa em partes, sem perguntar de novo",
            result["status"] == "executed" and {k: report["run_mode"][k] for k in ("mode", "setting", "reason")} == {"mode": "large", "setting": "large", "reason": ""},
            report.get("run_mode"),
        )  # fmt: skip
        notice = page.locator(".run-notice").last
        check("o aviso de fim diz que rodou no modo grande volume",
              "no modo grande volume" in notice.inner_text(), notice.inner_text())  # fmt: skip
        check("a resposta não muda o modo do fluxo",
              page.evaluate("() => window.__S.store.workflow.execution?.mode") == "memory")  # fmt: skip
        # o resultado ficou guardado (a próxima execução não leria nada): limpa o cache pelo menu, como a pessoa faria
        page.locator("#topActions .run-arrow").click()
        page.locator(".menu-item", has_text="Limpar o cache deste fluxo").click()
        page.locator(".toast", has_text="Cache deste fluxo limpo").wait_for(timeout=10000)
        mem = _run_and_wait_ask(page)  # e a próxima leitura pergunta de novo
        mem.locator("button", has_text="Continuar assim mesmo").click()
        report = _wait_run(page)
        result = next(iter(report["node_results"].values()))
        check(
            "Continuar assim mesmo lê o arquivo e a estimativa fica no relatório da caixa",
            result["status"] == "executed" and result["extra"].get("estimativa", {}).get("bytes", 0) > 0
            and report["run_mode"]["mode"] == "memory",
            result.get("error"),
        )  # fmt: skip
    finally:
        page.close()
        base.stop_server(server)


PORT_MODE = 8794


def modo_grande_volume(pg: Page) -> None:
    """RF-5311, RF-5314: o diálogo com os três modos (desenho e frase), a lista das caixas que precisam da tabela
    inteira (levando à caixa) e o Automático escolhendo o grande volume quando a fonte não cabe, com o motivo no Log."""
    server, page = _small_memory_server(pg, PORT_MODE, "conferir-modo-")
    try:
        base.new_flow(page)
        ids = page.evaluate(
            """() => {
              const a = window.__A.addNode('io.input_data', 160, 200, { dataset: 'vendas_grandes.csv' });
              const s = window.__A.addNode('transform.summarize', 420, 200,
                { group_by: ['uf'], aggregations: [{ agg: 'count_all' }] });
              const m = window.__A.addNode('prep.multirow', 420, 380, { recipe: 'diff', base: 'valor', column: 'variacao' });
              window.__A.connect(a.id, 'out', s.id, 'in');
              window.__A.connect(a.id, 'out', m.id, 'in');
              return { a: a.id, s: s.id, m: m.id };
            }"""
        )
        dlg = _open_run_settings(page)
        cards = dlg.locator(".rm-mode[data-mode]")
        check(
            "três modos, cada um com o desenho e a frase; Automático é o padrão e vem marcado",
            cards.count() == 3 and dlg.locator(".rm-mode[data-mode] .rm-art svg").count() == 3
            and dlg.locator('.rm-mode[data-mode][aria-checked="true"]').inner_text().startswith("Automático")
            and "padrão" in dlg.locator('.rm-mode[data-mode][aria-checked="true"]').inner_text(),
            dlg.inner_text(),
        )  # fmt: skip
        whole = dlg.locator(".rm-whole")
        whole.locator(".rm-whole-box").first.wait_for(timeout=10000)
        check(
            "no Automático, a lista das caixas que trabalham com a tabela inteira, com o motivo",
            whole.locator(".rm-whole-box").count() == 1
            and "tabela inteira" in whole.inner_text()
            and "ainda não lê em partes" in whole.inner_text(),
            whole.inner_text(),
        )
        _shots(page, "modo-execucao")
        dlg.locator(".rm-mode[data-mode=memory]").click()
        check("no Memória, a lista some", whole.is_hidden())
        dlg.locator(".rm-mode[data-mode=memory]").press("ArrowDown")  # as setas mudam a escolha
        check("as setas passam para o Grande volume",
              dlg.locator('.rm-mode[data-mode][aria-checked="true"]').inner_text().startswith("Grande volume")
              and whole.is_visible())  # fmt: skip
        summary = dlg.locator(".run-cfg-summary").inner_text()
        check("o resumo diz o modo", "modo grande volume" in summary.lower(), summary)
        dlg.locator("button", has_text="Restaurar padrão").click()
        check("Restaurar padrão volta ao Automático",
              dlg.locator('.rm-mode[data-mode][aria-checked="true"]').inner_text().startswith("Automático"))  # fmt: skip
        whole.locator(".rm-whole-box").first.click()
        page.wait_for_timeout(300)
        check(
            "a caixa da lista leva à caixa no desenho (o diálogo fecha e a caixa fica selecionada)",
            page.locator("dialog[open]", has=page.locator(".rm-modes")).count() == 0
            and page.evaluate("() => window.__S.store.selection.nodeId") == ids["m"],
        )
        page.evaluate(
            "(id) => window.__A.removeNodes([id])", ids["m"]
        )  # sem a tabela inteira: tudo em partes
        page.evaluate("() => { import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run()); }")
        report = _wait_run(page)
        check(
            "no Automático, a fonte que não cabe faz o fluxo rodar no grande volume, sem perguntar",
            report["run_mode"]["mode"] == "large" and report["run_mode"]["setting"] == "auto"
            and all(r["status"] == "executed" for r in report["node_results"].values())
            and page.locator("dialog[open]", has=page.locator(".mem-bar")).count() == 0,
            report.get("run_mode"),
        )  # fmt: skip
        notice = page.locator(".run-notice").last
        check("o aviso de fim diz grande volume (automático)",
              "no grande volume (automático)" in notice.inner_text(), notice.inner_text())  # fmt: skip
        logs = [entry for entry in report["logs"] if entry["node_name"] == "Modo de execução"]
        check("o Log diz por que o Automático escolheu o grande volume",
              len(logs) == 1 and "deve ler cerca de" in logs[0]["message"], logs)  # fmt: skip
        _shots(page, "modo-automatico-aviso")
    finally:
        page.close()
        base.stop_server(server)


PORT_PROGRESS = 8799


def progresso_real(pg: Page) -> None:
    """RF-5331..5333, CA-04: no grande volume, uma leitura de 6 mi de linhas mostra a porcentagem subindo de verdade
    na barra de status e na barra fina do cartão, e as três caixas com o selo "parte do mesmo plano". A Formula no
    caminho dá o ritmo (cada lote passa pelo código da fórmula). Depois, a Formula fica com o selo "no plano"."""
    import polars as pl

    folder = Path(tempfile.mkdtemp(prefix="conferir-progresso-"))
    csv = folder / "transacoes.csv"
    n = pl.int_range(0, 6_000_000)
    pl.LazyFrame().select(
        n.alias("id"), pl.format("U{}", n % 27).alias("uf"), (n * 1.5).alias("valor")
    ).sink_csv(csv, separator=";")
    # Nesta máquina, 6 mi de linhas leem em ~0,2 s: a pausa por lote (só da conferência; os lotes correm em paralelo,
    # uma pausa por thread) deixa a barra visível; o
    # plano, a leitura e o contador são os de verdade.
    server = base.start_server(folder / "dados", PORT_PROGRESS, "ana", {"PRODATA_CONFERIR_LOTE_MS": "800"})
    page = pg.context.new_page()
    try:
        resp = page.request.post(  # antes de abrir a tela, como nas outras conferências
            f"http://127.0.0.1:{PORT_PROGRESS}/api/datasets",
            multipart={"file": {"name": csv.name, "mimeType": "text/csv", "buffer": csv.read_bytes()}},
            timeout=300000,
        )
        check("o CSV de 6 mi de linhas sobe", resp.ok, resp.status)
        base.ready(page, f"http://127.0.0.1:{PORT_PROGRESS}/")
        base.new_flow(page)
        ids = page.evaluate(
            """() => {
              const A = window.__A;
              // o modo antes das caixas: a execução automática, que roda quando o fluxo muda, já sai no grande volume
              window.__S.mutate((wf) => { wf.execution = { mode: 'large' }; });
              const a = A.addNode('io.input_data', 120, 200, { dataset: 'transacoes.csv', __label: 'Transações' }).id;
              const f = A.addNode('prep.formula', 380, 200, { formulas: [{ column: 'dobro', expression: '[valor] * 2' }] }).id;
              const s = A.addNode('transform.summarize', 640, 200, { group_by: ['uf'],
                aggregations: [{ column: 'dobro', agg: 'sum', alias: 'total' }, { agg: 'count_all' }] }).id;
              A.connect(a, 'out', f, 'in');
              A.connect(f, 'out', s, 'in');
              return { a, f, s };
            }"""
        )
        page.wait_for_timeout(600)  # a execução automática começa sozinha; sem ela, o Executar
        page.evaluate(
            "() => { if (!window.__S.store.running) import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run()); }"
        )
        bar = page.locator(".node .node-progress").first
        bar.wait_for(timeout=120000)
        steps: list[int] = []
        texts: list[str] = []
        together = 0
        shot = False
        for _ in range(60):
            if not page.locator(".node .node-progress").count():
                break
            value = bar.get_attribute("aria-valuenow")
            if value is not None and (not steps or int(value) != steps[-1]):
                steps.append(int(value))
            texts.append(page.locator("#statusbar").inner_text())
            together = max(together, page.locator(".node.run-plan .node-plan-chip").count())
            if not shot and steps and steps[-1] >= 20:
                _shots(page, "progresso-plano")  # no meio da leitura, nos dois temas
                shot = True
            page.wait_for_timeout(100)
        check(
            "a barra fina do cartão sobe de verdade, em vários passos",
            len(steps) >= 3 and steps == sorted(steps),
            steps,
        )
        check(
            "a barra de status diz as linhas lidas sobre o total estimado e a porcentagem",
            any("lendo" in x and "de ~" in x and "linhas (" in x for x in texts),
            texts[-3:],
        )
        check('as três caixas aparecem juntas, com o selo "parte do mesmo plano"', together == 3, together)
        page.wait_for_function("() => !window.__S.store.running", timeout=300000)
        report = page.evaluate("() => window.__S.store.execution")
        check(
            "o fluxo termina e o resumo sai certo (27 grupos)",
            report["node_results"][ids["s"]]["anchors"]["out"]["row_count"] == 27,
            report["node_results"][ids["s"]].get("error"),
        )
        badge = page.locator(f'.node[data-id="{ids["f"]}"] .node-plan')
        check(
            'depois, a Formula fica com o selo "no plano"',
            badge.count() == 1 and "no plano" in badge.inner_text(),
        )
        check("e nada de barra nem do selo de execução sobrando",
              page.locator(".node-progress").count() == 0 and page.locator(".node-plan-chip").count() == 0)  # fmt: skip
        _shots(page, "progresso-depois")
    finally:
        page.close()
        base.stop_server(server)


PORT_PARALLEL = 8798


def paralelo(pg: Page) -> None:
    """Spec 054, RF-5401, RF-5404: dois ramos independentes (dois CSVs de 3 mi de linhas, cada um resumido) rodam ao
    mesmo tempo: as duas fontes acesas juntas no desenho; o relatório sai na ordem do fluxo e cada caixa diz quando
    começou (as faixas da linha do tempo)."""
    import polars as pl

    folder = Path(tempfile.mkdtemp(prefix="conferir-paralelo-"))
    files = []
    for name in ("vendas_norte", "vendas_sul"):
        n = pl.int_range(0, 3_000_000)
        csv = folder / f"{name}.csv"
        pl.LazyFrame().select(
            n.alias("id"), pl.format("U{}", n % 27).alias("uf"), (n * 1.5).alias("valor")
        ).sink_csv(csv, separator=";")
        files.append(csv)
    server = base.start_server(folder / "dados", PORT_PARALLEL, "ana")
    page = pg.context.new_page()
    try:
        for csv in files:
            resp = page.request.post(
                f"http://127.0.0.1:{PORT_PARALLEL}/api/datasets",
                multipart={"file": {"name": csv.name, "mimeType": "text/csv", "buffer": csv.read_bytes()}},
                timeout=300000,
            )
            check(f"{csv.name} sobe", resp.ok, resp.status)
        base.ready(page, f"http://127.0.0.1:{PORT_PARALLEL}/")
        base.new_flow(page)
        ids = page.evaluate(
            """() => {
              const A = window.__A;
              const out = {};
              [['norte', 120], ['sul', 300]].forEach(([name, y]) => {
                const src = A.addNode('io.input_data', 120, y, { dataset: `vendas_${name}.csv`, __label: `Vendas ${name}` }).id;
                const sum = A.addNode('transform.summarize', 400, y, { group_by: ['uf'],
                  aggregations: [{ column: 'valor', agg: 'sum', alias: 'total' }], __label: `Total ${name}` }).id;
                A.connect(src, 'out', sum, 'in');
                out[name] = src; out[`${name}_total`] = sum;
              });
              return out;
            }"""
        )
        page.wait_for_timeout(600)  # a execução automática começa sozinha; sem ela, o Executar
        page.evaluate(
            "() => { if (!window.__S.store.running) import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run()); }"
        )
        together = 0
        shot = False
        for _ in range(200):
            lit = page.locator(".node.run-now").count()
            together = max(together, lit)
            if lit >= 2 and not shot:
                _shots(page, "paralelo-acesas")
                shot = True
            if together >= 2 and not page.evaluate("() => window.__S.store.running"):
                break
            page.wait_for_timeout(50)
        check("as duas fontes ficam acesas ao mesmo tempo", together >= 2, together)
        page.wait_for_function("() => !window.__S.store.running", timeout=300000)
        report = page.evaluate("() => window.__S.store.execution")
        order = list(report["node_results"])
        check(
            "o relatório sai na ordem do fluxo",
            [log["node_id"] for log in report["logs"] if log["node_id"] in order] == order,
        )
        starts = {k: (r.get("metrics") or {}).get("started_ms") for k, r in report["node_results"].items()}
        check(
            "as duas fontes começaram juntas (as faixas da linha do tempo)",
            starts[ids["norte"]] is not None and abs(starts[ids["norte"]] - starts[ids["sul"]]) < 300,
            starts,
        )
    finally:
        page.close()
        base.stop_server(server)


PORT_PROFILES = 8800


def perfis(pg: Page) -> None:
    """Spec 054, RF-5431..5435: os três perfis em Execução do fluxo… (desenho, frase e o efeito neste computador) e o
    diálogo Exibir → Desempenho do programa (perfil do programa; a memória para os resultados com o aviso acima de 50%,
    o personalizado e Voltar ao do perfil), valendo na hora."""
    folder = Path(tempfile.mkdtemp(prefix="conferir-perfis-"))
    server = base.start_server(folder / "dados", PORT_PROFILES, "ana")
    page = pg.context.new_page()
    try:
        base.ready(page, f"http://127.0.0.1:{PORT_PROFILES}/")
        base.new_flow(page)
        dlg = _open_run_settings(page)
        cards = dlg.locator(".rm-mode[data-profile]")
        cards.first.locator(".pf-effect").wait_for(timeout=10000)
        check(
            "Execução do fluxo… mostra O do programa (padrão, marcado, com o de hoje) e os três perfis, cada um com o"
            " desenho e o efeito neste computador",
            cards.count() == 4 and dlg.locator(".rm-mode[data-profile] svg").count() == 4
            and cards.nth(0).get_attribute("data-profile") == "program"
            and cards.nth(0).get_attribute("aria-checked") == "true"
            and "Hoje: Equilibrado" in cards.nth(0).inner_text() and "padrão" in cards.nth(0).inner_text()
            and "caixas ao mesmo tempo" in cards.nth(2).inner_text() and "uma caixa por vez" in cards.nth(3).inner_text(),
            dlg.inner_text(),
        )  # fmt: skip
        dlg.locator('.rm-mode[data-profile="high"]').click()
        check(
            "o resumo diz o perfil",
            "perfil alta performance" in dlg.locator(".run-cfg-summary").inner_text().lower(),
        )
        _shots(page, "perfil-fluxo")
        dlg.locator("button", has_text="Aplicar").click()
        check(
            "o perfil fica no fluxo",
            page.evaluate("() => window.__S.store.workflow.execution?.profile") == "high",
        )
        page.locator("#topActions .top-menu", has_text="Exibir").click()
        page.locator(".menu-item", has_text="Desempenho do programa").click()
        prog = page.locator("dialog[open]", has=page.locator(".pf-range"))
        prog.wait_for(timeout=10000)
        prog.locator('.rm-mode[data-profile="low"]').click()
        page.wait_for_function(
            "() => document.querySelector('dialog[open] .rm-mode[data-profile=\"low\"]')?.getAttribute('aria-checked') === 'true'",
            timeout=10000,
        )
        info = page.evaluate("() => fetch('/api/desempenho').then((r) => r.json())")
        check("escolher o perfil do programa vale na hora", info["perfil"] == "low", info["perfil"])
        prog.locator("details.pf-advanced summary").click()
        top = int(prog.locator(".pf-range").get_attribute("max") or 0)
        prog.locator(".pf-range").evaluate(
            "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input')); el.dispatchEvent(new Event('change')); }",
            top,
        )
        page.wait_for_function(
            "() => document.querySelector('dialog[open] .pf-origin')?.textContent.startsWith('Personalizado')",
            timeout=10000,
        )
        check("acima de metade da memória, o aviso aparece", prog.locator(".pf-warn").is_visible())
        chosen = int(prog.locator(".pf-range").input_value())  # o controle anda de 256 em 256 MB
        limit = page.evaluate("() => fetch('/api/performance').then((r) => r.json())")["limite_resultados"]
        check("a memória personalizada vale na hora", limit == chosen * 2**20, (limit, chosen))
        _shots(page, "desempenho-programa")
        prog.locator("button", has_text="Voltar ao do perfil").click()
        page.wait_for_function(
            "() => document.querySelector('dialog[open] .pf-origin')?.textContent.startsWith('O do perfil')",
            timeout=10000,
        )
        check(
            "Voltar ao do perfil desfaz",
            page.evaluate("() => fetch('/api/desempenho').then((r) => r.json())")["memoria_personalizada_mb"]
            is None,
        )
        page.keyboard.press("Escape")
        prog.wait_for(state="hidden", timeout=5000)
        # O fluxo volta a seguir o programa, que agora está em Baixo consumo (RF-5432).
        dlg = _open_run_settings(page)
        program_card = dlg.locator('.rm-mode[data-profile="program"]')
        program_card.locator(".pf-effect").wait_for(timeout=10000)
        check(
            "O do programa mostra o perfil de hoje",
            "Hoje: Baixo consumo" in program_card.inner_text(),
            program_card.inner_text(),
        )
        program_card.click()
        summary = dlg.locator(".run-cfg-summary").inner_text().lower()
        check(
            "o resumo diz que segue o programa e qual é",
            "perfil do programa (baixo consumo)" in summary,
            summary,
        )
        _shots(page, "perfil-do-programa")
        dlg.locator("button", has_text="Aplicar").click()
        check(
            "O do programa não fica gravado no fluxo",
            page.evaluate("() => window.__S.store.workflow.execution?.profile ?? null") is None,
        )
    finally:
        page.close()
        base.stop_server(server)


def cnpj_alfa(pg: Page) -> None:
    """Spec 058: o CNPJ alfanumérico na tela — a regra da tela com os mesmos casos do motor, a Formatação de dados
    (prévia, grade e a fórmula de transformar em coluna), a peça CNPJ do Regex e os exemplos do Data Quality."""
    import importlib.util
    import json

    cases = json.loads((base.ROOT / "tests" / "cnpj_casos.json").read_text(encoding="utf-8"))
    spec = importlib.util.spec_from_file_location(
        "cnpj_alfa_testes", base.ROOT / "tests" / "test_cnpj_alfa.py"
    )
    assert spec and spec.loader
    tests = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tests)
    got = pg.evaluate(
        """async (c) => { const Q = await import('/static/js/quality_rules.js');
          return { ok: c.validos.map((v) => Q.validCnpj(v)), bad: c.invalidos.map((v) => Q.validCnpj(v)) }; }""",
        cases,
    )
    check("a regra do CNPJ na tela dá o mesmo que o motor (mesmos casos)",
          all(got["ok"]) and not any(got["bad"]), got)  # fmt: skip
    shown = pg.evaluate(
        """async () => { const F = await import('/static/js/col_format.js');
          const t = (v) => { const r = F.formatValue({ kind: 'document', mask: 'cnpj' }, v); return r.bad ? `!${r.bad}` : r.text; };
          return [t('12abc34501de35'), t('11222333000181'), t(11222333000181), t('12ABC34501DE3'), t('12ABC34501DEAB')]; }"""
    )
    check(
        "Formatação: o alfanumérico em maiúsculas, o numérico como antes, e o que não cabe explicado",
        shown == ["12.ABC.345/01DE-35", "11.222.333/0001-81", "11.222.333/0001-81",
                  "!tem 13 caracteres; CNPJ tem 14", "!os dois últimos caracteres do CNPJ são números"],
        shown,
    )  # fmt: skip
    expression = pg.evaluate(
        """async () => { const U = await import('/static/js/col_format_ui.js');
          return U.textFormula({ kind: 'document', mask: 'cnpj' }, 'c', 'String'); }"""
    )
    check("transformar em coluna gera a fórmula que mantém as letras (a mesma que o teste executa no motor)",
          expression == tests.CNPJ_TEXT_FORMULA, expression)  # fmt: skip
    piece = pg.evaluate(
        """async () => { const R = await import('/static/js/regex_builder.js');
          const cat = Object.values(window.__S.store.tools).flatMap((t) => t.config_fields || []).find((f) => f.catalog)?.catalog;
          return ['12.ABC.345/01DE-35', '12abc34501de35', '11.222.333/0001-81'].map((v) => R.infer(v, cat)[0]?.kind); }"""
    )
    check("Regex: o trecho marcado com o CNPJ alfanumérico vira a peça CNPJ", piece == ["cnpj"] * 3, piece)
    rule = pg.evaluate(
        """async () => { const Q = await import('/static/js/quality_rules.js');
          const r = Q.RULES.find((x) => x.kind === 'cnpj'); return [r.pass, r.fail, Q.validCnpj(r.pass), Q.validCnpj(r.fail)]; }"""
    )
    check("Data Quality: o cartão mostra um alfanumérico que passa e um que falha",
          rule == ["12.ABC.345/01DE-35", "12.ABC.345/01DE-36", True, False], rule)  # fmt: skip

    base.new_flow(pg)
    node = pg.evaluate(
        """() => window.__A.addNode('io.text_input', 120, 120, { table: { columns: ['cnpj', 'empresa'],
          rows: [['12abc34501de35', 'Nova'], ['11222333000181', 'Antiga'], ['12.ABC.345/01DE-3', 'Digitado errado']] } }).id"""
    )
    base.run(pg)
    results = pg.locator("#results")
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node)
    results.locator(".tabs .tab[data-tab=data]").click()
    results.locator(".data-table tbody tr").first.wait_for(timeout=15000)
    results.locator(".data-table th", has=pg.locator(".th-name", has_text="cnpj")).click(button="right")
    pg.locator(".menu .menu-item", has_text="Formato de exibição").click()
    dlg = pg.locator("dialog[open]", has=pg.locator(".cf-dialog"))
    dlg.wait_for(timeout=5000)
    check("o nome da coluna já sugere Documento CNPJ",
          dlg.locator(".cf-kind.on").get_attribute("data-kind") == "document"
          and dlg.locator("select[aria-label='Documento']").input_value() == "cnpj")  # fmt: skip
    preview = dlg.locator(".cf-table tbody").inner_text()
    check(
        "a prévia do diálogo mostra o CNPJ novo formatado e marca o incompleto",
        "12.ABC.345/01DE-35" in preview and "11.222.333/0001-81" in preview
        and dlg.locator(".cf-table .fmt-bad").count() == 1,
        preview,
    )  # fmt: skip
    _shots(pg, "cnpj-formato")
    dlg.locator(".dialog-footer button", has_text="Aplicar").click()
    pg.wait_for_timeout(300)
    grid = results.locator(".data-table tbody").inner_text()
    check("a grade mostra o CNPJ novo formatado", "12.ABC.345/01DE-35" in grid, grid)


def desempenho_caixa(pg: Page) -> None:
    """Spec 051, RF-5111..5116, CA-01 e CA-02: desligado, nada muda; ligado, cada caixa vira e mostra tempo, barra
    RAM/disco, linhas (com o ×3 em vermelho quando multiplicou) e a origem; Virar todas e o P; nada muda no fluxo;
    a caixa virada arrasta como a da frente."""
    base.new_flow(pg)
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(false))")
    ids = pg.evaluate(
        """() => { const A = window.__A;
          const a = A.addNode('io.text_input', 80, 80, { table: { columns: ['k', 'a'], rows: [['1', 'x'], ['1', 'y'], ['1', 'z']] }, __label: 'Pedidos' }).id;
          const b = A.addNode('io.text_input', 80, 260, { table: { columns: ['k', 'b'], rows: [['1', 'p'], ['1', 'q'], ['1', 'r']] }, __label: 'Itens' }).id;
          const j = A.addNode('transform.join', 380, 160, { keys: [{ left: 'k', right: 'k' }], __label: 'Juntar' }).id;
          A.connect(a, 'out', j, 'L'); A.connect(b, 'out', j, 'R');
          const s = A.addNode('prep.select', 680, 60, { __label: 'Ainda sem fio' }).id;
          return { a, b, j, s }; }"""
    )
    base.run(pg)
    check(
        "desligado (o padrão): nenhuma caixa tem botão de virar nem verso, e a barra não tem Virar todas",
        pg.locator(".node-flip").count() == 0 and pg.locator(".node-back").count() == 0
        and not pg.locator("#canvasToolbar .flip-all").is_visible(),
    )  # fmt: skip
    pg.locator("#topActions .top-menu", has_text="Exibir").click()
    pg.locator(".menu-item", has_text="Desempenho nas caixas").click()
    before = pg.evaluate("() => JSON.stringify(window.__S.store.workflow)")
    join = pg.locator(f'.node[data-id="{ids["j"]}"]')
    check("ligado: cada caixa ganha o botão de virar, e a barra, Virar todas",
          pg.locator(".node-flip").count() == 4 and pg.locator("#canvasToolbar .flip-all").is_visible())  # fmt: skip
    join.locator(".node-flip").click()
    pg.wait_for_timeout(450)
    back = join.locator(".node-back").inner_text()
    check(
        "o verso do Join: as duas pilhas, o tempo, o tamanho e 3 → 9 linhas com o ×3 em vermelho",
        "flipped" in (join.get_attribute("class") or "") and "ms" in back and "3 → 9" in back
        and join.locator(".nb-rows.up").count() == 1 and join.locator(".nb-stack.time").count() == 1
        and join.locator(".nb-stack.mem .nb-ram").count() == 1,
        back,
    )  # fmt: skip
    heights = pg.evaluate(
        """(ids) => Object.fromEntries(Object.entries(ids).map(([k, id]) => {
          const el = document.querySelector(`.node[data-id='${id}'] .nb-stack.mem .nb-disk`);
          return [k, el ? parseFloat(el.style.height) : null]; }))""",
        {"j": ids["j"], "a": ids["a"]},
    )
    check(
        "a pilha da memória é relativa ao fluxo: o maior resultado (o Join) enche, a fonte pequena fica baixa",
        heights["j"] == 100 and heights["a"] is not None and 0 < heights["a"] < 50,
        heights,
    )
    angle = pg.evaluate(
        "(id) => getComputedStyle(document.querySelector(`.node[data-id='${id}'] > .node-back`)).transform",
        ids["j"],
    )
    check(
        "o verso está de frente para quem olha (o giro terminou)",
        angle in ("none", "matrix(1, 0, 0, 1, 0, 0)"),
        angle,
    )
    _shots(pg, "desempenho-caixa")
    lone = pg.locator(f'.node[data-id="{ids["s"]}"]')
    lone.locator(".node-flip").click()
    pg.wait_for_timeout(400)
    check(
        "caixa ainda não executada diz isso no verso",
        "Ainda não executada" in lone.locator(".node-back").inner_text(),
    )
    pg.locator("#canvasToolbar .flip-all").click()
    pg.wait_for_timeout(450)
    check("Virar todas vira as quatro", pg.locator(".node.flipped").count() == 4)
    _shots(pg, "desempenho-todas")
    pg.keyboard.press("p")
    pg.wait_for_timeout(450)
    check("o P desvira todas", pg.locator(".node.flipped").count() == 0)
    after = pg.evaluate("() => JSON.stringify(window.__S.store.workflow)")
    check("virar não muda o fluxo (o lado de cada caixa é só da tela)", after == before)
    join.locator(".node-flip").click()
    pg.wait_for_timeout(450)
    box = join.bounding_box()
    assert box
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(box["x"] + box["width"] / 2 + 60, box["y"] + box["height"] / 2 + 30, steps=6)
    pg.mouse.up()
    moved = pg.evaluate("(id) => window.__S.store.workflow.nodes.find((n) => n.id === id).x", ids["j"])
    check("a caixa virada arrasta como a da frente", moved > 400, moved)
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(false))")


def painel_desempenho(pg: Page) -> None:
    """Spec 051, RF-5121..5127, CA-03, CA-05 e CA-06: o painel com a memória do programa (RAM e disco) ao vivo, o
    fluxo (as mais lentas levam à caixa), a linha do tempo, o aviso de linhas multiplicadas, o histórico (três
    execuções, comparação, detalhe, exportar e apagar), arrastar, minimizar, Ctrl+Shift+P e o verso que abre o painel."""
    base.new_flow(pg)
    pg.evaluate("() => import('/static/js/perf_panel.js').then((P) => P.closePanel())")
    ids = pg.evaluate(
        """() => { const A = window.__A;
          const g = A.addNode('io.generate_rows', 80, 80, { mode: 'numbers', column: 'n', start: 1, end: 60000, step: 1, __label: 'Números' }).id;
          const f = A.addNode('prep.formula', 340, 80, { formulas: [{ target: 'new', column: 'k', type: 'String', expression: "'x'" }], __label: 'Chave' }).id;
          const b = A.addNode('io.text_input', 340, 260, { table: { columns: ['k', 'b'], rows: [['x', '1'], ['x', '2'], ['x', '3']] }, __label: 'Três linhas' }).id;
          const j = A.addNode('transform.join', 620, 160, { keys: [{ left: 'k', right: 'k' }], __label: 'Juntar' }).id;
          A.connect(g, 'out', f, 'in'); A.connect(f, 'out', j, 'L'); A.connect(b, 'out', j, 'R');
          return { g, f, b, j }; }"""
    )
    for i in range(
        3
    ):  # três execuções manuais no histórico (CA-06); cada uma muda o fluxo, para executar de verdade
        if i:
            pg.evaluate("([id, v]) => window.__A.updateConfig(id, ['end'], v)", [ids["g"], 60000 + i])
        base.run(pg)
    pg.locator("#topActions .top-menu", has_text="Exibir").click()
    pg.locator(".menu-item", has_text="Painel de desempenho").click()
    win = pg.locator(".pp-window")
    win.wait_for(timeout=5000)
    pg.wait_for_function(
        "() => document.querySelectorAll('.pp-spark polyline.ram')[0]?.getAttribute('points')?.split(' ').length >= 3",
        timeout=10000,
    )
    program = win.locator(".pp-program").inner_text()
    check("Agora: a memória do programa na RAM e fora dela (no disco), ao vivo, com o minigráfico",
          "Na memória do computador" in program and "Fora da RAM" in program and "ao vivo" in program, program)  # fmt: skip
    flow = win.locator(".pp-flow").inner_text()
    check("Agora: o fluxo com o tempo total, o pico com ~, as mais lentas e as que mais ocupam",
          "Tempo total" in flow and "~" in flow and "Mais lentas" in flow and "Mais ocupam" in flow, flow)  # fmt: skip
    check(
        "nenhum texto solto (null, undefined) no painel",
        not any(w in win.inner_text() for w in ("null", "undefined", "NaN")),
    )
    _shots(pg, "painel-agora")
    pg.evaluate("() => window.__S.select(null)")
    link = win.locator(".pp-top .pp-link").nth(1)
    target = link.get_attribute("data-id")
    link.click()
    picked = pg.evaluate("() => window.__S.store.selection.nodeId")
    check(
        "clicar numa das mais lentas leva à caixa",
        picked == target and picked in ids.values(),
        (picked, target),
    )
    win.locator(".pp-tab[data-tab=timeline]").click()
    lanes = win.locator(".pp-lane").count()
    executed = pg.evaluate(
        "() => Object.values(window.__S.store.execution.node_results).filter((r) => r.status === 'executed').length"
    )
    check(
        "Linha do tempo: uma barra por caixa executada, com a régua",
        lanes == executed and lanes >= 3 and win.locator(".pp-axis-track span").count() == 3,
        (lanes, executed),
    )
    _shots(pg, "painel-linha-do-tempo")
    win.locator(".pp-tab[data-tab=warnings]").click()
    warn = win.locator(".pp-warnings").inner_text()
    check("Avisos: o Join que multiplicou as linhas (60.000 → 180.000), com a sugestão (CA-05)",
          "multiplicaram" in warn and "Unique" in warn, warn)  # fmt: skip
    pg.evaluate("() => window.__S.select(null)")
    win.locator(".pp-warning").first.click()
    check("clicar no aviso leva à caixa", pg.evaluate("() => window.__S.store.selection.nodeId") == ids["j"])
    win.locator(".pp-tab[data-tab=history]").click()
    win.locator(".pp-run").first.wait_for(timeout=10000)
    runs = win.locator(".pp-run").count()
    check(
        "Histórico: as três execuções, com a comparação",
        runs >= 3 and "A última levou" in win.locator(".pp-compare").inner_text(),
        runs,
    )
    win.locator(".pp-run").first.click()
    detail = win.locator(".pp-run-detail").inner_text()
    check("o detalhe de uma execução: a tabela das caixas, com a origem em português",
          detail.count("\n") >= 4 and "Juntar" in detail and "executada" in detail and "executed" not in detail, detail[:300])  # fmt: skip
    _shots(pg, "painel-historico")
    with pg.expect_download() as got:
        win.locator("button", has_text="Exportar CSV").click()
    csv_text = Path(got.value.path()).read_text(encoding="utf-8-sig")
    check(
        "Exportar CSV baixa o histórico", "Juntar" in csv_text and csv_text.count("\n") >= 3, csv_text[:120]
    )
    head = win.locator(".pp-head")
    box = head.bounding_box()
    assert box
    pg.mouse.move(box["x"] + 60, box["y"] + 12)
    pg.mouse.down()
    pg.mouse.move(box["x"] - 140, box["y"] + 72, steps=6)
    pg.mouse.up()
    moved = win.bounding_box()
    assert moved
    check(
        "arrastar pelo título move a janela",
        abs(moved["x"] - (box["x"] - 200)) < 30 and moved["y"] > box["y"] + 40,
        (box, moved),
    )
    pg.locator("#viewSwitch button[data-view=data]").click()
    pg.wait_for_timeout(300)
    check("fica aberta ao trocar de vista", win.is_visible())
    pg.locator("#viewSwitch button[data-view=designer]").click()
    win.locator("button[aria-label='Minimizar o painel de desempenho']").click()
    check("minimizar vira a pílula", not win.is_visible() and pg.locator(".pp-pill").is_visible())
    pg.locator(".pp-pill").click()
    check(
        "a pílula devolve a janela no mesmo lugar",
        win.is_visible() and abs((win.bounding_box() or {}).get("x", 0) - moved["x"]) < 2,
    )
    win.locator(".pp-tab[data-tab=history]").click()
    win.locator("button", has_text="Apagar o histórico").click()
    pg.locator("dialog[open] button", has_text="Apagar").last.click()
    pg.wait_for_function("() => !document.querySelector('.pp-run')", timeout=10000)
    check(
        "Apagar o histórico (com confirmação) esvazia a lista",
        "Nenhuma execução registrada" in win.inner_text(),
    )
    pg.keyboard.press("Control+Shift+P")
    check("Ctrl+Shift+P fecha o painel", pg.locator(".pp-window").count() == 0)
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(true))")
    node = pg.locator(f'.node[data-id="{ids["j"]}"]')
    node.locator(".node-flip").click()
    pg.wait_for_timeout(450)
    back = node.locator(".node-back").bounding_box()
    assert back
    pg.mouse.click(back["x"] + back["width"] * 0.6, back["y"] + back["height"] * 0.5)
    card = pg.locator(".pp-window .pp-card")
    card.wait_for(timeout=5000)
    check("clicar no verso abre o painel na caixa, com CPU, pico e as saídas",
          "Juntar" in card.inner_text() and "CPU" in card.inner_text() and card.locator(".pp-table").count() == 1, card.inner_text()[:200])  # fmt: skip
    _shots(pg, "painel-caixa")
    pg.evaluate("() => import('/static/js/perf_panel.js').then((P) => P.closePanel())")
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(false))")


def mapa_calor(pg: Page) -> None:
    """Spec 051, RF-5131..5134, CA-04: o mapa de calor pinta as caixas pela métrica (tempo, memória, linhas), relativo
    ao fluxo, com a legenda que troca a métrica e desliga; a caixa sem valor fica neutra; o verso usa o mesmo tom."""
    base.new_flow(pg)
    pg.evaluate(
        "() => import('/static/js/perf_state.js').then((P) => { P.setHeatMetric(null); P.setFlipOn(false); })"
    )
    ids = pg.evaluate(
        """() => { const A = window.__A;
          const g = A.addNode('io.generate_rows', 80, 80, { mode: 'numbers', column: 'n', start: 1, end: 200000, step: 1, __label: 'Muitos números' }).id;
          const f = A.addNode('prep.formula', 340, 80, { formulas: [{ target: 'new', column: 'dobro', type: 'Float64', expression: '[n] * 2' }], __label: 'Dobro' }).id;
          const s = A.addNode('transform.summarize', 600, 80, { aggregations: [{ column: 'dobro', agg: 'sum', alias: 'total' }], __label: 'Soma' }).id;
          const t = A.addNode('io.text_input', 80, 280, { table: { columns: ['a'], rows: [['1']] }, __label: 'Pequena' }).id;
          const x = A.addNode('prep.select', 340, 280, { __label: 'Sem fio' }).id;
          A.connect(g, 'out', f, 'in'); A.connect(f, 'out', s, 'in');
          return { g, f, s, t, x }; }"""
    )
    base.run(pg)
    check("desligado (o padrão): nenhuma caixa pintada e sem legenda",
          pg.locator(".node[data-heat]").count() == 0 and not pg.locator(".heat-legend").is_visible())  # fmt: skip
    pg.locator("#topActions .top-menu", has_text="Exibir").click()
    pg.locator(".menu-item", has_text="Mapa de calor").click()
    pg.locator(".menu-item", has_text="Memória").click()
    legend = pg.locator(".heat-legend")
    legend.wait_for(timeout=5000)
    level = lambda key: pg.locator(f'.node[data-id="{ids[key]}"]').get_attribute("data-heat")  # noqa: E731
    check(
        "Memória: o maior resultado no tom mais forte, o menor no mais claro, a caixa sem valor neutra",
        level("f") == "5" and level("t") == "1" and level("x") is None,
        {k: level(k) for k in ids},
    )  # fmt: skip
    check("a legenda: a métrica, os cinco tons e a escala com unidades",
          legend.locator(".heat-steps span").count() == 5 and "B" in legend.locator(".heat-range").inner_text()
          and legend.locator('.heat-metric[aria-checked="true"]').inner_text() == "Memória")  # fmt: skip
    title = pg.locator(f'.node[data-id="{ids["f"]}"] .node-card').get_attribute("title") or ""
    check(
        "o valor na dica da caixa", "Mapa de calor · Memória:" in title and "o maior do fluxo" in title, title
    )
    toolbar = pg.locator("#canvasToolbar").bounding_box()
    box = legend.bounding_box()
    assert toolbar and box
    check(
        "a legenda não cobre a barra do canvas",
        box["y"] + box["height"] < toolbar["y"] or box["x"] > toolbar["x"] + toolbar["width"],
        (box, toolbar),
    )
    _shots(pg, "mapa-calor")
    legend.locator('.heat-metric[data-metric="rows"]').click()
    check(
        "trocar para Linhas na legenda repinta (o que gera 200 mil no forte)",
        level("g") == "5" and level("t") == "1",
        {k: level(k) for k in ids},
    )
    legend.locator('.heat-metric[data-metric="time"]').click()
    executed = pg.evaluate(
        "() => Object.entries(window.__S.store.execution.node_results).filter(([, r]) => r.status === 'executed').map(([id]) => id)"
    )
    painted = pg.locator(".node[data-heat]").count()
    check(
        "Tempo: só as caixas executadas ganham cor",
        painted == len(executed) and painted >= 3,
        (painted, executed),
    )
    pg.evaluate(
        "() => import('/static/js/perf_state.js').then((P) => { P.setHeatMetric('memory'); P.setFlipOn(true); })"
    )
    node = pg.locator(f'.node[data-id="{ids["f"]}"]')
    node.locator(".node-flip").click()
    pg.wait_for_timeout(450)
    colors = pg.evaluate(
        """(id) => { const el = document.querySelector(`.node[data-id='${id}']`);
          return [getComputedStyle(el.querySelector('.nb-ram')).backgroundColor, getComputedStyle(el.querySelector('.node-heat')).backgroundColor]; }""",
        ids["f"],
    )
    check("o verso usa o mesmo tom na barra da memória", colors[0] == colors[1], colors)
    _shots(pg, "mapa-calor-verso")
    legend.locator(".heat-close").click()
    check(
        "o × da legenda desliga o mapa",
        pg.locator(".node[data-heat]").count() == 0 and not legend.is_visible(),
    )
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(false))")


def desempenho_estados(pg: Page) -> None:
    """Spec 051, RF-5113..5115, T08: o verso de uma caixa com erro (o tempo até o erro e o motivo curto), o da caixa
    recolhida (só o tempo e a barra), o reduzir movimento (troca direto) e os rótulos para leitor de tela."""
    base.new_flow(pg)
    ids = pg.evaluate(
        """() => { const A = window.__A;
          const t = A.addNode('io.text_input', 80, 80, { table: { columns: ['a'], rows: [['1'], ['2']] }, __label: 'Origem' }).id;
          const f = A.addNode('prep.formula', 340, 80, { formulas: [{ target: 'new', column: 'b', type: 'Float64', expression: '[nao_existe] * 2' }], __label: 'Conta errada' }).id;
          const c = A.addNode('prep.select', 80, 260, { __label: 'Recolhida' }).id;
          A.connect(t, 'out', f, 'in'); A.connect(t, 'out', c, 'in');
          return { t, f, c }; }"""
    )
    base.run(pg)
    pg.evaluate(
        "(id) => import('/static/js/canvas_collapse.js').then((C) => C.setNodesCollapsed([id], true))",
        ids["c"],
    )
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => { P.setFlipOn(true); P.flipAll(); })")
    pg.wait_for_timeout(450)
    err = pg.locator(f'.node[data-id="{ids["f"]}"] .node-back')
    check("caixa com erro: o tempo até o erro e o motivo curto no verso",
          err.locator(".nb-origin.err").count() == 1 and "nao_existe" in err.locator(".nb-reason").inner_text(), err.inner_text())  # fmt: skip
    small = pg.locator(f'.node[data-id="{ids["c"]}"] .node-back')
    check("caixa recolhida: só as duas pilhas e o tempo",
          "compact" in (small.get_attribute("class") or "") and small.locator(".nb-time").count() == 1
          and small.locator(".nb-stack").count() == 2 and small.locator(".nb-rows").count() == 0, small.inner_text())  # fmt: skip
    labels = pg.evaluate(
        """() => [...document.querySelectorAll('.node-flip')].every((b) => b.getAttribute('aria-label')?.startsWith('Desempenho de'))
          && [...document.querySelectorAll('.node.flipped > .node-back')].every((b) => b.getAttribute('aria-hidden') === 'false')
          && [...document.querySelectorAll('.node:not(.flipped) > .node-back')].every((b) => b.getAttribute('aria-hidden') === 'true')"""
    )
    check("rótulos para leitor de tela: o botão diz a caixa; só o lado à vista é lido", labels)
    _shots(pg, "desempenho-estados")
    pg.emulate_media(reduced_motion="reduce")
    moving = pg.evaluate("() => getComputedStyle(document.querySelector('.node-back')).transitionDuration")
    check("com reduzir movimento, o giro troca direto (sem animação)", moving in ("0s", "0s, 0s, 0s"), moving)
    pg.emulate_media(reduced_motion="no-preference")
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(false))")


CHECKS_097 = {
    "abas_excel": abas_excel,
    "arquivo_fluxo": arquivo_fluxo,
    "fluxo_json": fluxo_json,
    "titulo_planilha": titulo_planilha,
    "caixa_distante": caixa_distante,
    "minimapa": minimapa,
    "mapa_sql_fios": mapa_sql_fios,
    "recuperacao": recuperacao,
    "limites": limites,
    "retomar": retomar,
    "fila": fila,
    "parar_isolada": parar_isolada,
    "memoria_estimada": memoria_estimada,
    "modo_grande_volume": modo_grande_volume,
    "progresso_real": progresso_real,
    "paralelo": paralelo,
    "perfis": perfis,
    "cnpj_alfa": cnpj_alfa,
    "desempenho_caixa": desempenho_caixa,
    "painel_desempenho": painel_desempenho,
    "mapa_calor": mapa_calor,
    "desempenho_estados": desempenho_estados,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_097)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_097)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
