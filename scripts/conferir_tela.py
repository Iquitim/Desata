"""Conferências da tela no navegador, como uma pessoa usando o programa (antes de cada versão).

    uv run --with playwright python scripts/conferir_tela.py            # todas
    uv run --with playwright python scripts/conferir_tela.py fio versoes  # só algumas

Sobe o próprio servidor, com uma pasta de dados temporária (nada vai para a biblioteca de ninguém), abre o Chrome sem
janela e confere o comportamento de ponta a ponta: o que os testes do motor não enxergam (cliques, arrastos, diálogos,
animações). Sai com 1 se alguma conferência falhar ou se a página tiver erro de JavaScript.

Conferências: salvar (spec 045), versoes, fio, fonte, erros e pilula (spec 046), equipe, equipe2 a equipe6 (specs 047 e 048,
duas pessoas: sobe um segundo servidor).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8795
URL = f"http://127.0.0.1:{PORT}/"
PORT_BRUNO = 8794  # segunda pessoa, para as conferências com duas pessoas (spec 047)
URL_BRUNO = f"http://127.0.0.1:{PORT_BRUNO}/"
DATA = (
    Path(tempfile.gettempdir()) / "conferir-tela-dados"
)  # trocada em main(): a pasta de dados do servidor da Ana
UPLOAD = """async ([name, text]) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
  fd.append('overwrite', 'true'); const r = await fetch('/api/datasets', { method: 'POST', body: fd }); return (await r.json()).name; }"""


class Checks:
    def __init__(self) -> None:
        self.failed = 0
        self.total = 0

    def __call__(self, name: str, ok: object, detail: object = "") -> None:
        self.total += 1
        self.failed += not ok
        print(("OK    " if ok else "FALHA ") + name + ("" if ok else f"  {detail}"))


check = Checks()

# ---------------------------------------------------------------- ajudantes


def ready(pg: Page, url: str = URL, keep_recovery: bool = False) -> None:
    if not keep_recovery:
        # Cópias de recuperação (spec 055) das conferências anteriores abririam a tela de recuperar por cima de tudo.
        request = urllib.request.Request(f"{url}api/recovery", method="DELETE")  # noqa: S310 (servidor local)
        with contextlib.suppress(OSError):
            urllib.request.urlopen(request, timeout=10).close()  # noqa: S310 (servidor local da conferência)
    pg.goto(url)
    pg.wait_for_function("() => document.querySelectorAll('.node').length > 15", timeout=90000)
    pg.evaluate("""async () => { window.__S = await import('/static/js/store.js'); window.__A = await import('/static/js/actions.js');
      window.__CV = await import('/static/js/canvas.js'); }""")
    pg.wait_for_function("() => window.__S.store.execution && !window.__S.store.running", timeout=180000)


def new_flow(pg: Page) -> str:
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)
    return str(pg.evaluate("() => window.__S.store.workflow.id"))


def run(pg: Page) -> None:
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.wait_for_timeout(400)


def save_named(pg: Page, name: str) -> None:
    pg.locator("#topActions .save-main").click()
    dlg = pg.locator("dialog[open]")
    dlg.wait_for()
    dlg.locator("input").fill(name)
    dlg.locator("input").press("Enter")
    pg.wait_for_function("() => !window.__S.isDirty()", timeout=10000)


def configure(pg: Page, node_id: str) -> None:
    pg.evaluate("id => window.__S.select(id)", node_id)
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(300)


# ---------------------------------------------------------------- spec 045: primeiro Salvar e salvar automático


def salvar(pg: Page) -> None:
    library = "() => fetch('/api/workflows').then((r) => r.json()).then((l) => l.map((w) => w.id).sort())"
    new_flow(pg)
    before = pg.evaluate(library)
    pg.locator("#topActions .save-arrow").click()
    item = pg.locator(".menu .menu-item", has_text="Salvar automaticamente")
    check("fluxo novo: salvar automático indisponível", item.is_disabled())
    pg.keyboard.press("Escape")
    pg.keyboard.press("Control+s")
    dlg = pg.locator("dialog[open]")
    dlg.wait_for(timeout=5000)
    check("primeiro Salvar pergunta o nome", dlg.locator("input").input_value() == "Novo fluxo")
    dlg.locator("button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)
    check("Cancelar não grava nada na biblioteca", pg.evaluate(library) == before)
    save_named(pg, "Conferência do nome")
    check("grava com o nome escolhido", pg.locator("#wfName").input_value() == "Conferência do nome")
    pg.locator("#topActions .save-arrow").click()
    check(
        "depois de salvo, o automático fica disponível",
        not pg.locator(".menu .menu-item", has_text="Salvar automaticamente").is_disabled(),
    )
    pg.keyboard.press("Escape")
    pg.keyboard.press("Control+s")
    pg.wait_for_timeout(500)
    check("o segundo Salvar não pergunta de novo", pg.locator("dialog[open]").count() == 0)


# ---------------------------------------------------------------- spec 046, C: versões anteriores


def versoes(pg: Page) -> None:
    pg.locator(".top-menu", has_text="Arquivo").click()
    check(
        "no exemplo, Versões anteriores fica indisponível",
        pg.locator(".menu .menu-item", has_text="Versões anteriores").is_disabled(),
    )
    pg.keyboard.press("Escape")
    new_flow(pg)
    pg.evaluate("""() => { const A = window.__A; for (let i = 0; i < 3; i++) A.addNode('prep.select', 100 + i * 260, 200);
      A.addNode('io.input_data', 100, 420); }""")
    save_named(pg, "Conferência das versões")
    pg.evaluate("""() => { const S = window.__S; const ids = S.store.workflow.nodes.slice(1, 3).map((n) => n.id);
      S.mutate((wf) => { wf.nodes = wf.nodes.filter((n) => !ids.includes(n.id)); wf.nodes[0].label = 'Mudou'; }, { structural: true }); }""")
    pg.keyboard.press("Control+s")
    pg.wait_for_function("() => !window.__S.isDirty()", timeout=10000)
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Versões anteriores").click()
    dlg = pg.locator("dialog[open]")
    dlg.locator(".ver-item").first.wait_for()
    check("duas versões guardadas", dlg.locator(".ver-item").count() == 2, dlg.locator(".ver-item").count())
    dlg.locator(".ver-item").nth(1).click()
    dlg.locator(".ver-preview .ver-node").first.wait_for()
    pg.wait_for_timeout(300)
    back, changed = dlg.locator(".ver-node.back").count(), dlg.locator(".ver-node.changed").count()
    check("prévia marca 2 que voltam e 1 diferente", (back, changed) == (2, 1), (back, changed))
    pg.evaluate("() => window.__S.mutate((wf) => { wf.description = 'rascunho'; })")
    dlg.locator("button", has_text="Restaurar esta versão").click()
    pg.wait_for_timeout(500)
    check("restaurar traz as 4 caixas, como mudança não salva",
          pg.evaluate("() => window.__S.store.workflow.nodes.length === 4 && window.__S.isDirty()"))  # fmt: skip
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check(
        "Ctrl+Z volta ao de antes", pg.evaluate("() => window.__S.store.workflow.description === 'rascunho'")
    )
    wid = pg.evaluate("() => window.__S.store.workflow.id")
    listed = pg.evaluate("id => fetch('/api/workflows/' + id + '/versions').then((r) => r.json())", wid)
    check(
        "o que estava aberto virou 'Antes de restaurar'",
        listed and listed[0]["origin"] == "restore",
        [v["origin"] for v in listed],
    )


# ---------------------------------------------------------------- spec 046, D: fio inteligente


def fio(pg: Page) -> None:
    pg.evaluate("() => localStorage.removeItem('prodata.nextTools')")
    new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      return { i: A.addNode('io.text_input', 0, 0).id, s: A.addNode('prep.select', 400, -150).id, j: A.addNode('transform.join', 400, 150).id }; }""")
    pg.evaluate("() => window.__CV.fitView()")
    pg.wait_for_timeout(400)

    def center(selector: str) -> tuple[float, float]:
        b = pg.locator(selector).first.bounding_box()
        assert b is not None
        return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2

    def drag(x: float, y: float, release: bool = True) -> str:
        ox, oy = center(f".port.out[data-node='{ids['i']}']")
        pg.mouse.move(ox, oy)
        pg.mouse.down()
        pg.mouse.move(ox + 30, oy + 5, steps=3)
        pg.mouse.move(x, y, steps=8)
        pg.wait_for_timeout(120)
        tip = str(pg.evaluate("() => document.querySelector('.wire-tip')?.innerText || ''"))
        if release:
            pg.mouse.up()
            pg.wait_for_timeout(250)
        return tip

    def edges() -> list[list[str]]:
        return pg.evaluate(
            "() => window.__S.store.workflow.edges.map((e) => [e.source, e.target, e.targetHandle])"
        )

    sx, sy = center(f".port.in[data-node='{ids['s']}']")
    tip = drag(sx - 18, sy + 8, release=False)
    check(f"ímã: a etiqueta diz o que vai acontecer ({tip!r})", tip.startswith("Ligar em"))
    check("entradas compatíveis acesas durante o arrasto", pg.locator(".port.in.wire-ok").count() >= 3)
    pg.mouse.up()
    pg.wait_for_timeout(250)
    check("soltar perto da entrada liga", [ids["i"], ids["s"], "in"] in edges(), edges())
    jx, jy = center(f".node[data-id='{ids['j']}'] .node-card")
    tip = drag(jx, jy)
    check(
        f"em cima do Join: escolher a entrada ({tip!r})",
        "escolher a entrada" in tip and pg.locator(".port-chooser").count() == 1,
    )
    if pg.locator(".port-chooser").count():
        pg.locator(".port-chooser .port-choice").nth(1).click()
        pg.wait_for_timeout(250)
        check("o seletor liga na entrada escolhida", any(e[1] == ids["j"] for e in edges()), edges())
    before = len(edges())
    sb = pg.locator(f".node[data-id='{ids['s']}'] .node-card").bounding_box()
    assert sb is not None
    tip = drag(sb["x"] + sb["width"] / 2, sb["y"] + sb["height"] + 40)
    check(
        "faixa neutra: nada acontece",
        tip == "" and pg.locator(".quick-add").count() == 0 and len(edges()) == before,
    )
    tb = pg.locator(f".node[data-id='{ids['i']}']").bounding_box()
    assert tb is not None
    tip = drag(tb["x"] + 20, tb["y"] + tb["height"] + 150)
    groups = [g.upper() for g in pg.locator(".quick-add .quick-group").all_inner_texts()]
    check(
        f"longe de tudo: lista com as sugeridas ({tip!r})",
        "adicionar" in tip and "SUGERIDAS" in groups,
        groups,
    )
    pg.keyboard.press("Escape")


# ---------------------------------------------------------------- spec 046, A e B: fonte que muda e erros


def fonte(pg: Page) -> None:
    ds = pg.evaluate(UPLOAD, ["conferencia_formato.csv", "uf;valor\nSP;120,50\nRJ;89,90\nMG;15,00\n"])
    new_flow(pg)
    ids = pg.evaluate(
        """(ds) => { const A = window.__A;
      const i = A.addNode('io.input_data', 0, 0, { dataset: ds }).id;
      const f = A.addNode('prep.formula', 300, -120, { formulas: [{ name: 'dobro', expression: '[valor] * 2', type: 'Float64' }] }).id;
      const s = A.addNode('transform.summarize', 300, 120, { group_by: ['uf'], aggregations: [{ column: 'valor', agg: 'sum' }] }).id;
      A.connect(i, 'out', f, 'in'); A.connect(i, 'out', s, 'in'); return { i, f, s }; }""",
        ds,
    )
    pg.evaluate("() => window.__CV.fitView()")
    run(pg)
    names = pg.evaluate(
        "(id) => window.__S.store.workflow.schemas?.[id]?.ports?.out?.map((c) => c.name)", ids["i"]
    )
    check(
        "primeira leitura só lembra o formato",
        names == ["uf", "valor"] and pg.locator(".node-drift").count() == 0,
        names,
    )
    pg.evaluate(
        UPLOAD, ["conferencia_formato.csv", "uf;valor_total;desconto\nSP;120,50;1\nRJ;89,90;2\nMG;15,00;0\n"]
    )
    run(pg)
    check(
        "selo 'formato mudou' na entrada", pg.locator(f".node[data-id='{ids['i']}'] .node-drift").count() == 1
    )
    configure(pg, ids["i"])
    notice = pg.locator("#leftPanel .drift-notice")
    notice.wait_for(timeout=5000)
    text = notice.inner_text()
    check(
        "aviso lista a nova, a que sumiu e as caixas",
        "desconto" in text and "usada em 2 caixas" in text,
        text,
    )
    notice.locator("button", has_text="Mostrar").click()
    pg.wait_for_timeout(400)
    check(
        "acende as 2 caixas atingidas",
        pg.locator(".node.drift-hit").count() == 2,
        pg.locator(".node.drift-hit").count(),
    )
    notice.locator("button", has_text="Trocar por").click()
    dlg = pg.locator("dialog[open]")
    dlg.wait_for()
    check(
        "sugere a coluna do mesmo tipo",
        dlg.locator("input[type=radio]:checked").get_attribute("value") == "valor_total",
    )
    dlg.locator("button", has_text="Trocar em 2 caixas").click()
    pg.wait_for_timeout(500)
    cfg = pg.evaluate(
        "(ids) => [window.__S.node(ids.f).config.formulas[0].expression, window.__S.node(ids.s).config.aggregations[0].column]",
        ids,
    )
    check("troca na fórmula e no Summarize", cfg == ["[valor_total] * 2", "valor_total"], cfg)
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check(
        "um Desfazer volta tudo",
        pg.evaluate("(id) => window.__S.node(id).config.formulas[0].expression", ids["f"]) == "[valor] * 2",
    )
    pg.keyboard.press("Control+y")
    pg.wait_for_timeout(300)
    run(pg)
    status = pg.evaluate(
        "(ids) => [ids.f, ids.s].map((id) => window.__S.store.execution.node_results[id].status)", ids
    )
    check("executa sem erro depois da troca", status == ["executed", "executed"], status)
    configure(pg, ids["i"])
    pg.locator("#leftPanel .drift-notice button", has_text="Entendi").click()
    pg.wait_for_timeout(300)
    check(
        "Entendi apaga o aviso e o selo",
        pg.locator("#leftPanel .drift-notice").count() == 0 and pg.locator(".node-drift").count() == 0,
    )


def erros(pg: Page) -> None:
    new_flow(pg)
    ids = pg.evaluate("""() => { const A = window.__A;
      const t = A.addNode('io.text_input', 0, 0, { table: { columns: ['uf', 'valor'], rows: [['SP', '10'], ['RJ', '20']] } }).id;
      const f = A.addNode('prep.formula', 300, -100, { formulas: [{ name: 'dobro', expression: '[valr] * 2', type: 'Float64' }] }).id;
      const q = A.addNode('transform.sql_query', 300, 120, { sql: 'SELEC * FROM input_1' }).id;
      A.connect(t, 'out', f, 'in'); A.connect(t, 'out', q, 'in'); return { t, f, q }; }""")
    run(pg)
    configure(pg, ids["f"])
    err = pg.locator("#leftPanel .banner-error").first
    err.wait_for()
    check(
        "erro de coluna mostra a parecida",
        "Parecidas com" in err.inner_text() and "valor" in err.inner_text(),
        err.inner_text(),
    )
    check("tem Escolher outra coluna", err.locator("button", has_text="Escolher outra coluna").count() == 1)
    err.locator("button", has_text="valor").first.click()
    pg.wait_for_timeout(400)
    check(
        "um clique troca na fórmula",
        pg.evaluate("(id) => window.__S.node(id).config.formulas[0].expression", ids["f"]) == "[valor] * 2",
    )
    configure(pg, ids["q"])
    err = pg.locator("#leftPanel .banner-error").first
    check("erro do SQL em português", "Erro de sintaxe" in err.inner_text(), err.inner_text())
    err.locator(".err-tech summary").click()
    check(
        "Detalhes técnicos com o texto original", "Parser Error" in err.locator(".err-tech pre").inner_text()
    )


