"""Capturas da spec 061 (fontes em grupo e a memória sob controle), para o guia, nas duas marcas e nos dois temas.

- ``dados-marcar``: fontes marcadas na vista Dados (retângulo do mouse pela coluna dos ícones) e a barra embaixo, com
  **Excluir**;
- ``dados-excluir``: a janela de excluir as marcadas, por tipo, com o cofre e os fluxos que deixam de funcionar;
- ``dados-excluir-pasta``: **Excluir pasta** com a escolha **A pasta e as N fontes**;
- ``dados-por-fluxo``: o agrupamento **Fluxos**, com a aba aberta não salva primeiro e as caixas que leem;
- ``painel-memoria``: a seção **Onde está a memória** do painel de desempenho (este fluxo, outra aba, fluxo fechado);
- ``limpar-memoria``: a confirmação do **Limpar**, com o que não muda e o aviso de Continuar de onde parou;
- ``resumo-barra``: o resumo do desempenho na barra de status.

O arquivo vinculado fica na temporária do gerador, que o ``shot`` troca por ``D:\\Dados`` no print.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

Shot = Callable[..., None]

UPLOAD = """async ([name, text]) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
  fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); }"""
SEND = """async ([method, url, body]) => { const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) }); if (!r.ok) throw new Error(await r.text()); return r.status === 204 ? null : r.json(); }"""
REFRESH = """() => Promise.all([import('/static/js/datasets.js').then((D) => D.refreshDatasets()),
  import('/static/js/constants.js').then((C) => C.refreshConstants()),
  import('/static/js/organization.js').then((O) => O.refreshOrganization())])"""

CSV = "filial,mes,valor\nSP,jan,1250\nRJ,jan,980\nMG,jan,720\n"
LOTE = ["fechamento_jan.csv", "fechamento_fev.csv", "fechamento_mar.csv"]


def part_061(pg: Any, tmp: Path, shot: Shot) -> None:
    steps: list[tuple[str, Callable[[], None]]] = [
        ("excluir", lambda: _excluir(pg, tmp, shot)),
        ("por_fluxo", lambda: _por_fluxo(pg, shot)),
        ("memoria", lambda: _memoria(pg, shot)),
    ]
    only = os.environ.get("IMAGENS_061")  # para refazer só algumas etapas: IMAGENS_061=memoria
    for name, step in steps:
        if not only or name in only.split(","):
            step()


# ---------------------------------------------------------------- auxiliares


def _quiet(pg: Any) -> None:
    pg.evaluate(
        "() => document.querySelectorAll('.toast, .canvas-hint, .bi-hover, .run-notice').forEach((e) => e.remove())"
    )


def _new_flow(pg: Any) -> None:
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)


def _name(pg: Any, name: str) -> None:
    pg.evaluate("n => import('/static/js/store.js').then((S) => S.mutate((wf) => { wf.name = n; }))", name)
    pg.wait_for_timeout(200)


def _run(pg: Any) -> None:
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.wait_for_timeout(600)


def _mode(pg: Any, mode: str) -> None:
    """Agrupar por Pastas, Tipos ou Fluxos: pelo botão de agrupar e ordenar da barra (spec 066)."""
    pg.locator(".dl-options").click()
    pg.locator(".menu .menu-item", has_text="Agrupar por").click()
    pg.locator(".menu.submenu .menu-item", has_text=mode).click()
    pg.wait_for_timeout(300)


def _data_view(pg: Any, search: str = "", mode: str = "Pastas") -> None:
    # os Cartões, sem juntar os arquivos numerados em séries (spec 066): estas conferências são das fontes uma a uma
    pg.evaluate(
        "() => import('/static/js/data_prefs.js').then((P) => { P.prefs.view = 'cards'; P.prefs.series = false; })"
    )
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".org-list .dv-card-item").first.wait_for(timeout=15000)
    _mode(pg, mode)
    pg.locator(".dv-list input[type=search]").fill(search)
    pg.wait_for_timeout(600)


def _list_shot(pg: Any, shot: Shot, name: str, height: int = 0) -> None:
    _quiet(pg)
    box = pg.locator(".dv-list").bounding_box()
    h = min(height, box["height"]) if height else box["height"]
    shot(pg, name, clip={"x": box["x"], "y": box["y"], "width": box["width"], "height": h})


def _folder_with(pg: Any, name: str, color: str, keys: list[str]) -> str:
    org = pg.evaluate(SEND, ["POST", "/api/organization/folders", {"name": name, "color": color}])
    folder = next(f["id"] for f in org["folders"] if f["name"] == name)
    pg.evaluate(SEND, ["PUT", "/api/organization/sources", {"keys": keys, "changes": {"folder": folder}}])
    return str(folder)


# ---------------------------------------------------------------- excluir em grupo e com a pasta


def _excluir(pg: Any, tmp: Path, shot: Shot) -> None:
    for name in LOTE:
        pg.evaluate(UPLOAD, [name, CSV])
    linked = tmp / "Fechamento" / "fechamento_abr.csv"
    linked.parent.mkdir(parents=True, exist_ok=True)
    linked.write_text(CSV, encoding="utf-8")
    pg.evaluate(SEND, ["POST", "/api/datasets/link", {"path": str(linked)}])
    pg.evaluate(
        SEND,
        [
            "POST",
            "/api/constants",
            {"constant": {"name": "meta_fechamento", "type": "number", "value": "1000"}},
        ],
    )
    keys = [f"file:{n}" for n in [*LOTE, "fechamento_abr.csv"]] + ["const:meta_fechamento"]
    folder = _folder_with(pg, "Fechamento do trimestre", "ambar", keys)
    flow = {
        "id": "fechamento_mensal",
        "name": "Fechamento mensal",
        "nodes": [
            {"id": "i", "type": "io.input_data", "label": "Janeiro", "config": {"dataset": "fechamento_jan.csv"}},
            {"id": "f", "type": "prep.filter", "label": "Acima da meta", "config": {"mode": "expression", "expression": "valor > [#meta_fechamento]"}},
        ],
        "edges": [{"id": "e", "source": "i", "target": "f"}],
    }  # fmt: skip
    pg.evaluate(SEND, ["PUT", "/api/workflows/fechamento_mensal", flow])
    pg.evaluate(REFRESH)
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    _data_view(pg, "fechamento")
    # o retângulo do mouse pela coluna dos ícones marca três; Ctrl+clique soma a constante
    cards = pg.locator(f'.org-group[data-group="{folder}"] .dv-card-item')
    a = cards.nth(0).locator(".dv-card-icon").bounding_box()
    c = cards.nth(2).locator(".dv-card-icon").bounding_box()
    pg.mouse.move(a["x"] + 4, a["y"] + 4)
    pg.mouse.down()
    pg.mouse.move(a["x"] + 10, a["y"] + 30, steps=4)
    pg.mouse.move(c["x"] + 14, c["y"] + 20, steps=8)
    pg.mouse.up()
    pg.locator('.org-list .dv-card-item[data-key="const:meta_fechamento"]').click(modifiers=["Control"])
    pg.wait_for_timeout(300)
    _list_shot(pg, shot, "dados-marcar")
    pg.locator('.org-picked [data-action="remove"]').click()
    dialog = pg.locator("dialog[open]")
    dialog.locator(".rm-kinds").wait_for(timeout=5000)
    pg.wait_for_timeout(300)
    _quiet(pg)
    shot(dialog, "dados-excluir")
    dialog.locator(".dialog-footer button", has_text="Cancelar").click()
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    title = pg.locator(f'.org-group[data-group="{folder}"] .org-folder-title')
    title.locator('button[title^="Opções da pasta"]').click()
    pg.locator(".menu .menu-item", has_text="Excluir pasta").click()
    dialog = pg.locator("dialog[open]")
    dialog.locator('.rm-choice[data-choice="all"]').click()
    pg.wait_for_timeout(300)
    _quiet(pg)
    shot(dialog, "dados-excluir-pasta")
    dialog.locator(".dialog-footer button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)


# ---------------------------------------------------------------- por fluxo


def _por_fluxo(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    pg.evaluate(
        """() => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 80, { dataset: 'fechamento_fev.csv', __label: 'Fevereiro' }).id;
        const f = A.addNode('prep.filter', 320, 80, { mode: 'expression', expression: 'valor > [#meta_fechamento]', __label: 'Acima da meta' }).id;
        A.connect(i, 'out', f, 'in'); }"""
    )
    _name(pg, "Fechamento de fevereiro")
    _data_view(pg, "fechamento", mode="Fluxos")
    pg.locator('.org-group[data-group^="flow:tab:"]').first.wait_for(timeout=10000)
    pg.wait_for_timeout(500)
    _list_shot(pg, shot, "dados-por-fluxo")
    _mode(pg, "Pastas")
    pg.locator(".dv-list input[type=search]").fill("")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.wait_for_timeout(300)


# ---------------------------------------------------------------- onde está a memória, Limpar e o resumo


def _memoria(pg: Any, shot: Shot) -> None:
    # Um fluxo fechado (executado e não aberto), a aba de antes e esta aba, cada uma com o próprio resultado.
    closed = {
        "id": "metas_regionais",
        "name": "Metas regionais",
        "nodes": [
            {
                "id": "m",
                "type": "io.input_data",
                "label": "Metas",
                "config": {"dataset": "fechamento_mar.csv"},
            }
        ],
        "edges": [],
    }
    pg.evaluate(SEND, ["PUT", "/api/workflows/metas_regionais", closed])
    pg.evaluate(SEND, ["POST", "/api/execute", {"workflow": closed}])
    _run(pg)  # a aba Por fluxo (Fevereiro)
    _new_flow(pg)
    pg.evaluate(
        """() => { const A = window.__A;
        A.addNode('io.input_data', 80, 80, { dataset: 'fechamento_jan.csv', __label: 'Janeiro' });
        A.addNode('io.text_input', 80, 240, { table: { columns: ['filial', 'meta'],
          rows: Array.from({ length: 3000 }, (_, i) => ['F' + i, String(i * 10)]) }, __label: 'Metas por filial' }); }"""
    )
    _name(pg, "Fechamento de janeiro")
    _run(pg)
    pg.evaluate("() => import('/static/js/perf_panel.js').then((P) => P.openPanel())")
    win = pg.locator(".pp-window")
    win.wait_for(timeout=5000)
    pg.locator(".pp-tab", has_text="Agora").click()
    pg.locator(".pp-mem-flow").first.wait_for(timeout=15000)
    pg.evaluate(
        "() => { const w = document.querySelector('.pp-window'); w.style.height = '820px'; w.style.top = '60px'; }"
    )
    pg.wait_for_timeout(1200)  # a seção relê a memória
    pg.locator('.pp-mem-flow[data-origin="here"] summary').click()
    pg.locator(".pp-mem").evaluate("el => el.scrollIntoView({ block: 'start' })")
    pg.mouse.move(5, 5)
    pg.wait_for_timeout(400)
    _quiet(pg)
    shot(win, "painel-memoria")
    # Continuar de onde parou: a aba parou no meio (o aviso da confirmação)
    pg.evaluate(
        """() => { const ex = window.__S.store.execution; const ids = Object.keys(ex.node_results);
        ex.node_results[ids[0]].extra = { ...(ex.node_results[ids[0]].extra || {}), stopped: true }; }"""
    )
    win.locator(".pp-clear").click()
    dialog = pg.locator("dialog[open]")
    dialog.locator(".pp-clear-safe").wait_for(timeout=5000)
    pg.wait_for_timeout(300)
    _quiet(pg)
    shot(dialog, "limpar-memoria")
    dialog.locator(".dialog-footer button", has_text="Cancelar").click()
    pg.evaluate("() => import('/static/js/perf_panel.js').then((P) => P.closePanel())")
    pg.evaluate("() => import('/static/js/perf_status.js').then((S) => S.showStatusSummary(true))")
    pg.locator("#statusbar .ps-sum .ps-main", has_text="RAM").wait_for(timeout=5000)
    pg.wait_for_timeout(500)
    _quiet(pg)
    bar = pg.locator("#statusbar").bounding_box()
    width = 640
    shot(
        pg,
        "resumo-barra",
        clip={
            "x": bar["x"] + bar["width"] - width,
            "y": bar["y"] - 1,
            "width": width,
            "height": bar["height"] + 2,
        },
    )
    pg.evaluate("() => import('/static/js/perf_status.js').then((S) => S.showStatusSummary(false))")
