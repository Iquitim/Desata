"""Conferências da tela da spec 060, com os ajudantes e o servidor do ``conferir_tela.py``.

uv run --with playwright python scripts/conferir_tela_060.py            # todas
uv run --with playwright python scripts/conferir_tela_060.py na_pasta   # só algumas
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Locator, Page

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


def _mixed_folder() -> Path:
    folder = Path(tempfile.mkdtemp(prefix="na-pasta-")) / "Fechamento"
    folder.mkdir()
    for i in range(1, 5):
        (folder / f"vendas_filial_0{i}.csv").write_text(f"uf,valor\nSP,{i}0\nRJ,{i}5\n", encoding="utf-8")
    (folder / "metas.csv").write_text("uf,meta\nSP,100\n", encoding="utf-8")
    (folder / "leia-me.docx").write_bytes(b"x")
    (folder / "~$cadastro.xlsx").write_bytes(b"x")
    (folder / "antigos").mkdir()
    return folder


def na_pasta(pg: Page) -> None:
    """RF-6011..6013: Na pasta com os tipos e os nomes parecidos; padrão ajustado; clique aplica o padrão."""
    folder = _mixed_folder()
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.evaluate("p => import('/static/js/data_view.js').then((D) => D.newFolderFrom(p))", str(folder))
    box = pg.locator(".fs-box")
    box.locator(".fs-chip").first.wait_for(timeout=10000)
    pg.wait_for_function(
        "() => document.querySelector('.fd-live .fd-file-list')?.children.length === 5", timeout=10000
    )
    pattern = pg.locator(".fd-form input.mono").nth(1)
    check(
        "pasta só de CSV: o padrão vira *.csv, com a nota",
        pattern.input_value() == "*.csv" and "Padrão ajustado para *.csv" in box.inner_text(),
        pattern.input_value(),
    )
    chips = box.locator(".fs-chip").all_inner_texts()
    check("chips por tipo e por nome parecido", len(chips) == 2 and "vendas_filial_*.csv" in chips[1], chips)
    check("o chip em uso fica marcado", box.locator(".fs-chip.on").inner_text().startswith("*.csv"))
    name = pg.locator(".fd-form input").first.input_value()
    check("o nome vem da pasta", name == "Fechamento", name)
    box.locator("details.fs-others summary").click()
    others = box.locator(".fs-others").inner_text()
    check(
        "o que não entra aparece com o motivo, e a subpasta contada",
        "leia-me.docx" in others and "temporário do Excel" in others and "1 subpasta" in others,
        others,
    )
    _shots(pg, "na-pasta", ".fd-editor")
    box.locator(".fs-chip", has_text="vendas_filial_").click()
    pg.wait_for_function(
        "() => document.querySelector('.fd-live .fd-file-list')?.children.length === 4", timeout=10000
    )
    check(
        "clicar num grupo vira o padrão e a lista ao vivo segue",
        pattern.input_value() == "vendas_filial_*.csv" and "Padrão ajustado" not in box.inner_text(),
    )
    pattern.fill("*.json")
    pg.wait_for_function("() => document.querySelector('.fs-note.warn')", timeout=10000)
    check("padrão digitado sem arquivo avisa, sem trocar sozinho", pattern.input_value() == "*.json")
    pattern.fill("metas.csv")
    pg.wait_for_function(
        "() => document.querySelector('.fd-live .fd-file-list')?.children.length === 1", timeout=10000
    )
    check("nenhum chip marcado com um padrão próprio", box.locator(".fs-chip.on").count() == 0)
    # Pasta vazia e pasta que não existe.
    empty = Path(tempfile.mkdtemp(prefix="vazia-"))
    pg.locator(".fd-form input.mono").first.fill(str(empty))
    pg.wait_for_function(
        "() => /pasta está vazia/.test(document.querySelector('.fs-box')?.innerText || '')", timeout=10000
    )
    check("pasta vazia explica", True)
    pg.locator(".fd-form input.mono").first.fill(str(empty / "sumiu"))
    pg.wait_for_function(
        "() => /não existe/.test(document.querySelector('.fs-box')?.innerText || '')", timeout=10000
    )
    check("pasta que não existe explica", True)


FAKE_DROP = """([x, y, dirs]) => {
  const files = dirs.map((d, i) => ({ name: `item${i}`, size: 0 }));
  const items = dirs.map((d) => ({ kind: 'file', webkitGetAsEntry: () => ({ isDirectory: d }) }));
  const ev = new Event('drop', { bubbles: true, cancelable: true });
  Object.defineProperty(ev, 'dataTransfer', { value: { files, items, types: ['Files'], getData: () => '' } });
  Object.defineProperty(ev, 'clientX', { value: x });
  Object.defineProperty(ev, 'clientY', { value: y });
  (document.elementFromPoint(x, y) || document.body).dispatchEvent(ev);
  return ev.defaultPrevented;
}"""


def _canvas_point(pg: Page) -> tuple[float, float]:
    box = pg.locator("#canvas").bounding_box()
    assert box
    return box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.4


def pasta_solta(pg: Page) -> None:
    """RF-6001..6005: pasta solta no Designer (uma caixa ou uma por arquivo), na vista Dados, várias e no navegador."""
    folder = _mixed_folder()
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    x, y = _canvas_point(pg)
    before = pg.evaluate("() => window.__S.store.workflow.nodes.length")
    pg.evaluate(FAKE_DROP, [x, y, [False]])  # o drop chega à página; o desktop manda o caminho logo depois
    pg.evaluate("p => window.prodataDropFolders([p])", str(folder))
    dlg = pg.locator("dialog[open]", has_text="Nova pasta de arquivos")
    dlg.wait_for(timeout=10000)
    dlg.locator(".fs-chip.on").wait_for(timeout=10000)
    check(
        "Designer: o cadastro abre numa janela, já com a pasta e o padrão",
        dlg.locator(".fd-form input.mono").nth(1).input_value() == "*.csv",
    )
    dlg.locator(".fd-live .fd-file-list").wait_for(timeout=10000)
    _shots(pg, "pasta-solta-designer", "dialog[open]")
    dlg.locator("button", has_text="Cadastrar pasta").click()
    dlg.wait_for(state="detached", timeout=10000)
    got = pg.evaluate(
        """([x, y]) => { const S = window.__S; const n = S.store.workflow.nodes.at(-1);
      return { count: S.store.workflow.nodes.length, dataset: n.config.dataset, label: n.label, x: n.x, y: n.y }; }""",
        [x, y],
    )
    world = pg.evaluate(
        "([x, y]) => import('/static/js/canvas_state.js').then((C) => C.toWorld(x, y))", [x, y]
    )
    check(
        "a caixa nasce onde a pasta foi solta, lendo a pasta cadastrada",
        got["count"] == before + 1
        and got["dataset"].startswith("folder:")
        and got["label"] == "Fechamento"
        and abs(got["x"] - (world["x"] - 94)) <= 10
        and abs(got["y"] - (world["y"] - 28)) <= 10,
        got,
    )
    pg.keyboard.press("Control+z")
    check("Ctrl+Z tira a caixa", pg.evaluate("() => window.__S.store.workflow.nodes.length") == before)
    # Um por arquivo: uma caixa por arquivo, numa etapa com o nome da pasta.
    pg.evaluate(FAKE_DROP, [x, y, [False]])
    pg.evaluate("p => window.prodataDropFolders([p])", str(folder))
    dlg.wait_for(timeout=10000)
    dlg.locator(".fd-mode[data-mode=each]").click()
    dlg.locator("button", has_text="Vincular").wait_for(timeout=5000)
    pg.wait_for_function(
        "() => /Vincular 5/.test(document.querySelector('dialog[open] .dialog-footer')?.innerText || '')",
        timeout=10000,
    )
    dlg.locator("button", has_text="Vincular").click()
    dlg.wait_for(state="detached", timeout=10000)
    pg.wait_for_function(f"() => window.__S.store.workflow.nodes.length === {before + 5}", timeout=10000)
    stage = pg.evaluate("() => window.__S.store.workflow.containers.at(-1)?.title")
    check("Um por arquivo: 5 caixas numa etapa com o nome da pasta", stage == "Fechamento", stage)
    pg.keyboard.press("Control+z")
    check("Ctrl+Z tira as 5 caixas e a etapa de uma vez",
          pg.evaluate("() => window.__S.store.workflow.nodes.length") == before)  # fmt: skip
    # Várias pastas: abre a primeira e avisa.
    other = folder.parent / "Outra"
    other.mkdir()
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.evaluate("([a, b]) => window.prodataDropFolders([a, b])", [str(folder), str(other)])
    pg.locator(".toast", has_text="Uma pasta por vez").wait_for(timeout=5000)
    pg.locator(".fs-chip.on").wait_for(timeout=10000)
    value = pg.locator(".fd-form input.mono").first.input_value()
    check(
        "vista Dados: Nova pasta de arquivos com a primeira pasta; aviso das outras",
        value == str(folder),
        value,
    )
    # Navegador: uma pasta solta não vira envio e explica.
    uploads = pg.evaluate("() => window.__S.store.datasets.length")
    prevented = pg.evaluate(FAKE_DROP, [x, y, [True]])
    pg.locator(".toast", has_text="programa instalado ou portátil").wait_for(timeout=5000)
    check(
        "navegador: a pasta não entra e o aviso explica",
        prevented and pg.evaluate("() => window.__S.store.datasets.length") == uploads,
    )


def _drag_wire(pg: Page, source: str, target: str, port: str = "in") -> None:
    a = pg.locator(f'.port.out[data-node="{source}"]').first.bounding_box()
    b = pg.locator(f'.port.in[data-node="{target}"][data-port="{port}"]').bounding_box()
    assert a and b
    pg.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(b["x"] - 30, b["y"] + b["height"] / 2, steps=8)
    pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=4)
    pg.mouse.up()
    pg.wait_for_timeout(250)


HANDLES = "id => window.__S.store.workflow.edges.filter((e) => e.target === id).map((e) => [e.source, e.targetHandle]).sort((a, b) => a[1].localeCompare(b[1]))"


def union_varias(pg: Page) -> None:
    """RF-6041..6044: vários fios no mesmo ponto do Union, números, mesma saída recusada, reordenar, desligar."""
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const t = (label, rows, x, y) => A.addNode('io.text_input', x, y, { table: { columns: ['uf', 'valor'], rows }, __label: label }).id;
      const a = t('Vendas SP', [['SP', '10'], ['SP', '7']], 80, 80);
      const b = t('Vendas MG', [['MG', '5']], 80, 240);
      const c = A.addNode('io.text_input', 80, 400, { table: { columns: ['uf', 'meta'], rows: [['BA', '3']] }, __label: 'Metas BA' }).id;
      const u = A.addNode('transform.union', 420, 240, { source_column: 'origem' }).id;
      return { a, b, c, u }; }""")
    pg.evaluate("() => window.__CV.fitView()")
    pg.wait_for_timeout(400)
    check("o Union tem um ponto de entrada só", pg.locator(f'.port.in[data-node="{ids["u"]}"]').count() == 1)
    for key in ("a", "b", "c"):
        _drag_wire(pg, ids[key], ids["u"])
    got = pg.evaluate(HANDLES, ids["u"])
    check(
        "três fios no mesmo ponto viram #1, #2, #3",
        got == [[ids["a"], "in1"], [ids["b"], "in2"], [ids["c"], "in3"]],
        got,
    )
    badges = pg.evaluate(
        "() => [...document.querySelectorAll('svg g.edge-order text')].map((t) => t.textContent)"
    )
    check("o número de cada fio aparece perto da chegada", sorted(badges) == ["#1", "#2", "#3"], badges)
    _drag_wire(pg, ids["a"], ids["u"])
    pg.locator(".toast", has_text="já está ligada nesta caixa, como a entrada #1").wait_for(timeout=5000)
    check("a mesma saída duas vezes é recusada com o motivo", len(pg.evaluate(HANDLES, ids["u"])) == 3)
    base.run(pg)
    out = pg.evaluate("id => window.__S.store.execution.node_results[id]", ids["u"])
    check(
        "o Union empilha as três",
        out["status"] == "executed" and out["anchors"]["out"]["row_count"] == 4,
        out["status"],
    )
    base.configure(pg, ids["u"])
    panel = pg.locator("#leftPanel .gi-block")
    panel.wait_for(timeout=5000)
    rows = panel.locator(".gi-row").all_inner_texts()
    check(
        "Entradas lista os fios na ordem, com as linhas",
        len(rows) == 3 and "Vendas SP" in rows[0] and "2 linha" in rows[0],
        rows,
    )
    pg.locator("#leftPanel .x-pair.x-many").wait_for(timeout=10000)
    explained = pg.locator("#leftPanel .x-pair.x-many").inner_text()
    check(
        "a explicação mostra as três entradas",
        "#3" in explained and "metas ba" in explained.lower(),
        explained[:120],
    )
    _shots(pg, "union-varias")
    panel.locator(".gi-row").first.locator("button[title='Descer na ordem']").click()
    pg.wait_for_timeout(300)
    got = pg.evaluate(HANDLES, ids["u"])
    check(
        "↓ troca a ordem: Vendas MG vira #1", got[0] == [ids["b"], "in1"] and got[1] == [ids["a"], "in2"], got
    )
    pg.locator("#leftPanel .gi-block .gi-row").nth(1).locator("button[title='Desligar esta entrada']").click()
    pg.wait_for_timeout(300)
    got = pg.evaluate(HANDLES, ids["u"])
    check("desligar a #2 renumera a #3 para #2", got == [[ids["b"], "in1"], [ids["c"], "in2"]], got)
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check("Ctrl+Z religa", len(pg.evaluate(HANDLES, ids["u"])) == 3)
    base.run(pg)
    origem = pg.evaluate(
        """id => import('/static/js/api.js').then((m) => m.api.results(window.__S.store.workflow.id, id, 'out', { limit: 10 }))
          .then((p) => p.rows.map((r) => r.origem))""",
        ids["u"],
    )
    check("a coluna de origem segue a ordem nova", origem == [1, 2, 2, 3], origem)


