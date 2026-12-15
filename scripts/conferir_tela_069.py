"""Conferências da tela da spec 069 (DateTime com várias operações e duração; o seletor Outra linha inteiro na tela).

    uv run --with playwright python scripts/conferir_tela_069.py                # todas
    uv run --with playwright python scripts/conferir_tela_069.py outra_linha    # só uma

Rode nas duas marcas (``PRODATA_MARCA``): os prints saem na pasta temporária com o nome da marca.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import conferir_tela as base
from playwright.sync_api import Locator, Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")
VIAGENS = """id,saida,duracao,pausa
1,06/03/2026 17:00,1:30,0:20
2,09/03/2026 10:00,2h30,0:45
3,31/12/2026 23:00,90 min,0:10
"""


def _shot(pg: Page, name: str, selector: str = "#leftPanel") -> None:
    shot = Path(tempfile.gettempdir()) / f"conferir-069-{BRAND}-{name}.png"
    pg.locator(selector).first.screenshot(path=str(shot))
    print(f"      print: {shot}")


def _flow(pg: Page, tool: str, config: dict[str, Any]) -> None:
    pg.evaluate(base.UPLOAD, ["c069_viagens.csv", VIAGENS])
    base.new_flow(pg)
    pg.evaluate(
        """([tool, config]) => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 120, { dataset: 'c069_viagens.csv', __label: 'Viagens' }).id;
        const d = A.addNode(tool, 360, 120, config).id; const s = A.addNode('prep.select', 640, 120, {}).id;
        A.connect(i, 'out', d, 'in'); A.connect(d, 'out', s, 'in'); window.__n = d; window.__sel = s; }""",
        [tool, config],
    )
    base.run(pg)
    base.configure(pg, pg.evaluate("() => window.__n"))
    pg.wait_for_timeout(600)


def _steps(pg: Page) -> list[dict[str, Any]]:
    return list(
        pg.evaluate("() => window.__S.store.workflow.nodes.find((n) => n.id === window.__n).config.steps")
    )


def _items(pg: Page) -> Locator:
    return pg.locator("#leftPanel .list-field").first.locator(":scope > .list-item")


def _field(item: Locator, title: str) -> Locator:
    return item.locator(".field", has=item.page.locator(f".field-label:text-is('{title}')")).first


def outra_linha(pg: Page) -> None:
    """RF-6901: o seletor inteiro, com Inserir à vista, na janela expandida e no painel, em três tamanhos de tela."""
    view = pg.viewport_size
    for width, height in ((1440, 900), (1280, 720), (1100, 620)):
        pg.set_viewport_size({"width": width, "height": height})
        formula = {"recipe": "custom", "target": "new", "column": "viz", "type": "Auto", "expression": ""}
        _flow(pg, "prep.multirow", {"formulas": [formula]})
        pg.locator("#leftPanel .fx-expand").first.click()
        pg.locator("dialog .fx-row-ref").click()
        picker = pg.locator(".row-picker")
        for distance in ("1", "7"):  # além de 3 a régua cresce
            picker.locator(".rp-distance").fill(distance)
            pg.wait_for_timeout(150)
            box = picker.bounding_box()
            assert box is not None
            check(f"{width}×{height}, distância {distance}: o seletor cabe inteiro", box["y"] >= 0 and box["y"] + box["height"] <= height, box)  # fmt: skip
        _shot(pg, f"outra-linha-{width}", "dialog[open]")
        picker.locator("select").select_option("pausa")
        picker.get_by_role("button", name="Inserir").click(timeout=3000)
        pg.wait_for_timeout(300)
        wrote = pg.locator("dialog .fx textarea").input_value()
        check(f"{width}×{height}: Inserir escreve na fórmula", wrote == "[Row-7:pausa]", wrote)
        pg.get_by_role("button", name="Concluir").click()
        pg.wait_for_timeout(200)
    if view:
        pg.set_viewport_size(view)


def varias_operacoes(pg: Page) -> None:
    """RF-6902..6907, 6911..6914: montar a fila pela tela, com as colunas de cima, e conferir o resultado."""
    _flow(
        pg, "prep.datetime", {"recipe": "convert", "column": "saida"}
    )  # formato da 1.0.0: vira uma operação
    check("a caixa no formato da 1.0.0 abre com uma operação", len(_steps(pg)) == 1, _steps(pg))
    add = pg.get_by_role("button", name="Adicionar operação")
    add.click()
    pg.wait_for_timeout(400)
    check("adicionar recolhe a de cima e abre a nova", _items(pg).nth(0).evaluate("(e) => e.classList.contains('collapsed')") and _items(pg).count() == 2)  # fmt: skip
    _items(pg).nth(1).locator(".mr-card[data-recipe=convert]").click()
    _field(_items(pg).nth(1), "Coluna").locator("select").select_option("duracao")
    pg.wait_for_timeout(300)
    _field(_items(pg).nth(1), "Tipo do resultado").locator("select").select_option("Duration")
    pg.wait_for_timeout(300)
    add.click()
    pg.wait_for_timeout(400)
    third = _items(pg).nth(2)
    third.locator(".mr-card[data-recipe=shift]").click()
    pg.wait_for_timeout(300)
    options = _field(_items(pg).nth(2), "Coluna").locator("select option").all_inner_texts()
    check(
        "a operação 3 vê as de cima com o tipo novo",
        any(o.startswith("saida") and "data/hora" in o for o in options)
        and any(o.startswith("duracao") and "duração" in o for o in options),
        options,
    )
    _field(_items(pg).nth(2), "Coluna").locator("select").select_option("duracao")
    pg.wait_for_timeout(300)
    _field(_items(pg).nth(2), "Unidade").locator("select").select_option("duration")
    pg.wait_for_timeout(300)
    amount = _field(_items(pg).nth(2), "Quanto").locator("input")
    amount.fill("0:45")
    name = _field(_items(pg).nth(2), "Nome da coluna nova").locator("input")
    name.fill("total")
    name.dispatch_event("change")
    pg.wait_for_timeout(300)
    caption = pg.locator("#leftPanel .explainer .x-caption").inner_text()
    check("'Como funciona' explica a operação aberta", caption.startswith("Operação 3 (Somar ou tirar tempo): Soma 0:45"), caption)  # fmt: skip
    _shot(pg, "tres-operacoes")

    add.click()
    pg.wait_for_timeout(400)
    _items(pg).nth(3).locator(".mr-card[data-recipe=shift]").click()
    pg.wait_for_timeout(300)
    _field(_items(pg).nth(3), "Coluna").locator("select").select_option("saida")
    pg.wait_for_timeout(300)
    _field(_items(pg).nth(3), "Ou a quantidade de uma coluna").locator("select").select_option("total")
    pg.wait_for_timeout(300)
    options = _field(_items(pg).nth(3), "Coluna").locator("select option").all_inner_texts()
    check("a coluna criada diz de qual operação veio", any("total" in o and "operação 3" in o for o in options), options)  # fmt: skip
    cols = pg.evaluate("() => window.__S.upstreamColumns(window.__sel).map((c) => `${c.name}:${c.type}`)")
    check("a caixa de baixo já vê as colunas, antes de executar", "total:Duration" in cols and "saida_somado:Datetime" in cols, cols)  # fmt: skip
    base.run(pg)
    out = pg.evaluate(
        """async () => { const r = await (await fetch(`/api/results/${window.__S.store.workflow.id}/${window.__n}/out?limit=5`)).json();
        return r.rows.map((x) => [x.total, x.saida_somado]); }"""
    )
    check("1:30 + 0:45 = 2:15, somado a 06/03 17:00 dá 19:15", out[0][0] == 8100 and "19:15" in str(out[0][1]), out)  # fmt: skip

    # renomear acompanha; remover avisa
    _items(pg).nth(2).locator(".list-item-head .li-toggle").click()
    pg.wait_for_timeout(400)
    name = _field(_items(pg).nth(2), "Nome da coluna nova").locator("input")
    name.focus()
    name.fill("tempo_total")
    name.dispatch_event("change")
    pg.wait_for_timeout(500)
    check("renomear troca a referência na operação 4", _steps(pg)[3]["amount_column"] == "tempo_total", _steps(pg)[3])  # fmt: skip
    pg.locator(".toast").last.get_by_role("button", name="Desfazer").click()
    pg.wait_for_timeout(400)
    check("Desfazer volta o nome e a referência", (_steps(pg)[2]["target"], _steps(pg)[3]["amount_column"]) == ("total", "total"))  # fmt: skip
    _items(pg).nth(2).locator("button[title='Remover']").click()
    pg.wait_for_timeout(300)
    dialog = pg.locator(".dialog").last.inner_text()
    check("remover avisa quem fica com erro", "total" in dialog and "na operação 4" in dialog, dialog)
    pg.locator(".dialog").last.get_by_role("button", name="Cancelar").click()
    pg.wait_for_timeout(300)

    # fora de ordem: o erro diz a operação e como resolver
    _items(pg).nth(3).locator("button[title='Mover para cima']").click()
    pg.wait_for_timeout(300)
    base.run(pg)
    error = pg.evaluate("() => window.__S.nodeResult(window.__n)?.error || ''")
    check("fora de ordem, o erro diz como resolver", "Operação 3" in error and "a partir da operação 4" in error, error)  # fmt: skip
    _shot(pg, "erro-de-ordem")


CHECKS_069 = {"outra_linha": outra_linha, "varias_operacoes": varias_operacoes}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_069)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_069)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
