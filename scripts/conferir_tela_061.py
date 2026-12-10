"""Conferências da tela da spec 061, com os ajudantes e o servidor do ``conferir_tela.py``.

uv run --with playwright python scripts/conferir_tela_061.py            # todas
uv run --with playwright python scripts/conferir_tela_061.py memoria    # só algumas
"""

from __future__ import annotations

import contextlib
import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

check = base.check


def _shots(pg: Page, name: str, target: str | None = None) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-{name}-{theme}.png"
        if target:
            pg.locator(target).first.screenshot(path=str(shot))
        else:
            pg.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _flow_with_rows(pg: Page, label: str, rows: int) -> str:
    wf = base.new_flow(pg)
    pg.evaluate(
        """([label, n]) => { const A = window.__A;
        A.addNode('io.text_input', 80, 80, { table: { columns: ['a', 'b'],
          rows: Array.from({ length: n }, (_, i) => [String(i), 'linha ' + i]) }, __label: label }); }""",
        [label, rows],
    )
    base.run(pg)
    return wf


def _open_panel(pg: Page) -> None:
    pg.evaluate("() => import('/static/js/perf_panel.js').then((P) => P.openPanel())")
    pg.locator(".pp-window").wait_for(timeout=5000)
    pg.locator(".pp-tab", has_text="Agora").click()
    pg.locator(".pp-mem-flow").first.wait_for(timeout=10000)


def memoria(pg: Page) -> None:
    """RF-6121..6123: as origens (este fluxo, outra aba), os nomes das caixas e o título da última execução."""
    first = _flow_with_rows(pg, "Clientes antigos", 4000)
    second = _flow_with_rows(pg, "Metas novas", 50)
    _open_panel(pg)
    origins = pg.evaluate(
        "() => Object.fromEntries([...document.querySelectorAll('.pp-mem-flow')].map((d) => [d.dataset.workflow, d.dataset.origin]))"
    )
    check(
        "a aba ativa é Este fluxo; a outra aba aparece como Aberto em outra aba",
        origins.get(second) == "here" and origins.get(first) == "tab",
        origins,
    )
    other = pg.locator(f'.pp-mem-flow[data-workflow="{first}"]')
    other.locator("summary").click()
    names = other.locator(".pp-mem-nodes .pp-link").all_inner_texts()
    check("o nome da caixa de outra aba é achado", "Clientes antigos" in names, names)
    pg.locator(".pp-mem").scroll_into_view_if_needed()
    _shots(pg, "061-memoria", ".pp-window")
    other.locator(".pp-mem-nodes .pp-link", has_text="Clientes antigos").click()
    pg.wait_for_timeout(600)
    now = pg.evaluate("() => window.__S.store.workflow.id")
    check("clicar na caixa de outra aba troca para a aba", now == first, now)


def limpar(pg: Page) -> None:
    """RF-6131..6134: a confirmação (o que não muda, o aviso de Continuar de onde parou) e o Limpar de verdade."""
    _flow_with_rows(pg, "Para limpar", 3000)
    pg.evaluate(
        """() => { const ex = window.__S.store.execution; const ids = Object.keys(ex.node_results);
        ex.node_results[ids[0]].extra = { ...(ex.node_results[ids[0]].extra || {}), stopped: true };
        ex.node_results['fantasma'] = { status: 'executed' }; }"""
    )  # parou no meio: tem Continuar de onde parou
    _open_panel(pg)
    pg.locator(".pp-window .pp-clear").click()
    dialog = pg.locator(".dialog", has_text="Limpar a memória?")
    dialog.wait_for(timeout=5000)
    text = dialog.inner_text()
    check(
        "a confirmação diz o que não muda (versões, recuperação, histórico, agendadas)",
        all(w in text for w in ("versões anteriores", "recuperação", "histórico", "execuções agendadas")),
        text,
    )
    check("o aviso de Continuar de onde parou aparece", dialog.locator(".pp-clear-resume").count() == 1, text)
    _shots(pg, "061-limpar", ".dialog")
    dialog.locator("button", has_text="Limpar").last.click()
    pg.locator(".toast", has_text="Liberados").wait_for(timeout=10000)
    pg.wait_for_timeout(400)
    left = pg.evaluate(
        "() => fetch('/api/performance/breakdown').then((r) => r.json()).then((d) => d.fluxos.length)"
    )
    check("depois de limpar não sobra resultado", left == 0, left)
    check(
        "a aba mostra as caixas como não executadas", pg.evaluate("() => window.__S.store.execution === null")
    )


