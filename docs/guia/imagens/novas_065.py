"""Capturas da spec 065 (caixa Python e arquivos de texto fora do comum), para o guia.

- ``python-painel``: a caixa Python com o modelo Cartão de ponto: o editor, as saídas e o arquivo de exemplo;
- ``python-testar``: o Testar com a contagem das linhas do arquivo e a saída ``nao_entendidas`` destacada;
- ``python-selo``: a caixa com o selo Aguardando aprovação no canvas;
- ``python-aprovar``: a janela Aprovar o código, com os pontos de atenção e a diferença para o último aprovado;
- ``python-bibliotecas``: a janela Python… com o plano de uma biblioteca (de um .whl, sem rede) e o aviso;
- ``texto-regua``: a prévia de um texto de largura fixa, com a régua e as colunas;
- ``texto-xml``: a árvore do XML, com o elemento que se repete escolhido.
"""

from __future__ import annotations

import base64
import hashlib
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

Shot = Callable[..., None]

UPLOAD = """async ([name, text]) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
  fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); }"""

ARRIVED = """import os
import subprocess

tabela = entrada[1]
os.remove("C:/temp/velho.txt")
subprocess.run(["notepad.exe"])
saida[1] = tabela
"""

FIXED = (
    "12345678901JOSE DA SILVA       0000012,5020261201\n"
    "98765432100MARIA SOUZA         0000300,0020261202\n"
    "11122233344ANA PAULA           0000045,9920261203\n"
    "55566677788PEDRO ALVES         0001000,0020261204\n"
    "66655544433CARLA MENDES        0000078,1020261205\n"
)
LAYOUT = "cpf, 1, 11\nnome, 12, 20\nvalor, 32, 10\ndata, 42, 8"

XML = """<?xml version="1.0" encoding="UTF-8"?>
<notas>
  <nota numero="101" serie="A"><cliente>José Almeida</cliente><item>caneta</item><item>lápis</item><total>10,50</total></nota>
  <nota numero="102" serie="A"><cliente>Ana Souza</cliente><item>papel A4</item><total>32,00</total></nota>
  <nota numero="103" serie="B"><cliente>Bia Lima</cliente><item>régua</item><total>4,90</total></nota>
</notas>
"""


def _new_flow(pg: Any) -> None:
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)


def _run(pg: Any) -> None:
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.wait_for_timeout(500)


def _configure(pg: Any, node_id: str) -> None:
    pg.evaluate("id => { window.__S.select(null); window.__S.select(id); }", node_id)
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(700)


def _node_box(pg: Any, node_id: str, pad: int = 30) -> dict[str, float]:
    return dict(
        pg.evaluate(
            """([id, pad]) => { const r = document.querySelector(`.node[data-id="${id}"]`).getBoundingClientRect();
              return { x: r.left - pad - 20, y: r.top - pad, width: r.width + 2 * pad + 40, height: r.height + 2 * pad }; }""",
            [node_id, pad],
        )
    )


def part_065(pg: Any, shot: Shot, tmp: Path) -> None:
    pg.set_viewport_size({"width": 1600, "height": 1500})  # o painel da caixa Python é comprido
    try:
        _python_box(pg, shot)
        _approval(pg, shot)
    finally:
        pg.set_viewport_size({"width": 1600, "height": 1000})
    _libraries(pg, shot, tmp)
    _ruler(pg, shot)
    _xml(pg, shot)


