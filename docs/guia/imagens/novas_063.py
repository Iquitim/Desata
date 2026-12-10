"""Capturas da spec 063 (Formula e Multi-Row com várias fórmulas, Outra linha), para o guia.

- ``formula-encadeada``: a Formula com duas fórmulas; a segunda usa a coluna da primeira, com a prévia;
- ``formula-autocompletar``: a terceira fórmula sugerindo as colunas criadas em cima, com a origem;
- ``multirow-formulas``: a Multi-Row com duas fórmulas, a primeira com a receita e "Comparar com";
- ``outra-linha``: o seletor Outra linha com a régua, 12 linhas acima (o mesmo mês do ano anterior).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Shot = Callable[..., None]

UPLOAD = """async ([name, text]) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
  fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); }"""

VENDAS = """uf,mes,receita,custo
SP,2026-01-01,1200,700
SP,2026-02-01,1350,760
SP,2026-03-01,1280,750
SP,2026-04-01,1500,820
RJ,2026-01-01,800,500
RJ,2026-02-01,760,480
RJ,2026-03-01,900,540
RJ,2026-04-01,950,560
"""

ORDER = [{"column": "mes", "descending": False}]


def _f(column: str, expression: str, **extra: Any) -> dict[str, Any]:
    return {
        "target": "new",
        "column": column,
        "existing": "",
        "type": "Auto",
        "expression": expression,
        **extra,
    }


def _closed(item: dict[str, Any]) -> dict[str, Any]:
    return {**item, "_ui": {"collapsed": True}}


def part_063(pg: Any, shot: Shot) -> None:
    pg.evaluate(UPLOAD, ["vendas_mensais_uf.csv", VENDAS])
    pg.set_viewport_size(
        {"width": 1600, "height": 1500}
    )  # o item aberto, inteiro, sem a barra de baixo por cima
    try:
        _formula(pg, shot)
        _multirow(pg, shot)
    finally:
        pg.set_viewport_size({"width": 1600, "height": 1000})


def _formula(pg: Any, shot: Shot) -> None:
    margem = _f("margem", "[receita] - [custo]")
    pct = _f("margem_pct", "Round([margem] / [receita] * 100, 1)")
    _flow(pg, "prep.formula", {"formulas": [_closed(margem), pct]})
    _wait_preview(pg, 1)
    shot(pg, "formula-encadeada", clip=_box(pg, ["#leftPanel .list-field"]))

    _set(pg, {"formulas": [_closed(margem), _closed(pct), _f("faixa", "")]})
    area = _items(pg).nth(2).locator(".fx textarea").first
    area.click()
    area.type("IF [mar")
    pg.wait_for_selector(".fx-suggest", timeout=5000)
    pg.wait_for_timeout(300)
    # só a fórmula 3 e as sugestões: o resto do painel já está no print de cima, e o canvas não entra
    box = pg.evaluate(
        """() => { const item = document.querySelectorAll('#leftPanel .list-field > .list-item')[2].getBoundingClientRect();
          const pop = document.querySelector('.fx-suggest').getBoundingClientRect();
          const x = item.left - 6, y = item.top - 6;
          return { x, y, width: Math.max(item.right, pop.right) + 6 - x, height: Math.max(item.bottom, pop.bottom) + 6 - y }; }"""
    )
    shot(pg, "formula-autocompletar", clip=box)
    area.press("Escape")


def _multirow(pg: Any, shot: Shot) -> None:
    pct = _f("receita_variacao_pct", "", recipe="pct", base="receita", direction="above", distance=1)
    mavg = _f("receita_media_movel", "", recipe="mavg", base="receita", window=3)
    pct, mavg = _recipes(pg, [pct, mavg])
    _flow(pg, "prep.multirow", {"formulas": [_closed(mavg), pct], "order_by": ORDER, "group_by": ["uf"]})
    _wait_preview(pg, 1)
    # do topo da lista até a prévia: "Resultado em", nome e tipo ficam de fora (o print iria além de uma página)
    shot(
        pg,
        "multirow-formulas",
        clip=_box(pg, ["#leftPanel .list-field", "#leftPanel .list-field .fx-preview"], cut=True),
    )

    _set(
        pg,
        {
            "formulas": [_f("mesmo_mes_ano_anterior", "", recipe="custom")],
            "order_by": ORDER,
            "group_by": ["uf"],
        },
    )
    _items(pg).nth(0).locator(".fx-row-ref").click()
    picker = pg.locator(".row-picker")
    picker.wait_for(timeout=5000)
    picker.locator(".rp-distance").fill("12")
    picker.locator(".rp-distance").dispatch_event("input")
    picker.locator("select").select_option("receita")
    pg.wait_for_timeout(300)
    # o seletor flutua sobre o painel: nos cantos arredondados, o painel por baixo apareceria no print
    pg.evaluate("() => document.querySelector('#leftPanel').style.visibility = 'hidden'")
    try:
        shot(picker, "outra-linha")
    finally:
        pg.evaluate("() => document.querySelector('#leftPanel').style.visibility = ''")
    pg.keyboard.press("Escape")


# ---------------------------------------------------------------- auxiliares


def _flow(pg: Any, tool: str, config: dict[str, Any]) -> None:
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)
    pg.evaluate(
        """([tool, config]) => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 140, { dataset: 'vendas_mensais_uf.csv', __label: 'Vendas por mês' }).id;
        const f = A.addNode(tool, 360, 140, config).id;
        A.connect(i, 'out', f, 'in'); window.__f063 = f; }""",
        [tool, config],
    )
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.evaluate("() => window.__S.select(window.__f063)")
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(900)
    pg.evaluate(
        "() => document.querySelectorAll('.toast, .run-notice, .canvas-hint').forEach((e) => e.remove())"
    )


def _set(pg: Any, config: dict[str, Any]) -> None:
    pg.evaluate(
        """(config) => window.__S.mutate((wf) => { const n = wf.nodes.find((k) => k.id === window.__f063);
        n.config = { ...n.config, ...config }; })""",
        config,
    )
    pg.evaluate("() => { window.__S.select(null); window.__S.select(window.__f063); }")
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(900)


def _recipes(pg: Any, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A fórmula que cada receita escreve, pela mesma conta da tela (``recipePatch``)."""
    return list(
        pg.evaluate(
            """(items) => import('/static/js/multirow_recipes.js').then((R) => items.map((it) => {
              const out = { ...it };
              for (const f of ['recipe', 'base']) Object.assign(out, R.recipePatch(out, f));
              return out; }))""",
            items,
        )
    )


