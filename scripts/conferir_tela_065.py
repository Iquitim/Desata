"""Conferências da tela da spec 065 (caixa Python), com o servidor do ``conferir_tela.py``.

uv run --with playwright python scripts/conferir_tela_065.py            # todas
uv run --with playwright python scripts/conferir_tela_065.py aprovar    # só algumas

painel: o editor com as colunas da entrada, sem selo numa caixa nova; aprovar: código que chegou de fora mostra o
selo na caixa, a janela Aprovar o código com os pontos de atenção e, depois de mudar fora, a diferença; testar: o
Testar com amostra e a linha do erro marcada; janela: Arquivo › Python: bibliotecas e códigos aprovados… com as abas Bibliotecas e Códigos aprovados.
Os prints ficam na pasta temporária, nos dois temas.
"""

from __future__ import annotations

import base64
import hashlib
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

check = base.check

ARRIVED = """import os
import subprocess

tabela = entrada[1]
os.remove("C:/temp/velho.txt")
subprocess.run(["notepad.exe"])
saida[1] = tabela
"""

BUILD = """async ({ code }) => {
  const A = window.__A;
  const t = A.addNode('io.text_input', 120, 200, { table: { columns: ['nome', 'valor'], rows: [['ana', '10'], ['bia', '20'], ['caio', '30']] } }).id;
  const py = A.addNode('code.python', 420, 200, code ? { codigo: code } : {}).id;
  A.connect(t, 'out', py, 'in1');
  return { t, py };
}"""


def _shots(pg: Page, name: str, target: str | None = None) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-{name}-{theme}.png"
        (pg.locator(target).first if target else pg).screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _build(pg: Page, code: str = "") -> dict[str, str]:
    base.new_flow(pg)
    ids = pg.evaluate(BUILD, {"code": code})
    pg.wait_for_timeout(1200)  # o selo pergunta ao servidor com atraso
    return ids


def painel(pg: Page) -> None:
    ids = _build(pg)
    check(
        "caixa nova, com o código inicial, não pede aprovação", pg.locator(".node-approval").count() == 0, ""
    )
    base.run(pg)
    base.configure(pg, ids["py"])
    panel = pg.locator(".py-panel")
    check("o painel da caixa Python aparece", panel.count() == 1, "")
    side = pg.locator(".py-side-col").all_inner_texts()
    check("as colunas da entrada ficam ao lado do editor", any("nome" in s for s in side), side)
    area = pg.locator(".py-area")
    area.click()
    pg.keyboard.press("Control+End")
    pg.keyboard.type("\nprint('linhas:', len(tabela))")
    pg.wait_for_timeout(1500)
    code = pg.evaluate(
        "id => window.__S.store.workflow.nodes.find((n) => n.id === id).config.codigo", ids["py"]
    )
    check("digitar no editor grava o código da caixa", "print('linhas:'" in code, code[-60:])
    check("o código escrito aqui continua aprovado", pg.locator(".node-approval").count() == 0, "")
    check("as cores do código aparecem", pg.locator(".py-hl .py-help").count() > 0, "")
    _shots(pg, "065-painel", "#leftPanel")
    pg.locator(".py-toolbar button", has_text="Tela grande").click()
    big = pg.locator("dialog[open] .py-large")
    big.wait_for()
    width = big.evaluate("e => e.getBoundingClientRect().width")
    check("a Tela grande usa a largura da janela", width > 900, width)
    _shots(pg, "065-tela-grande", "dialog[open]")
    pg.keyboard.press("Escape")