def _python_box(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    node = pg.evaluate("() => window.__A.addNode('code.python', 360, 200, { __label: 'Cartão de ponto' }).id")
    _configure(pg, node)
    pg.locator(".py-toolbar button", has_text="Modelos").click()
    pg.locator(".menu .menu-item", has_text="Cartão de ponto").click()
    pg.wait_for_timeout(1500)
    _run(pg)
    pg.evaluate("() => document.documentElement.style.setProperty('--left-w', '620px')")  # o código à vista
    _configure(pg, node)
    pg.wait_for_timeout(600)
    pg.locator(".py-area").evaluate("e => { e.scrollTop = 0; }")
    panel = pg.locator("#leftPanel .py-panel")
    box = panel.bounding_box()
    tools = pg.locator("#leftPanel .py-block").first.bounding_box()
    status = pg.locator("#statusbar").bounding_box()
    assert box and tools and status
    bottom = min(tools["y"] + tools["height"] + 8, status["y"] - 1)  # sem a barra de status
    shot(
        pg,
        "python-painel",
        clip={
            "x": box["x"] - 8,
            "y": box["y"] - 8,
            "width": box["width"] + 16,
            "height": bottom - box["y"] + 8,
        },
    )
    pg.evaluate("() => document.documentElement.style.removeProperty('--left-w')")
    pg.locator(".py-try button", has_text="Testar").click()
    pg.locator(".py-stats").wait_for(timeout=60000)
    pg.wait_for_timeout(400)
    tried = pg.locator("#leftPanel .py-try")
    tried.scroll_into_view_if_needed()
    shot(tried, "python-testar")


def _approval(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    ids = pg.evaluate(
        """(code) => { const A = window.__A;
          const t = A.addNode('io.text_input', 120, 200, { __label: 'Pedidos', table: { columns: ['id', 'valor'], rows: [['1', '10'], ['2', '20']] } }).id;
          const py = A.addNode('code.python', 420, 200, { __label: 'Limpeza recebida', codigo: code }).id;
          A.connect(t, 'out', py, 'in1'); return { t, py }; }""",
        ARRIVED,
    )
    badge = pg.locator(".node-approval")
    badge.wait_for(timeout=10000)
    pg.evaluate("() => window.__S.select(null)")
    pg.wait_for_timeout(300)
    shot(pg, "python-selo", clip=_node_box(pg, ids["py"]))
    # aprovado uma vez; depois o código muda fora do editor (como um arquivo recebido de novo): a diferença aparece
    badge.click()
    pg.locator("dialog[open] button", has_text="Aprovar este código").click()
    pg.wait_for_timeout(800)
    pg.evaluate(
        """(id) => window.__A.updateConfig(id, ['codigo'], window.__S.store.workflow.nodes.find((n) => n.id === id).config.codigo
          .replace('notepad.exe', 'C:/Ferramentas/limpa.exe'))""",
        ids["py"],
    )
    pg.evaluate("() => window.__S.emit('workflow:changed', { structural: true })")
    badge.wait_for(timeout=10000)
    badge.click()
    dlg = pg.locator("dialog[open]")
    dlg.locator(".py-diff").wait_for()
    pg.wait_for_timeout(300)
    shot(dlg, "python-aprovar")
    pg.keyboard.press("Escape")


def _wheel(folder: Path, name: str = "rapidfuzz_demo", version: str = "3.10.1") -> Path:
    """Uma roda pura mínima, para o plano sem rede."""
    dist = f"{name}-{version}.dist-info"
    files = {
        f"{name}/__init__.py": "VALOR = 42\n",
        f"{dist}/METADATA": f"Metadata-Version: 2.1\nName: {name.replace('_', '-')}\nVersion: {version}\nSummary: Comparação aproximada de textos\n",
        f"{dist}/WHEEL": "Wheel-Version: 1.0\nGenerator: guia\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{dist}/top_level.txt": f"{name}\n",
    }
    record = []
    for path, text in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest()).rstrip(b"=").decode()
        record.append(f"{path},sha256={digest},{len(text.encode())}")
    files[f"{dist}/RECORD"] = "\n".join([*record, f"{dist}/RECORD,,"]) + "\n"
    folder.mkdir(parents=True, exist_ok=True)
    wheel = folder / f"{name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as zf:
        for path, text in files.items():
            zf.writestr(path, text)
    return wheel


def _libraries(pg: Any, shot: Shot, tmp: Path) -> None:
    wheel = _wheel(tmp / "rodas-065")
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Python: bibliotecas e códigos aprovados…").click()
    dlg = pg.locator("dialog[open]").first
    dlg.locator(".py-window").wait_for()
    dlg.locator("button", has_text="De um arquivo .whl").click()
    ask = pg.locator("dialog[open]").last
    ask.locator("input").fill(str(wheel))
    ask.locator("input").press("Enter")
    dlg.locator(".py-plan-table").wait_for(timeout=120000)
    pg.wait_for_timeout(300)
    pg.evaluate("() => document.activeElement?.blur()")  # sem o anel de foco no print
    shot(dlg, "python-bibliotecas")
    dlg.locator(".py-plan button", has_text="Cancelar").click()
    pg.keyboard.press("Escape")


def _preview(pg: Any, name: str, text: str) -> Any:
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.evaluate(UPLOAD, [name, text])
    pg.evaluate("n => import('/static/js/datasets.js').then((m) => m.openPreview(n))", name)
    dlg = pg.locator("dialog[open]")
    dlg.locator(".preview-table table").wait_for(timeout=20000)
    return dlg


def _ruler(pg: Any, shot: Shot) -> None:
    dlg = _preview(pg, "folha_pagamento.dat", FIXED)
    dlg.locator(".fr-stage").wait_for(timeout=20000)
    dlg.locator(".fr-tools button", has_text="Colar leiaute").click()
    paste = pg.locator("dialog[open]").last
    paste.locator("textarea").fill(LAYOUT)
    paste.locator("button", has_text="Usar este leiaute").click()
    pg.wait_for_timeout(1500)
    dlg.evaluate(
        "d => [...d.querySelectorAll('label, .field-label')]"
        ".find((e) => e.textContent.trim().startsWith('Ignorar linhas que começam'))?.scrollIntoView({ block: 'start' })"
    )  # o campo de cima inteiro, e a régua com as colunas embaixo
    pg.wait_for_timeout(300)
    pg.evaluate("() => document.activeElement?.blur()")  # sem o anel de foco no print
    shot(dlg, "texto-regua")
    pg.keyboard.press("Escape")


def _xml(pg: Any, shot: Shot) -> None:
    dlg = _preview(pg, "notas_fiscais.xml", XML)
    dlg.locator(".xt-tree").wait_for(timeout=20000)
    pg.wait_for_timeout(400)
    pg.evaluate("() => document.activeElement?.blur()")  # sem o anel de foco no print
    shot(dlg, "texto-xml")
    pg.keyboard.press("Escape")