# ---------------------------------------------------------------- spec 047: espaço da equipe (marco 1)


def equipe(pg: Page) -> None:
    # Sem espaço, nada de equipe aparece além do item de menu (RF-4702)
    pg.locator(".top-menu", has_text="Arquivo").click()
    check(
        "sem espaço: Arquivo tem Espaços da equipe…",
        pg.locator(".menu .menu-item", has_text="Espaços da equipe").count() == 1,
    )
    pg.locator(".menu .menu-item", has_text="Abrir da biblioteca").click()
    pg.locator("dialog[open]").wait_for()
    check(
        "sem espaço: a biblioteca não tem abas de equipe", pg.locator("dialog[open] .team-tabs").count() == 0
    )
    pg.keyboard.press("Escape")
    pg.locator("#topActions .save-arrow").click()
    check(
        "sem espaço: Salvar não oferece o espaço",
        pg.locator(".menu .menu-item", has_text="Salvar no espaço").count() == 0,
    )
    pg.keyboard.press("Escape")

    folder = Path(tempfile.mkdtemp(prefix="conferir-espaco-"))
    try:
        pg.locator(".top-menu", has_text="Arquivo").click()
        pg.locator(".menu .menu-item", has_text="Espaços da equipe").click()
        dlg = pg.locator("dialog[open][aria-label='Espaços da equipe']")
        dlg.wait_for()
        dlg.locator("input[aria-label='Seu nome no espaço']").fill("Ana Souza")
        dlg.locator("button", has_text="Criar espaço").click()
        ask = pg.locator("dialog[open][aria-label='Pasta do espaço da equipe']")
        ask.locator("input").fill(str(folder))
        ask.locator("input").press("Enter")
        name = pg.locator("dialog[open][aria-label='Nome do espaço']")
        name.locator("input[aria-label='Nome do espaço']").fill("Equipe de teste")
        name.locator("input[aria-label='Nome do espaço']").press("Enter")
        pg.wait_for_selector("dialog[open] .team-space", timeout=10000)
        check("cria o espaço na pasta", (folder / "_equipe" / "espaco.json").is_file())
        check(
            "o espaço aparece com o papel de quem criou",
            "Administrador" in pg.locator("dialog[open] .team-space").first.inner_text(),
        )
        pg.keyboard.press("Escape")

        new_flow(pg)
        pg.evaluate("() => window.__A.addNode('prep.select', 200, 200)")
        save_named(pg, "Fluxo da equipe")
        pg.locator("#topActions .save-arrow").click()
        pg.locator(".menu .menu-item", has_text="Salvar no espaço").click()
        pg.wait_for_timeout(600)
        wid = pg.evaluate("() => window.__S.store.workflow.id")
        badge = pg.locator("#fileBadge").inner_text()
        check(
            f"salvo no espaço, com o selo ({badge!r})",
            (folder / f"{wid}.prodata.json").is_file() and "Equipe de teste" in badge,
        )
        pg.evaluate("() => window.__S.mutate((wf) => { wf.description = 'mudou no espaço'; })")
        pg.keyboard.press("Control+s")
        pg.wait_for_function("() => !window.__S.isDirty()", timeout=10000)
        check(
            "Salvar de novo grava no espaço",
            "mudou no espaço" in (folder / f"{wid}.prodata.json").read_text(encoding="utf-8"),
        )
        check(
            "na pasta, só o fluxo e a assinatura (nada de amostra ou resultado)",
            {p.name for p in folder.iterdir()}
            == {"_equipe", f"{wid}.prodata.json", f"{wid}.prodata.json.sig"},
        )

        pg.locator(".top-menu", has_text="Arquivo").click()
        pg.locator(".menu .menu-item", has_text="Abrir da biblioteca").click()
        lib = pg.locator("dialog[open]")
        lib.locator(".team-tabs").wait_for()
        lib.locator(".team-tabs .segment", has_text="Equipe de teste").click()
        lib.locator(".wf-item", has_text="Fluxo da equipe").wait_for(timeout=10000)
        check(
            "a biblioteca ganha a aba do espaço, com o fluxo",
            lib.locator(".wf-item", has_text="Fluxo da equipe").count() == 1,
        )
        pg.keyboard.press("Escape")

        pg.reload()
        ready(pg)
        check(
            "a aba do espaço volta ao reabrir",
            pg.locator(".wf-tab[title*='espaço Equipe de teste']").count() >= 1,
        )

        # Marco 2: membros e assinaturas (RF-4711..4718)
        pg.locator(".top-menu", has_text="Arquivo").click()
        pg.locator(".menu .menu-item", has_text="Espaços da equipe").click()
        spaces = pg.locator("dialog[open][aria-label='Espaços da equipe']")
        spaces.locator(".team-space .team-chip", has_text="Administrador").wait_for(timeout=10000)
        check(
            "quem cria o espaço é administrador",
            spaces.locator(".team-chip", has_text="Administrador").count() == 1,
        )
        spaces.locator("button", has_text="Membros").click()
        members = pg.locator("dialog[open][aria-label='Membros · Equipe de teste']")
        members.locator(".team-member").first.wait_for(timeout=10000)
        text = members.inner_text()
        check(
            "Membros mostra a Ana e avisa que só há um administrador",
            "Ana Souza" in text and "Só há um administrador" in text,
            text,
        )
        check("Membros explica como o espaço fica seguro", members.locator(".team-help").count() == 1)
        pg.keyboard.press("Escape")
        pg.keyboard.press("Escape")

        path = folder / f"{wid}.prodata.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["name"] = "Adulterado por fora"
        path.write_text(json.dumps(data), encoding="utf-8")
        pg.reload()
        pg.wait_for_function("() => document.querySelectorAll('.wf-tab').length > 0", timeout=90000)
        pg.locator(".wf-tab[title*='espaço Equipe de teste']").first.click()
        banner = pg.locator(".trust-banner")
        banner.wait_for(timeout=10000)
        check(
            "fluxo mudado fora do programa abre protegido, com o motivo",
            "alterado fora do programa" in banner.inner_text(),
            banner.inner_text(),
        )
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- spec 047: duas pessoas (marco 3)

POST = """async ([url, body]) => { const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) }); const j = await r.json(); if (!r.ok) throw new Error(JSON.stringify(j)); return j; }"""
PUT = """async ([url, body]) => { const r = await fetch(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) }); if (!r.ok) throw new Error(await r.text()); return r.json(); }"""
TEAM_FLOW = {"id": "fluxo_time", "name": "Fluxo do time", "edges": [],
             "nodes": [{"id": "n1", "type": "prep.select", "x": 200, "y": 160, "config": {}}]}  # fmt: skip


def open_space_flow(pg: Page, space_name: str, flow_name: str) -> None:
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Abrir da biblioteca").click()
    lib = pg.locator("dialog[open]")
    lib.locator(".team-tabs .segment", has_text=space_name).click()
    lib.locator(".wf-item", has_text=flow_name).locator(".wf-main").click()


def node_x(pg: Page) -> float:
    return float(pg.evaluate("() => window.__S.store.workflow.nodes[0].x"))


def equipe2(pg: Page) -> None:
    folder = Path(tempfile.mkdtemp(prefix="conferir-espaco2-"))
    ctx2 = pg.context.browser.new_context(viewport={"width": 1500, "height": 950})  # type: ignore[union-attr]
    bruno = ctx2.new_page()
    try:
        pg.evaluate(POST, ["/api/equipe/identidade", {"nome": "Ana Souza"}])
        sid = pg.evaluate(
            POST, ["/api/equipe/espacos", {"acao": "criar", "caminho": str(folder), "nome": "Time"}]
        )["id"]
        pg.evaluate(PUT, [f"/api/equipe/espacos/{sid}/fluxos/fluxo_time", TEAM_FLOW])
        ready(bruno, URL_BRUNO)
        bruno.evaluate(POST, ["/api/equipe/identidade", {"nome": "Bruno Lima"}])
        joined = bruno.evaluate(POST, ["/api/equipe/espacos", {"acao": "entrar", "caminho": str(folder)}])
        check("Bruno entra como pedido", joined["papel"] is None and joined["pedido"])
        pg.evaluate(
            POST,
            [
                f"/api/equipe/espacos/{sid}/membros",
                {"acao": "aceitar", "usuario": "bruno", "papel": "editor"},
            ],
        )

        open_space_flow(pg, "Time", "Fluxo do time")
        pg.wait_for_function("() => window.__S.store.workflow?.id === 'fluxo_time'", timeout=10000)
        check("Ana abre para editar (sem faixa)", pg.locator(".readonly-bar").count() == 0)

        bruno.locator(".top-menu", has_text="Arquivo").click()
        bruno.locator(".menu .menu-item", has_text="Abrir da biblioteca").click()
        lib = bruno.locator("dialog[open]")
        lib.locator(".team-tabs .segment", has_text="Time").click()
        item = lib.locator(".wf-item", has_text="Fluxo do time")
        item.wait_for(timeout=10000)
        check(
            "a biblioteca do Bruno mostra que a Ana está editando",
            "Ana Souza" in item.inner_text(),
            item.inner_text(),
        )
        item.locator(".wf-main").click()
        conflict = bruno.locator("dialog[open][aria-label='Este fluxo está sendo editado']")
        conflict.wait_for(timeout=10000)
        check("Bruno é avisado: Ana está editando", "Ana Souza está editando" in conflict.inner_text())
        conflict.locator("button", has_text="Abrir só para ver").click()
        bar = bruno.locator(".readonly-bar")
        bar.wait_for(timeout=10000)
        check("abre só para ver, com a faixa", "Aberto só para ver" in bar.inner_text())
        before = node_x(bruno)
        box = bruno.locator(".node[data-id='n1'] .node-card").bounding_box()
        assert box is not None
        bruno.mouse.move(box["x"] + 40, box["y"] + 20)
        bruno.mouse.down()
        bruno.mouse.move(box["x"] + 240, box["y"] + 120, steps=8)
        bruno.mouse.up()
        check("só para ver: arrastar não move a caixa", node_x(bruno) == before)
        bruno.keyboard.press("Control+s")
        bruno.wait_for_timeout(400)
        check(
            "só para ver: Salvar não grava", "nada para salvar" in bruno.locator(".toast").last.inner_text()
        )

        pg.locator(".wf-tab.active .wf-tab-close").click()  # Ana fecha o fluxo: a marca é solta
        pg.wait_for_timeout(800)
        bar.locator("button", has_text="Editar").click()
        bruno.wait_for_selector(".readonly-bar", state="detached", timeout=10000)
        check("Bruno passa a editar quando fica livre", bruno.locator(".readonly-bar").count() == 0)
        box = bruno.locator(".node[data-id='n1'] .node-card").bounding_box()
        assert box is not None
        bruno.mouse.move(box["x"] + 40, box["y"] + 20)
        bruno.mouse.down()
        bruno.mouse.move(box["x"] + 240, box["y"] + 120, steps=8)
        bruno.mouse.up()
        bruno.keyboard.press("Control+s")
        bruno.wait_for_function("() => !window.__S.isDirty()", timeout=10000)
        saved = json.loads((folder / "fluxo_time.prodata.json").read_text(encoding="utf-8"))
        check(
            "editando, a mudança do Bruno vai para o espaço",
            saved["nodes"][0]["x"] != TEAM_FLOW["nodes"][0]["x"],
        )

        pg.evaluate(
            POST,
            [f"/api/equipe/espacos/{sid}/membros", {"acao": "papel", "usuario": "bruno", "papel": "leitor"}],
        )
        bruno.locator(".wf-tab.active .wf-tab-close").click()
        bruno.wait_for_timeout(500)
        open_space_flow(bruno, "Time", "Fluxo do time")
        bar = bruno.locator(".readonly-bar")
        bar.wait_for(timeout=10000)
        check(
            "Leitor abre só para ver, sem botão Editar",
            "Leitor" in bar.inner_text() and bar.locator("button").count() == 0,
            bar.inner_text(),
        )
    finally:
        ctx2.close()
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- spec 047: duas pessoas (marco 4)

SQL_FLOW = {"id": "fluxo_sql", "name": "Fluxo com SQL", "edges": [],
            "nodes": [{"id": "n1", "type": "prep.select", "x": 200, "y": 160, "config": {}},
                      {"id": "q1", "type": "transform.sql_query", "x": 520, "y": 160,
                       "config": {"sql": "SELECT 1"}}]}  # fmt: skip


def bruno_saves(bruno: Page, sid: str, x: int = 200, sql: str = "SELECT 1") -> None:
    body = json.loads(json.dumps(SQL_FLOW))
    body["nodes"][0]["x"] = x
    body["nodes"][1]["config"]["sql"] = sql
    bruno.evaluate(PUT, [f"/api/equipe/espacos/{sid}/fluxos/fluxo_sql", body])


def equipe3(pg: Page) -> None:
    folder = Path(tempfile.mkdtemp(prefix="conferir-espaco3-"))
    ctx2 = pg.context.browser.new_context(viewport={"width": 1500, "height": 950})  # type: ignore[union-attr]
    bruno = ctx2.new_page()
    try:
        pg.evaluate(POST, ["/api/equipe/identidade", {"nome": "Ana Souza"}])
        sid = pg.evaluate(
            POST, ["/api/equipe/espacos", {"acao": "criar", "caminho": str(folder), "nome": "Time 4"}]
        )["id"]
        pg.evaluate(PUT, [f"/api/equipe/espacos/{sid}/fluxos/fluxo_sql", SQL_FLOW])
        ready(bruno, URL_BRUNO)
        bruno.evaluate(POST, ["/api/equipe/identidade", {"nome": "Bruno Lima"}])
        bruno.evaluate(POST, ["/api/equipe/espacos", {"acao": "entrar", "caminho": str(folder)}])
        pg.evaluate(
            POST,
            [
                f"/api/equipe/espacos/{sid}/membros",
                {"acao": "aceitar", "usuario": "bruno", "papel": "editor"},
            ],
        )

        # Conflito: Bruno salva enquanto a Ana edita (RF-4761)
        open_space_flow(pg, "Time 4", "Fluxo com SQL")
        pg.wait_for_function("() => window.__S.store.workflow?.id === 'fluxo_sql'", timeout=10000)
        bruno_saves(bruno, sid, x=420)
        pg.evaluate("() => window.__S.mutate((wf) => { wf.description = 'da Ana'; })")
        pg.keyboard.press("Control+s")
        dlg = pg.locator("dialog[open][aria-label='Outra pessoa salvou este fluxo']")
        dlg.wait_for(timeout=10000)
        check(
            "salvar por cima do colega avisa e não sobrescreve",
            "Bruno Lima salvou enquanto você editava" in dlg.inner_text()
            and "da Ana" not in (folder / "fluxo_sql.prodata.json").read_text(encoding="utf-8"),
            dlg.inner_text(),
        )
        dlg.locator("button", has_text="Ver as duas").click()
        versions = pg.locator("dialog[open] .ver-list")
        versions.locator(".ver-item").first.wait_for(timeout=10000)
        text = versions.inner_text()
        check(
            "Versões anteriores mostra as duas, com o autor",
            "Bruno Lima" in text and "Ana Souza" in text and "outra pessoa editava" in text,
            text,
        )
        pg.keyboard.press("Escape")
        pg.keyboard.press("Control+s")
        dlg.wait_for(timeout=10000)
        dlg.locator("button", has_text="Abrir a do colega").click()
        pg.wait_for_function("() => window.__S.store.workflow.nodes[0].x === 420", timeout=10000)
        check("Abrir a do colega troca pela versão dele", not pg.evaluate("() => window.__S.isDirty()"))

        # Recarregar: Bruno salva de novo com o fluxo aberto na Ana (RF-4733)
        bruno_saves(bruno, sid, x=640)
        news = pg.locator(".news-bar")
        news.wait_for(timeout=40000)  # a tela confere a cada 30 s
        check(
            "a faixa avisa a versão nova do colega", "Bruno Lima salvou uma versão nova" in news.inner_text()
        )
        news.locator("button", has_text="Recarregar").click()
        pg.wait_for_function("() => window.__S.store.workflow.nodes[0].x === 640", timeout=10000)
        check("Recarregar traz a versão nova", pg.locator(".news-bar").count() == 0)

        # Atualizado por e confiança por diferença (RF-4732, RF-4741, CA-06)
        pg.locator(".wf-tab.active .wf-tab-close").click()
        pg.wait_for_timeout(500)
        bruno_saves(bruno, sid, x=640, sql="SELECT * FROM clientes")
        open_space_flow(pg, "Time 4", "Fluxo com SQL")
        news.wait_for(timeout=10000)
        check(
            "ao abrir: Atualizado por Bruno",
            "Atualizado por Bruno Lima" in news.inner_text(),
            news.inner_text(),
        )
        banner = pg.locator(".trust-banner")
        banner.wait_for(timeout=10000)
        check(
            "mudança sensível: conferir só o que mudou",
            banner.locator(".trust-item").count() == 1
            and "SQL" in banner.inner_text()
            and banner.locator("button", has_text="Conferir e confiar").count() == 1,
            banner.inner_text(),
        )
        banner.locator("button", has_text="Conferir e confiar").click()
        pg.wait_for_selector(".trust-banner", state="detached", timeout=10000)
        check("depois de conferir, o fluxo fica liberado", pg.locator(".trust-banner").count() == 0)
    finally:
        ctx2.close()
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- spec 047: versão oficial e agendamentos (marco 5)


