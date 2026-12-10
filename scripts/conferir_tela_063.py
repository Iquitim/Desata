"""Conferências da tela da spec 063 (Formula e Multi-Row), com os ajudantes e o servidor do ``conferir_tela.py``.

    uv run --with playwright python scripts/conferir_tela_063.py                  # todas
    uv run --with playwright python scripts/conferir_tela_063.py formula_colunas  # só algumas

Rode nas duas marcas (``PRODATA_MARCA`` com a pública e com a privada): os prints saem na pasta temporária com o
nome da marca. Conferências: formula_colunas (as colunas de cima no autocompletar, o erro da de baixo, renomear com
Desfazer, remover com aviso, a prévia e o esquema previsto), multirow_formulas (duas fórmulas na Multi-Row, a
direção da receita, o verso) e outra_linha (o seletor com a régua).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Locator, Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")

VENDAS = """uf,mes,valor,custo
SP,1,100,60
SP,2,120,70
RJ,1,50,30
SP,3,,10
RJ,2,65,40
RJ,3,60,35
"""


def _shot(pg: Page, name: str, selector: str = "#leftPanel") -> None:
    shot = Path(tempfile.gettempdir()) / f"conferir-063-{BRAND}-{name}.png"
    pg.locator(selector).screenshot(path=str(shot))
    print(f"      print: {shot}")


def _flow(pg: Page, tool: str, config: dict[str, object]) -> str:
    pg.evaluate(base.UPLOAD, ["c063_vendas.csv", VENDAS])
    base.new_flow(pg)
    node = pg.evaluate(
        """([tool, config]) => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 120, { dataset: 'c063_vendas.csv', __label: 'Vendas' }).id;
        const f = A.addNode(tool, 360, 120, config).id;
        const s = A.addNode('prep.select', 640, 120, {}).id;
        A.connect(i, 'out', f, 'in'); A.connect(f, 'out', s, 'in'); window.__f = f; window.__sel = s; return f; }""",
        [tool, config],
    )
    base.run(pg)
    base.configure(pg, node)
    pg.wait_for_timeout(600)
    return str(node)


def _items(pg: Page) -> Locator:
    return pg.locator("#leftPanel .list-field").first.locator(":scope > .list-item")


def _formula(target: str, expression: str) -> dict[str, object]:
    return {"target": "new", "column": target, "existing": "", "type": "Auto", "expression": expression}


def _config(pg: Page) -> dict[str, object]:
    return dict(pg.evaluate("() => window.__S.store.workflow.nodes.find((n) => n.id === window.__f).config"))


def _type_in(pg: Page, item: Locator, text: str) -> None:
    area = item.locator(".fx textarea").first
    area.click()
    area.fill(text)
    area.dispatch_event("input")
    pg.wait_for_timeout(700)


def formula_colunas(pg: Page) -> None:
    """RF-6301..6306: as colunas de cima, o erro da de baixo, renomear, remover, prévia e esquema previsto."""
    formulas = [_formula("margem", "[valor] - [custo]"), _formula("dobro", "[margem] * 2")]
    _flow(pg, "prep.formula", {"formulas": formulas})
    second = _items(pg).nth(1)
    status = second.locator(".expr-status").inner_text()
    check("a fórmula 2 com a coluna da 1: 'Expressão válida'", "Expressão válida" in status, status)
    bad = second.locator(".fx .fx-bad").count()
    check("a coluna de cima não fica marcada como desconhecida", bad == 0, bad)
    heads = [_items(pg).nth(k).locator(".li-name").inner_text() for k in range(2)]
    check("o cabeçalho de cada fórmula diz a coluna que ela cria", heads == ["margem", "dobro"], heads)

    # autocompletar: a coluna de cima aparece, com a origem
    area = second.locator(".fx textarea").first
    area.click()
    area.press("End")
    area.type(" + [mar")
    pg.wait_for_timeout(500)
    hints = pg.locator(".fx-suggest").first.inner_text() if pg.locator(".fx-suggest").count() else ""
    check(
        "o autocompletar oferece margem, criada na fórmula 1",
        "margem" in hints and "criada na fórmula 1" in hints,
        hints,
    )
    _shot(pg, "autocompletar")
    area.press("Escape")
    _type_in(pg, second, "[margem] * 2")

    # prévia com os dados
    pg.wait_for_selector("#leftPanel .fx-preview-table", timeout=8000)
    preview = second.locator(".fx-preview-table").inner_text()
    check(
        "a prévia da fórmula 2 mostra margem e dobro, com 80 na primeira linha",
        "dobro" in preview and "80" in preview,
        preview,
    )

    # erro da coluna de baixo
    first = _items(pg).nth(0)
    _type_in(pg, first, "[dobro] + 1")
    status = first.locator(".expr-status").inner_text()
    check(
        "citar a coluna da fórmula 2 na 1 explica como resolver",
        "só existe a partir da fórmula 2" in status,
        status,
    )
    _type_in(pg, first, "[valor] - [custo]")

    # renomear com Desfazer
    name = first.locator("input.input").first
    name.fill("margem_bruta")
    name.dispatch_event("change")
    pg.wait_for_timeout(600)
    expr = _config(pg)["formulas"][1]["expression"]  # type: ignore[index]
    toast = pg.locator(".toast").last.inner_text() if pg.locator(".toast").count() else ""
    check(
        "renomear troca a referência na fórmula 2 e avisa",
        expr == "[margem_bruta] * 2" and "1 referência trocada" in toast,
        (expr, toast),
    )
    _shot(pg, "renomear", "#toasts")
    pg.locator(".toast").last.get_by_role("button", name="Desfazer").click()
    pg.wait_for_timeout(500)
    cfg = _config(pg)["formulas"]
    check(
        "Desfazer volta o nome e a referência",
        cfg[0]["column"] == "margem" and cfg[1]["expression"] == "[margem] * 2",
        cfg,
    )  # type: ignore[index]

    # esquema previsto para a caixa de baixo, antes de executar
    pg.evaluate(
        """() => window.__S.mutate((wf) => { const n = wf.nodes.find((k) => k.id === window.__f);
        n.config.formulas.push({ target: 'new', column: 'triplo', existing: '', type: 'Float64', expression: '[valor] * 3' }); })"""
    )
    cols = pg.evaluate("() => window.__S.upstreamColumns(window.__sel).map((c) => c.name + ':' + c.type)")
    check(
        "a caixa de baixo já vê a coluna nova, com o tipo, antes de executar", "triplo:Float64" in cols, cols
    )

    # remover com aviso
    base.configure(pg, pg.evaluate("() => window.__f"))
    pg.wait_for_timeout(500)
    _items(pg).nth(0).locator("button[title='Remover']").click()
    pg.wait_for_timeout(300)
    dialog = pg.locator(".dialog").last.inner_text() if pg.locator(".dialog").count() else ""
    check(
        "remover a fórmula 1 avisa que a 2 fica com erro",
        "na fórmula 2" in dialog and "margem" in dialog,
        dialog,
    )
    _shot(pg, "remover", ".dialog")
    pg.locator(".dialog").last.get_by_role("button", name="Cancelar").click()
    pg.wait_for_timeout(300)
    check("Cancelar mantém as três fórmulas", len(_config(pg)["formulas"]) == 3, _config(pg))  # type: ignore[arg-type]

    # arrastar: a alça existe; subir a 3 para o topo revalida e mostra o erro da ordem
    handles = pg.locator("#leftPanel .li-drag").count()
    check("cada fórmula tem a alça de arrastar", handles == 3, handles)
    _items(pg).nth(1).locator("button[title='Mover para cima']").click()
    pg.wait_for_timeout(900)
    status = _items(pg).nth(0).locator(".expr-status").inner_text()
    check(
        "ao subir 'dobro' para o topo, ele avisa da ordem",
        "só existe a partir da fórmula 2" in status,
        status,
    )
    _shot(pg, "formula-colunas")


def multirow_formulas(pg: Page) -> None:
    """RF-6311..6315, RF-6324, RF-6325: duas fórmulas na Multi-Row, a receita com direção, o esquema e o verso."""
    anterior = {**_formula("anterior", "[Row-2:valor]"), "recipe": "prev", "base": "valor", "distance": 2}
    delta = {**_formula("delta", "[valor] - [anterior]"), "recipe": "custom"}
    _flow(
        pg,
        "prep.multirow",
        {"formulas": [anterior, delta], "order_by": [{"column": "mes"}], "group_by": ["uf"]},
    )
    items = _items(pg)
    check("duas fórmulas, cada uma com os cartões das receitas", items.count() == 2 and items.nth(1).locator(".mr-card").count() == 9,
          (items.count(), items.nth(1).locator(".mr-card").count()))  # fmt: skip
    active = items.nth(0).locator(".mr-card.active").get_attribute("data-recipe")
    box = items.nth(0).locator(".mr-formula code").inner_text()
    check(
        "a fórmula 1 é a receita 'Valor anterior' com 2 linhas",
        active == "prev" and box == "[Row-2:valor]",
        (active, box),
    )
    status = items.nth(1).locator(".expr-status").inner_text()
    check("a fórmula 2 usa a coluna da 1 e fica válida", "Expressão válida" in status, status)
    pg.wait_for_selector("#leftPanel .fx-preview-table", timeout=8000)
    previews = pg.locator("#leftPanel .fx-preview-table").count()
    check("as duas fórmulas têm prévia com os dados", previews == 2, previews)
    out = pg.evaluate(
        """async () => { const S = window.__S; const r = S.nodeResult(window.__f);
        const page = await (await fetch(`/api/results/${S.store.workflow.id}/${window.__f}/out?limit=20`)).json();
        return { extra: r.extra, rows: page.rows.filter((x) => x.uf === 'RJ').map((x) => x.delta) }; }"""
    )
    check("delta = valor - o de 2 meses antes, no mesmo estado", out["rows"] == [None, None, 10], out)
    facts = out["extra"]["multirow"]
    check(
        "o verso conta as linhas sem a vizinha", facts[0] == {"coluna": "anterior", "sem_vizinha": 4}, facts
    )
    caption = pg.locator("#leftPanel .explainer .x-caption").inner_text()
    check(
        "'Como funciona' explica a fórmula aberta, com o número",
        caption.startswith("Fórmula 1 (anterior)"),
        caption,
    )
    _shot(pg, "multirow-duas")

    # direção: para baixo
    items.nth(0).locator(".field", has=pg.locator(".field-label", has_text="Comparar com")).locator(
        "select"
    ).select_option("below")
    pg.wait_for_timeout(700)
    box = _items(pg).nth(0).locator(".mr-formula code").inner_text()
    check("'Linhas de baixo' escreve [Row+2:valor]", box == "[Row+2:valor]", box)
    caption = pg.locator("#leftPanel .explainer .x-caption").inner_text()
    check("e o esquema fala de 2 linhas depois", "2 linhas depois" in caption, caption)

    # a segunda fórmula com outra receita, na mesma caixa
    _items(pg).nth(1).locator(".mr-card[data-recipe=fill]").click()
    pg.wait_for_timeout(700)
    second = _config(pg)["formulas"][1]  # type: ignore[index]
    check(
        "dá para ter receita e fórmula livre na mesma caixa",
        second["recipe"] == "fill" and _config(pg)["formulas"][0]["recipe"] == "prev",
        second,
    )  # type: ignore[index]

    # RF-6315: a caixa que entra pela tela com o formato antigo (colada de uma versão anterior, criada por script)
    old = pg.evaluate(
        """() => window.__A.addNode('prep.multirow', 360, 400, { recipe: 'diff', base: 'valor', column: 'variacao' }).config"""
    )
    first = (old.get("formulas") or [{}])[0]
    check(
        "a config antiga criada pela tela vira a lista, com a fórmula e os campos do padrão",
        "recipe" not in old
        and first.get("recipe") == "diff"
        and first.get("column") == "variacao"
        and "distance" in first,
        old,
    )


def outra_linha(pg: Page) -> None:
    """RF-6321..6323: o botão Outra linha, a régua, o que vai ser inserido, a dica e o erro de distância."""
    custom = {**_formula("viz", ""), "recipe": "custom"}
    _flow(pg, "prep.multirow", {"formulas": [custom], "order_by": [{"column": "mes"}], "group_by": ["uf"]})
    item = _items(pg).nth(0)
    tools = item.locator(".fx-toolbar").inner_text()
    check(
        "a barra troca 'Linha anterior/seguinte' por 'Outra linha'",
        "Outra linha" in tools and "Linha anterior" not in tools,
        tools,
    )
    item.locator(".fx-row-ref").click()
    picker = pg.locator(".row-picker")
    picker.wait_for(timeout=3000)
    picker.locator(".rp-distance").fill("3")
    picker.locator(".rp-distance").dispatch_event("input")
    picker.locator("select").select_option("valor")
    pg.wait_for_timeout(200)
    phrase = picker.locator(".rp-phrase").inner_text()
    check(
        "acima, 3, valor: mostra [Row-3:valor], o valor de 3 linhas acima",
        phrase.startswith("[Row-3:valor]") and "3 linhas acima" in phrase,
        phrase,
    )
    cells = picker.locator(".rp-cell").all_inner_texts()
    picked = picker.locator(".rp-picked").inner_text()
    check(
        "a régua vai de −3 a +3 com a escolhida em destaque",
        cells[0] == "−3" and cells[-1] == "+3" and picked == "−3",
        (cells, picked),
    )
    picker.locator(".rp-distance").fill("7")
    picker.locator(".rp-distance").dispatch_event("input")
    picker.locator(".segment[data-direction=below]").click()
    pg.wait_for_timeout(200)
    cells = picker.locator(".rp-cell").all_inner_texts()
    check("além de 3, a régua corta com … e mostra +7 na ponta", cells[-2:] == ["…", "+7"], cells)
    _shot(pg, "outra-linha", ".row-picker")
    picker.locator(".rp-distance").fill("250")
    picker.locator(".rp-distance").dispatch_event("input")
    pg.wait_for_timeout(200)
    far = picker.locator(".rp-phrase").inner_text()
    check("distância acima de 100 fica em 100 (o limite do motor)", far.startswith("[Row+100:valor]"), far)
    picker.locator(".segment[data-direction=above]").click()
    picker.locator(".rp-distance").fill("3")
    picker.locator(".rp-distance").dispatch_event("input")
    picker.get_by_role("button", name="Inserir").click()
    pg.wait_for_timeout(700)
    expr = _config(pg)["formulas"][0]["expression"]  # type: ignore[index]
    check("Inserir escreve [Row-3:valor] na fórmula", expr == "[Row-3:valor]", expr)
    status = item.locator(".expr-status").inner_text()
    check("e a fórmula fica válida", "Expressão válida" in status, status)

    # a dica ao passar o mouse
    ref = pg.locator("#leftPanel .fx-hl .fx-col").first
    box = ref.bounding_box()
    assert box is not None
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.wait_for_timeout(200)
    tip = item.locator(".fx textarea").get_attribute("title") or ""
    check("passar o mouse diz '3 linhas acima, no mesmo grupo'", "3 linhas acima, no mesmo grupo" in tip, tip)

    # distância fora do limite
    _type_in(pg, item, "[Row-0:valor]")
    status = item.locator(".expr-status").inner_text()
    check("distância 0 é erro em português antes de executar", "entre 1 e 100 linhas" in status, status)


CHECKS_063 = {
    "outra_linha": outra_linha,
    "formula_colunas": formula_colunas,
    "multirow_formulas": multirow_formulas,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_063)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_063)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
