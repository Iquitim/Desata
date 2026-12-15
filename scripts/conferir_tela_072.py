"""Conferências da tela da spec 072 (as datas no modelo escolhido).

    uv run --with playwright python scripts/conferir_tela_072.py            # todas
    uv run --with playwright python scripts/conferir_tela_072.py grade      # só uma

menu: Exibir › Datas com os dois modelos e o valor atual, guardado ao recarregar; grade: a mesma coluna nos dois
modelos, sem executar de novo; painel: o eixo de data do dashboard; pedido: a tela manda o modelo ao servidor. Rode nas duas marcas (``PRODATA_MARCA``).
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")
BUILD = """() => { const A = window.__A;
  return A.addNode('io.input_data', 120, 200, { dataset: 'datas_072.csv' }).id; }"""
CSV = "id,aberto_em\n1,2026-12-31T14:30:00\n2,2026-07-08T09:05:00\n3,2026-01-02T23:59:00\n"
CELLS = """() => { const table = document.querySelector('#results .data-table');
  const names = [...table.querySelectorAll('thead th')].map((th) => th.querySelector('.th-name')?.textContent ?? '');
  const i = names.indexOf('aberto_em');
  return [...table.querySelectorAll('tbody tr')].slice(0, 3).map((tr) => tr.children[i]?.textContent.trim()); }"""
BR = re.compile(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}(:\d{2})?$")
US = re.compile(r"^\d{2}/\d{2}/\d{4} \d{1,2}:\d{2}(:\d{2})? (AM|PM)$")


def _shot(pg: Page, name: str, selector: str) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-072-{BRAND}-{name}-{theme}.png"
        pg.locator(selector).first.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _choose(pg: Page, name: str) -> None:
    pg.locator(".top-menu", has_text="Exibir").click()
    pg.locator(".menu:not(.submenu) .menu-item", has_text="Datas").hover()
    pg.locator(".menu.submenu").wait_for(timeout=5000)
    pg.locator(".menu.submenu .menu-item", has_text=name).click()
    pg.wait_for_timeout(400)


def _value(pg: Page) -> str:
    pg.locator(".top-menu", has_text="Exibir").click()
    text = pg.locator(".menu:not(.submenu) .menu-item", has_text="Datas").inner_text()
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    return text


def menu(pg: Page) -> None:
    """RF-7201: o submenu com os dois modelos e o exemplo, o valor atual à direita, guardado neste computador."""
    check("começa em Brasil", "Brasil" in _value(pg), _value(pg))
    pg.locator(".top-menu", has_text="Exibir").click()
    pg.locator(".menu:not(.submenu) .menu-item", has_text="Datas").hover()
    sub = pg.locator(".menu.submenu")
    sub.wait_for(timeout=5000)
    items = sub.locator(".menu-item").all_inner_texts()
    check("três opções", len(items) == 3, items)
    check("Brasil com o exemplo", any("31/12/2026 14:30" in t and "Brasil" in t for t in items), items)
    check("Estados Unidos com o exemplo", any("12/31/2026 2:30 PM" in t and "Estados Unidos" in t for t in items), items)  # fmt: skip
    check("ISO com o exemplo", any("2026-12-31 14:30" in t and "ISO" in t for t in items), items)
    _shot(pg, "menu", ".menu.submenu")
    pg.keyboard.press("Escape")
    pg.keyboard.press("Escape")
    _choose(pg, "Estados Unidos")
    check("o valor passa a Estados Unidos", "Estados Unidos" in _value(pg))
    base.ready(pg)
    check("a escolha fica guardada ao recarregar", "Estados Unidos" in _value(pg))
    _choose(pg, "Brasil")
    check("e volta a Brasil", "Brasil" in _value(pg))


def grade(pg: Page) -> None:
    """RF-7202 e aceite 3: a mesma coluna nos dois modelos, redesenhada sem executar o fluxo de novo."""
    pg.evaluate(base.UPLOAD, ["datas_072.csv", CSV])
    pg.evaluate("() => import('/static/js/datasets.js').then((D) => D.refreshDatasets())")
    base.new_flow(pg)
    node = pg.evaluate(BUILD)
    base.run(pg)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node)
    pg.locator("#results .tabs .tab[data-tab=data]").click()
    pg.locator("#results .data-table tbody tr").first.wait_for(timeout=15000)
    br = pg.evaluate(CELLS)
    check("Brasil: dia/mês/ano e 24 horas", bool(br) and all(BR.match(c or "") for c in br), br)
    pg.evaluate("() => { window.__run = window.__S.store.execution; }")
    _choose(pg, "Estados Unidos")
    us = pg.evaluate(CELLS)
    check("Estados Unidos: mês/dia/ano e AM/PM", bool(us) and all(US.match(c or "") for c in us), us)
    same = br[0][:2] == us[0][3:5] and br[0][3:5] == us[0][:2]
    check("o mesmo dia, com dia e mês trocados", same, [br[0], us[0]])
    check("sem executar de novo", pg.evaluate("() => window.__S.store.execution === window.__run"))
    _shot(pg, "grade-eua", "#results .data-table")
    _choose(pg, "ISO")
    iso = pg.evaluate(CELLS)
    check("ISO: ano-mês-dia e 24 horas", iso[0] == "2026-12-31 14:30" and iso[2] == "2026-01-02 23:59", iso)
    _shot(pg, "grade-iso", "#results .data-table")
    _choose(pg, "Brasil")
    check("e volta ao modelo do Brasil", pg.evaluate(CELLS) == br)
    check("o dia certo: 31/12/2026 14:30 e 12/31/2026 2:30 PM", br[0] == "31/12/2026 14:30" and us[0] == "12/31/2026 2:30 PM", [br[0], us[0]])  # fmt: skip


TICKS = "() => [...document.querySelectorAll('#dashboard .chart-card .x-tick')].map((t) => t.textContent)"


def painel(pg: Page) -> None:
    """RF-7205: o eixo de data do dashboard no modelo escolhido, sem executar de novo."""
    pg.evaluate(base.UPLOAD, ["datas_072.csv", CSV])
    pg.evaluate("() => import('/static/js/datasets.js').then((D) => D.refreshDatasets())")
    base.new_flow(pg)
    pg.evaluate(
        """(defaults) => { const A = window.__A;
          const i = A.addNode('io.input_data', 120, 200, { dataset: 'datas_072.csv' }).id;
          const c = A.addNode('bi.chart', 420, 200, { ...defaults, chart_type: 'bar', x_column: 'aberto_em', x_period: 'day',
            agg: 'count', sort: 'label', title: 'Por dia' }).id;
          A.connect(i, 'out', c, 'in'); }""",
        base.CHART_DEFAULTS,
    )
    base.run(pg)
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.locator("#dashboard .chart-card .x-tick").first.wait_for(timeout=20000)
    br = pg.evaluate(TICKS)
    check("Brasil: o eixo por dia em dia/mês/ano", br == ["02/01/2026", "08/07/2026", "31/12/2026"], br)
    pg.evaluate("() => { window.__run = window.__S.store.execution; }")
    for name, expected in (
        ("Estados Unidos", ["01/02/2026", "07/08/2026", "12/31/2026"]),
        ("ISO", ["2026-01-02", "2026-07-08", "2026-12-31"]),
    ):
        _choose(pg, name)
        ticks = pg.evaluate(TICKS)
        check(f"{name}: o mesmo eixo no modelo", ticks == expected, ticks)
    check("sem executar de novo", pg.evaluate("() => window.__S.store.execution === window.__run"))
    _shot(pg, "painel-iso", "#dashboard .chart-card")
    _choose(pg, "Brasil")
    check("e volta ao Brasil", pg.evaluate(TICKS) == br)
    pg.locator("#viewSwitch .segment[data-view=designer]").click()


def pedido(pg: Page) -> None:
    """RF-7204: cada pedido leva o modelo, para os textos que o servidor monta."""
    seen: list[str] = []
    pg.on(
        "request", lambda r: seen.append(r.headers.get("x-prodata-datas", "")) if "/api/" in r.url else None
    )
    _choose(pg, "Estados Unidos")
    pg.evaluate("() => import('/static/js/api.js').then((m) => m.api.limitsNotice())")
    pg.wait_for_timeout(500)
    check("o pedido leva us", "us" in seen, seen[-3:])
    _choose(pg, "ISO")
    seen.clear()
    pg.evaluate("() => import('/static/js/api.js').then((m) => m.api.limitsNotice())")
    pg.wait_for_timeout(500)
    check("o pedido leva iso", "iso" in seen, seen[-3:])
    _choose(pg, "Brasil")
    seen.clear()
    pg.evaluate("() => import('/static/js/api.js').then((m) => m.api.limitsNotice())")
    pg.wait_for_timeout(500)
    check("e br depois de voltar", "br" in seen and "us" not in seen, seen[-3:])


CHECKS_072 = {"menu": menu, "grade": grade, "painel": painel, "pedido": pedido}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_072)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_072)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