def equipe4(pg: Page) -> None:
    """Publicar como oficial, selo na biblioteca, agendar um fluxo do espaço (sem criar tarefa no Windows) e a lista
    de agendamentos do time."""
    folder = Path(tempfile.mkdtemp(prefix="conferir-espaco4-"))
    try:
        pg.evaluate(POST, ["/api/equipe/identidade", {"nome": "Ana Souza"}])
        sid = pg.evaluate(
            POST, ["/api/equipe/espacos", {"acao": "criar", "caminho": str(folder), "nome": "Time 5"}]
        )["id"]
        pg.evaluate(PUT, [f"/api/equipe/espacos/{sid}/fluxos/fluxo_time", TEAM_FLOW])
        pg.reload()  # a tela conhece o espaço novo e o papel
        ready(pg)
        open_space_flow(pg, "Time 5", "Fluxo do time")
        pg.wait_for_function("() => window.__S.store.workflow?.id === 'fluxo_time'", timeout=10000)
        pg.locator("#topActions .save-arrow").click()
        pg.locator(".menu .menu-item", has_text="Publicar como oficial").click()
        pg.locator(".toast", has_text="versão oficial").first.wait_for(timeout=10000)
        check(
            "Publicar como oficial grava a versão assinada",
            (folder / "_equipe" / "oficiais" / "fluxo_time.prodata.json.sig").is_file(),
        )
        pg.locator(".top-menu", has_text="Arquivo").click()
        pg.locator(".menu .menu-item", has_text="Abrir da biblioteca").click()
        lib = pg.locator("dialog[open]")
        lib.locator(".team-tabs .segment", has_text="Time 5").click()
        item = lib.locator(".wf-item", has_text="Fluxo do time")
        item.locator(".team-chip", has_text="Oficial").wait_for(timeout=10000)
        check("a biblioteca mostra o selo de oficial", "Oficial" in item.inner_text(), item.inner_text())
        pg.keyboard.press("Escape")

        pg.locator(".top-menu", has_text="Arquivo").click()
        pg.locator(".menu .menu-item", has_text="Agendar este fluxo").click()
        dlg = pg.locator("dialog[open]", has_text="Agendar")
        dlg.locator(".sch-sentence").wait_for(timeout=10000)
        pg.wait_for_function(
            "() => !document.querySelector('dialog[open] .sch-sentence').textContent.includes('…')",
            timeout=10000,
        )
        text = dlg.inner_text()
        check(
            "agendar fluxo do espaço explica que roda a versão oficial",
            "versão oficial do espaço" in text,
            text[:300],
        )
        dlg.locator("button", has_text="Cancelar").click()  # nada é criado no Agendador do Windows

        pg.locator(".top-menu", has_text="Arquivo").click()
        pg.locator(".menu .menu-item", has_text="Espaços da equipe").click()
        spaces = pg.locator("dialog[open][aria-label='Espaços da equipe']")
        spaces.locator(".team-space", has_text="Time 5").locator("button", has_text="Agendamentos").click()
        team = pg.locator("dialog[open][aria-label='Agendamentos · Time 5']")
        team.locator(".ver-empty").wait_for(timeout=10000)
        check(
            "Agendamentos do time abre, com a explicação",
            "Nenhum fluxo do espaço está agendado" in team.inner_text() and "assumir" in team.inner_text(),
            team.inner_text(),
        )
        pg.keyboard.press("Escape")
        pg.keyboard.press("Escape")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- spec 048: definições da equipe (marco 2)

FETCH = "async (url) => (await fetch(url)).json()"
META_FLOW = {"id": "fluxo_meta", "name": "Fluxo da meta", "edges": [{"id": "e", "source": "t", "target": "f"}],
             "nodes": [{"id": "t", "type": "io.text_input", "x": 160, "y": 160,
                        "config": {"table": {"columns": ["v"], "rows": [[2]]}}},
                       {"id": "f", "type": "prep.formula", "x": 460, "y": 160, "config": {"formulas": [
                           {"target": "new", "column": "x", "type": "Auto", "expression": "[v] * [#meta]"}]}}]}  # fmt: skip


def equipe5(pg: Page) -> None:
    folder = Path(tempfile.mkdtemp(prefix="conferir-espaco5-"))
    ctx2 = pg.context.browser.new_context(viewport={"width": 1500, "height": 950})  # type: ignore[union-attr]
    bruno = ctx2.new_page()
    try:
        pg.evaluate(POST, ["/api/equipe/identidade", {"nome": "Ana Souza"}])
        sid = pg.evaluate(
            POST, ["/api/equipe/espacos", {"acao": "criar", "caminho": str(folder), "nome": "Time 6"}]
        )["id"]
        pg.evaluate(POST, ["/api/constants", {"constant": {"name": "meta", "type": "number", "value": "50"}}])
        conn = {
            "id": "erp",
            "name": "ERP",
            "kind": "postgres",
            "host": "srv-erp",
            "database": "erp",
            "user": "ana",
        }
        pg.evaluate(PUT, ["/api/connections/erp", {"connection": conn, "password": "senha-da-ana"}])
        pg.reload()
        ready(pg)
        pg.locator("#viewSwitch .segment[data-view=data]").click()
        pg.locator(".dv-list").get_by_text("meta", exact=True).first.click()
        pg.locator(".dv-head-actions button", has_text="Compartilhar com a equipe").click()
        pick = pg.locator("dialog[open]", has_text="Compartilhar com a equipe")
        if pick.count():
            pick.locator(".wf-item", has_text="Time 6").locator(".wf-main").click()
        pg.locator(".toast", has_text="Compartilhada com a equipe").first.wait_for(timeout=10000)
        check(
            "Compartilhar com a equipe leva a constante para o espaço",
            (folder / "_equipe" / "definicoes" / "constantes" / "meta.json").is_file(),
        )
        pg.evaluate(
            POST, [f"/api/equipe/espacos/{sid}/definicoes/compartilhar", {"tipo": "conexoes", "id": "erp"}]
        )
        text = "".join(p.read_text(encoding="utf-8") for p in (folder / "_equipe").rglob("*") if p.is_file())
        check("a senha não vai para a pasta da equipe", "senha-da-ana" not in text)
        pg.evaluate(PUT, [f"/api/equipe/espacos/{sid}/fluxos/fluxo_meta", META_FLOW])

        ready(bruno, URL_BRUNO)
        bruno.evaluate(POST, ["/api/equipe/identidade", {"nome": "Bruno Lima"}])
        bruno.evaluate(POST, ["/api/equipe/espacos", {"acao": "entrar", "caminho": str(folder)}])
        pg.evaluate(
            POST,
            [
                f"/api/equipe/espacos/{sid}/membros",
                {"acao": "aceitar", "usuario": "bruno", "papel": "editor"},
            ],
        )
        bruno.reload()
        ready(bruno, URL_BRUNO)
        bruno.locator("#viewSwitch .segment[data-view=data]").click()
        section = bruno.locator(".team-defs-space", has_text="Da equipe · Time 6")
        section.wait_for(timeout=15000)
        check(
            "a vista Dados do Bruno mostra o que é da equipe",
            "meta" in section.inner_text() and "ERP" in section.inner_text(),
            section.inner_text(),
        )
        check(
            "a conexão pede a senha do Bruno",
            section.locator(".team-def-item", has_text="ERP")
            .locator(".team-chip", has_text="Sua senha")
            .count()
            == 1,
        )
        section.locator(".team-def-item", has_text="ERP").click()
        bruno.locator(".dv-head-actions button", has_text="Digitar a minha senha").click()
        dialog = bruno.locator("dialog[open]", has_text="Sua senha")
        dialog.locator("input[type=password]").fill("senha-do-bruno")
        dialog.locator("button", has_text="Guardar").click()
        bruno.locator(".dv-head-actions button", has_text="Trocar a minha senha").wait_for(timeout=10000)
        check(
            "a senha do Bruno fica no computador dele",
            "senha-do-bruno"
            not in "".join(
                p.read_text(encoding="utf-8") for p in (folder / "_equipe").rglob("*") if p.is_file()
            ),
        )

        open_space_flow(bruno, "Time 6", "Fluxo da meta")
        bruno.wait_for_function(
            "() => window.__S.store.workflow?.id === 'fluxo_meta' && !window.__S.store.running", timeout=20000
        )
        bruno.wait_for_timeout(800)
        rows = bruno.evaluate(FETCH, "/api/results/fluxo_meta/f/out").get("rows", [])
        check(
            "o fluxo do espaço usa a constante da equipe (sem cadastro no Bruno)",
            bool(rows) and rows[0].get("x") == 100,
            rows[:1],
        )

        # Comentários nas caixas (spec 048, marco 3)
        versions_before = len(list((folder / "_equipe" / "versoes").glob("fluxo_meta/*.json")))
        bruno.locator("#viewSwitch .segment[data-view=designer]").click()
        bruno.locator(".node[data-id='f'] .node-card").click(button="right")
        bruno.locator(".menu .menu-item", has_text="Comentar").click()
        panel = bruno.locator(".cm-panel")
        panel.wait_for(timeout=10000)
        panel.locator("textarea").fill("Por que multiplica pela meta?")
        panel.locator("button", has_text="Enviar").click()
        bruno.wait_for_timeout(1500)
        toasts = bruno.locator(".toast").all_inner_texts()
        check("enviar o comentário não dá erro", not any("Não foi possível" in t for t in toasts), toasts)
        bruno.locator(".node[data-id='f'] .node-comments").wait_for(timeout=10000)
        check(
            "comentar põe o selo na caixa",
            bruno.locator(".node[data-id='f'] .node-comments").inner_text().strip() == "1",
        )
        check(
            "comentar não cria versão do fluxo",
            len(list((folder / "_equipe" / "versoes").glob("fluxo_meta/*.json"))) == versions_before,
        )
        pg.locator("#viewSwitch .segment[data-view=designer]").click()
        open_space_flow(pg, "Time 6", "Fluxo da meta")
        conflict = pg.locator("dialog[open][aria-label='Este fluxo está sendo editado']")
        conflict.wait_for(timeout=10000)
        conflict.locator("button", has_text="Abrir só para ver").click()
        chip = pg.locator(".cm-chip")
        chip.wait_for(timeout=15000)
        check("a Ana vê o comentário novo", "1 novo" in chip.inner_text(), chip.inner_text())
        chip.click()
        thread = pg.locator(".cm-panel .cm-thread").first
        thread.wait_for(timeout=10000)
        check(
            "a conversa mostra quem comentou",
            "Bruno Lima" in thread.inner_text() and "meta" in thread.inner_text(),
        )
        thread.locator("button", has_text="Responder").click()
        thread.locator("textarea").fill("É a meta do trimestre, da equipe.")
        thread.locator("button", has_text="Enviar").click()
        pg.locator(".cm-panel .cm-msg.reply").wait_for(timeout=10000)
        pg.locator(".cm-panel .cm-thread").first.locator("button", has_text="Resolver").click()
        pg.locator(".cm-panel .cm-done").wait_for(timeout=10000)
        check("resolvido sai do selo da caixa", pg.locator(".node[data-id='f'] .node-comments").count() == 0)
    except Exception:
        bruno.screenshot(
            path=str(Path(tempfile.gettempdir()) / "conferir-equipe5-bruno.png")
        )  # a outra pessoa
        raise
    finally:
        ctx2.close()
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- spec 048: juntar caixa por caixa (marco 4)


def equipe6(pg: Page) -> None:
    folder = Path(tempfile.mkdtemp(prefix="conferir-espaco6-"))
    ctx2 = pg.context.browser.new_context(viewport={"width": 1500, "height": 950})  # type: ignore[union-attr]
    bruno = ctx2.new_page()
    try:
        pg.evaluate(POST, ["/api/equipe/identidade", {"nome": "Ana Souza"}])
        sid = pg.evaluate(
            POST, ["/api/equipe/espacos", {"acao": "criar", "caminho": str(folder), "nome": "Time 7"}]
        )["id"]
        pg.evaluate(PUT, [f"/api/equipe/espacos/{sid}/fluxos/fluxo_sql", SQL_FLOW])
        ready(bruno, URL_BRUNO)
        bruno.evaluate(POST, ["/api/equipe/identidade", {"nome": "Bruno Lima"}])
        bruno.evaluate(POST, ["/api/equipe/espacos", {"acao": "entrar", "caminho": str(folder)}])
        pg.evaluate(
            POST,
            [
                f"/api/equipe/espacos/{sid}/membros",
                {"acao": "aceitar", "usuario": "bruno", "papel": "editor"},
            ],
        )

        # Caixas diferentes: entra tudo sozinho
        open_space_flow(pg, "Time 7", "Fluxo com SQL")
        pg.wait_for_function(
            "() => window.__S.store.workflow?.id === 'fluxo_sql' && !window.__S.store.running", timeout=20000
        )
        bruno_saves(bruno, sid, sql="SELECT 2")  # Bruno muda a caixa SQL
        pg.evaluate("() => window.__S.mutate((wf) => { wf.nodes[0].label = 'Colunas da Ana'; })")
        pg.keyboard.press("Control+s")
        dlg = pg.locator("dialog[open][aria-label='Outra pessoa salvou este fluxo']")
        dlg.wait_for(timeout=10000)
        dlg.locator("button", has_text="Juntar as duas").click()
        merge = pg.locator("dialog[open]", has=pg.locator(".mg-layout"))
        merge.locator(".mg-summary").wait_for(timeout=10000)
        check(
            "juntar: caixas diferentes entram sozinhas, sem perguntar",
            "2 mudanças juntadas" in merge.inner_text() and merge.locator(".mg-conflict").count() == 0,
            merge.inner_text()[:300],
        )
        merge.locator("button", has_text="Aplicar").click()
        merge.wait_for(
            state="detached", timeout=10000
        )  # o Aplicar terminou (o fluxo já estava com mudanças não salvas)
        pg.wait_for_function(
            "() => window.__S.store.workflow.nodes[1].config.sql === 'SELECT 2'", timeout=10000
        )
        joined = pg.evaluate(
            "() => window.__S.store.workflow.nodes.map((n) => [n.label || '', n.config.sql || ''])"
        )
        check(
            "o resultado tem as duas mudanças",
            ["Colunas da Ana", ""] in joined and ["", "SELECT 2"] in joined,
            joined,
        )
        pg.keyboard.press("Control+s")
        pg.wait_for_function("() => !window.__S.isDirty()", timeout=10000)
        check(
            "depois de juntar, Salvar grava sem novo conflito",
            pg.locator("dialog[open][aria-label='Outra pessoa salvou este fluxo']").count() == 0,
        )

        # A mesma caixa: escolher
        bruno_saves(bruno, sid, sql="SELECT 3")
        pg.evaluate("() => window.__S.mutate((wf) => { wf.nodes[1].config.sql = 'SELECT 4'; })")
        pg.keyboard.press("Control+s")
        dlg.wait_for(timeout=10000)
        dlg.locator("button", has_text="Juntar as duas").click()
        merge.locator(".mg-conflict").first.wait_for(timeout=10000)
        check("a mesma caixa nos dois: a janela pergunta só essa", merge.locator(".mg-conflict").count() == 1)
        merge.locator(".mg-option", has_text="A de Bruno Lima").click()
        merge.locator("button", has_text="Aplicar").click()
        pg.wait_for_function(
            "() => window.__S.store.workflow.nodes[1].config.sql === 'SELECT 3'", timeout=10000
        )
        check("a escolha vale: ficou a do Bruno", True)
        pg.keyboard.press("Control+z")
        check(
            "Desfazer volta ao de antes de juntar",
            pg.evaluate("() => window.__S.store.workflow.nodes[1].config.sql") == "SELECT 4",
        )
    except Exception:
        bruno.screenshot(path=str(Path(tempfile.gettempdir()) / "conferir-equipe6-bruno.png"))
        raise
    finally:
        ctx2.close()
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- spec 048: recomendações de limpeza (marco 5)