def resumo(pg: Page) -> None:
    """RF-6141..6143: pôr pelo painel, as cores, tirar pelo ×, pôr pelo menu Exibir."""
    _open_panel(pg)
    pg.locator('.pp-window button[aria-label*="barra de status"], .pp-window .pp-to-status').first.click()
    summary = pg.locator("#statusbar .ps-sum")
    summary.locator(".ps-main", has_text="RAM").wait_for(timeout=5000)
    check(
        "o resumo aparece na barra de status com a RAM e os resultados", "Resultados" in summary.inner_text()
    )
    _shots(pg, "061-resumo", "#statusbar")
    tones = pg.evaluate(
        """() => import('/static/js/perf_status.js').then((S) => [
          S.toneOf({ memoria_computador: 100, memoria_livre: 50, resultados_ram: 10, limite_resultados: 100 }).tone,
          S.toneOf({ memoria_computador: 100, memoria_livre: 8, resultados_ram: 10, limite_resultados: 100 }).tone,
          S.toneOf({ memoria_computador: 100, memoria_livre: 50, resultados_ram: 90, limite_resultados: 100 }).tone,
          S.toneOf({ memoria_computador: 100, memoria_livre: 4, resultados_ram: 90, limite_resultados: 100 }).tone])"""
    )
    check(
        "as cores: normal, âmbar (<10%), âmbar (>80% do limite), vermelho (<5%)",
        tones == ["", "warn", "warn", "danger"],
        tones,
    )
    summary.locator(".ps-close").click()
    check("o × tira o resumo", summary.is_hidden())
    pg.locator(".top-menu", has_text="Exibir").click()
    pg.locator(".menu .menu-item", has_text="Resumo do desempenho na barra de status").click()
    check("o menu Exibir põe de volta", summary.is_visible())
    pg.reload()
    pg.locator("#statusbar .ps-sum .ps-main").wait_for(timeout=10000)
    check("a escolha fica guardada", pg.locator("#statusbar .ps-sum").is_visible())


def _upload(pg: Page, *names: str) -> None:
    for n in names:
        pg.evaluate(base.UPLOAD, [n, "uf,valor\nSP,1\nRJ,2\n"])
    pg.evaluate("() => import('/static/js/datasets.js').then((D) => D.refreshDatasets())")


def _data_view(pg: Page, search: str = "") -> None:
    # os Cartões, sem juntar os arquivos numerados em séries (spec 066): estas conferências são das fontes uma a uma
    pg.evaluate(
        "() => import('/static/js/data_prefs.js').then((P) => { P.prefs.view = 'cards'; P.prefs.series = false; })"
    )
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".org-list .dv-card-item").first.wait_for(timeout=10000)
    box = pg.locator(".dv-list input[type=search]")
    box.fill(search)
    pg.wait_for_timeout(300)


def _mode(pg: Page, mode: str) -> None:
    """Agrupar por Pastas, Tipos ou Fluxos: pelo botão de agrupar e ordenar da barra (spec 066)."""
    pg.locator(".dl-options").click()
    pg.locator(".menu .menu-item", has_text="Agrupar por").click()
    pg.locator(".menu.submenu .menu-item", has_text=mode).click()
    pg.wait_for_timeout(300)


def _picked(pg: Page) -> list[str]:
    return list(
        pg.evaluate(
            "() => [...document.querySelectorAll('.org-list .dv-card-item.picked')].map((c) => c.dataset.key)"
        )
    )


def _card(pg: Page, key: str):
    return pg.locator(f'.org-list .dv-card-item[data-key="{key}"]')