def aprovar(pg: Page) -> None:
    ids = _build(pg, ARRIVED)
    badge = pg.locator(".node-approval")
    badge.wait_for(timeout=5000)
    check("código que chegou de fora mostra o selo na caixa", badge.count() == 1, "")
    _shots(pg, "065-selo", "#canvas")
    badge.click()
    dlg = pg.locator("dialog[open]")
    dlg.locator(".py-review").wait_for()
    points = dlg.locator(".py-points li").all_inner_texts()
    check("os pontos de atenção aparecem com a linha", any("Linha 5" in p for p in points), points)
    check("a frase do RF-6512 está na janela", "não consegue impedir" in dlg.inner_text(), "")
    check("sem aprovação anterior, não há diferença", dlg.locator(".py-diff").count() == 0, "")
    _shots(pg, "065-aprovar", "dialog[open]")
    dlg.locator("button", has_text="Aprovar este código").click()
    pg.wait_for_timeout(800)
    check("aprovar tira o selo", pg.locator(".node-approval").count() == 0, "")
    # o código muda fora do editor (como um arquivo recebido de novo): volta a pedir aprovação, com a diferença
    pg.evaluate(
        "id => window.__A.updateConfig(id, ['codigo'], window.__S.store.workflow.nodes.find((n) => n.id === id).config.codigo.replace('notepad.exe', 'calc.exe'))",
        ids["py"],
    )
    pg.evaluate("() => window.__S.emit('workflow:changed', { structural: true })")
    badge.wait_for(timeout=5000)
    check("mudar o código fora volta a pedir aprovação", badge.count() == 1, "")
    badge.click()
    dlg.locator(".py-diff").wait_for()
    added = dlg.locator(".py-diff-add").all_inner_texts()
    removed = dlg.locator(".py-diff-del").all_inner_texts()
    check(
        "a diferença mostra a linha que entrou e a que saiu",
        any("calc.exe" in a for a in added) and any("notepad.exe" in r for r in removed),
        (added, removed),
    )
    _shots(pg, "065-diferenca", "dialog[open]")
    pg.keyboard.press("Escape")


def testar(pg: Page) -> None:
    ids = _build(pg, "tabela = entrada[1]\nprint('oi')\nsaida[1] = tabela.filter(pl.col('valor') > 10)\n")
    base.run(pg)
    pg.wait_for_timeout(1200)
    if pg.locator(".node-approval").count():  # escrito pelo teste: aprova como a pessoa faria
        pg.locator(".node-approval").click()
        pg.locator("dialog[open] button", has_text="Aprovar este código").click()
        pg.wait_for_timeout(600)
    base.configure(pg, ids["py"])
    pg.locator(".py-try button", has_text="Testar").click()
    pg.locator(".py-out, .py-try-out .banner").first.wait_for(timeout=60000)
    head = pg.locator(".py-out-head").first.inner_text()
    check("o Testar mostra a saída com as linhas", "2 linhas" in head, head)
    _shots(pg, "065-testar", "#leftPanel")
    area = pg.locator(".py-area")
    area.click()
    pg.keyboard.press("Control+End")
    pg.keyboard.type("\nx = 1 / 0")
    pg.wait_for_timeout(900)
    pg.locator(".py-try button", has_text="Testar").click()
    pg.locator(".py-try-out .banner-error").wait_for(timeout=60000)
    check("o erro marca a linha no editor", pg.locator(".py-gutter .py-bad").count() == 1, "")
    _shots(pg, "065-erro", "#leftPanel")


def modelos(pg: Page) -> None:
    ids = _build(pg)
    base.configure(pg, ids["py"])
    pg.locator(".py-toolbar button", has_text="Modelos").click()
    pg.locator(".menu .menu-item", has_text="Cartão de ponto").click()
    pg.wait_for_timeout(1500)
    cfg = pg.evaluate("id => window.__S.store.workflow.nodes.find((n) => n.id === id).config", ids["py"])
    check(
        "o modelo traz o código, as saídas e o arquivo de exemplo",
        cfg["saidas"] == 2 and cfg["nomes"] == ["marcacoes", "nao_entendidas"] and len(cfg["arquivos"]) == 1,
        {k: cfg[k] for k in ("saidas", "nomes", "arquivos")},
    )
    check("o modelo escrito aqui não pede aprovação", pg.locator(".node-approval").count() == 0, "")
    pg.locator(".py-files button[title='Ver o texto do arquivo']").click()
    pg.locator(".py-text-body").wait_for(timeout=10000)
    check("o Texto do arquivo mostra as linhas numeradas", pg.locator(".py-text-line").count() > 10, "")
    base.run(pg)
    base.configure(pg, ids["py"])
    pg.locator(".py-try button", has_text="Testar").click()
    pg.locator(".py-stats").wait_for(timeout=60000)
    stats = pg.locator(".py-stats").inner_text()
    check("o Testar conta as linhas do arquivo e o que virou registro", "viraram registro" in stats, stats)
    check(
        "a saída nao_entendidas aparece destacada",
        pg.locator(".py-out-left .py-out-head", has_text="nao_entendidas").count() == 1,
        "",
    )
    _shots(pg, "065-modelo", "#leftPanel")