def limpeza(pg: Page) -> None:
    new_flow(pg)
    node_id = pg.evaluate("""() => window.__A.addNode('io.text_input', 200, 200, { table: { columns: ['uf', 'valor'],
      rows: [['SP', '10'], ['sp', 'N/D'], ['RJ', '30'], ['MG', '40'], ['RJ', '50']] } }).id""")
    run(pg)
    dot = pg.locator(f".node[data-id='{node_id}'] .node-cleaning")
    dot.wait_for(timeout=15000)
    check("a caixa de entrada ganha o ponto de limpeza", dot.count() == 1)
    dot.click()
    card = pg.locator(".cl-card")
    card.wait_for(timeout=15000)
    text = card.inner_text()
    check(
        "o Perfil mostra as recomendações",
        "parece número" in text and "N/D" in text and "maiúsculas" in text,
        text[:300],
    )
    before = pg.evaluate("() => window.__S.store.workflow.nodes.length")
    card.locator(".cl-item", has_text="parece número").locator("button", has_text="Corrigir").click()
    confirm = pg.locator("dialog[open]", has_text="Inserir")
    confirm.wait_for(timeout=10000)
    check(
        "Corrigir mostra antes o que muda",
        "N/D" in confirm.inner_text() and "→" in confirm.inner_text(),
        confirm.inner_text()[:200],
    )
    confirm.locator("button", has_text="Inserir").click()
    pg.wait_for_function(f"() => window.__S.store.workflow.nodes.length === {before + 1}", timeout=10000)
    added = pg.evaluate("() => window.__S.store.workflow.nodes.at(-1)")
    check(
        "insere o Select com a troca de tipo, ligado depois da caixa",
        added["type"] == "prep.select"
        and added["config"]["fields"][0]["cast"] in ("Int64", "Float64")
        and pg.evaluate(
            f"() => window.__S.store.workflow.edges.some((e) => e.source === '{node_id}' && e.target === '{added['id']}')"
        ),
        added,
    )
    pg.keyboard.press("Control+z")
    check(
        "Desfazer tira a caixa inserida",
        pg.evaluate("() => window.__S.store.workflow.nodes.length") == before,
    )
    dot.click()
    card.wait_for(timeout=15000)
    card.locator(".cl-item", has_text="maiúsculas").locator("button", has_text="Corrigir").click()
    confirm = pg.locator("dialog[open]", has_text="Inserir")
    confirm.wait_for(timeout=10000)
    confirm.locator("button", has_text="Inserir").click()
    pg.wait_for_function(f"() => window.__S.store.workflow.nodes.length === {before + 1}", timeout=10000)
    added = pg.evaluate("() => window.__S.store.workflow.nodes.at(-1)")
    check(
        "Corrigir maiúsculas insere o Data Cleansing configurado",
        added["type"] == "prep.cleanse" and added["config"]["case_mode"] == "upper",
        added,
    )
    pg.keyboard.press("Control+z")
    dot.click()
    card.wait_for(timeout=15000)
    card.locator(".cl-item", has_text="maiúsculas").locator("button", has_text="Ignorar").click()
    ignored = pg.evaluate(f"() => window.__S.store.workflow.ignored_cleaning?.['{node_id}'] || []")
    check("Ignorar fica gravado no fluxo", ignored == ["caixa:uf"], ignored)


# ---------------------------------------------------------------- spec 049: dados públicos do Brasil


def _print(pg: Page, name: str) -> None:
    shot = Path(tempfile.gettempdir()) / f"conferir-catalogo-{name}.png"
    pg.screenshot(path=str(shot))
    print(f"      print: {shot}")


def catalogo(pg: Page) -> None:
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Dados públicos do Brasil").click()
    dlg = pg.locator("dialog.pd-dialog[open]")
    dlg.wait_for(timeout=15000)
    dlg.locator(".pd-card").first.wait_for(timeout=20000)
    menu = dlg.locator(".pd-menu").inner_text()
    check(
        "o menu tem destaques, categorias e portais",
        all(
            t in menu
            for t in ("Destaques", "Economia e juros", "Território", "Empresas (CNPJ)", "ANEEL", "Recife")
        ),
        menu[:300],
    )
    check(
        "os destaques aparecem como cartões com o selo Pronto",
        "Pronto" in dlg.locator(".pd-card").first.inner_text(),
    )
    _print(pg, "abertura")
    dlg.locator(".pd-search input").fill("municipios")
    pg.wait_for_timeout(900)
    first = dlg.locator(".pd-card h3").first.inner_text()
    check("a busca sem acento acha Municípios do Brasil primeiro", first == "Municípios do Brasil", first)
    dlg.locator(".pd-search input").fill("")
    dlg.locator(".pd-menu-item", has_text="Território").click()
    pg.wait_for_timeout(700)
    check(
        "a categoria Território mostra 3 fontes",
        dlg.locator(".pd-card").count() == 3,
        dlg.locator(".pd-card").count(),
    )
    dlg.locator(".pd-card").first.click()
    check("o detalhe abre ao lado", dlg.locator(".pd-detail h2").inner_text() != "")
    star = dlg.locator(".pd-card").first.locator(".pd-star")
    star.click()
    pg.wait_for_timeout(400)
    dlg.locator(".pd-menu-item", has_text="Favoritos").click()
    pg.wait_for_timeout(700)
    check("a estrela leva a fonte para Favoritos", dlg.locator(".pd-card").count() == 1)
    # O catálogo dos órgãos é lido direto da fonte, em segundo plano, ao abrir pela primeira vez (RF-4933).
    for _ in range(240):  # evaluate espera a promessa; wait_for_function trataria a promessa como "pronto"
        if not pg.evaluate(
            "() => fetch('/api/catalogo/atualizar').then((r) => r.json()).then((s) => s.rodando)"
        ):
            break
        pg.wait_for_timeout(1000)
    pg.wait_for_timeout(1500)
    dlg.locator(".pd-menu-item", has_text="ANEEL").click()
    dlg.locator(".pd-card").first.wait_for(timeout=20000)
    check(
        "o portal da ANEEL lista conjuntos com Leitura automática",
        "Leitura automática" in dlg.locator(".pd-card").first.inner_text(),
    )
    _print(pg, "portal")
    # T08: o detalhe de um destaque, com a prévia lida na hora e as colunas explicadas.
    dlg.locator(".pd-menu-item", has_text="Economia e juros").click()
    dlg.locator(".pd-card", has_text="Taxa Selic meta").click()
    detail = dlg.locator(".pd-detail")
    detail.locator(".pd-table tbody tr").first.wait_for(timeout=30000)
    text = detail.inner_text()
    check("o detalhe diz o último dado e a licença", "Último dado" in text and "Licença" in text, text[-400:])
    check("nada de null escrito no detalhe", "null" not in text, text[:200])
    detail.locator(".pd-table").scroll_into_view_if_needed()
    check("a prévia de um destaque já vem lida", detail.locator(".pd-table tbody tr").count() >= 5)
    check(
        "Adicionar não pede prévia num destaque Pronto",
        not detail.locator(".pd-actions .pd-why").count()
        or "Chega" in detail.locator(".pd-actions button").first.get_attribute("title"),
    )
    # T11: a situação do órgão, conferida ao abrir, com Conferir de novo e a barra de 30 dias.
    detail.locator(".pd-health").wait_for(timeout=15000)
    pg.wait_for_function(
        "() => !document.querySelector('.pd-health.is-nao_conferido') || document.querySelector('.pd-offline')",
        timeout=30000,
    )
    health_text = detail.locator(".pd-health").inner_text()
    check(
        "o detalhe diz se o Banco Central está no ar",
        any(t in health_text for t in ("No ar", "Lenta", "Fora do ar")),
        health_text,
    )
    check("a barra tem os 30 dias", detail.locator(".pd-day").count() == 30)
    check("os pontos de situação aparecem no menu", dlg.locator(".pd-menu .pd-dot").count() >= 5)
    detail.locator(".pd-health button", has_text="Conferir de novo").click()
    pg.wait_for_timeout(500)
    detail.locator(".pd-health button", has_text="Conferir de novo").wait_for(timeout=20000)
    check("Conferir de novo atualiza a hora", "conferido agora" in detail.locator(".pd-health").inner_text())
    _print(pg, "detalhe")
    # Um conjunto de portal: escolher o arquivo abre a prévia obrigatória.
    dlg.locator(".pd-menu-item", has_text="CVM").click()
    dlg.locator(".pd-card").first.wait_for(timeout=20000)
    dlg.locator(".pd-card").first.click()
    detail.locator(".pd-files").wait_for(timeout=30000)
    check(
        "Adicionar fica travado até escolher o arquivo",
        "Escolha um arquivo" in detail.locator(".pd-actions").inner_text(),
    )
    detail.locator(".pd-file button", has_text="Usar este").first.click()
    detail.locator(".pd-must .pd-table, .pd-must .pd-note-err").first.wait_for(timeout=120000)
    check(
        "a prévia obrigatória mostra a tabela lida do portal",
        detail.locator(".pd-must .pd-table tbody tr").count() > 0,
        detail.locator(".pd-must").inner_text()[:300],
    )
    _print(pg, "arquivo")
    # T09a: Editar feriados, com um município que não é capital (CA-10).
    dlg.locator(".pd-menu-item", has_text="Calendário").click()
    dlg.locator(".pd-card", has_text="Feriados").first.click()
    detail.locator("button", has_text="Editar feriados").click()
    editor = pg.locator("dialog.hol-dialog[open]")
    editor.locator(".hol-row").first.wait_for(timeout=15000)
    local = editor.locator(".hol-top input").first
    local.fill("3509502")
    local.press("Tab")
    editor.locator(".hol-row", has_text="Revolução Constitucionalista").wait_for(timeout=15000)
    check(
        "Campinas mostra o 9 de julho de São Paulo", editor.locator(".hol-row", has_text="09/07").count() >= 1
    )
    editor.locator("button", has_text="Incluir feriado").click()
    editor.locator(".hol-form input").first.fill("Nossa Senhora da Conceição")
    editor.locator(".hol-rule input.input").fill("08/12")
    editor.locator(".hol-form button", has_text="Incluir").click()
    mine = editor.locator(".hol-row", has_text="Nossa Senhora da Conceição")
    mine.wait_for(timeout=15000)
    check("o feriado incluído aparece como Seu", "Seu" in mine.inner_text(), mine.inner_text())
    check("nada de null escrito no editor", "null" not in editor.inner_text())
    _print(pg, "feriados")
    editor.locator("header button").click()


def caixa_publica(pg: Page) -> None:
    """T12: do catálogo para o fluxo, executar, o cartão do Configurar e Trocar."""
    new_flow(pg)
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Dados públicos do Brasil").click()
    dlg = pg.locator("dialog.pd-dialog[open]")
    dlg.locator(".pd-card").first.wait_for(timeout=20000)
    dlg.locator(".pd-card", has_text="Taxa Selic diária").click()
    detail = dlg.locator(".pd-detail")
    add = detail.locator(".pd-actions button", has_text="Adicionar ao fluxo")
    add.wait_for(timeout=20000)
    pg.wait_for_function(
        "() => { const b = [...document.querySelectorAll('.pd-actions button')].find((x) => x.textContent.includes('Adicionar ao fluxo')); return b && !b.disabled; }",
        timeout=30000,
    )
    add.click()
    pg.wait_for_function(
        "() => window.__S.store.workflow.nodes.some((n) => n.type === 'io.public_data')", timeout=10000
    )
    node = pg.evaluate("() => window.__S.store.workflow.nodes.find((n) => n.type === 'io.public_data')")
    check(
        "a caixa entra no fluxo com a fonte e as escolhas",
        node["config"]["fonte"]["id"] == "bcb.sgs/11"
        and node["config"]["fonte"]["escolhas"]["periodo"]["kind"] == "ultimos_anos",
        node["config"],
    )
    check("o fluxo não guarda endereço nem dados", "http" not in json.dumps(node["config"]))
    run(pg)
    status = pg.evaluate(f"() => window.__S.store.execution?.node_results?.['{node['id']}']?.status")
    check("a caixa executa lendo do Banco Central", status in ("executed", "cached"), status)
    configure(pg, node["id"])
    card = pg.locator(".pd-box")
    card.wait_for(timeout=10000)
    check(
        "o Configurar mostra a fonte em palavras",
        "Taxa Selic diária" in card.inner_text() and "últimos 5 anos" in card.inner_text(),
        card.inner_text(),
    )
    _print(pg, "caixa")
    card.locator("button", has_text="Trocar").click()
    dlg.wait_for(timeout=10000)
    dlg.locator(".pd-detail h2").wait_for(timeout=20000)
    check(
        "Trocar abre o catálogo na mesma fonte",
        "Taxa Selic diária" in dlg.locator(".pd-detail h2").inner_text(),
    )
    check(
        "o botão diz Usar nesta caixa",
        dlg.locator(".pd-actions button", has_text="Usar nesta caixa").count() == 1,
    )
    dlg.locator("header button").first.click()