def marcar(pg: Page) -> None:
    """RF-6111: Shift+clique, Ctrl+A, Esc, o retângulo pela coluna dos ícones, Shift+↓ e espaço na vista Dados."""
    names = [f"m061_{i}.csv" for i in range(1, 6)]
    _upload(pg, *names)
    _data_view(pg, "m061_")
    keys = [f"file:{n}" for n in names]
    _card(pg, keys[0]).click()
    pg.wait_for_timeout(300)
    _card(pg, keys[3]).click(modifiers=["Shift"])
    check("Shift+clique marca do aberto até ali, na ordem da tela", _picked(pg) == keys[:4], _picked(pg))
    bar = pg.locator(".org-picked")
    check(
        "a barra das marcadas fica embaixo da lista, com Excluir",
        bar.is_visible() and "Excluir" in bar.inner_text(),
        bar.inner_text(),
    )
    _card(pg, keys[1]).focus()
    pg.keyboard.press("Control+a")
    check("Ctrl+A marca todas as que aparecem (com a busca)", sorted(_picked(pg)) == keys, _picked(pg))
    pg.keyboard.press("Escape")
    check("Esc desmarca", _picked(pg) == [])
    a = _card(pg, keys[0]).locator(".dv-card-icon").bounding_box()
    c = _card(pg, keys[2]).locator(".dv-card-icon").bounding_box()
    assert a and c
    pg.mouse.move(a["x"] + 6, a["y"] + 6)
    pg.mouse.down()
    pg.mouse.move(a["x"] + 12, a["y"] + 30, steps=4)
    pg.mouse.move(c["x"] + 10, c["y"] + 10, steps=8)
    pg.mouse.up()
    check(
        "segurar e arrastar pela coluna dos ícones marca as que o retângulo toca",
        sorted(_picked(pg)) == keys[:3],
        _picked(pg),
    )
    check("o retângulo não abre a fonte nem a leva para uma pasta", pg.locator(".lasso").count() == 0)
    pg.keyboard.press("Escape")
    _card(pg, keys[1]).focus()
    pg.keyboard.press("Shift+ArrowDown")
    pg.keyboard.press("Shift+ArrowDown")
    check("Shift+↓ marca do ponto de partida até onde o foco chegou", _picked(pg) == keys[1:4], _picked(pg))
    pg.keyboard.press("Space")
    check("espaço desmarca a fonte com o foco", _picked(pg) == keys[1:3], _picked(pg))
    _card(pg, keys[4]).locator(".dv-card-check").click(force=True)
    check(
        "a caixa de seleção no ícone marca e fica marcada",
        keys[4] in _picked(pg) and _card(pg, keys[4]).locator(".dv-card-check").is_checked(),
        _picked(pg),
    )
    _shots(pg, "061-marcar", ".dv-list")
    pg.keyboard.press("Escape")


def excluir(pg: Page) -> None:
    """RF-6103, RF-6112: Excluir as marcadas: o que acontece com cada tipo, falha no meio, o vinculado fica no disco."""
    _upload(pg, "x061_1.csv", "x061_2.csv", "x061_3.csv")
    linked = Path(tempfile.mkdtemp(prefix="x061-")) / "x061_vinculado.csv"
    linked.write_text("uf,valor\nSP,1\n", encoding="utf-8")
    pg.evaluate(base.POST, ["/api/datasets/link", {"path": str(linked)}])
    pg.evaluate(
        base.POST, ["/api/constants", {"constant": {"name": "x061_meta", "type": "number", "value": "5"}}]
    )
    pg.evaluate("() => import('/static/js/datasets.js').then((D) => D.refreshDatasets())")
    pg.evaluate("() => import('/static/js/constants.js').then((C) => C.refreshConstants())")
    _data_view(pg, "x061")
    pg.locator(".org-list .dv-card-item").first.focus()
    pg.keyboard.press("Control+a")
    check("as 5 fontes marcadas", len(_picked(pg)) == 5, _picked(pg))
    pg.locator('.org-picked [data-action="remove"]').click()
    dialog = pg.locator("dialog", has_text="Excluir 5 fontes?")
    dialog.wait_for(timeout=5000)
    groups = dialog.locator(".rm-kind").evaluate_all("(els) => els.map((e) => e.dataset.group)")
    check(
        "a janela agrupa por tipo: enviados, vinculados, constantes",
        groups == ["uploaded", "linked", "const"],
        groups,
    )
    text = dialog.inner_text()
    check(
        "o vinculado só perde o vínculo; o arquivo continua no computador",
        "continuam no computador" in text,
        text,
    )
    go = dialog.locator(".dialog-footer .btn-danger")
    check(
        "o botão diz o que faz",
        go.inner_text().strip() == "Excluir / remover vínculo de 5 fontes",
        go.inner_text(),
    )
    _shots(pg, "061-excluir", "dialog")
    pg.route(
        "**/api/datasets/x061_2.csv",
        lambda route: route.fulfill(status=500, json={"detail": "arquivo em uso por outro programa"}),
    )
    go.click()
    dialog.locator(".rm-failed").wait_for(timeout=15000)
    result = dialog.inner_text()
    check(
        "segue nas outras e diz qual não saiu, com o motivo",
        "4 fontes saíram" in result
        and "x061_2.csv" in result
        and "arquivo em uso" in result
        and "null" not in result,
        result,
    )
    pg.unroute("**/api/datasets/x061_2.csv")
    _shots(pg, "061-excluir-falha", "dialog")
    dialog.locator(".dialog-footer button", has_text="Fechar").click()
    left = pg.evaluate(
        "() => fetch('/api/datasets').then((r) => r.json()).then((l) => l.map((d) => d.name).filter((n) => n.startsWith('x061')))"
    )
    check("só a que falhou ficou", left == ["x061_2.csv"], left)
    check("o arquivo vinculado continua no computador", linked.exists())


