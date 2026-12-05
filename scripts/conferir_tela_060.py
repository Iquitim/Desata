"""Conferências da tela da spec 060, com os ajudantes e o servidor do ``conferir_tela.py``.

uv run --with playwright python scripts/conferir_tela_060.py            # todas
uv run --with playwright python scripts/conferir_tela_060.py na_pasta   # só algumas
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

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


CHECKS_060 = {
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