def multiple_join(pg: Page) -> None:
    """RF-6051..6056: três tabelas no ponto do Multiple Join, chave sugerida, renomeadas, explicação e resultado."""
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const t = (label, columns, rows, x, y) => A.addNode('io.text_input', x, y, { table: { columns, rows }, __label: label }).id;
      const a = t('Clientes', ['id', 'nome', 'uf'], [['1', 'Ana', 'SP'], ['2', 'Bia', 'RJ'], ['3', 'Caio', 'MG']], 80, 80);
      const b = t('Vendas', ['id', 'valor', 'uf'], [['1', '10', 'SP'], ['2', '20', 'RJ'], ['2', '5', 'RJ'], ['5', '7', 'BA']], 80, 240);
      const c = t('Metas', ['id', 'meta'], [['1', '100'], ['3', '300']], 80, 400);
      const j = A.addNode('transform.join_multi', 420, 240, {}).id;
      return { a, b, c, j }; }""")
    pg.evaluate("() => window.__CV.fitView()")
    pg.wait_for_timeout(400)
    check(
        "o Multiple Join tem um ponto de entrada só",
        pg.locator(f'.port.in[data-node="{ids["j"]}"]').count() == 1,
    )
    for key in ("a", "b", "c"):
        _drag_wire(pg, ids[key], ids["j"])
    got = pg.evaluate(HANDLES, ids["j"])
    check("três tabelas viram #1, #2, #3", [h for _, h in got] == ["in1", "in2", "in3"], got)
    base.run(pg)
    base.configure(pg, ids["j"])
    pg.locator("#leftPanel .gi-base").wait_for(timeout=5000)
    check("a #1 aparece como base", "Clientes" in pg.locator("#leftPanel .gi-row").first.inner_text())
    pg.wait_for_timeout(600)
    keys = pg.evaluate("id => window.__S.store.workflow.nodes.find((n) => n.id === id).config.keys", ids["j"])
    check("a chave comum (id) é sugerida sozinha", keys == [{"columns": ["id"]}], keys)
    note = pg.locator("#leftPanel .mk-note").inner_text()
    check("a sugestão é explicada", "[id]" in note, note)
    renamed = pg.locator("#leftPanel .mk-renamed").inner_text()
    check("a coluna repetida mostra o prefixo", "vendas_uf" in renamed, renamed)
    base.run(pg)
    out = pg.evaluate("id => window.__S.store.execution.node_results[id]", ids["j"])
    check(
        "o resultado junta pela chave",
        out["status"] == "executed" and out["anchors"]["out"]["row_count"] == 1,
        out["anchors"],
    )
    base.configure(pg, ids["j"])
    pg.locator("#leftPanel .x-mj-bar").first.wait_for(timeout=10000)
    bars = pg.locator("#leftPanel .x-mj-bar").all_inner_texts()
    check("uma barra por entrada, casaram X de Y", len(bars) == 3 and "casaram 1 de 4" in bars[1], bars)
    check("a repetição da chave aparece na entrada", "a chave repete" in bars[1], bars[1])
    explained = pg.locator("#leftPanel .x-pair.x-many").inner_text()
    check(
        "a explicação mostra as três tabelas",
        "(base)" in explained.lower() and "#3" in explained,
        explained[:120],
    )
    pg.locator("#leftPanel .x-pair.x-many").scroll_into_view_if_needed()
    _shots(pg, "multiple-join")
    pg.evaluate("id => window.__A.updateConfig(id, ['keep'], 'base')", ids["j"])
    base.run(pg)
    out = pg.evaluate("id => window.__S.store.execution.node_results[id]", ids["j"])
    check(
        "Manter todas da base: 3 clientes, Bia duas vezes",
        out["anchors"]["out"]["row_count"] == 4,
        out["anchors"]["out"]["row_count"],
    )


FONTES = {
    "mf_clientes.csv": "id,nome,uf\n1,Ana,SP\n2,Bia,RJ\n3,Caio,MG\n",
    "mf_vendas.csv": "id,valor,uf\n1,10,SP\n2,20,RJ\n5,7,BA\n",
    "mf_metas.csv": "id,meta\n1,100\n3,300\n",
}
NODES = "() => window.__S.store.workflow.nodes.map((n) => [n.type, n.config.dataset || '', JSON.stringify(n.config.keys || null)])"
EDGES_TO = "id => window.__S.store.workflow.edges.filter((e) => e.target === id).map((e) => [window.__S.store.workflow.nodes.find((n) => n.id === e.source).config.dataset, e.targetHandle]).sort((a, b) => a[1].localeCompare(b[1]))"


def _item(pg: Page, name: str) -> Locator:
    return pg.locator(f'#leftPanel .dataset-item[data-key="file:{name}"]')


def _mark(pg: Page, *names: str) -> None:
    for name in names:
        _item(pg, name).locator(".dataset-main").click(modifiers=["Control"])


def _insert(pg: Page, mode: str) -> None:
    pg.locator("#leftPanel .dataset-bar button", has_text="Inserir no fluxo").click()
    dialog = pg.locator(".dialog", has_text="Como colocar")
    dialog.wait_for(timeout=5000)
    dialog.locator(f'.xb-shape[data-mode="{mode}"]').click()
    pg.wait_for_function(
        "() => !document.querySelector('.dialog .xb-result')?.textContent.includes('Lendo')", timeout=10000
    )


def varias_fontes(pg: Page) -> None:
    """RF-6021..6026: marcar várias fontes no painel e colocar como caixas, Union, Join ou Multiple Join."""
    for name, text in FONTES.items():
        pg.evaluate(base.UPLOAD, [name, text])
    pg.evaluate("() => import('/static/js/datasets.js').then((m) => m.refreshDatasets())")
    base.new_flow(pg)
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    pg.locator('#leftPanel input[aria-label="Buscar fonte"]').fill("mf_")
    pg.wait_for_timeout(300)
    _mark(pg, "mf_vendas.csv", "mf_clientes.csv")
    bar = pg.locator("#leftPanel .dataset-bar")
    check(
        "Ctrl+clique marca e mostra a barra",
        bar.is_visible() and "2 fontes marcadas" in bar.inner_text(),
        bar.inner_text(),
    )
    check("Ctrl+clique não abre a vista Dados", pg.evaluate("() => window.__S.store.view") != "data")
    _item(pg, "mf_metas.csv").locator(".dataset-main").click(modifiers=["Shift"])
    check("Shift+clique marca até a fonte", pg.locator("#leftPanel .dataset-item.marked").count() == 3)
    _shots(pg, "varias-fontes-painel", "#leftPanel")
    pg.locator("#leftPanel .dataset-item.marked .dataset-main").first.focus()
    pg.keyboard.press("Escape")
    check(
        "Esc desmarca tudo",
        pg.locator("#leftPanel .dataset-item.marked").count() == 0 and not bar.is_visible(),
    )
    _item(pg, "mf_clientes.csv").hover()
    _item(pg, "mf_clientes.csv").locator(".dataset-check").click()
    _mark(pg, "mf_vendas.csv", "mf_metas.csv")
    before = len(pg.evaluate(NODES))
    _insert(pg, "join")
    dialog = pg.locator(".dialog", has_text="Como colocar")
    check(
        "três fontes: o Join vira Multiple Join", "Multiple Join" in dialog.locator(".xb-shapes").inner_text()
    )
    key = dialog.locator(".mi-key select").input_value()
    check("a chave comum (id) vem sugerida", key == "id", key)
    _shots(pg, "varias-fontes-join", ".dialog")
    dialog.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(400)
    nodes = pg.evaluate(NODES)
    multi = [n for n in nodes if n[0] == "transform.join_multi"]
    check(
        "cria as 3 fontes e o Multiple Join com a chave",
        len(nodes) == before + 4 and multi and multi[0][2] == '[{"columns":["id"]}]',
        nodes[-4:],
    )
    jid = pg.evaluate("() => window.__S.store.selection.nodeId")
    got = pg.evaluate(EDGES_TO, jid)
    check(
        "ligadas na ordem em que foram marcadas",
        got == [["mf_clientes.csv", "in1"], ["mf_vendas.csv", "in2"], ["mf_metas.csv", "in3"]],
        got,
    )
    pg.keyboard.press("Escape")
    pg.locator("#canvas").click(position={"x": 30, "y": 30})
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check("Ctrl+Z desfaz a inserção inteira", len(pg.evaluate(NODES)) == before, len(pg.evaluate(NODES)))
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    _mark(pg, "mf_clientes.csv", "mf_vendas.csv")
    _insert(pg, "join")
    check("duas fontes: Join de sempre", "Multiple Join" not in dialog.locator(".xb-shapes").inner_text())
    dialog.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(400)
    jid = pg.evaluate("() => window.__S.store.selection.nodeId")
    join = pg.evaluate("id => window.__S.store.workflow.nodes.find((n) => n.id === id)", jid)
    check(
        "Join com L e R e a chave nos dois lados",
        join["type"] == "transform.join" and join["config"]["keys"] == [{"left": "id", "right": "id"}],
        join["config"].get("keys"),
    )
    check(
        "#1 em L, #2 em R",
        pg.evaluate(EDGES_TO, jid) == [["mf_clientes.csv", "L"], ["mf_vendas.csv", "R"]],
        pg.evaluate(EDGES_TO, jid),
    )
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    _mark(pg, "mf_clientes.csv", "mf_vendas.csv", "mf_metas.csv")
    _insert(pg, "union")
    warn = dialog.locator(".xb-chip.warn").all_inner_texts()
    check(
        "Union mostra as colunas que faltam em alguma fonte",
        set(warn) == {"nome", "valor", "uf", "meta"},
        warn,
    )
    _shots(pg, "varias-fontes-union", ".dialog")
    dialog.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(400)
    uid = pg.evaluate("() => window.__S.store.selection.nodeId")
    check(
        "Union com as três no mesmo ponto",
        [h for _, h in pg.evaluate(EDGES_TO, uid)] == ["in1", "in2", "in3"],
    )
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    _mark(pg, "mf_clientes.csv", "mf_vendas.csv")
    _insert(pg, "each")
    dialog.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(400)
    stages = pg.evaluate("() => (window.__S.store.workflow.containers || []).map((c) => c.title)")
    check("Caixas separadas numa etapa", "2 fontes" in stages, stages)
    base.run(pg)
    out = pg.evaluate("id => window.__S.store.execution.node_results[id]?.anchors?.out?.row_count", uid)
    check("o Union criado executa", out == 8, out)
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    _mark(pg, "mf_clientes.csv", "mf_metas.csv")
    dropped = pg.evaluate("""() => { const dt = new DataTransfer();
      const item = document.querySelector('#leftPanel .dataset-item.marked');
      item.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }));
      const svg = document.querySelector('#canvas'); const r = svg.getBoundingClientRect();
      const at = { bubbles: true, cancelable: true, dataTransfer: dt, clientX: r.left + r.width / 2, clientY: r.top + 80 };
      svg.dispatchEvent(new DragEvent('dragover', at)); svg.dispatchEvent(new DragEvent('drop', at));
      return dt.types.includes('application/x-prodata-sources'); }""")
    dialog.wait_for(timeout=5000)
    check(
        "arrastar uma marcada leva todas",
        dropped and "2 fontes" in dialog.locator(".dialog-title, h2").first.inner_text(),
    )
    dialog.locator("button", has_text="Cancelar").click()


def paleta(pg: Page) -> None:
    """Na paleta, o ponto de várias entradas aparece como N, numa linha só, como nas outras ferramentas."""
    base.new_flow(pg)
    for name, want in (("Union", "N → O"), ("Multiple Join", "N → J")):
        item = pg.locator(".tool-item").filter(has=pg.get_by_text(name, exact=True)).first
        item.scroll_into_view_if_needed()
        sig = item.locator(".tool-sig")
        text = sig.inner_text().strip()
        height = (sig.bounding_box() or {"height": 99})["height"]
        check(f"{name}: assinatura {want} numa linha", text == want and height < 24, (text, height))
    tip = (
        pg.locator(".tool-item").filter(has=pg.get_by_text("Union", exact=True)).first.get_attribute("title")
        or ""
    )
    check("a dica explica o N", "N: várias entradas no mesmo ponto" in tip, tip[:120])
    _shots(pg, "paleta-n", ".palette-list")


def desempenho_multiplas(pg: Page) -> None:
    """O verso das caixas de várias entradas: o Union empilha (não multiplicou); o Multiple Join multiplica pela chave."""
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const t = (label, keys, y) => A.addNode('io.text_input', 80, y, { table: { columns: ['k'], rows: keys.map((k) => [k]) }, __label: label }).id;
      const a = t('Lote A', ['1', '1', '1'], 60), b = t('Lote B', ['1', '1', '1'], 200), c = t('Lote C', ['1'], 340);
      const u = A.addNode('transform.union', 420, 120, { __label: 'Empilhar' }).id;
      const m = A.addNode('transform.join_multi', 420, 320, { keys: [{ columns: ['k'] }], __label: 'Juntar lotes' }).id;
      for (const s of [a, b, c]) { A.connect(s, 'out', u, 'in'); A.connect(s, 'out', m, 'in'); }
      return { u, m }; }""")
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(true))")
    pg.evaluate("() => window.__CV.fitView()")
    base.run(pg)
    pg.locator("#canvasToolbar .flip-all").click()
    pg.wait_for_timeout(500)
    union = pg.locator(f'.node[data-id="{ids["u"]}"]')
    rows = union.locator(".nb-rows")
    tip = rows.get_attribute("title") or ""
    check(
        "Union: 7 → 7, sem o ×, e a dica diz que as 3 entradas foram empilhadas",
        rows.inner_text().strip() == "7 → 7" and union.locator(".nb-rows.up").count() == 0
        and "de 3 entradas, empilhadas" in tip,
        (rows.inner_text(), tip),
    )  # fmt: skip
    join = pg.locator(f'.node[data-id="{ids["m"]}"]')
    rows = join.locator(".nb-rows")
    check(
        "Multiple Join: a maior entrada (3) → 9, com o ×3 em vermelho",
        rows.inner_text().strip() == "3 → 9 ×3" and join.locator(".nb-rows.up").count() == 1,
        rows.inner_text(),
    )
    warns = pg.evaluate("() => (window.__S.store.execution?.perf_warnings || []).map((w) => w.node_id)")
    check("nenhum aviso de desempenho por empilhar no Union", ids["u"] not in warns, warns)
    _shots(pg, "desempenho-multiplas", "#canvas")
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(false))")