def pasta(pg: Page) -> None:
    """RF-6101..6103: Excluir pasta com fontes: Só a pasta (padrão) ou A pasta e as fontes, com os fluxos afetados."""
    _upload(pg, "p061_1.csv", "p061_2.csv", "p061_3.csv")
    org = pg.evaluate(base.POST, ["/api/organization/folders", {"name": "Lote 061", "color": "azul"}])
    folder = next(f["id"] for f in org["folders"] if f["name"] == "Lote 061")
    keys = ["file:p061_1.csv", "file:p061_2.csv", "file:p061_3.csv"]
    pg.evaluate(base.PUT, ["/api/organization/sources", {"keys": keys, "changes": {"folder": folder}}])
    wf = {"id": "fluxo061", "name": "Fechamento 061", "nodes": [
        {"id": "i", "type": "io.input_data", "label": "Entrada", "config": {"dataset": "p061_1.csv"}}], "edges": []}  # fmt: skip
    pg.evaluate(base.PUT, ["/api/workflows/fluxo061", wf])
    pg.evaluate("() => import('/static/js/organization.js').then((O) => O.refreshOrganization?.())")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    _data_view(pg, "")
    pg.locator(".dv-list input[type=search]").fill("")
    title = pg.locator(f'.org-group[data-group="{folder}"] > .org-folder-title')
    title.wait_for(timeout=10000)

    def open_dialog():
        title.locator('button[title^="Opções da pasta"]').click()
        pg.locator(".menu .menu-item", has_text="Excluir pasta").click()
        d = pg.locator("dialog", has_text="Excluir a pasta Lote 061?")
        d.wait_for(timeout=5000)
        return d

    dialog = open_dialog()
    go = dialog.locator(".dialog-footer .btn-danger")
    check(
        "Só a pasta vem marcada, e os detalhes ficam escondidos",
        dialog.locator('input[value="folder"]').is_checked() and dialog.locator(".rm-details").is_hidden()
        and go.inner_text().strip() == "Excluir só a pasta",
        go.inner_text(),
    )  # fmt: skip
    dialog.locator('.rm-choice[data-choice="all"]').click()
    text = dialog.inner_text()
    check(
        "A pasta e as 3 fontes: o botão muda",
        go.inner_text().strip() == "Excluir a pasta e 3 fontes",
        go.inner_text(),
    )
    check(
        "os fluxos que deixam de funcionar aparecem, com o nome",
        "Fechamento 061" in text and "1 fluxo deixa" in text,
        text,
    )
    _shots(pg, "061-pasta", "dialog")
    dialog.locator(".dialog-footer button", has_text="Cancelar").click()
    dialog = open_dialog()
    dialog.locator(".dialog-footer .btn-danger").click()
    pg.wait_for_timeout(800)
    names = pg.evaluate(
        "() => fetch('/api/datasets').then((r) => r.json()).then((l) => l.map((d) => d.name).filter((n) => n.startsWith('p061')))"
    )
    check(
        "Só a pasta: a pasta sai e as fontes ficam",
        pg.locator(f'.org-group[data-group="{folder}"]').count() == 0 and len(names) == 3,
        names,
    )
    org = pg.evaluate(base.POST, ["/api/organization/folders", {"name": "Lote 061 b", "color": "verde"}])
    folder = next(f["id"] for f in org["folders"] if f["name"] == "Lote 061 b")
    pg.evaluate(base.PUT, ["/api/organization/sources", {"keys": keys[1:], "changes": {"folder": folder}}])
    pg.evaluate("() => import('/static/js/organization.js').then((O) => O.refreshOrganization())")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    _data_view(pg, "")
    title = pg.locator(f'.org-group[data-group="{folder}"] > .org-folder-title')
    title.locator('button[title^="Opções da pasta"]').click()
    pg.locator(".menu .menu-item", has_text="Excluir pasta").click()
    dialog = pg.locator("dialog", has_text="Excluir a pasta Lote 061 b?")
    dialog.locator('.rm-choice[data-choice="all"]').click()
    dialog.locator(".dialog-footer .btn-danger").click()
    pg.locator(".toast", has_text="Pasta Lote 061 b e 2 fontes excluídas").wait_for(timeout=10000)
    names = pg.evaluate(
        "() => fetch('/api/datasets').then((r) => r.json()).then((l) => l.map((d) => d.name).filter((n) => n.startsWith('p061')))"
    )
    check(
        "A pasta e as fontes: as duas saem e a pasta também",
        names == ["p061_1.csv"] and pg.locator(f'.org-group[data-group="{folder}"]').count() == 0,
        names,
    )
    # Uma fonte não sai: a pasta fica, com as que sobraram (RF-6103).
    _upload(pg, "p061_4.csv")
    org = pg.evaluate(base.POST, ["/api/organization/folders", {"name": "Lote 061 c", "color": "roxo"}])
    folder = next(f["id"] for f in org["folders"] if f["name"] == "Lote 061 c")
    pg.evaluate(
        base.PUT,
        [
            "/api/organization/sources",
            {"keys": ["file:p061_1.csv", "file:p061_4.csv"], "changes": {"folder": folder}},
        ],
    )
    pg.evaluate("() => import('/static/js/organization.js').then((O) => O.refreshOrganization())")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    _data_view(pg, "")
    pg.route("**/api/datasets/p061_1.csv", lambda route: route.fulfill(status=500, json={"detail": "em uso"}))
    title = pg.locator(f'.org-group[data-group="{folder}"] > .org-folder-title')
    title.locator('button[title^="Opções da pasta"]').click()
    pg.locator(".menu .menu-item", has_text="Excluir pasta").click()
    dialog = pg.locator("dialog", has_text="Excluir a pasta Lote 061 c?")
    dialog.locator('.rm-choice[data-choice="all"]').click()
    dialog.locator(".dialog-footer .btn-danger").click()
    dialog.locator(".rm-failed").wait_for(timeout=15000)
    pg.unroute("**/api/datasets/p061_1.csv")
    check(
        "uma falha: a janela diz que a pasta fica",
        "A pasta Lote 061 c fica" in dialog.inner_text(),
        dialog.inner_text(),
    )
    dialog.locator(".dialog-footer button", has_text="Fechar").click()
    group = pg.locator(f'.org-group[data-group="{folder}"]')
    check(
        "a pasta fica com a que sobrou",
        group.count() == 1 and group.locator(".dv-card-item").all_inner_texts()[0].startswith("p061_1.csv"),
        group.all_inner_texts(),
    )