def pasta_publica(pg: Page) -> None:
    """T13: À vista Dados, a pasta Dados públicos, Usar no fluxo e o aviso Dados novos (na vista e na caixa)."""
    new_flow(pg)
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Dados públicos do Brasil").click()
    dlg = pg.locator("dialog.pd-dialog[open]")
    dlg.locator(".pd-card").first.wait_for(timeout=20000)
    dlg.locator(".pd-card", has_text="Taxa Selic diária").click()
    pg.wait_for_function(
        "() => { const b = [...document.querySelectorAll('.pd-actions button')].find((x) => x.textContent.includes('À vista Dados')); return b && !b.disabled; }",
        timeout=30000,
    )
    dlg.locator(".pd-actions button", has_text="À vista Dados").click()
    folder = pg.locator(".pd-saved")
    folder.wait_for(timeout=10000)
    check(
        "a pasta Dados públicos aparece na vista Dados",
        "Taxa Selic diária" in folder.inner_text(),
        folder.inner_text(),
    )
    head = pg.locator(".dv-detail .dv-head")
    head.wait_for(timeout=10000)
    check("o detalhe abre na fonte guardada", "Taxa Selic diária" in head.inner_text() and "Ainda não usada" in head.inner_text(),
          head.inner_text())  # fmt: skip
    facts = pg.locator(".pd-saved-facts").inner_text()
    # Ainda não lida, ou a data da leitura quando outra conferência já leu a mesma consulta neste servidor.
    read = "ainda não lida" in facts or bool(
        re.search(r"Última leitura neste computador\s+\d{2}/\d{2}/\d{4}", facts)
    )
    check("o detalhe diz as escolhas e a última leitura", "últimos 5 anos" in facts and read, facts)
    _print(pg, "pasta")
    head.locator("button", has_text="Usar no fluxo").click()
    pg.wait_for_function(
        "() => window.__S.store.view === 'designer' && window.__S.store.workflow.nodes.some((n) => n.type === 'io.public_data')",
        timeout=10000,
    )
    node_id = pg.evaluate("() => window.__S.store.workflow.nodes.find((n) => n.type === 'io.public_data').id")
    run(pg)
    check(
        "sem novidade, a caixa não tem o aviso",
        pg.locator(f".node[data-id='{node_id}'] .node-news").count() == 0,
    )
    # O órgão "publica" dados mais novos que a leitura (o que a conferência do catálogo gravaria).
    tomorrow = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400))
    (DATA / "catalogo" / "novidades.json").write_text(json.dumps({"bcb.sgs/11": {
        "atualizado": tomorrow, "rotulo": "último dado em", "conferido_em": time.strftime("%Y-%m-%dT%H:%M:%S")}}), encoding="utf-8")  # fmt: skip
    pg.evaluate("() => import('/static/js/public_news.js').then((m) => m.refreshNodeNews())")
    badge = pg.locator(f".node[data-id='{node_id}'] .node-news")
    badge.wait_for(timeout=10000)
    check("a caixa ganha o aviso Dados novos", "Dados novos" in badge.inner_text() and "a última leitura vai até" in (badge.get_attribute("title") or ""),
          badge.get_attribute("title"))  # fmt: skip
    _print(pg, "dados-novos-caixa")
    save_named(pg, "Selic com aviso")
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    item = pg.locator(".pd-saved .team-def-item", has_text="Taxa Selic diária")
    item.locator(".pd-news-chip").wait_for(timeout=10000)
    item.click()
    note = pg.locator(".pd-news-note")
    note.wait_for(timeout=10000)
    check(
        "a vista Dados mostra o aviso e o que muda",
        "próxima execução" in note.inner_text(),
        note.inner_text(),
    )
    pg.wait_for_function(
        "() => document.querySelector('.dv-detail .dv-head')?.textContent.includes('Usada em 1 fluxo')",
        timeout=10000,
    )
    check("o detalhe mostra onde é usada", pg.locator(".dv-detail .dv-lanes").count() == 1)
    # A conferência que começou ao abrir o catálogo leva alguns segundos; a pasta se atualiza quando ela termina.
    with contextlib.suppress(Exception):  # se não chegar, a conferência abaixo diz o que apareceu
        pg.wait_for_function(
            "() => /No ar|Lenta/.test(document.querySelector('.dv-detail .pd-saved-health')?.textContent || '')",
            timeout=30000,
        )
    health = pg.locator(".dv-detail .pd-saved-health").inner_text()
    check(
        "o detalhe mostra a situação do órgão, conferida ao abrir o catálogo",
        health in ("No ar", "Lenta"),
        health,
    )
    _print(pg, "dados-novos-vista")
    pg.locator(".dv-detail .dv-head button", has_text="Tirar da vista Dados").click()
    confirm = pg.locator("dialog[open]")
    check(
        "tirar avisa que o fluxo continua funcionando",
        "continuam funcionando" in confirm.inner_text(),
        confirm.inner_text(),
    )
    confirm.locator("button", has_text="Tirar da vista Dados").click()
    pg.wait_for_function("() => !document.querySelector('.pd-saved')", timeout=10000)
    check("a pasta some quando fica vazia", pg.locator(".pd-saved").count() == 0)


def _public_box(source_id: str) -> dict[str, Any]:
    from prodata.catalog import curated, hosts

    s = curated.get(source_id)
    assert s is not None
    return {"fonte": {"id": s.id, "nome": s.nome, "orgao": hosts.SERVICES[s.servico].agency, "citacao": s.citacao,
                      "licenca": s.licenca, "escolhas": {"periodo": {"kind": "ultimos_anos", "anos": 1}}}}  # fmt: skip


def citacao(pg: Page) -> None:
    """T14 (CA-07): dicionário no Perfil e na dica da coluna; citação de Selic e IPCA no dashboard e no HTML."""
    new_flow(pg)
    ids = pg.evaluate(
        """([selic, ipca]) => {
          const a = window.__A.addNode('io.public_data', 100, 100, { ...selic, __label: selic.fonte.nome }).id; const b = window.__A.addNode('io.public_data', 100, 260, { ...ipca, __label: ipca.fonte.nome }).id;
          const ka = window.__A.addNode('bi.kpi_card', 400, 100, { title: 'Dias de Selic', metric: 'count' }).id;
          const kb = window.__A.addNode('bi.kpi_card', 400, 260, { title: 'Meses de IPCA', metric: 'count' }).id;
          window.__A.connect(a, 'out', ka, 'in'); window.__A.connect(b, 'out', kb, 'in'); return [a, b]; }""",
        [_public_box("bcb.sgs/11"), _public_box("ibge.agregado/1737")],
    )
    run(pg)
    statuses = pg.evaluate("ids => ids.map((id) => window.__S.store.execution.node_results[id]?.status)", ids)
    check("as duas fontes executam", all(s in ("executed", "cached") for s in statuses), statuses)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", ids[0])
    pg.locator("#results .tab[data-tab=profile]").click()
    source = pg.locator(".profile-source")
    source.wait_for(timeout=10000)
    check("o Perfil mostra a fonte e como citar", "Como citar" in source.inner_text() and "SGS 11" in source.inner_text(),
          source.inner_text())  # fmt: skip
    meanings = pg.locator(".profile-meaning").all_inner_texts()
    check("cada coluna da fonte tem o significado no Perfil", len(meanings) == 2 and all(meanings), meanings)
    _print(pg, "perfil")
    pg.locator("#results .tab[data-tab=data]").click()
    th = pg.locator("th.sortable", has_text="valor").first
    th.wait_for(timeout=10000)
    check("a dica do cabeçalho explica a coluna", "Taxa" in (th.get_attribute("title") or "") or "%" in (th.get_attribute("title") or ""),
          th.get_attribute("title"))  # fmt: skip
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    cite = pg.locator(".dash-citation")
    cite.wait_for(timeout=20000)
    text = cite.inner_text()
    check(
        "o dashboard cita as duas fontes com a data",
        "SGS 11" in text and "IBGE" in text and "Lidos em" in text,
        text,
    )
    check("a licença que pede atribuição vem escrita", "ODbL" in text, text)
    pg.wait_for_timeout(700)  # a troca de vista desliza: o print sai com a página parada
    cite.scroll_into_view_if_needed()
    _print(pg, "dashboard")
    cite.locator("button", has_text="Ocultar").click()
    pg.locator(".dash-citation-off").wait_for(timeout=5000)
    check(
        "dá para ocultar a citação",
        pg.evaluate("() => window.__S.store.workflow.dashboard.cite_sources") is False,
    )
    pg.locator(".dash-citation-off button", has_text="Mostrar").click()
    pg.locator(".dash-citation:not(.dash-citation-off)").wait_for(timeout=5000)
    pg.locator(".dash-download").click()
    pg.locator(".dash-export-menu button", has_text="Baixar HTML").click()
    dlg = pg.locator("dialog[open]")
    dlg.wait_for(timeout=10000)
    with pg.expect_download(timeout=30000) as info:
        dlg.locator("button", has_text="Salvar HTML").click()
    html_path = Path(tempfile.gettempdir()) / "conferir-citacao.html"
    info.value.save_as(str(html_path))
    viewer = pg.context.new_page()
    viewer.goto(html_path.as_uri())
    footer = viewer.locator(".dash-citation")
    footer.wait_for(timeout=10000)
    check(
        "o HTML exportado traz a citação",
        "SGS 11" in footer.inner_text() and "Lidos em" in footer.inner_text(),
        footer.inner_text(),
    )
    check("no HTML, sem o botão Ocultar", footer.locator("button").count() == 0)
    viewer.screenshot(path=str(Path(tempfile.gettempdir()) / "conferir-catalogo-html.png"), full_page=True)
    viewer.close()
    pg.locator(".dash-download").click()
    with pg.expect_download(timeout=60000) as image:
        pg.locator(".dash-export-menu button", has_text="Baixar imagem").click()
    png = Path(tempfile.gettempdir()) / "conferir-catalogo-imagem.png"
    image.value.save_as(str(png))
    check("a imagem do dashboard foi gerada", png.stat().st_size > 10000, png.stat().st_size)
    print(f"      print: {png}")


def cnpj(pg: Page) -> None:
    """T17: Baixar o CNPJ (só as tabelas pequenas, de verdade), a faixa na vista Dados, o filtro na leitura, a
    pergunta de memória e o Baixar aqui do colega."""
    target = DATA.parent / "cnpj-escolhida"
    target.mkdir(exist_ok=True)
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Dados públicos do Brasil").click()
    dlg = pg.locator("dialog.pd-dialog[open]")
    dlg.locator(".pd-card").first.wait_for(timeout=20000)
    dlg.locator(".pd-search input").fill("cnpj")
    dlg.locator(".pd-card", has_text="Cadastro de empresas").first.click()
    dlg.locator(".pd-actions button", has_text="Baixar").click()
    box = pg.locator("dialog[open]", has=pg.locator(".cnpj-dialog"))
    box.locator(".cnpj-group").first.wait_for(timeout=30000)
    text = box.inner_text()
    check("o diálogo mostra o mês, as partes e o tamanho",
          "Estabelecimentos" in text and "GB" in text and "mais recente" in text, text[:300])  # fmt: skip
    for name in ("Empresas", "Estabelecimentos"):
        item = box.locator(".cnpj-group", has_text=name).first
        if item.locator("input").is_checked():
            item.locator("input").uncheck()
    box.locator("button", has_text="Escolher pasta").click()
    ask = pg.locator("dialog[open]", has_text="Onde salvar o CNPJ")
    ask.locator("input").fill(str(target))
    ask.locator("button", has_text="OK").click()
    box.locator(".cnpj-disk").wait_for(timeout=20000)
    check("confere o espaço livre na pasta escolhida", "livres" in box.locator(".cnpj-plan").inner_text())
    _print(pg, "cnpj-baixar")
    box.get_by_role("button", name="Baixar", exact=True).click()
    dlg.locator("header button").first.click()
    job = pg.locator(".cnpj-job").first
    job.wait_for(timeout=20000)
    pg.wait_for_function(
        "() => document.querySelector('.cnpj-job')?.classList.contains('is-concluido')", timeout=120000
    )
    check("a faixa da vista Dados mostra o download pronto", "Pronto" in job.inner_text(), job.inner_text())
    pg.wait_for_function(
        "() => (document.querySelector('.dv-list')?.textContent || '').includes('CNAE')", timeout=20000
    )
    check("as fontes prontas aparecem na lista", True)
    _print(pg, "cnpj-pronto")
    month = sorted(p.name for p in target.iterdir())[0].removeprefix("CNPJ-")
    dest = target / f"CNPJ-{month}"
    check(
        "só a subpasta CNPJ-AAAA-MM, com nomes fixos",
        (dest / "cnaes.csv").is_file() and not list(dest.glob("*.zip")),
    )
    # Estabelecimentos de mentira (o de verdade tem 5 GB), para o filtro na leitura no editor da fonte
    names = ("cnpj_basico;cnpj_ordem;cnpj_dv;identificador_matriz_filial;nome_fantasia;situacao_cadastral;"
             "data_situacao_cadastral;motivo_situacao_cadastral;nome_cidade_exterior;pais;data_inicio_atividade;"
             "cnae_fiscal_principal;cnae_fiscal_secundaria;tipo_logradouro;logradouro;numero;complemento;bairro;cep;uf;"
             "municipio;ddd_1;telefone_1;ddd_2;telefone_2;ddd_fax;fax;correio_eletronico;situacao_especial;"
             "data_situacao_especial")  # fmt: skip

    def row(basic: str, order: str, dv: str, uf: str, cnae: str) -> str:
        fields = [basic, order, dv, "1", "LOJA", "02", "20050101", "00", "", "", "19990315", cnae, "", "RUA", "A", "1", "",
                  "C", "01001000", uf, "7107"] + [""] * 9  # fmt: skip
        return ";".join(f'"{f}"' for f in fields)

    lines = [names, row("00000000", "0001", "91", "DF", "6422100"), row("12345678", "0001", "95", "SP", "1091101"),
             row("12345678", "0002", "76", "RJ", "1091101")]  # fmt: skip
    (dest / "estabelecimentos_0.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    created = pg.evaluate(
        """(folder) => fetch('/api/folders', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: 'CNPJ teste · Estabelecimentos', folder, pattern: 'estabelecimentos_*.csv',
            file_column: '', format: 'csv', delimiter: ';', encoding: 'utf-8', has_header: true,
            layout: 'receita.cnpj/estabelecimentos' }) }).then((r) => r.json())""",
        str(dest),
    )
    pg.evaluate("() => import('/static/js/folder_sources.js').then((m) => m.refreshFolderSources())")
    pg.locator(".dv-list").get_by_text("CNPJ teste · Estabelecimentos").first.click()
    pg.locator(".dv-detail .dv-tab", has_text="Cadastro").first.click()
    section = pg.locator(".cf-section")
    section.wait_for(timeout=10000)
    section.locator(".cf-uf", has_text="SP").click()
    section.locator("textarea").fill("00.000.000/0001-91\n191\n12.345.678\nnão é cnpj")
    section.locator("button", has_text="Conferir e incluir").click()
    pg.wait_for_function("() => document.querySelectorAll('.cf-chip').length >= 2", timeout=10000)
    result = section.locator(".cf-result").inner_text()
    check("o CNPJ colado é convertido e o inválido fica marcado",
          "00.000.000/0001-91" in result and "empresa inteira" in result and "não é um CNPJ válido" in result, result)  # fmt: skip
    section.locator(".cf-uf", has_text="SP").click()  # tira SP: fica só o CNPJ
    pg.wait_for_timeout(1500)
    _print(pg, "cnpj-filtro")
    pg.locator(".dv-editor-actions button", has_text="Salvar").first.click()
    saved: dict[str, Any] = {}
    for _ in range(50):  # espera o salvamento (até 15 s): um tempo fixo às vezes lia antes de gravar
        saved = pg.evaluate(
            "(id) => fetch('/api/folders').then((r) => r.json()).then((l) => l.find((s) => s.id === id))",
            created["id"],
        )
        if saved.get("layout_filter", {}).get("cnpj"):
            break
        pg.wait_for_timeout(300)
    check("o filtro salvo guarda os CNPJs no formato da Receita",
          sorted(saved["layout_filter"].get("cnpj", [])) == ["00000000000191", "12345678"], saved["layout_filter"])  # fmt: skip
    # a pergunta de memória (o freio de verdade é testado no motor; aqui, a tela)
    pg.evaluate(
        """() => import('/static/js/memory_ask.js').then((m) => { window.__mem = null; m.askMemory({ node_results: { x: {
          status: 'error', error: 'Esta leitura deve ocupar cerca de 6,0 GB, mais de 1/4 da memória deste computador (16,0 GB).',
          extra: { pergunta_memoria: { estimado: 6 * 1024 ** 3, memoria: 16 * 1024 ** 3, limite: 4 * 1024 ** 3,
            titulo: 'Esta leitura passa de 1/4 da memória',
            dica: 'Com um filtro na fonte (UF, município, CNAE, situação ou CNPJ), o programa lê os arquivos aos poucos e guarda só as linhas que passam.' }
          } } } }).then((ids) => { window.__mem = ids; }); })"""
    )
    mem = pg.locator("dialog[open]", has=pg.locator(".mem-bar"))
    mem.wait_for(timeout=5000)
    check(
        "a pergunta do CNPJ mantém o título e a dica do filtro (spec 053, RF-5304)",
        "passa de 1/4 da memória" in mem.inner_text() and "UF, município" in mem.inner_text(),
        mem.inner_text(),
    )
    check("a pergunta de memória mostra a barra e os dois botões (o CNPJ não lê em partes: sem o grande volume)",
          mem.locator("button", has_text="Parar").count() == 1
          and mem.locator("button", has_text="Continuar assim mesmo").count() == 1
          and mem.locator("button", has_text="grande volume").count() == 0)  # fmt: skip
    _print(pg, "cnpj-memoria")
    mem.locator("button", has_text="Continuar assim mesmo").click()
    pg.wait_for_function("() => window.__mem !== null", timeout=5000)
    check("Continuar libera a caixa", pg.evaluate("() => window.__mem") == {"allowed": ["x"], "mode": None})
    # o colega: o fluxo usa o CNPJ de um mês que não está aqui
    new_flow(pg)
    pg.evaluate(
        "() => window.__A.addNode('io.input_data', 200, 200, { dataset: 'folder:cnpj_2024_01_estabelecimentos' })"
    )
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    missing = pg.locator(".pt-item", has_text="cnpj_2024_01_estabelecimentos")
    missing.wait_for(timeout=10000)
    here = missing.locator("button", has_text="Baixar os dados do CNPJ aqui")
    check("o colega vê Baixar os dados do CNPJ aqui", here.count() == 1)
    here.click()
    box = pg.locator("dialog[open]", has=pg.locator(".cnpj-dialog"))
    pg.wait_for_function(
        "() => { const t = document.querySelector('.cnpj-dialog')?.textContent || ''; return t.includes('Mês') || t.includes('não tem mais'); }",
        timeout=30000,
    )
    text = box.inner_text()
    if "não tem mais o mês" in text:
        check("mês que a Receita apagou: o motivo em palavras", "o mais recente é" in text, text[:200])
    else:
        marked = box.locator(".cnpj-group", has_text="Estabelecimentos").first.locator("input")
        check(
            "abre no mês do fluxo, com Estabelecimentos marcado",
            "2024-01" in text and marked.is_checked(),
            text[:200],
        )
    box.locator("button", has_text="Cancelar").first.click()