def _open_sql_map(pg: Page) -> None:
    pg.locator("#viewSwitch .segment[data-view=sql]").click()
    pg.locator(".sql-view button", has_text="Fluxo completo").wait_for(timeout=30000)
    pg.wait_for_function("() => !document.querySelector('.sql-view .sql-loading')", timeout=30000)
    pg.locator(".sql-view button", has_text="Fluxo completo").click()
    pg.locator(".sql-map:not([hidden]) .sql-map-node").first.wait_for(timeout=10000)
    pg.wait_for_timeout(300)


def sql_multiplas(pg: Page) -> None:
    """Union e Multiple Join com três fios no mesmo ponto na aba SQL: o código usa as três entradas, na ordem, e o
    mapa Fluxo completo desenha os seis fios iguais aos do canvas."""
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const t = (label, rows, y) => A.addNode('io.text_input', 80, y, { table: { columns: ['id', 'valor'], rows }, __label: label }).id;
      const a = t('Lote A', [['1', '10'], ['2', '20']], 60), b = t('Lote B', [['2', '5'], ['3', '7']], 220), c = t('Lote C', [['2', '1']], 380);
      const u = A.addNode('transform.union', 460, 120, { __label: 'Empilhar' }).id;
      const m = A.addNode('transform.join_multi', 460, 340, { keys: [{ columns: ['id'] }], keep: 'base', __label: 'Juntar lotes' }).id;
      for (const s of [a, b, c]) { A.connect(s, 'out', u, 'in'); A.connect(s, 'out', m, 'in'); }
      return { a, b, c, u, m }; }""")
    pg.evaluate("() => window.__CV.fitView()")
    base.run(pg)
    _open_sql_map(pg)
    edges = pg.evaluate(
        "(ids) => window.__S.store.workflow.edges.filter((e) => e.target === ids.u || e.target === ids.m).map((e) => e.id)",
        ids,
    )
    got = pg.evaluate(
        """(edges) => {
          const canvas = new Map([...document.querySelectorAll('#canvas svg g.edge')].map((g) => [g.dataset.edge, g.querySelector('.edge-line')?.getAttribute('d')]));
          const map = new Map([...document.querySelectorAll('.sql-map-stage svg path[data-edge]')].map((p) => [p.dataset.edge, p.getAttribute('d')]));
          return { faltam: edges.filter((id) => !map.has(id)), diferentes: edges.filter((id) => map.has(id) && map.get(id) !== canvas.get(id)) };
        }""",
        edges,
    )
    check(
        "mapa SQL: os seis fios do Union e do Multiple Join, iguais aos do canvas",
        len(edges) == 6 and not got["faltam"] and not got["diferentes"],
        got,
    )
    nodes = pg.evaluate(
        """(ids) => Object.fromEntries([ids.u, ids.m].map((id) => {
          const el = document.querySelector(`.sql-map-node[data-node="${id}"]`);
          return [id, el ? el.className : null]; }))""",
        ids,
    )
    check(
        "mapa SQL: as duas caixas aparecem e nenhuma está sem SQL",
        all(v and "no-sql" not in v and "blocked" not in v for v in nodes.values()),
        nodes,
    )
    _shots(pg, "sql-multiplas-mapa")
    pg.locator(".sql-map-head button").last.click()
    gen = """([sel, dialect]) => import('/static/js/api.js').then(({ api }) =>
      api.sqlGenerate(window.__S.store.workflow, [sel], null, dialect))"""
    union = pg.evaluate(gen, [f"{ids['u']}|out", "duckdb"])
    multi = pg.evaluate(gen, [f"{ids['m']}|out", "duckdb"])
    body = union["text"].split("empilhar AS (")[-1]
    check(
        "SQL do Union: as três entradas na ordem #1, #2, #3, conferido com o resultado",
        body.index("lote_a") < body.index("lote_b") < body.index("lote_c") and body.count("UNION ALL") == 2
        and union["outputs"][0]["state"]["checked"] == union["outputs"][0]["state"]["total"],
        union["text"][-600:],
    )  # fmt: skip
    body = multi["text"].split("juntar_lotes AS (")[-1]
    check(
        "SQL do Multiple Join: a #1 é a base, um LEFT JOIN … ON para cada outra, com o prefixo pelo nome da caixa",
        "FROM lote_a" in body and body.count("LEFT JOIN") == 2 and body.count(" ON ") == 2
        and "lote_b_valor" in body and "lote_c_valor" in body and "USING" not in body,
        body[:700],
    )  # fmt: skip
    for dialect in ("tsql", "spark"):
        texts = [pg.evaluate(gen, [f"{ids[k]}|out", dialect])["text"] for k in ("u", "m")]
        check(
            f"SQL para o Fabric ({dialect}): sem UNION ALL BY NAME e sem USING, que só o DuckDB entende",
            all("BY NAME" not in t and "USING" not in t for t in texts),
            [t[-300:] for t in texts],
        )


def multiple_join_conta(pg: Page) -> None:
    """RF-6059: antes de executar, o painel do Multiple Join diz quantas linhas vão sair e qual entrada multiplica;
    depois de executar, o número bate."""
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const t = (label, column, keys, y) => A.addNode('io.text_input', 80, y, { table: { columns: [column], rows: keys.map((k) => [k]) }, __label: label }).id;
      const a = t('Clientes', 'id', ['1', '2', '3', '4'], 60);
      const b = t('Vendas', 'id', ['1', '1', '1', '1', '1', '2', '3', '4'], 220);
      const c = t('Metas', 'id', ['1', '1', '1', '1', '1', '1', '2'], 380);
      const m = A.addNode('transform.join_multi', 420, 220, { keys: [{ columns: ['id'] }], __label: 'Juntar' }).id;
      for (const s of [a, b, c]) A.connect(s, 'out', m, 'in');
      return { a, b, c, m }; }""")
    pg.evaluate("() => window.__CV.fitView()")
    base.configure(pg, ids["m"])
    panel = pg.locator("#leftPanel .mj-estimate")
    check(
        "sem executar as entradas: a conta vem depois",
        "depois de executar" in panel.inner_text(),
        panel.inner_text(),
    )
    base.run(pg)
    base.configure(pg, ids["m"])
    check(
        "executada a caixa, o aviso sai (quem fala é o resultado)",
        panel.inner_text().strip() == "",
        panel.inner_text(),
    )
    keep = pg.locator("#leftPanel select").filter(has=pg.locator("option", has_text="Tudo da base"))
    keep.select_option(label=keep.locator("option", has_text="Tudo da base").inner_text())
    pg.wait_for_function("() => document.querySelector('#leftPanel .mj-estimate .banner-warn')", timeout=8000)
    text = panel.inner_text()
    check(
        "mudou o modo: vai sair 33 linhas, e a #3 (Metas) repete a chave, de 8 para 33",
        "33 linhas" in text and "#3 (Metas)" in text and "de 8 para 33" in text and "4 → 8 → 33" in text,
        text,
    )
    _shots(pg, "multiple-join-conta", "#leftPanel")
    panel.locator("button", has_text="Ver os dados da #3").click()
    pg.wait_for_timeout(500)
    base.run(pg)
    rows = pg.evaluate("(id) => window.__S.store.execution.node_results[id].anchors.out.row_count", ids["m"])
    check("executado, o resultado tem as 33 linhas da conta", rows == 33, rows)


