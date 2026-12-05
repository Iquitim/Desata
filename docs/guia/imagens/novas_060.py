"""Capturas da spec 060 (várias de uma vez), para o guia, nas duas marcas e nos dois temas.

- ``pasta-solta``: a pasta solta no Designer abre o cadastro numa janela, já com a pasta e o padrão;
- ``na-pasta``: o bloco **Na pasta**, com os tipos, os nomes parecidos e o que não entra;
- ``union-varias``: três fios no mesmo ponto do Union, com os números, o bloco Entradas e a explicação;
- ``multiple-join``: a chave do Multiple Join, sugerida, e as colunas que ganham prefixo;
- ``multiple-join-explica``: "casaram X de Y" por entrada e as tabelas lado a lado;
- ``multiple-join-conta``: antes de executar, quantas linhas vão sair e a entrada que repete a chave;
- ``varias-fontes-painel`` e ``varias-fontes``: fontes marcadas no painel, arrastando o mouse pela coluna dos ícones, e
  a pergunta "Como colocar no fluxo?";
- ``escolher-varias``: três fontes marcadas na janela Escolher a fonte do Input Data (RF-6027).

Os caminhos das pastas ficam na temporária do gerador, que o ``shot`` troca por ``D:\\Dados`` no print.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

Shot = Callable[..., None]

FAKE_DROP = """([x, y]) => {
  const ev = new Event('drop', { bubbles: true, cancelable: true });
  Object.defineProperty(ev, 'dataTransfer', { value: { files: [{ name: 'Fechamento', size: 0 }],
    items: [{ kind: 'file', webkitGetAsEntry: () => ({ isDirectory: false }) }], types: ['Files'], getData: () => '' } });
  Object.defineProperty(ev, 'clientX', { value: x });
  Object.defineProperty(ev, 'clientY', { value: y });
  (document.elementFromPoint(x, y) || document.body).dispatchEvent(ev);
}"""

UPLOAD = """async ([name, text]) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
  fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); }"""

FONTES = {
    "clientes_2026.csv": "id_cliente,nome,uf\n101,Ana Souza,SP\n102,Bruno Lima,RJ\n103,Carla Dias,MG\n104,Davi Rocha,SP\n",
    "vendas_2026.csv": "id_cliente,valor,uf\n101,1250,SP\n102,980,RJ\n102,310,RJ\n105,720,BA\n",
    "metas_2026.csv": "id_cliente,meta\n101,1500\n102,1200\n103,900\n",
}


def part_060(pg: Any, tmp: Path, shot: Shot) -> None:
    steps: list[tuple[str, Callable[[], None]]] = [
        ("pasta", lambda: _pasta(pg, tmp, shot)),
        ("union", lambda: _union(pg, shot)),
        ("multiple_join", lambda: _multiple_join(pg, shot)),
        ("varias_fontes", lambda: _varias_fontes(pg, shot)),
    ]
    only = os.environ.get("IMAGENS_060")  # para refazer só algumas etapas: IMAGENS_060=union
    for name, step in steps:
        if not only or name in only.split(","):
            step()


# ---------------------------------------------------------------- auxiliares


def _quiet(pg: Any) -> None:
    pg.evaluate(
        "() => document.querySelectorAll('.toast, .canvas-hint, .bi-hover, .run-notice').forEach((e) => e.remove())"
    )


def _new_flow(pg: Any) -> None:
    active = pg.locator(".wf-tab.active", has_text="Novo fluxo")
    if active.count():
        active.locator(".wf-tab-close").dispatch_event("click")
        pg.wait_for_timeout(400)
        ask = pg.locator("dialog[open] button", has_text="Não salvar")
        if ask.count():
            ask.click()
        pg.wait_for_timeout(500)
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)


def _configure(pg: Any, node_id: str) -> None:
    pg.evaluate("id => window.__S.select(id)", node_id)
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(500)


def _run(pg: Any) -> None:
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.wait_for_timeout(600)


def _fit(pg: Any) -> None:
    pg.evaluate("() => import('/static/js/canvas.js').then((C) => C.fitView())")
    pg.wait_for_timeout(500)


def _wire(pg: Any, source: str, target: str) -> None:
    """Puxa o fio com o mouse, como a pessoa faz: todos no mesmo ponto de entrada."""
    a = pg.locator(f'.port.out[data-node="{source}"]').first.bounding_box()
    b = pg.locator(f'.port.in[data-node="{target}"][data-port="in"]').bounding_box()
    pg.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(b["x"] - 30, b["y"] + b["height"] / 2, steps=8)
    pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=4)
    pg.mouse.up()
    pg.wait_for_timeout(250)


def _panel_at(pg: Any, selector: str, shot: Shot, name: str, height: int = 0) -> None:
    """Rola o painel até o assunto ficar no alto (com um respiro) e fotografa o painel, recortado em ``height``."""
    pg.locator(f"#leftPanel {selector}").first.evaluate(
        """el => { let box = el.parentElement;
          while (box && !(box.scrollHeight > box.clientHeight && /(auto|scroll)/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
          const head = document.querySelector('#leftPanel .inspector-header');
          const top = head ? head.getBoundingClientRect().bottom : box.getBoundingClientRect().top;
          box.scrollTop += el.getBoundingClientRect().top - top - 12; }"""
    )
    pg.wait_for_timeout(300)
    _quiet(pg)
    if not height:
        shot(pg.locator("#leftPanel"), name)
        return
    box = pg.locator("#leftPanel").bounding_box()
    shot(
        pg,
        name,
        clip={"x": box["x"], "y": box["y"], "width": box["width"], "height": min(height, box["height"])},
    )


def _wide_panel(pg: Any, width: int = 0) -> None:
    """Painel da esquerda mais largo, como quem puxa o divisor: as tabelas das entradas cabem lado a lado."""
    pg.evaluate(
        "w => w ? document.documentElement.style.setProperty('--left-w', w + 'px') : document.documentElement.style.removeProperty('--left-w')",
        width,
    )
    pg.wait_for_timeout(300)


def _tables(pg: Any, specs: list[tuple[str, list[str], list[list[str]], int, int]]) -> list[str]:
    return [
        pg.evaluate(
            "([label, columns, rows, x, y]) => window.__A.addNode('io.text_input', x, y, { table: { columns, rows }, __label: label }).id",
            list(spec),
        )
        for spec in specs
    ]


# ---------------------------------------------------------------- RF-6001..6014: pasta solta e Na pasta


def _pasta(pg: Any, tmp: Path, shot: Shot) -> None:
    folder = tmp / "Fechamento"
    folder.mkdir(exist_ok=True)
    for i, filial in enumerate(["01_sp", "02_rj", "03_mg", "04_ba"], start=1):
        (folder / f"vendas_filial_{filial}.csv").write_text(
            f"uf,valor\n{filial[3:].upper()},{i}250\n", encoding="utf-8"
        )
    (folder / "metas_2026.csv").write_text("uf,meta\nSP,5000\n", encoding="utf-8")
    (folder / "leia-me.docx").write_bytes(b"x")
    (folder / "~$cadastro.xlsx").write_bytes(b"x")
    (folder / "antigos").mkdir(exist_ok=True)
    _new_flow(pg)
    box = pg.locator("#canvas").bounding_box()
    x, y = box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.4
    pg.evaluate(FAKE_DROP, [x, y])
    pg.evaluate("p => window.prodataDropFolders([p])", str(folder))
    dlg = pg.locator("dialog[open]", has_text="Nova pasta de arquivos")
    dlg.wait_for(timeout=10000)
    dlg.locator(".fs-chip.on").wait_for(timeout=10000)
    dlg.locator(".fd-live .fd-file-list").wait_for(timeout=10000)
    pg.wait_for_timeout(500)
    _quiet(pg)
    shot(dlg, "pasta-solta")
    dlg.locator("details.fs-others summary").click()
    pg.wait_for_timeout(300)
    shot(dlg.locator(".fs-box"), "na-pasta")
    dlg.locator("button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)


# ---------------------------------------------------------------- RF-6041..6044: Union com várias entradas


def _union(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    _wide_panel(pg, 470)
    a, b, c = _tables(pg, [
        ("Vendas SP", ["uf", "valor"], [["SP", "1250"], ["SP", "980"]], 80, 60),
        ("Vendas MG", ["uf", "valor", "canal"], [["MG", "720", "Loja"]], 80, 200),
        ("Vendas BA", ["uf", "valor"], [["BA", "310"], ["BA", "455"]], 80, 340),
    ])  # fmt: skip
    u = pg.evaluate(
        "() => window.__A.addNode('transform.union', 420, 200, { source_column: 'origem', source_values: 'label' }).id"
    )
    _fit(pg)
    for src in (a, b, c):
        _wire(pg, src, u)
    _run(pg)
    _configure(pg, u)
    pg.locator("#leftPanel .x-pair.x-many").wait_for(timeout=10000)
    pg.locator("#leftPanel .gi-block").scroll_into_view_if_needed()
    pg.wait_for_timeout(400)
    _quiet(pg)
    right = pg.locator(f'.node[data-id="{u}"]').bounding_box()
    top = pg.locator("#leftPanel").bounding_box()
    shot(
        pg,
        "union-varias",
        clip={"x": 0, "y": top["y"], "width": right["x"] + right["width"] + 70, "height": 640},
    )
    _panel_at(pg, "details:has(> .x-head)", shot, "union-varias-explica", 640)
    _wide_panel(pg)


# ---------------------------------------------------------------- RF-6051..6056: Multiple Join


def _multiple_join(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    _wide_panel(pg, 470)
    ids = _tables(pg, [
        ("Clientes", ["id_cliente", "nome", "uf"], [["101", "Ana", "SP"], ["102", "Bruno", "RJ"], ["103", "Carla", "MG"]], 80, 60),
        ("Vendas", ["id_cliente", "valor", "uf"], [["101", "1250", "SP"], ["102", "980", "RJ"], ["102", "310", "RJ"], ["105", "720", "BA"]], 80, 200),
        ("Metas", ["id_cliente", "meta"], [["101", "1500"], ["102", "1200"], ["103", "900"]], 80, 340),
    ])  # fmt: skip
    j = pg.evaluate(
        "() => window.__A.addNode('transform.join_multi', 420, 200, { keep: 'base', allow_multiply: true }).id"
    )
    _fit(pg)
    for src in ids:
        _wire(pg, src, j)
    _run(pg)
    _configure(pg, j)
    pg.locator("#leftPanel .mk-note").wait_for(timeout=10000)
    _run(pg)
    _configure(pg, j)
    _panel_at(pg, ".field:has(.mk-wrap)", shot, "multiple-join", 400)
    pg.locator("#leftPanel .x-mj-bar").first.wait_for(timeout=10000)
    _panel_at(pg, "details:has(> .x-head)", shot, "multiple-join-explica", 720)
    # RF-6059: a conta antes de executar. Uma quarta tabela repete a chave; trocar o modo deixa a caixa por executar.
    contatos = _tables(pg, [("Contatos", ["id_cliente", "telefone"],
                             [["101", "1111"], *[["102", f"22{k}"] for k in range(6)]], 80, 480)])  # fmt: skip
    _fit(pg)
    _wire(pg, contatos[0], j)
    _run(pg)
    _configure(pg, j)
    keep = pg.locator("#leftPanel select").filter(has=pg.locator("option", has_text="Tudo de todas"))
    keep.select_option(label=keep.locator("option", has_text="Tudo de todas").inner_text())
    pg.locator("#leftPanel .mj-estimate .banner-warn").wait_for(timeout=10000)
    banner = pg.locator("#leftPanel .mj-estimate .banner")
    banner.scroll_into_view_if_needed()
    _quiet(pg)
    box, panel = banner.bounding_box(), pg.locator("#leftPanel").bounding_box()
    clip = {"x": panel["x"], "y": box["y"] - 10, "width": panel["width"], "height": box["height"] + 20}
    shot(pg, "multiple-join-conta", clip=clip)
    _wide_panel(pg)


# ---------------------------------------------------------------- RF-6021..6025: várias fontes de uma vez


def _varias_fontes(pg: Any, shot: Shot) -> None:
    for name, text in FONTES.items():
        pg.evaluate(UPLOAD, [name, text])
    pg.evaluate("() => import('/static/js/datasets.js').then((m) => m.refreshDatasets())")
    _new_flow(pg)
    pg.locator("#leftPanel .tab[data-tab=data]").click()
    pg.locator('#leftPanel input[aria-label="Buscar fonte"]').fill("_2026.csv")  # só as três (dados públicos têm 2026 na descrição)
    pg.wait_for_timeout(300)
    # Segurando o mouse na coluna dos ícones e arrastando: o retângulo marca as três (o print sai no meio do arrasto).
    icons = [pg.locator(f'#leftPanel .dataset-item[data-key="file:{n}"] .dataset-icon').bounding_box() for n in FONTES]
    top, bottom = min(icons, key=lambda b: b["y"]), max(icons, key=lambda b: b["y"])
    pg.mouse.move(top["x"] - 2, top["y"] - 4)
    pg.mouse.down()
    pg.mouse.move(top["x"] + 4, top["y"] + 10, steps=3)
    pg.mouse.move(bottom["x"] + bottom["width"] + 40, bottom["y"] + bottom["height"] - 6, steps=10)
    pg.wait_for_timeout(300)
    _quiet(pg)
    panel = pg.locator("#leftPanel").bounding_box()
    shot(
        pg,
        "varias-fontes-painel",
        clip={"x": panel["x"], "y": panel["y"], "width": panel["width"], "height": 520},
    )
    pg.mouse.up()
    pg.wait_for_timeout(200)
    pg.locator("#leftPanel .dataset-bar button", has_text="Inserir no fluxo").click()
    dlg = pg.locator("dialog[open]", has_text="Como colocar")
    dlg.wait_for(timeout=5000)
    dlg.locator('.xb-shape[data-mode="join"]').click()
    pg.wait_for_function("() => document.querySelector('dialog[open] .mi-key select')", timeout=30000)
    pg.wait_for_timeout(300)
    _quiet(pg)
    shot(dlg, "varias-fontes")
    dlg.locator("button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)
    # RF-6027: na janela Escolher a fonte do Input Data, as mesmas três marcadas.
    node = pg.evaluate("() => window.__A.addNode('io.input_data', 200, 200, {}).id")
    _configure(pg, node)
    pg.locator("#leftPanel .src-card button").first.click()
    picker = pg.locator("dialog[open]", has_text="Escolher a fonte")
    picker.wait_for(timeout=5000)
    picker.locator('input[aria-label="Buscar fonte"]').fill("_2026.csv")
    pg.wait_for_timeout(300)
    for name in FONTES:
        picker.locator(f'.sp-item[data-value="{name}"]').click(modifiers=["Control"])
    pg.wait_for_timeout(400)  # a prévia da última marcada
    pg.mouse.move(5, 5)
    _quiet(pg)
    shot(picker, "escolher-varias")
    picker.locator("button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)