def receitas(pg: Page) -> None:
    """T18: Corrigir pelo IPCA e Converter pela PTAX pelo menu da coluna, com o IBGE e o Banco Central de verdade."""
    new_flow(pg)
    node_id = pg.evaluate("""() => window.__A.addNode('io.text_input', 100, 200, { table: { columns: ['data', 'valor'],
      rows: [['2025-01-15', '100'], ['2025-06-14', '250'], ['2025-09-20', '80']] } }).id""")
    run(pg)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node_id)
    pg.locator("#results .tab[data-tab=data]").click()

    def menu(label: str) -> None:
        pg.locator("th.sortable", has_text="valor").first.click(button="right")
        pg.locator(".menu .menu-item", has_text=label).click()

    menu("Corrigir valores pelo IPCA")
    dlg = pg.locator("dialog[open]", has=pg.locator(".rc-dialog"))
    dlg.wait_for(timeout=5000)
    check("o diálogo mostra o esquema da receita", "Junta pelo mês" in dlg.inner_text())
    _print(pg, "receita-ipca")
    dlg.locator("button", has_text="Inserir no fluxo").click()
    pg.wait_for_function(
        "() => window.__S.store.workflow.containers.some((c) => c.title.includes('IPCA'))", timeout=5000
    )
    check("as caixas entram numa etapa nomeada", True)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node_id)
    menu("Converter para dólar pela PTAX")
    dlg = pg.locator("dialog[open]", has=pg.locator(".rc-dialog"))
    dlg.locator("button", has_text="Inserir no fluxo").click()
    pg.wait_for_function("() => window.__S.store.workflow.containers.length >= 2", timeout=5000)
    run(pg)
    errors = pg.evaluate(
        "() => Object.entries(window.__S.store.execution.node_results).filter(([, r]) => r.status === 'error').map(([k, r]) => k + ': ' + r.error)"
    )
    check("as duas receitas executam com as fontes de verdade", not errors, errors)
    last = pg.evaluate("""() => { const wf = window.__S.store.workflow; const used = new Set(wf.edges.map((e) => e.source));
      return wf.nodes.find((n) => n.type === 'prep.formula' && !used.has(n.id)).id; }""")
    rows = pg.evaluate(
        f"() => fetch('/api/results/' + window.__S.store.workflow.id + '/{last}/out').then((r) => r.json()).then((d) => d.rows)"
    )
    check("o fim da corrente tem o valor em dólar e o valor corrigido",
          all(r.get("valor_usd") and r.get("valor_corrigido") for r in rows), rows[:1])  # fmt: skip
    joins = pg.evaluate("""() => { const wf = window.__S.store.workflow; const res = window.__S.store.execution.node_results;
      return wf.nodes.filter((n) => n.type === 'transform.join' && n.config.match === 'previous').map((n) => (res[n.id]?.extra?.warnings || []).join(' ')); }""")
    check(
        "a PTAX avisa quantas datas usaram o dia útil anterior",
        any("data anterior" in w for w in joins),
        joins,
    )
    pg.evaluate("() => window.__CV.fitView?.()")
    pg.wait_for_timeout(500)
    _print(pg, "receitas-canvas")
    overlap = pg.evaluate("""() => { const wf = window.__S.store.workflow; const [a, b] = wf.containers;
      const inside = (c, n) => n.x >= c.x && n.x <= c.x + c.width && n.y >= c.y && n.y <= c.y + c.height;
      return wf.nodes.filter((n) => inside(a, n) && inside(b, n)).map((n) => n.label); }""")
    check("as etapas das duas receitas não se sobrepõem", not overlap, overlap)
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check(
        "um Desfazer tira a última receita inteira",
        pg.evaluate("() => window.__S.store.workflow.containers.length") == 1,
    )


def municipios(pg: Page) -> None:
    """T19: Juntar com municípios do IBGE pelo menu da coluna, com a conferência antes, e a lista real do IBGE."""
    new_flow(pg)
    node_id = pg.evaluate("""() => window.__A.addNode('io.text_input', 100, 200, { table: { columns: ['cidade', 'vendas'],
      rows: [['Sao Paulo/SP', '10'], ['355030', '5'], ['3509502', '7'], ['SANTA BARBARA D\\'OESTE - SP', '3'],
             ['Bom Jesus', '2'], ['Cidade Inventada', '1']] } }).id""")
    run(pg)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node_id)
    pg.locator("#results .tab[data-tab=data]").click()
    pg.locator("th.sortable", has_text="cidade").first.click(button="right")
    pg.locator(".menu .menu-item", has_text="Juntar com municípios do IBGE").click()
    dlg = pg.locator("dialog[open]", has=pg.locator(".rc-dialog"))
    dlg.locator(".rc-match").wait_for(timeout=60000)
    text = dlg.inner_text()
    check("a conferência conta antes de inserir", "4 de 6 linhas casam" in text, text[:300])
    check(
        "lista o que não casa, com o motivo",
        "Bom Jesus" in text and "mais de um estado" in text and "Cidade Inventada" in text,
        text[-400:],
    )
    _print(pg, "municipios")
    dlg.locator("button", has_text="Inserir no fluxo").click()
    pg.wait_for_function(
        "() => window.__S.store.workflow.containers.some((c) => c.title.includes('municípios'))", timeout=5000
    )
    run(pg)
    last = pg.evaluate(
        "() => window.__S.store.workflow.nodes.find((n) => n.type === 'transform.sql_query').id"
    )
    rows = pg.evaluate(
        f"() => fetch('/api/results/' + window.__S.store.workflow.id + '/{last}/out').then((r) => r.json()).then((d) => d.rows)"
    )
    codes = [r.get("ibge_municipio_codigo") for r in rows]
    check(
        "o fluxo dá o mesmo que a conferência",
        codes[:4] == ["3550308", "3550308", "3509502", "3545803"] and codes[4:] == [None, None],
        codes,
    )


def ajustes(pg: Page) -> None:
    """Ajustes da 0.9.6 pedidos antes da T20: Organizar com seleção, ELSEIF, Comece por aqui, ponto de limpeza,
    abas do painel Formato numa linha só e curinga no rótulo do PDF."""
    # 1) Organizar com um visual selecionado: a escolha aparece e o padrão é arrumar todos
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.wait_for_timeout(1200)
    pg.locator(".dash-actions button", has_text="Editar layout").click()
    pg.wait_for_timeout(600)
    pg.locator(".dash-page .dash-item").nth(3).click()
    pg.locator(".dash-actions button", has_text="Organizar").click()
    dlg = pg.locator("dialog[open]", has=pg.locator(".organize-grid"))
    dlg.locator(".organize-option").first.wait_for(timeout=15000)
    scope = dlg.locator(".organize-scope")
    check(
        "com seleção, a galeria pergunta todos ou só os selecionados",
        scope.count() == 1 and "Todos os visuais" in scope.inner_text(),
    )
    check(
        "um só selecionado: o padrão é arrumar todos",
        "on" in (scope.locator(".seg-btn").first.get_attribute("class") or ""),
    )
    thumbs = dlg.locator(".organize-thumb").evaluate_all("(els) => new Set(els.map((e) => e.innerHTML)).size")
    check("os seis layouts saem diferentes", thumbs >= 4, thumbs)
    _print(pg, "ajuste-organizar")
    dlg.locator("header button").first.click()
    # 5) abas do painel Formato numa linha só, mesmo num monitor menor
    pg.set_viewport_size({"width": 1100, "height": 800})
    pg.wait_for_timeout(600)
    pg.locator(".dash-page .dash-item").nth(3).click()
    pg.locator(".format-tab").first.wait_for(timeout=5000)
    pg.locator(".format-tab").last.click()
    tops = pg.locator(".format-tab").evaluate_all(
        "(els) => [...new Set(els.map((e) => Math.round(e.getBoundingClientRect().top)))]"
    )
    heights = pg.locator(".format-tab").evaluate_all(
        "(els) => [...new Set(els.map((e) => Math.round(e.getBoundingClientRect().height)))]"
    )
    check(
        "as abas do Formato ficam numa linha só, todas da mesma altura",
        len(tops) == 1 and len(heights) == 1,
        (tops, heights),
    )
    _print(pg, "ajuste-abas")
    pg.set_viewport_size({"width": 1500, "height": 950})
    pg.locator(".dash-actions button", has_text="Concluir").click()
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    # 2) ELSEIF na barra da fórmula
    new_flow(pg)
    node_id = pg.evaluate("""() => window.__A.addNode('io.text_input', 100, 200, { table: { columns: ['uf', 'v'],
      rows: [['SP', '1'], ['sp', '2'], ['RJ', '3'], ['MG', '4']] } }).id""")
    formula, after = pg.evaluate(
        """(src) => { const f = window.__A.addNode('prep.formula', 360, 200, { formulas: [{ target: 'new', column: 'rotulo',
      type: 'String', expression: 'IIF([uf] = "RJ", "alto", "Alto")' }] }).id; window.__A.connect(src, 'out', f, 'in');
      const s = window.__A.addNode('prep.sort', 620, 200, {}).id; window.__A.connect(f, 'out', s, 'in'); return [f, s]; }""",
        node_id,
    )
    configure(pg, formula)
    pg.locator("#leftPanel textarea").first.click()  # a barra de operadores aparece com a expressão em foco
    pg.locator(".fx-chip", has_text="ELSEIF").first.wait_for(timeout=5000)
    tip = pg.locator(".fx-chip", has_text="IF…ENDIF").first.get_attribute("title") or ""
    check("a dica do IF mostra o ELSEIF", "ELSEIF" in tip, tip)
    # 4) o ponto de limpeza na caixa onde o problema surge (a fórmula cria "Alto" e "alto" numa coluna nova)
    run(pg)
    pg.wait_for_function(
        f"() => document.querySelector(\".node[data-id='{formula}'] .node-cleaning\")", timeout=20000
    )
    check("a caixa do meio que cria um problema ganha o ponto", True)
    check(
        "a entrada também tem o dela", pg.locator(f".node[data-id='{node_id}'] .node-cleaning").count() == 1
    )
    check(
        "a caixa seguinte, que só herda os problemas, não repete o ponto",
        pg.locator(f".node[data-id='{after}'] .node-cleaning").count() == 0,
    )
    _print(pg, "ajuste-limpeza")
    # 6) curinga no rótulo do PDF
    got = pg.evaluate(
        "() => import('/static/js/pdf_format.js').then((m) => m.generalizeLabel('a julho de 2026, a arrecadação alcançou'))"
    )
    check(
        "o rótulo marcado no PDF já vira curinga",
        got["label"] == "a [mês] de [ano] a arrecadação alcançou" and len(got["changed"]) == 2,
        got,
    )
    # 3) Comece por aqui com todas as origens
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.evaluate(
        "() => import('/static/js/data_view.js').then((m) => { m.openInData(null); m.renderDataView(); })"
    )
    welcome = pg.locator(".dv-welcome")
    welcome.wait_for(timeout=5000)
    text = welcome.inner_text()
    check("Comece por aqui mostra todas as origens",
          all(t in text for t in ("Arquivo ou pasta", "Dados públicos do Brasil", "Banco de dados", "API", "PDF", "Jira")), text[:300])  # fmt: skip
    pg.wait_for_timeout(700)  # a troca de vista desliza: o print sai com a tela parada
    _print(pg, "ajuste-comece")


# ---------------------------------------------------------------- 0.9.6: um visual sozinho na imagem


def visual_isolado(pg: Page) -> None:
    """A imagem de um visual sozinho: moldura única com o rótulo no rodapé, em todos os níveis, e o PNG baixado."""
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.locator(".dash-item").first.wait_for(timeout=20000)
    pg.wait_for_timeout(800)
    names = {
        "publico": "Público",
        "interno": "Interno",
        "confidencial": "Confidencial",
        "restrito": "Restrito",
    }
    for level, name in names.items():
        got = pg.evaluate(
            """async (level) => {
              window.__S.mutate((wf) => { wf.dashboard.confidentiality = level; });
              const P = await import('/static/js/dash_png.js'); const st = await import('/static/js/dash_state.js');
              const item = st.dash().items.find((i) => i.kind === 'visual' && st.page.shownWidgets()[i.node_id]);
              const el = P.soloVisual(item, st.page.shownWidgets()[item.node_id]);
              return { text: el.querySelector('.dash-solo-label')?.textContent || '', dot: el.querySelector('.dash-solo-dot')?.className || '',
                       frames: el.querySelectorAll('.dash-solo-frame').length, top: el.querySelectorAll('.label-bar').length }; }""",
            level,
        )
        check(f"visual sozinho, {name}: o rodapé traz a classificação e o ponto na cor do nível",
              f"Classificação: {name}" in got["text"] and f"label-{level}" in got["dot"] and got["frames"] == 1 and got["top"] == 0, got)  # fmt: skip
    pg.evaluate("() => window.__S.mutate((wf) => { wf.dashboard.confidentiality = 'interno'; })")
    button = pg.locator('.dash-item button[title*="(PNG)"]').first
    with pg.expect_download(timeout=30000) as info:
        button.click()
    path = Path(tempfile.gettempdir()) / "conferir-visual-isolado.png"
    info.value.save_as(str(path))
    head = path.read_bytes()[:8]
    check(
        "o PNG do visual sozinho é baixado",
        head[1:4] == b"PNG" and path.stat().st_size > 5000,
        path.stat().st_size,
    )
    print(f"      print: {path}")