def _drag(pg: Page, start: Locator, end: Locator, dx: float = 0) -> None:
    """Segura o mouse em ``start`` e solta em ``end``, em vários passos, como a pessoa faz."""
    a, b = start.bounding_box(), end.bounding_box()
    assert a and b
    pg.mouse.move(a["x"] + a["width"] / 2 + dx, a["y"] + a["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(a["x"] + a["width"] / 2 + dx, a["y"] + a["height"] / 2 + 12, steps=3)
    pg.mouse.move(b["x"] + b["width"] / 2 + dx, b["y"] + b["height"] / 2, steps=8)
    pg.mouse.up()
    pg.wait_for_timeout(200)


def _fontes(pg: Page) -> None:
    for name, text in FONTES.items():
        pg.evaluate(base.UPLOAD, [name, text])
    pg.evaluate("() => import('/static/js/datasets.js').then((m) => m.refreshDatasets())")


def _open_picker(pg: Page, node_id: str) -> Locator:
    base.configure(pg, node_id)
    pg.locator("#leftPanel .src-card button").first.click()
    dialog = pg.locator(".dialog", has_text="Escolher a fonte")
    dialog.wait_for(timeout=5000)
    dialog.locator('input[aria-label="Buscar fonte"]').fill("mf_")
    pg.wait_for_timeout(300)
    return dialog


def escolher_varias(pg: Page) -> None:
    """RF-6027: na janela Escolher a fonte do Input Data, marcar várias; a caixa fica com a #1 e os fios dela saem
    da caixa que junta."""
    _fontes(pg)
    base.new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const i = A.addNode('io.input_data', 80, 120, {}).id;
      const s = A.addNode('prep.sort', 520, 120, {}).id;
      A.connect(i, 'out', s, 'in');
      return { i, s }; }""")
    dialog = _open_picker(pg, ids["i"])
    item = lambda n: dialog.locator(f'.sp-item[data-value="{n}"]')  # noqa: E731
    item("mf_clientes.csv").click()
    pick = dialog.locator(".dialog-actions button, .dialog-footer button", has_text="Escolher").last
    check(
        "clique simples: uma só, botão Escolher", pick.inner_text().strip() == "Escolher", pick.inner_text()
    )
    item("mf_vendas.csv").click(modifiers=["Control"])
    item("mf_metas.csv").click(modifiers=["Control"])
    item("mf_clientes.csv").click(modifiers=["Control"])
    bar = dialog.locator(".sp-marked")
    check(
        "Ctrl+clique marca: a faixa e o botão Escolher 3 fontes",
        "3 fontes marcadas" in bar.inner_text() and "Escolher 3 fontes" in pick.inner_text(),
        f"{bar.inner_text()} | {pick.inner_text()}",
    )
    _shots(pg, "escolher-varias", ".dialog")
    pick.click()
    mi = pg.locator(".dialog", has_text="Como colocar")
    mi.wait_for(timeout=5000)
    mi.locator('.xb-shape[data-mode="union"]').click()
    pg.wait_for_function(
        "() => !document.querySelector('.dialog .xb-result')?.textContent.includes('Lendo')", timeout=10000
    )
    note = mi.locator(".mi-from").inner_text()
    check(
        "a tela diz quem fica com a #1 e que o fio muda",
        "fica com a #1" in note and "passa a sair do Union" in note,
        note,
    )
    _shots(pg, "escolher-varias-como", ".dialog")
    before = len(pg.evaluate(NODES))
    mi.locator("button", has_text="Criar").click()
    pg.wait_for_timeout(400)
    nodes = pg.evaluate(
        "() => window.__S.store.workflow.nodes.map((n) => [n.id, n.type, n.config.dataset || '', n.label])"
    )
    first = next(n for n in nodes if n[0] == ids["i"])
    check(
        "a caixa aberta fica com a #1 (marcada primeiro) e o nome dela",
        first[2] == "mf_vendas.csv" and "mf_vendas" in first[3],
        first,
    )
    check("nascem mais duas caixas e o Union", len(nodes) == before + 3, len(nodes))
    uid = pg.evaluate("() => window.__S.store.selection.nodeId")
    got = pg.evaluate(EDGES_TO, uid)
    check(
        "Union com as três na ordem marcada",
        got == [["mf_vendas.csv", "in1"], ["mf_metas.csv", "in2"], ["mf_clientes.csv", "in3"]],
        got,
    )
    into_sort = pg.evaluate(
        "id => window.__S.store.workflow.edges.filter((e) => e.target === id).map((e) => e.source)", ids["s"]
    )
    check("o fio que ia para o Sort sai do Union", into_sort == [uid], into_sort)
    pg.keyboard.press("Escape")
    pg.locator("#canvas").click(position={"x": 30, "y": 30})
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    back = pg.evaluate(
        "id => window.__S.store.workflow.nodes.find((n) => n.id === id).config.dataset || ''", ids["i"]
    )
    check("Ctrl+Z desfaz tudo de uma vez", len(pg.evaluate(NODES)) == before and back == "", back)
    dialog = _open_picker(pg, ids["i"])
    dialog.locator('.sp-item[data-value="mf_metas.csv"]').dblclick()
    pg.wait_for_timeout(300)
    one = pg.evaluate(
        "id => window.__S.store.workflow.nodes.find((n) => n.id === id).config.dataset", ids["i"]
    )
    check(
        "dois cliques continuam escolhendo uma só",
        one == "mf_metas.csv" and len(pg.evaluate(NODES)) == before,
        one,
    )


def marcar_arrastando(pg: Page) -> None:
    """RF-6021 e RF-6027: segurar e arrastar o mouse marca; Shift+↓ marca; o clique continua sendo clique."""
    _fontes(pg)
    base.new_flow(pg)
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    pg.locator('#leftPanel input[aria-label="Buscar fonte"]').fill("mf_")
    pg.wait_for_timeout(300)
    icon_of = lambda n: _item(pg, n).locator(".dataset-icon")  # noqa: E731
    _drag(pg, icon_of("mf_clientes.csv"), icon_of("mf_vendas.csv"))
    marked = pg.locator("#leftPanel .dataset-item.marked").count()
    check("painel: arrastar pela coluna dos ícones marca as três", marked == 3, marked)
    check("painel: arrastar não abre a vista Dados", pg.evaluate("() => window.__S.store.view") != "data")
    _shots(pg, "marcar-arrastando-painel", "#leftPanel")
    pg.keyboard.press("Escape")
    pg.locator("#leftPanel .dataset-bar button", has_text="Desmarcar").click() if pg.locator(
        "#leftPanel .dataset-bar"
    ).is_visible() else None
    _item(pg, "mf_clientes.csv").locator(".dataset-main").focus()
    pg.keyboard.press("Shift+ArrowDown")
    pg.keyboard.press("Shift+ArrowDown")
    keys = pg.evaluate(
        "() => [...document.querySelectorAll('#leftPanel .dataset-item.marked')].map((e) => e.dataset.key)"
    )
    check("painel: Shift+↓ duas vezes marca três", len(keys) == 3, keys)
    pg.keyboard.press("Shift+ArrowUp")
    keys = pg.evaluate(
        "() => [...document.querySelectorAll('#leftPanel .dataset-item.marked')].map((e) => e.dataset.key)"
    )
    check("painel: Shift+↑ volta e desmarca a última", len(keys) == 2, keys)
    pg.keyboard.press("Escape")
    nid = pg.evaluate("() => window.__A.addNode('io.input_data', 80, 120, {}).id")
    dialog = _open_picker(pg, nid)
    item = lambda n: dialog.locator(f'.sp-item[data-value="{n}"]')  # noqa: E731
    _drag(pg, item("mf_clientes.csv"), item("mf_vendas.csv"))
    n = dialog.locator(".sp-item.marked").count()
    check("janela: arrastar sobre as fontes marca as três", n == 3, n)
    check("janela: o arrasto não escolhe nada sozinho", dialog.is_visible())
    _shots(pg, "marcar-arrastando-janela", ".dialog")
    dialog.locator(".sp-marked button", has_text="Desmarcar").click()
    item("mf_clientes.csv").click()
    pg.keyboard.press("Shift+ArrowDown")
    n = dialog.locator(".sp-item.marked").count()
    check("janela: Shift+↓ marca duas", n == 2, n)
    dialog.locator("button", has_text="Cancelar").click()


def busca_sinonimos(pg: Page) -> None:
    """Na busca de comandos (Ctrl+K), as palavras em português acham a caixa: os sinônimos apontam para nomes que
    existem (dois apontavam para caixas que não existem e não achavam nada)."""
    base.new_flow(pg)
    for word, tool in [("acumulado", "Running Total"), ("acrescentar colunas", "Append Fields"),
                       ("join múltiplo", "Multiple Join"), ("empilhar", "Union")]:  # fmt: skip
        pg.evaluate("() => import('/static/js/command_palette.js').then((m) => m.togglePalette())")
        box = pg.locator("dialog.cmd-dialog[open] .cmd-input")
        box.wait_for(timeout=5000)
        box.fill(word)
        pg.wait_for_timeout(250)
        names = pg.locator("dialog.cmd-dialog[open] .cmd-row b").all_inner_texts()
        check(f'"{word}" acha a caixa {tool}', tool in names, names[:5])
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(150)


CHECKS_060 = {
    "busca_sinonimos": busca_sinonimos,
    "escolher_varias": escolher_varias,
    "marcar_arrastando": marcar_arrastando,
    "multiple_join_conta": multiple_join_conta,
    "sql_multiplas": sql_multiplas,
    "desempenho_multiplas": desempenho_multiplas,
    "paleta": paleta,
    "varias_fontes": varias_fontes,
    "multiple_join": multiple_join,
    "union_varias": union_varias,
    "na_pasta": na_pasta,
    "pasta_solta": pasta_solta,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_060)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_060)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