def janela(pg: Page) -> None:
    _build(pg, ARRIVED)
    pg.locator(".node-approval").click()
    pg.locator("dialog[open] button", has_text="Aprovar este código").click()
    pg.wait_for_timeout(600)
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Python: bibliotecas e códigos aprovados…").click()
    dlg = pg.locator("dialog[open]")
    dlg.locator(".py-window").wait_for()
    dlg.locator(".py-lib-list, .py-installed .field-help").first.wait_for(timeout=10000)
    text = dlg.inner_text()
    check("a aba Bibliotecas mostra as do programa", "polars" in text and "Python 3" in text, text[:200])
    _shots(pg, "065-bibliotecas", "dialog[open]")
    dlg.locator(".segment", has_text="Códigos aprovados").click()
    dlg.locator(".py-approved li").first.wait_for()
    dlg.locator(".py-approved-wrap input").fill(pg.evaluate("() => window.__S.store.workflow.id"))
    items = dlg.locator(".py-approved li").count()
    check("a aba Códigos aprovados lista o aprovado", items == 1, items)
    _shots(pg, "065-aprovados", "dialog[open]")
    dlg.locator(".py-approved button", has_text="Revogar").click()
    pg.locator("dialog[open] .btn-danger", has_text="Revogar").click()
    pg.wait_for_timeout(1000)
    check("revogar volta a pedir aprovação", pg.locator(".node-approval").count() == 1, "")


FIXED = (
    "12345678901JOSE DA SILVA       0000012,5020261201\n"
    "98765432100MARIA SOUZA         0000300,0020261202\n"
    "11122233344ANA PAULA           0000045,9920261203\n"
    "55566677788PEDRO ALVES         0001000,0020261204\n"
)
XML = """<?xml version="1.0"?>
<notas>
  <nota numero="1"><cliente>José</cliente><item>caneta</item><item>lápis</item></nota>
  <nota numero="2"><cliente>Ana</cliente><item>papel</item></nota>
  <nota numero="3"><cliente>Bia</cliente><item>régua</item></nota>
</notas>
"""


def _preview(pg: Page, name: str, text: str) -> None:
    pg.evaluate(base.UPLOAD, [name, text])
    pg.evaluate("n => import('/static/js/datasets.js').then((m) => m.openPreview(n))", name)
    pg.locator("dialog[open] .preview-table table").wait_for(timeout=20000)


def regua(pg: Page) -> None:
    _preview(pg, "folha.txt", FIXED)  # .txt: o programa lê como CSV e sugere a largura fixa pelo conteúdo
    dlg = pg.locator("dialog[open]")
    hint = dlg.locator(".mode-hint")
    check(
        "o programa sugere ler como largura fixa",
        hint.count() == 1 and "largura fixa" in hint.inner_text(),
        "",
    )
    hint.locator("button").click()
    dlg.locator(".fr-stage").wait_for(timeout=20000)
    pg.wait_for_timeout(600)
    cols = dlg.locator(".fr-col").count()
    check("a régua mostra os cortes sugeridos", cols >= 2, cols)
    heads = dlg.locator(".preview-table th").count()
    check("a prévia tem uma coluna por faixa", heads == cols, (heads, cols))
    _shots(pg, "065-regua", "dialog[open]")
    stage = dlg.locator(".fr-stage")
    box = stage.bounding_box()
    cw = pg.evaluate(
        "() => { const s = document.createElement('span'); s.className = 'fr-probe'; s.textContent = '0'.repeat(50);"
        " document.querySelector('.fr').append(s); const w = s.getBoundingClientRect().width / 50; s.remove(); return w; }"
    )
    assert box is not None
    pg.mouse.click(box["x"] + 8 + 3 * cw + 1, box["y"] + 30)  # um corte antes da 4ª posição
    pg.wait_for_timeout(900)
    after = dlg.locator(".fr-col").count()
    check("clicar na régua põe um corte (uma coluna a mais)", after == cols + 1, (cols, after))
    first = dlg.locator(".fr-col input").first
    first.fill("cpf_inicio")
    first.press("Tab")
    pg.wait_for_timeout(900)
    names = dlg.locator(".preview-table th").all_inner_texts()
    check(
        "o nome da faixa vira o nome da coluna",
        any("cpf_inicio" in n for n in names),
        (names[:5], dlg.locator(".preview-meta").inner_text()),
    )
    dlg.locator(".fr-tools button", has_text="Colar leiaute").click()
    paste = pg.locator("dialog[open]").last
    paste.locator("textarea").fill("cpf, 1, 11\nnome, 12, 20\nvalor, 32, 10\ndata, 42, 8")
    paste.locator("button", has_text="Usar este leiaute").click()
    pg.wait_for_timeout(1200)
    names = dlg.locator(".preview-table th").all_inner_texts()
    check(
        "colar o leiaute troca as colunas",
        [n.split("\n")[0] for n in names[:4]] == ["cpf", "nome", "valor", "data"],
        names[:4],
    )
    check("nenhum 'null' escrito na janela", "null" not in dlg.inner_text(), "")
    _shots(pg, "065-leiaute", "dialog[open]")
    pg.keyboard.press("Escape")
    base.new_flow(pg)
    node = pg.evaluate(
        "() => window.__A.addNode('io.input_data', 200, 200, { dataset: 'folha.txt', format: 'fixed' }).id"
    )
    base.configure(pg, node)
    pg.locator("#leftPanel .fr-stage").wait_for(timeout=20000)
    check("a régua aparece também no painel da caixa", pg.locator("#leftPanel .fr-col").count() >= 2, "")