def formato_coluna(pg: Page) -> None:
    """Spec 050: formato de exibição — herança igual à do motor, formatos, diálogo com prévia, Resultado da caixa e da
    seguinte, foco da célula, Perfil, gráfico e KPI, HTML exportado, Excel e Criar coluna de texto."""
    cases = json.loads((ROOT / "tests" / "fixtures" / "formatos_heranca.json").read_text(encoding="utf-8"))
    got = pg.evaluate(
        """async (fx) => { const F = await import('/static/js/col_format.js');
          return fx.cases.map((c) => Object.fromEntries(Object.keys(c.expect).map((id) => [id, Object.fromEntries(
            Object.entries(F.effectiveFormats(c.formats, c.nodes.map(([i, t]) => ({ id: i, type: t })),
              c.edges.map(([s, t, h]) => ({ source: s, target: t, targetHandle: h })), id, (t) => fx.ports[t] || []))
              .map(([col, s]) => [col, s.kind]))]))); }""",
        cases,
    )
    check(
        "herança na tela igual à do motor (mesmos casos)", got == [c["expect"] for c in cases["cases"]], got
    )
    samples = pg.evaluate(
        """async () => { const F = await import('/static/js/col_format.js');
          const t = (s, v, o) => { const r = F.formatValue(s, v, o); return r && (r.bad ? `!${r.text}` : r.text); };
          return [t({ kind: 'document', mask: 'cpf' }, 1234567890), t({ kind: 'document', mask: 'cpf' }, 123456789012),
            t({ kind: 'document', mask: 'cpf' }, '123.456.789-01'), t({ kind: 'document', mask: 'phone' }, 11987654321),
            t({ kind: 'document', mask: 'phone' }, '1132345678'), t({ kind: 'document', mask: 'AB-##' }, 7),
            t({ kind: 'currency', symbol: 'R$', decimals: 2 }, -10), t({ kind: 'currency', symbol: 'US$', decimals: 0 }, 2500000, { compact: true }),
            t({ kind: 'percent', decimals: 1, base: 'fraction' }, 0.153), t({ kind: 'percent', decimals: 0, base: 'hundred' }, 15),
            t({ kind: 'number', decimals: 2, thousands: false }, 1234.5), t({ kind: 'date', pattern: 'dmy' }, '2026-11-26'),
            t({ kind: 'date', pattern: 'long' }, '2026-11-26'), t({ kind: 'date', pattern: 'dmy_hm' }, '2026-11-26T14:30:00'),
            t({ kind: 'date', pattern: 'my' }, 'ontem'), t({ kind: 'currency' }, 'abc')]; }"""
    )
    check(
        "formatos: documento, moeda, porcentagem, número e data; o que não cabe vem marcado",
        samples
        == [
            "012.345.678-90", "!123456789012", "123.456.789-01", "(11) 98765-4321", "(11) 3234-5678", "AB-07",
            "-R$ 10,00", "US$ 2,5 mi", "15,3%", "15%", "1234,50", "26/11/2026", "26 de nov. de 2026",
            "26/11/2026 14:30", "!ontem", "!abc",
        ],
        samples,
    )  # fmt: skip

    new_flow(pg)
    ids = pg.evaluate(
        """(base) => { const A = window.__A;
          const t = A.addNode('io.text_input', 80, 80, { table: { columns: ['nome', 'valor', 'cpf', 'data_txt'],
            rows: [['Ana', '1234,5', '1234567890', '2026-11-26'], ['Bia', '-10', '12345678901', '2026-01-02'],
                   ['Caio', '99', '123456789012', '2026-03-05']] } }).id;
          const f = A.addNode('prep.formula', 360, 80, { formulas: [{ target: 'new', column: 'data', type: 'Date', expression: 'ToDate([data_txt])' }] }).id;
          const c = A.addNode('bi.chart', 640, 0, { ...base, title: 'Valor por nome', chart_type: 'bar', x_column: 'nome', y_column: 'valor', agg: 'sum' }).id;
          const k = A.addNode('bi.kpi_card', 640, 160, { title: 'Total', column: 'valor', metric: 'sum' }).id;
          const o = A.addNode('io.output_data', 640, 320, { filename: 'formatos', format: 'excel', if_exists: 'replace' }).id;
          A.connect(t, 'out', f, 'in'); A.connect(f, 'out', c, 'in'); A.connect(f, 'out', k, 'in'); A.connect(f, 'out', o, 'in');
          return { t, f, c, k, o }; }""",
        CHART_DEFAULTS,
    )
    run(pg)
    results = pg.locator("#results")

    def inspect(node_id: str) -> None:
        pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", node_id)
        results.locator(".tabs .tab[data-tab=data]").click()
        results.locator(".data-table tbody tr").first.wait_for(timeout=15000)

    def open_dialog(column: str) -> Any:
        results.locator(
            ".data-table th", has=pg.locator(".th-name", has_text=re.compile(f"^{column}$"))
        ).click(button="right")
        pg.locator(".menu .menu-item", has_text="Formato de exibição").click()
        dlg = pg.locator("dialog[open]", has=pg.locator(".cf-dialog"))
        dlg.wait_for(timeout=5000)
        return dlg

    inspect(ids["t"])
    dlg = open_dialog("cpf")
    check("CPF guardado como número: o diálogo já sugere Documento CPF",
          dlg.locator(".cf-kind.on").get_attribute("data-kind") == "document")  # fmt: skip
    preview = dlg.locator(".cf-table tbody")
    check(
        "prévia: zero à esquerda volta e o valor com 12 dígitos vem marcado, com a contagem",
        "012.345.678-90" in preview.inner_text()
        and preview.locator(".fmt-bad").count() == 1
        and "1 de 3 valores" in dlg.locator(".cf-preview").inner_text(),
        preview.inner_text(),
    )
    check("esquema Guardado → Formato → Na tela", "012.345.678-90" in dlg.locator(".cf-scheme").inner_text())
    dlg.locator(".dialog-footer button", has_text="Aplicar").click()
    dlg = open_dialog("valor")
    dlg.locator(".cf-kind[data-kind=currency]").click()
    check(
        "prévia da moeda",
        "R$ 1.234,50" in dlg.locator(".cf-table").inner_text(),
        dlg.locator(".cf-table").inner_text(),
    )
    dlg.locator(".dialog-footer button", has_text="Aplicar").click()
    inspect(ids["f"])
    dlg = open_dialog("data")
    dlg.locator("select[aria-label='Formato da data']").select_option("long")
    dlg.locator(".dialog-footer button", has_text="Aplicar").click()
    pg.wait_for_timeout(300)
    texts = results.locator(".data-table tbody tr").first.inner_text()
    badges = results.locator(".th-fmt").all_inner_texts()
    check(
        "na caixa seguinte: moeda, CPF e data formatados, com os selos no cabeçalho",
        "R$ 1.234,50" in texts and "012.345.678-90" in texts and "26 de nov. de 2026" in texts
        and sorted(badges) == sorted(["R$", "CPF", "nov."]),
        [texts, badges],
    )  # fmt: skip
    tip = (
        results.locator(
            ".data-table th", has=pg.locator(".th-name", has_text=re.compile("^cpf$"))
        ).get_attribute("title")
        or ""
    )
    check("a dica diz o formato e de onde veio", "Documento: CPF" in tip and "definido em" in tip, tip)
    check("valor que não cabe: marcado, com o motivo", results.locator("td.fmt-bad").count() == 1
          and "12 dígitos" in (results.locator("td.fmt-bad").get_attribute("title") or ""))  # fmt: skip
    results.locator(".data-table tbody tr").first.locator("td").nth(2).click()  # coluna valor
    foot = results.locator(".cell-foot").inner_text()
    check(
        "foco da célula: o texto da tela e o valor guardado",
        "R$ 1.234,50" in foot and "guardado: 1234.5" in foot,
        foot,
    )
    results.locator(".tabs .tab[data-tab=profile]").click()
    card = results.locator(".profile-card", has=pg.locator("strong", has_text=re.compile("^valor$")))
    check("Perfil: soma e média no formato", "R$ 1.323,50" in card.inner_text(), card.inner_text())
    results.locator(".tabs .tab[data-tab=data]").click()

    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.locator(".dash-item").first.wait_for(timeout=20000)
    pg.wait_for_timeout(800)
    kpi = pg.locator(".dash-item[data-id] .kpi").first.inner_text()
    chart = pg.locator(".chart-card", has_text="Valor por nome")
    tips = chart.locator("[data-tip]").evaluate_all(
        "els => els.map((e) => e.getAttribute('data-tip')).join(' ')"
    )
    check("Dashboard: KPI, eixo e dica do gráfico na moeda", "R$ 1.323,50" in kpi
          and "R$" in (chart.locator(".y-tick").first.text_content() or "") and "R$ 1.234,50" in tips, [kpi, tips[:200]])  # fmt: skip
    pg.locator(".dash-download").click()
    pg.locator(".dash-export-menu button", has_text="Baixar HTML").click()
    box = pg.locator("dialog[open]")
    box.wait_for(timeout=10000)
    with pg.expect_download(timeout=30000) as info:
        box.locator("button", has_text="Salvar HTML").click()
    html_path = Path(tempfile.gettempdir()) / "conferir-formatos.html"
    info.value.save_as(str(html_path))
    viewer = pg.context.new_page()
    viewer.goto(html_path.as_uri())
    viewer.locator(".kpi").first.wait_for(timeout=10000)
    check("HTML exportado: os mesmos formatos", "R$ 1.323,50" in viewer.locator(".kpi").first.inner_text())
    viewer.close()
    pg.locator("#viewSwitch .segment[data-view=designer]").click()

    run(pg)  # o Output Data grava de novo, agora com os formatos
    from openpyxl import load_workbook

    xlsx = DATA / "exports" / "formatos.xlsx"
    ws = load_workbook(xlsx).active
    heads = {ws.cell(1, i).value: i for i in range(1, ws.max_column + 1)}
    codes = {name: ws.cell(2, heads[name]).number_format for name in ("valor", "cpf", "data")}
    check(
        "Excel: moeda, máscara do CPF e data, com as células numéricas",
        codes == {"valor": '"R$" #,##0.00;-"R$" #,##0.00', "cpf": '000"."000"."000"-"00', "data": '[$-416]d" de "mmm". de "yyyy'}
        and ws.cell(2, heads["cpf"]).value == 1234567890,
        codes,
    )  # fmt: skip

    inspect(ids["t"])
    dlg = open_dialog("cpf")
    dlg.locator(".dialog-footer button", has_text="Criar coluna de texto").click()
    recipe = pg.locator("dialog[open]", has_text="Criar coluna de texto").last
    expr = recipe.locator(".cf-expr").inner_text()
    recipe.locator("button", has_text="Criar a Formula").click()
    pg.wait_for_timeout(400)
    created = pg.evaluate(
        "() => window.__S.store.workflow.nodes.find((n) => n.type === 'prep.formula' && n.config.formulas?.[0]?.column === 'cpf_texto')?.id"
    )
    run(pg)
    inspect(created)
    texts = results.locator(".data-table tbody").inner_text()
    check("Criar coluna de texto: a Formula dá o mesmo texto da tela", bool(created) and "RegexReplace" in expr
          and texts.count("012.345.678-90") >= 2 and "123456789012" in texts, [expr, texts[:300]])  # fmt: skip


def logo_tema(pg: Page) -> None:
    """O logo da marca posto na página troca para a versão de fundo escuro: no tema escuro, numa página de cor
    escura e na imagem PNG; a cor de página clara traz de volta a versão de fundo claro."""
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.locator(".dash-item").first.wait_for(timeout=20000)
    pg.evaluate(
        """async () => {
          const I = await import('/static/js/dash_insert.js'); const img = await I.logoImage();
          window.__S.mutate((wf) => { wf.dashboard.items.push({ id: 'logo_t', kind: 'image', x: 0, y: 0, w: 120, h: 150, content: img.data, format: {} }); });
        }"""
    )
    pg.locator(".dash-item[data-id=logo_t] img.logo-on-dark").wait_for(state="attached", timeout=10000)
    shown = """(bg) => {
      if (bg !== undefined) window.__S.mutate((wf) => { wf.dashboard.page = { ...wf.dashboard.page, background: bg }; });
      return new Promise((r) => requestAnimationFrame(() => r(['light', 'dark'].filter((t) =>
        getComputedStyle(document.querySelector(`.dash-item[data-id=logo_t] img.logo-on-${t}`)).display !== 'none'))));
    }"""
    # A imagem PNG do logo na página comparada, pixel a pixel, com as duas versões do logo da marca ativa.
    pixels = """async () => {
      const E = await import('/static/js/dash_export.js'); const I = await import('/static/js/dash_insert.js');
      const logos = await I.brandLogos();
      const draw = async (el) => {
        el.style.cssText = 'position:relative;width:120px;height:150px';
        const img = new Image(); img.src = await E.renderPng(el, 120, 150, { scale: 1, background: '#808080' }); await img.decode();
        const c = document.createElement('canvas'); c.width = 120; c.height = 150;
        const ctx = c.getContext('2d'); ctx.drawImage(img, 0, 0); return ctx.getImageData(0, 0, 120, 150).data;
      };
      const plain = (src) => { const d = document.createElement('div'); const i = document.createElement('img');
        i.className = 'dash-image'; i.src = src; i.style.objectFit = 'contain'; d.append(i); return d; };
      const got = await draw(document.querySelector('.dash-item[data-id=logo_t]').cloneNode(true));
      const diff = async (src) => { const ref = await draw(plain(src)); let s = 0; for (let i = 0; i < got.length; i++) s += Math.abs(got[i] - ref[i]); return s / got.length; };
      return { claro: await diff(logos.light), escuro: await diff(logos.dark) };
    }"""
    root = "document.documentElement"
    try:
        pg.evaluate(f"() => {root}.setAttribute('data-theme', 'light')")
        check(
            "tema claro: aparece o logo para fundo claro", pg.evaluate(shown) == ["light"], pg.evaluate(shown)
        )
        light_px = pg.evaluate(pixels)
        pg.evaluate(f"() => {root}.setAttribute('data-theme', 'dark')")
        check(
            "tema escuro: aparece o logo para fundo escuro",
            pg.evaluate(shown) == ["dark"],
            pg.evaluate(shown),
        )
        dark_px = pg.evaluate(pixels)
        check(
            "na imagem PNG o logo sai na versão do tema: claro no claro, escuro no escuro",
            light_px["claro"] < 1 < light_px["escuro"] and dark_px["escuro"] < 1 < dark_px["claro"],
            {"tema claro": light_px, "tema escuro": dark_px},
        )
        check(
            "tema escuro com página branca: volta o logo para fundo claro",
            pg.evaluate(shown, "#ffffff") == ["light"],
        )
        pg.evaluate(f"() => {root}.setAttribute('data-theme', 'light')")
        check(
            "tema claro com página escura: aparece o logo para fundo escuro",
            pg.evaluate(shown, "#0b2545") == ["dark"],
        )
    finally:
        pg.evaluate(
            f"""() => {{ {root}.setAttribute('data-theme', 'light');
              window.__S.mutate((wf) => {{ wf.dashboard.items = wf.dashboard.items.filter((i) => i.id !== 'logo_t');
                wf.dashboard.page = {{ ...wf.dashboard.page, background: '' }}; }}); }}"""
        )
    # No HTML exportado: o logo do exemplo (d_logo) e o do cabeçalho seguem o tema de quem abre o arquivo.
    if not pg.locator(".dash-item[data-id=d_logo]").count():
        check("o exemplo tem o logo da marca na página", False)
        return
    pg.locator(".dash-download").click()
    pg.locator(".dash-export-menu button", has_text="Baixar HTML").click()
    dlg = pg.locator("dialog[open]")
    dlg.wait_for(timeout=10000)
    with pg.expect_download(timeout=30000) as info:
        dlg.locator("button", has_text="Salvar HTML").click()
    html_path = Path(tempfile.gettempdir()) / "conferir-logo.html"
    info.value.save_as(str(html_path))
    viewer = pg.context.new_page()
    viewer.goto(html_path.as_uri())
    viewer.locator(".dash-item[data-id=d_logo] img").first.wait_for(state="attached", timeout=10000)
    seen = """(theme) => { document.documentElement.setAttribute('data-theme', theme);
      const vis = (sel) => ['light', 'dark'].filter((t) => { const i = document.querySelector(`${sel} img.logo-on-${t}`);
        return i && getComputedStyle(i).display !== 'none'; });
      return { page: vis('.dash-item[data-id=d_logo]'), head: vis('.dash-brand') }; }"""
    for theme, want in (("dark", ["dark"]), ("light", ["light"])):
        got = viewer.evaluate(seen, theme)
        check(f"HTML exportado, tema {'escuro' if theme == 'dark' else 'claro'}: logo da página e do cabeçalho na versão certa",
              got == {"page": want, "head": want}, got)  # fmt: skip
    viewer.close()


# ---------------------------------------------------------------- 0.9.6: estados, capitais, mapa e lugares


