"""Conferências da tela da spec 070 (segurança das consultas de banco): a janela, o selo do editor e os limites.

    uv run --with playwright python scripts/conferir_tela_070.py            # todas
    uv run --with playwright python scripts/conferir_tela_070.py janela     # só uma

Rode nas duas marcas (``PRODATA_MARCA``): os prints saem na pasta temporária com o nome da marca. Nada aqui acessa
um banco de verdade: conferir só lê o texto da consulta.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")
CONN = {
    "id": "c070_dw",
    "name": "DW vendas",
    "kind": "postgres",
    "host": "db.local",
    "database": "vendas",
    "user": "ana",
}
QUERIES = {
    "c070_boa": "SELECT id, valor\nFROM vendas\nWHERE dia >= '2026-01-01'",
    "c070_pesada": "SELECT *\nFROM vendas\nORDER BY valor",
}


def _shot(pg: Page, name: str, selector: str = "dialog[open]") -> None:
    shot = Path(tempfile.gettempdir()) / f"conferir-070-{BRAND}-{name}.png"
    pg.locator(selector).last.screenshot(path=str(shot))
    print(f"      print: {shot}")


def _seed(pg: Page) -> None:
    """Uma conexão e duas consultas salvas. Salvar confere a consulta, mas não abre o banco."""
    pg.evaluate(base.PUT, ["/api/connections/c070_dw", {"connection": CONN}])
    for qid, query in QUERIES.items():
        body = {"id": qid, "name": qid.replace("c070_", "Vendas "), "connection": "c070_dw", "mode": "query", "query": query}  # fmt: skip
        pg.evaluate(base.PUT, [f"/api/queries/{qid}", body])
    pg.evaluate("""async () => { const C = await import('/static/js/connections.js');
      await C.refreshConnections(); await C.refreshQueries(); }""")


def _close(pg: Page) -> None:
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)


def janela(pg: Page) -> None:
    """RF-7022/7023/7024: aberta pela busca, as salvas com o selo, e a área de colar com a escolha do banco."""
    _seed(pg)
    pg.keyboard.press("Control+k")
    pg.locator(".cmd-input").fill("segurança")
    pg.wait_for_timeout(200)
    pg.locator(".cmd-input").press("Enter")
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".qg-row").first.wait_for()
    check("a busca abre a janela", "Segurança das consultas" in dialog.locator("h2").inner_text())
    intro = dialog.locator(".qg-intro").inner_text()
    check("diz que não acessa o banco e recomenda usuário só de leitura", "sem acessar o banco" in intro and "só com permissão de leitura" in intro, intro)  # fmt: skip
    rows = dialog.locator(".qg-row")
    names = [rows.nth(i).locator(".qg-row-head b").inner_text() for i in range(rows.count())]
    check("a com aviso vem primeiro", names.index("Vendas pesada") < names.index("Vendas boa"), names)
    pesada = dialog.locator(".qg-row", has_text="Vendas pesada")
    check("selo Atenção na pesada", pesada.locator(".qg-seal").inner_text().strip() == "Atenção")
    check("selo Segura na boa", dialog.locator(".qg-row", has_text="Vendas boa").locator(".qg-seal").inner_text().strip() == "Segura")  # fmt: skip
    pesada.locator(".qg-row-head").click()
    body = pesada.locator(".qg-row-body").inner_text()
    check("aberta, mostra o aviso e como resolver", "Lê as tabelas inteiras" in body and "Filtre no WHERE" in body, body)  # fmt: skip
    check("e o SQL", "ORDER BY valor" in pesada.locator(".qg-sql").inner_text())
    _shot(pg, "janela-salvas")

    dialog.get_by_role("tab", name="Conferir uma consulta").click()
    area = dialog.locator(".qg-area")
    dialog.locator("select[aria-label='Banco']").select_option("odbc")
    area.fill("SELECT 1 /*!; DROP TABLE x */")
    pg.wait_for_timeout(700)
    live = dialog.locator(".qg-live")
    check("ODBC: comentário executável é barrado", live.locator(".qg-seal").inner_text().strip() == "Barrada", live.inner_text())  # fmt: skip
    check("e diz em que leitura", "Lida como MySQL" in live.inner_text(), live.inner_text())
    dialog.locator("select[aria-label='Banco']").select_option("mssql")
    pg.wait_for_timeout(700)
    check("no SQL Server é só comentário", live.locator(".qg-seal").inner_text().strip() == "Segura", live.inner_text())  # fmt: skip
    area.fill("UPDATE vendas SET valor = 0")
    pg.wait_for_timeout(700)
    check("UPDATE sem WHERE explica o risco", "TODAS as linhas" in live.inner_text(), live.inner_text())
    _shot(pg, "janela-colar")
    _close(pg)


def editor(pg: Page) -> None:
    """RF-7021: o selo ao vivo no editor; barrada desliga a prévia e o salvar; clicar leva até a linha."""
    _seed(pg)
    pg.evaluate(
        "() => import('/static/js/connections.js').then((C) => C.openQueryEditor({ connectionId: 'c070_dw' }))"
    )
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".segment", has_text="Consulta SQL").click()
    box = dialog.locator("textarea.code")
    box.fill("SELECT a\nFROM vendas\nWHERE a = 1\n  DELETE FROM vendas")
    pg.wait_for_timeout(700)
    live = dialog.locator(".qg-live")
    check(
        "barrada enquanto escreve",
        live.locator(".qg-seal").inner_text().strip() == "Barrada",
        live.inner_text(),
    )
    check("diz a linha", "linha 4" in live.inner_text(), live.inner_text())
    preview = dialog.get_by_role("button", name="Pré-visualizar")
    save = dialog.get_by_role("button", name="Salvar e adicionar ao fluxo")
    check("prévia desligada", preview.is_disabled())
    check("salvar desligado", save.is_disabled())
    _shot(pg, "editor-barrada")
    live.locator("button.qg-pick").first.click()
    start = pg.evaluate("() => document.querySelector('dialog[open] textarea.code').selectionStart")
    check(
        "clicar leva até a linha do problema", start == len("SELECT a\nFROM vendas\nWHERE a = 1\n  "), start
    )
    box.fill("SELECT a\nFROM vendas\nWHERE a = 1")
    pg.wait_for_timeout(700)
    check(
        "corrigida, fica Segura", live.locator(".qg-seal").inner_text().strip() == "Segura", live.inner_text()
    )
    check("prévia volta", preview.is_enabled())
    check("salvar volta", save.is_enabled())
    _close(pg)


def limites(pg: Page) -> None:
    """RF-7012/7016: conexão nova com 10 minutos; a nota muda com o banco; conexão antiga continua sem limite."""
    _seed(pg)
    pg.evaluate("() => import('/static/js/connections.js').then((C) => C.openConnectionDialog())")
    dialog = pg.locator("dialog[open]").last
    fieldset = dialog.locator(".qg-limits")
    check("seção Limites de segurança", "Limites de segurança" in fieldset.inner_text())
    timeout = fieldset.locator("select[aria-label='Tempo máximo']")
    check("conexão nova vem com 10 minutos", timeout.input_value() == "600", timeout.input_value())
    note = fieldset.locator(".qg-kind-note")
    check(
        "PostgreSQL: encerra no servidor",
        "encerrado no próprio servidor" in note.inner_text(),
        note.inner_text(),
    )
    _shot(pg, "limites-postgres", "dialog[open] .qg-limits")
    parallel = fieldset.locator("select[aria-label='Consultas ao mesmo tempo']")
    check("a fila vem com 2 ao mesmo tempo", parallel.input_value() == "2", parallel.input_value())
    unlimited = fieldset.locator(".qg-unlimited")
    check("com tempo, sem o alerta de Sem limite", unlimited.is_hidden())
    timeout.select_option("0")
    check("Sem limite mostra o alerta", unlimited.is_visible() and "por horas" in unlimited.inner_text())
    _shot(pg, "limites-sem-limite", "dialog[open] .qg-limits")
    timeout.select_option("600")
    dialog.locator("select.input").nth(0).select_option("mssql")
    check("SQL Server: tempo no servidor e Parar", "vale no servidor pelo driver" in note.inner_text(), note.inner_text())  # fmt: skip
    dialog.locator("select.input").nth(0).select_option("odbc")
    check("ODBC: depende do driver", "dependem do driver" in note.inner_text(), note.inner_text())
    _close(pg)

    old = pg.evaluate("() => window.__S.store.connections.find((c) => c.id === 'c070_dw')")
    pg.evaluate("(c) => import('/static/js/connections.js').then((C) => C.openConnectionDialog(c))", old)
    dialog = pg.locator("dialog[open]").last
    value = dialog.locator("select[aria-label='Tempo máximo']").input_value()
    check("conexão sem os campos ganha 10 minutos", value == "600", value)
    dialog.locator("select[aria-label='Máximo de linhas']").select_option("1000000")
    dialog.locator("select[aria-label='Consultas ao mesmo tempo']").select_option("1")
    dialog.locator(".qg-limits .switch").click()
    dialog.get_by_role("button", name="Salvar").click()
    pg.wait_for_timeout(600)
    saved = pg.evaluate(
        "async () => (await (await fetch('/api/connections')).json()).find((c) => c.id === 'c070_dw')"
    )
    check("salva o máximo de linhas, a fila e Exigir filtro", (saved["max_rows"], saved["require_filter"], saved["timeout_seconds"], saved["max_parallel"]) == (1_000_000, True, 600, 1), saved)  # fmt: skip


def aviso(pg: Page) -> None:
    """RF-7031: conexão antiga, gravada sem o tempo máximo, ganha 10 minutos e o aviso aparece uma vez."""
    shown = pg.evaluate("""async () => {
      const Q = await import('/static/js/query_guard.js');
      const real = window.fetch;
      window.fetch = (url, opts) => String(url).endsWith('/api/connections/limits-notice')
        ? Promise.resolve(new Response(JSON.stringify({ names: ['DW vendas', 'ERP'] }), { headers: { 'Content-Type': 'application/json' } }))
        : real(url, opts);
      await Q.showLimitsNotice();
      window.fetch = real;
      return true; }""")
    dialog = pg.locator("dialog[open]").last
    text = dialog.inner_text()
    check(
        "o aviso lista as conexões",
        shown and "DW vendas e ERP ganharam o tempo máximo de 10 minutos" in text,
        text,
    )
    check(
        "e conta da fila e do Parar", "2 consultas ao mesmo tempo" in text and "Parar cancela" in text, text
    )
    _shot(pg, "aviso-limites")
    dialog.get_by_role("button", name="Entendi").click()
    pg.wait_for_timeout(300)
    again = pg.evaluate(
        "async () => { const Q = await import('/static/js/query_guard.js'); await Q.showLimitsNotice(); return document.querySelectorAll('dialog[open]').length; }"
    )
    check("não aparece de novo na mesma sessão", again == 0, again)


CHECKS_070 = {"janela": janela, "editor": editor, "limites": limites, "aviso": aviso}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_070)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_070)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