def por_fluxo(pg: Page) -> None:
    """RF-6151..6153: Por fluxo com a aba aberta não salva primeiro, o fluxo da biblioteca, Sem uso e a busca."""
    _upload(pg, "f061_salvo.csv", "f061_aba.csv", "f061_solto.csv")
    pg.evaluate(
        base.POST, ["/api/constants", {"constant": {"name": "f061_meta", "type": "number", "value": "9"}}]
    )
    pg.evaluate("() => import('/static/js/constants.js').then((C) => C.refreshConstants())")
    saved = {"id": "fluxo061f", "name": "Biblioteca 061", "nodes": [
        {"id": "i", "type": "io.input_data", "label": "Base salva", "config": {"dataset": "f061_salvo.csv"}}], "edges": []}  # fmt: skip
    pg.evaluate(base.PUT, ["/api/workflows/fluxo061f", saved])
    base.new_flow(pg)
    pg.evaluate(
        """() => { const A = window.__A;
        A.addNode('io.input_data', 80, 80, { dataset: 'f061_aba.csv', __label: 'Pedidos da aba' });
        A.addNode('prep.filter', 320, 80, { mode: 'expression', expression: 'valor > [#f061_meta]', __label: 'Acima da meta' }); }"""
    )
    _data_view(pg, "f061")
    _mode(pg, "Fluxos")
    pg.wait_for_function(
        "() => document.querySelector('.org-group[data-group^=\"flow:tab:\"]')", timeout=10000
    )
    groups = pg.locator(".org-group").evaluate_all("(els) => els.map((e) => e.dataset.group)")
    first = pg.locator(".org-group").first
    head = first.locator(".org-folder-title").inner_text()
    check(
        "a aba ativa vem primeiro, marcada aberto e não salvo",
        groups[0].startswith("flow:tab:") and "aberto" in head and "não salvo" in head,
        (groups, head),
    )
    keys = first.locator(".dv-card-item").evaluate_all("(els) => els.map((e) => e.dataset.key)")
    check(
        "a aba conta como está agora: o arquivo e a constante",
        set(keys) == {"file:f061_aba.csv", "const:f061_meta"},
        keys,
    )
    readers = first.locator('.dv-card-item[data-key="file:f061_aba.csv"] .dv-card-readers').inner_text()
    check("o cartão diz qual caixa lê", "Input Data" in readers and "Pedidos da aba" in readers, readers)
    foot = first.locator('.dv-card-item[data-key="file:f061_aba.csv"] .dv-card-use').inner_text()
    check("só a aba usa: o cartão não diz sem uso", foot == "ainda não salva em nenhum fluxo", foot)
    edges = pg.evaluate(
        """() => { const s = document.querySelector('.dl-options')?.getBoundingClientRect();
        const p = document.querySelector('.dv-list')?.getBoundingClientRect();
        return s && p && s.width ? [s.right, p.right] : null; }"""
    )  # medidos juntos: a lista é redesenhada quando o uso das abas chega
    check("a ordem cabe na lista com os três agrupamentos", bool(edges and edges[0] <= edges[1]), edges)
    library = pg.locator('.org-group[data-group="flow:fluxo061f"]')
    check(
        "o fluxo da biblioteca aparece, com Abrir o fluxo",
        library.count() == 1
        and library.locator('[data-action="open-flow"]').inner_text().strip() == "Abrir o fluxo",
    )
    unused = pg.locator('.org-group[data-group="flow:unused"]')
    check(
        "Sem uso fica no fim, com a fonte que ninguém lê",
        groups[-1] == "flow:unused" and "f061_solto.csv" in unused.inner_text(),
        groups,
    )
    _shots(pg, "061-por-fluxo", ".dv-list")
    pg.locator(".dv-list input[type=search]").fill("Biblioteca 061")
    pg.wait_for_timeout(300)
    groups = pg.locator(".org-group").evaluate_all("(els) => els.map((e) => e.dataset.group)")
    check("a busca acha pelo nome do fluxo", groups == ["flow:fluxo061f"], groups)
    pg.locator(".dv-list input[type=search]").fill("f061")
    pg.wait_for_timeout(300)
    library.locator('[data-action="open-flow"]').click()
    pg.wait_for_function("() => window.__S.store.workflow?.id === 'fluxo061f'", timeout=10000)
    check("Abrir o fluxo abre no Designer", pg.evaluate("() => window.__S.store.view") == "designer")
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator('.org-group[data-group^="flow:tab:"]').first.wait_for(timeout=10000)
    with contextlib.suppress(PlaywrightTimeout):  # o uso das abas é relido ao entrar na vista
        pg.wait_for_function(
            "() => /biblioteca 061/i.test(document.querySelector('.org-group')?.innerText || '')",
            timeout=5000,
        )
    check(
        "o fluxo aberto aparece só como a aba, não duas vezes",
        pg.locator('.org-group[data-group="flow:fluxo061f"]').count() == 0
        and "biblioteca 061" in pg.locator(".org-group").first.inner_text().lower(),
    )
    other = pg.locator(".org-group", has_text="em outra aba")
    check(
        "a aba de antes aparece como em outra aba, com Ir para a aba",
        other.locator('[data-action="open-flow"]').inner_text().strip() == "Ir para a aba",
    )
    _mode(pg, "Pastas")


CHECKS_061 = {
    "memoria": memoria,
    "limpar": limpar,
    "resumo": resumo,
    "marcar": marcar,
    "excluir": excluir,
    "pasta": pasta,
    "por_fluxo": por_fluxo,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_061)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_061)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