def xml(pg: Page) -> None:
    _preview(pg, "notas.xml", XML)
    dlg = pg.locator("dialog[open]")
    dlg.locator(".xt-tree").wait_for(timeout=20000)
    chosen = dlg.locator(".xt-node.on").inner_text()
    check("a árvore do XML marca o elemento sugerido", "<nota>" in chosen and "sugerido" in chosen, chosen)
    names = [n.split("\n")[0] for n in dlg.locator(".preview-table th").all_inner_texts()]
    check(
        "cada nota vira uma linha com os atributos e filhos",
        names[:3] == ["numero", "cliente", "item"],
        names,
    )
    dlg.locator(".xt-node", has_text="<item>").click()
    pg.wait_for_timeout(1200)
    rows = dlg.locator(".preview-table tbody tr").count()
    check("escolher outro elemento muda as linhas", rows == 4, rows)
    _shots(pg, "065-xml", "dialog[open]")
    pg.keyboard.press("Escape")


def _wheel(folder: Path, name: str = "demo_lib", version: str = "1.0") -> Path:
    """Uma roda pura mínima, com ``RECORD`` correto: instalar sem rede."""
    dist = f"{name}-{version}.dist-info"
    files = {
        f"{name}/__init__.py": "VALOR = 42\n",
        f"{dist}/METADATA": f"Metadata-Version: 2.1\nName: {name.replace('_', '-')}\nVersion: {version}\nSummary: Biblioteca de teste\n",
        f"{dist}/WHEEL": "Wheel-Version: 1.0\nGenerator: teste\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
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


def instalar(pg: Page) -> None:
    wheel = _wheel(Path(tempfile.mkdtemp(prefix="conferir-roda-")))
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Python: bibliotecas e códigos aprovados…").click()
    dlg = pg.locator("dialog[open]").first
    dlg.locator(".py-window").wait_for()
    dlg.locator("button", has_text="De um arquivo .whl").click()
    ask = pg.locator("dialog[open]").last
    ask.locator("input").fill(str(wheel))
    ask.locator("input").press("Enter")
    dlg.locator(".py-plan-table").wait_for(timeout=120000)
    rows = dlg.locator(".py-plan-table tbody tr").all_inner_texts()
    check("o plano mostra o que vem, com a versão", any("demo-lib" in r and "1.0" in r for r in rows), rows)
    check(
        "o aviso de permissões aparece antes de instalar",
        "mesmas permissões que você" in dlg.inner_text(),
        "",
    )
    check("o plano de um .whl não escreve 'null'", "null" not in dlg.inner_text(), "")
    _shots(pg, "065-plano", "dialog[open]")
    dlg.locator(".py-plan .btn-primary", has_text="Instalar").click()
    dlg.locator(".py-lib-list li", has_text="demo-lib").wait_for(timeout=120000)
    check("depois de instalar, a biblioteca aparece na lista", True)
    _shots(pg, "065-instalada", "dialog[open]")
    dlg.locator(".py-lib-list li", has_text="demo-lib").locator("button", has_text="Remover").click()
    pg.locator("dialog[open] .btn-danger", has_text="Remover").click()
    dlg.locator(".py-installed .field-help").wait_for(timeout=30000)
    check("remover tira a biblioteca", dlg.locator(".py-lib-list li").count() == 0, "")


CHECKS_065 = {
    "painel": painel,
    "aprovar": aprovar,
    "testar": testar,
    "modelos": modelos,
    "janela": janela,
    "instalar": instalar,
    "regua": regua,
    "xml": xml,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_065)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_065)
    sys.argv = [sys.argv[0], *chosen]
    started = time.time()
    code = base.main()
    print(f"({time.time() - started:.0f} s)")
    return code


if __name__ == "__main__":
    sys.exit(main())