def _items(pg: Any) -> Any:
    return pg.locator("#leftPanel .list-field").first.locator(":scope > .list-item")


def _wait_preview(pg: Any, index: int) -> None:
    _items(pg).nth(index).locator(".fx-preview-table").wait_for(timeout=20000)
    pg.wait_for_timeout(400)


def _box(pg: Any, selectors: list[str], cut: bool = False) -> dict[str, float]:
    """A caixa que cobre todos os seletores visíveis, com uma margem. ``cut``: termina no fim do último seletor."""
    box = dict(
        pg.evaluate(
            """(sels) => { const rs = sels.flatMap((s) => [...document.querySelectorAll(s)].filter((e) => e.getClientRects().length).slice(0, 1))
              .filter((e) => e.getClientRects().length).map((e) => e.getBoundingClientRect());
            const x = Math.min(...rs.map((r) => r.left)) - 6, y = Math.min(...rs.map((r) => r.top)) - 6;
            const r = Math.max(...rs.map((r) => r.right)) + 6, b = Math.max(...rs.map((r) => r.bottom)) + 6;
            const end = rs[rs.length - 1].bottom + 8;
            return { x, y, width: r - x, height: b - y, end }; }""",
            selectors,
        )
    )
    end = box.pop("end")
    if cut:
        box["height"] = end - box["y"]
    return box