def estados_mapa(pg: Page) -> None:
    """Revisão de 2026-11-26 (CA-15..CA-19): todos os estados e capitais com o motivo, o mapa, a busca de lugares,
    Demais municípios e a atualização que não mexe na rolagem."""
    new_flow(pg)
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Dados públicos do Brasil").click()
    dlg = pg.locator("dialog.pd-dialog[open]")
    dlg.locator(".pd-card").first.wait_for(timeout=30000)
    groups = dlg.locator(".pd-menu-group")
    states = groups.filter(has_text="Estaduais").locator(".pd-menu-item")
    capitals = groups.filter(has_text="Municipais").locator(".pd-menu-item")
    check("Estaduais lista os 27 estados", states.count() == 27, states.count())
    check("Municipais lista as 27 capitais e Demais municípios", capitals.count() == 28, capitals.count())
    names = states.all_inner_texts()
    check(
        "São Paulo e Rio de Janeiro estão entre os estados",
        any("São Paulo" in n for n in names) and any("Rio de Janeiro" in n for n in names),
    )
    ceara = states.filter(has_text="Ceará")
    check(
        "um estado que não lê diz o motivo na dica",
        "Bloqueia" in (ceara.get_attribute("title") or ""),
        ceara.get_attribute("title"),
    )
    ceara.click()
    panel = dlg.locator(".pd-place")
    panel.wait_for(timeout=10000)
    check("o painel do Ceará mostra a situação e Abrir no navegador",
          "Bloqueia leitura automática" in panel.inner_text() and panel.locator("button", has_text="Abrir no navegador").count() >= 1,
          panel.inner_text()[:300])  # fmt: skip
    # Durante a atualização, a rolagem do menu não se mexe sozinha (CA-16)
    nav = dlg.locator(".pd-menu")
    dlg.locator(".pd-top button", has_text="Atualizar o catálogo").click()
    dlg.locator(".pd-refreshing").wait_for(timeout=15000)
    nav.evaluate("(el) => { el.scrollTop = el.scrollHeight; }")
    before = nav.evaluate("(el) => el.scrollTop")
    pg.wait_for_timeout(3500)
    after = nav.evaluate("(el) => el.scrollTop")
    bar = dlg.locator(".pd-refreshing").inner_text() if dlg.locator(".pd-refreshing").count() else ""
    check(
        "durante a atualização a rolagem do menu fica onde está",
        before > 0 and abs(after - before) < 2,
        (before, after),
    )
    check(
        "a barra mostra quantos catálogos já foram lidos",
        bool(re.search(r"\d+ de \d+ catálogos lidos", bar)) or not bar,
        bar,
    )
    # O mapa (CA-17)
    dlg.locator(".pd-menu-item", has_text="Mapa do Brasil").click()
    dlg.locator(".pd-uf").first.wait_for(timeout=10000)
    check("o mapa desenha os 27 estados", dlg.locator(".pd-uf").count() == 27, dlg.locator(".pd-uf").count())
    check("a lista em botões tem os 27 estados", dlg.locator(".pd-map-key").count() == 27)
    dlg.locator('.pd-uf[data-uf="MG"]').click()
    panel.wait_for(timeout=10000)
    pg.wait_for_function(
        "() => (document.querySelector('.pd-place')?.textContent || '').includes('Belo Horizonte')",
        timeout=10000,
    )
    text = panel.inner_text()
    check(
        "Minas Gerais mostra o portal do estado e o de Belo Horizonte",
        "Portal do estado" in text and "Belo Horizonte" in text,
        text[:300],
    )
    finder = panel.locator(".pd-place-finder input")
    finder.fill("juiz de fora")
    panel.locator(".pd-place-mun", has_text="Juiz de Fora").first.click()
    pg.wait_for_function(
        "() => (document.querySelector('.pd-place h2')?.textContent || '').includes('Juiz de Fora')",
        timeout=10000,
    )
    dlg.locator(".pd-place-source", has_text="População estimada").click()
    add = dlg.locator(".pd-detail .pd-actions button", has_text="Adicionar ao fluxo")
    add.wait_for(timeout=30000)
    pg.wait_for_function(
        "() => { const b = [...document.querySelectorAll('.pd-actions button')].find((x) => x.textContent.includes('Adicionar ao fluxo')); return b && !b.disabled; }",
        timeout=60000,
    )
    add.click()
    pg.wait_for_function(
        "() => window.__S.store.workflow.nodes.some((n) => n.type === 'io.public_data')", timeout=10000
    )
    node = pg.evaluate("() => window.__S.store.workflow.nodes.find((n) => n.type === 'io.public_data')")
    escolhas = node["config"]["fonte"]["escolhas"]
    check("a população entra no fluxo filtrada por Juiz de Fora (3136702)",
          escolhas.get("localidades") == "3136702" and escolhas.get("nivel") == "N6", escolhas)  # fmt: skip
    run(pg)
    status = pg.evaluate(f"() => window.__S.store.execution?.node_results?.['{node['id']}']")
    rows = pg.evaluate(
        f"() => fetch('/api/results/' + window.__S.store.workflow.id + '/{node['id']}/out').then((r) => r.json()).then((d) => d.rows)"
    )
    check("a caixa executa e só traz Juiz de Fora", status and status.get("status") in ("executed", "cached")
          and rows and all(r.get("codigo") == "3136702" for r in rows), (status or {}).get("error"))  # fmt: skip
    # A busca acha lugares e Demais municípios (CA-19)
    pg.locator("#viewSwitch .segment", has_text="Dados").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Dados públicos do Brasil").click()
    dlg.locator(".pd-card").first.wait_for(timeout=30000)
    dlg.locator(".pd-search input").fill("campinas")
    first = dlg.locator(".pd-place-card").first
    first.wait_for(timeout=10000)
    check(
        "buscar campinas mostra Campinas (SP) primeiro",
        "Campinas (SP)" in first.inner_text(),
        first.inner_text(),
    )
    first.click()
    pg.wait_for_function(
        "() => (document.querySelector('.pd-place h2')?.textContent || '').includes('Campinas')",
        timeout=10000,
    )
    check(
        "o painel de Campinas traz a população e o PIB",
        dlg.locator(".pd-place-source", has_text="PIB").count() == 1,
    )
    dlg.locator(".pd-menu-item", has_text="Demais municípios").click()
    sp = dlg.locator(".pd-others-state", has_text="São Paulo")
    sp.locator("summary").click()
    first_city = sp.locator(".pd-place-mun").first
    first_city.wait_for(timeout=10000)
    check(
        "em Demais municípios, Mogi das Cruzes vem no topo de São Paulo",
        "Mogi das Cruzes" in first_city.inner_text(),
        first_city.inner_text(),
    )
    dlg.locator("header button").first.click()


# ---------------------------------------------------------------- 0.9.6: linha no tempo, motor e HTML iguais

CHART_DEFAULTS = {"title": "Série", "series_column": "", "sort": "value_desc", "max_items": 12, "tip_columns": [],
                  "pareto_threshold": 80, "x_value_column": "", "size_column": ""}  # fmt: skip


def grafico_serie(pg: Page) -> None:
    """A linha de datas vai inteira (amostra espalhada acima de 2.000 pontos), e o cálculo do HTML exportado
    (dash_compute.js) dá o mesmo que o motor, ponto a ponto; colunas cortadas avisam quantas categorias eram."""
    from datetime import date, timedelta

    rows = [
        [(date(2019, 1, 1) + timedelta(days=i)).isoformat(), str(i % 17), f"Loja {i % 20:02d}"]
        for i in range(2500)
    ]
    cases = [
        {"chart_type": "line", "x_column": "data", "y_column": "valor", "agg": "mean"},
        {
            "chart_type": "area",
            "x_column": "data",
            "y_column": "valor",
            "agg": "sum",
            "series_column": "loja",
        },
        {"chart_type": "bar", "x_column": "loja", "y_column": "valor", "agg": "sum"},
        {"chart_type": "line", "x_column": "loja", "y_column": "valor", "agg": "mean"},
    ]
    new_flow(pg)
    ids = pg.evaluate(
        """([rows, cases, base]) => { const t = window.__A.addNode('io.text_input', 80, 80, { table: { columns: ['data', 'valor', 'loja'], rows } }).id;
          return cases.map((c, i) => { const id = window.__A.addNode('bi.chart', 420, 80 + i * 140, { ...base, ...c }).id;
            window.__A.connect(t, 'out', id, 'in'); return id; }); }""",
        [rows, cases, CHART_DEFAULTS],
    )
    run(pg)
    for node_id, case in zip(ids, cases, strict=True):
        engine = pg.evaluate("id => window.__S.store.execution.node_results[id]?.extra?.bi_widget", node_id)
        page = pg.evaluate(
            """async ([rows, cfg]) => { const m = await import('/static/js/dash_compute.js');
              const table = m.makeTable({ data: rows.map((r) => r[0]), valor: rows.map((r) => r[1]), loja: rows.map((r) => r[2]) },
                { data: 'string', valor: 'string', loja: 'string' }, rows.length);
              return m.computeWidget('bi.chart', cfg, table); }""",
            [rows, {**CHART_DEFAULTS, **case}],
        )
        name = f"{case['chart_type']} por {case['x_column']}"
        same = engine is not None and [(s["label"], s["value"]) for s in engine["series"]] == [
            (s["label"], s["value"]) for s in page["series"]
        ]
        check(f"{name}: o HTML exportado calcula o mesmo que o motor", same,
              [(a, b) for a, b in zip([(s["label"], s["value"]) for s in (engine or {}).get("series", [])], [(s["label"], s["value"]) for s in page["series"]], strict=False) if a != b][:4])  # fmt: skip
        keys = ("point_count", "sampled", "category_count")
        check(f"{name}: o mesmo aviso do que ficou de fora", {k: (engine or {}).get(k) for k in keys} == {k: page.get(k) for k in keys},
              ({k: (engine or {}).get(k) for k in keys}, {k: page.get(k) for k in keys}))  # fmt: skip
    line = pg.evaluate("id => window.__S.store.execution.node_results[id].extra.bi_widget", ids[0])
    labels = [s["label"] for s in line["series"]]
    check("a linha de 2.500 dias vira 2.000 pontos, do primeiro ao último dia",
          len(labels) == 2000 and labels[0] == "2019-01-01" and labels[-1] == rows[-1][0] and line["sampled"], labels[:2])  # fmt: skip
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    notes = pg.locator(".chart-note")
    notes.first.wait_for(timeout=20000)
    text = " ".join(notes.all_inner_texts())
    check("o dashboard avisa a amostra e as categorias cortadas",
          "2.000 de 2.500 pontos" in text and "12 de 20 categorias" in text, text)  # fmt: skip
    pg.locator("#viewSwitch .segment[data-view=designer]").click()


# ---------------------------------------------------------------- spec 046, E: pílula deslizante

PILL = """() => { const p = document.querySelector('#viewSwitch .seg-pill').getBoundingClientRect();
  const b = document.querySelector('#viewSwitch .segment[aria-selected=true]').getBoundingClientRect();
  return Math.abs(p.left - b.left) + Math.abs(p.width - b.width); }"""


def pilula(pg: Page, reduced: bool = False) -> None:
    label = "com reduzir movimento" if reduced else "normal"
    pg.wait_for_timeout(500)
    check(f"[{label}] pílula parada na vista atual", pg.evaluate(PILL) < 1.5)
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.wait_for_timeout(70)
    moving = pg.evaluate(PILL) > 3
    check(f"[{label}] {'troca instantânea' if reduced else 'desliza no meio do caminho'}", moving != reduced)
    pg.wait_for_timeout(350)
    check(f"[{label}] chega ao Dashboard", pg.evaluate(PILL) < 1.5)


CHECKS: dict[str, Callable[[Page], None]] = {
    "salvar": salvar, "versoes": versoes, "fio": fio, "fonte": fonte, "erros": erros, "pilula": pilula,
    "equipe": equipe,
    "equipe2": equipe2,
    "equipe3": equipe3,
    "equipe4": equipe4,
    "equipe5": equipe5,
    "equipe6": equipe6,
    "limpeza": limpeza,
    "catalogo": catalogo,
    "caixa_publica": caixa_publica,
    "pasta_publica": pasta_publica,
    "citacao": citacao,
    "cnpj": cnpj,
    "receitas": receitas,
    "municipios": municipios,
    "ajustes": ajustes,
    "grafico_serie": grafico_serie,
    "estados_mapa": estados_mapa,
    "visual_isolado": visual_isolado,
    "logo_tema": logo_tema,
    "formato_coluna": formato_coluna,
}  # fmt: skip

# ---------------------------------------------------------------- servidor e navegador


def start_server(
    data: Path, port: int = PORT, user: str = "ana", extra_env: dict[str, str] | None = None
) -> subprocess.Popen[bytes]:
    env = {
        **os.environ,
        **(extra_env or {}),
        "PRODATA_USUARIO": user,  # identidade de teste (spec 047): cada servidor é uma pessoa
        "PRODATA_PORT": str(port),
        "PRODATA_STORAGE_DIR": str(data),
        "PRODATA_SECRETS_BACKEND": "memory",
    }
    try:  # um servidor que sobrou (de uma conferência interrompida) responderia no lugar deste, com o código antigo
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2)
        raise SystemExit(
            f"A porta {port} já tem um servidor rodando (de uma conferência interrompida?): feche-o antes."
        )
    except OSError:
        pass
    uv = shutil.which("uv") or "uv"
    quiet = subprocess.DEVNULL
    server = subprocess.Popen([uv, "run", "prodata"], cwd=ROOT, env=env, stdout=quiet, stderr=quiet)  # noqa: S603
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health")
            return server
        except OSError:
            time.sleep(1)
    raise SystemExit("O servidor não subiu em 2 minutos.")


def stop_server(server: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":  # o uv abre um processo filho: derruba a árvore inteira
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(server.pid)], capture_output=True, check=False)  # noqa: S603, S607
    else:
        server.terminate()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # acentos certos no console do Windows
        getattr(stream, "reconfigure", lambda **_: None)(encoding="utf-8", errors="replace")
    chosen = sys.argv[1:] or list(CHECKS)
    unknown = [c for c in chosen if c not in CHECKS]
    if unknown:
        print(f"Conferência desconhecida: {', '.join(unknown)}. Use: {', '.join(CHECKS)}.")
        return 2
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="conferir-tela-") as folder:
        global DATA
        DATA = Path(folder) / "dados"
        server = start_server(DATA)
        # Duas pessoas (spec 047): o Bruno tem o próprio servidor, pasta de dados e usuário.
        second = (
            start_server(Path(folder) / "dados-bruno", PORT_BRUNO, "bruno")
            if {"equipe2", "equipe3", "equipe5", "equipe6"} & set(chosen)
            else None
        )
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="chrome", headless=True)
                runs: list[tuple[str, Callable[[Page], None], dict[str, Any]]] = [
                    (c, CHECKS[c], {}) for c in chosen
                ]
                if "pilula" in chosen:
                    runs.append(("pilula", lambda pg: pilula(pg, reduced=True), {"reduced_motion": "reduce"}))
                for name, fn, options in runs:
                    print(f"== {name}")
                    ctx = browser.new_context(viewport={"width": 1500, "height": 950}, **options)
                    pg = ctx.new_page()
                    pg.on("pageerror", lambda e, n=name: errors.append(f"{n}: {e}"))
                    try:
                        ready(pg)
                        fn(pg)
                    except Exception as exc:  # uma conferência quebrada não impede as outras
                        shot = Path(tempfile.gettempdir()) / f"conferir-{name}.png"
                        pg.screenshot(path=str(shot))  # a tela no momento da falha, para entender o que houve
                        detail = (
                            f"{type(exc).__name__}: {(str(exc).splitlines() or [''])[0]} (tela em {shot})"
                        )
                        check(f"{name} rodou até o fim", False, detail)
                    ctx.close()
                browser.close()
        finally:
            stop_server(server)
            if second is not None:
                stop_server(second)
    check("nenhum erro de JavaScript na página", not errors, errors[:3])
    print(
        f"{check.total - check.failed}/{check.total} conferências"
        + (f", {check.failed} falha(s)" if check.failed else "")
    )
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
