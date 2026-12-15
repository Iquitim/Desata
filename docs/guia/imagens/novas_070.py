"""Capturas das specs 069, 070 e 071 (DateTime com várias operações e duração; segurança das consultas; as
bibliotecas do Python à vista), para o guia.

- ``datetime-operacoes``: a DateTime com cinco operações; a quarta, aberta, usa as colunas convertidas em cima;
- ``datetime-duracao``: o Como funciona de Subtrair a pausa de uma duração, com as linhas de verdade;
- ``consulta-selo``: o editor de consulta com uma consulta barrada, a linha e o motivo;
- ``consultas-seguranca``: a janela Segurança das consultas, com as salvas e o selo de cada uma;
- ``conexao-limites``: os Limites de segurança do cadastro da conexão;
- ``python-secao-bibliotecas``: a seção Bibliotecas da caixa Python, com uma que vem com o programa e uma que falta;
- ``datas-brasil`` e ``datas-eua``: a mesma grade com as datas no modelo do Brasil e no dos Estados Unidos (spec 072).

Nada aqui acessa um banco de verdade: a conexão é cadastrada, mas conferir só lê o texto das consultas.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from novas_062 import CHAMADOS, UPLOAD, _configure, _flow, _new_flow, _quiet, _run

Shot = Callable[..., None]

VIAGENS = """viagem,saida,duracao,pausa
SP-RJ,06/03/2026 17:00,5:30,0:20
SP-BH,09/03/2026 10:00,8h15,0:45
RJ-VIX,10/03/2026 06:30,7:10,0:30
BH-BSB,12/03/2026 22:00,9h40,1:00
"""

STEPS = [
    {"recipe": "convert", "column": "saida", "result_type": "Datetime", "target": "saida"},
    {"recipe": "convert", "column": "duracao", "result_type": "Duration", "target": "duracao"},
    {"recipe": "convert", "column": "pausa", "result_type": "Duration", "target": "pausa"},
    {
        "recipe": "shift",
        "column": "duracao",
        "direction": "subtract",
        "shift_unit": "duration",
        "amount_column": "pausa",
        "target": "em_movimento",
    },
    {
        "recipe": "shift",
        "column": "saida",
        "direction": "add",
        "shift_unit": "duration",
        "amount_column": "duracao",
        "target": "chegada",
    },
]

CONN = {"id": "dw_vendas", "name": "DW vendas", "kind": "postgres", "host": "dw.empresa.local", "database": "vendas", "user": "leitura", "timeout_seconds": 600, "max_rows": 1_000_000}  # fmt: skip
QUERIES = {
    "vendas_mes": ("Vendas do mês", "SELECT loja, dia, valor\nFROM vendas\nWHERE dia >= '2026-03-01'"),
    "clientes": ("Clientes", "SELECT *\nFROM clientes\nORDER BY nome"),
    "metas": ("Metas por loja", "SELECT m.loja, m.meta, v.valor\nFROM metas m, vendas v"),
}
PUT = """async ([url, body]) => { const r = await fetch(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) }); if (!r.ok) throw new Error(await r.text()); }"""


def part_070(pg: Any, shot: Shot) -> None:
    pg.evaluate(UPLOAD, ["viagens.csv", VIAGENS])
    pg.evaluate(UPLOAD, ["chamados_suporte.csv", CHAMADOS])  # as datas (spec 072); também quando esta etapa roda sozinha
    pg.set_viewport_size(
        {"width": 1600, "height": 1300}
    )  # as três operações e o Como funciona, sem a barra por cima
    try:
        _datetime(pg, shot)
    finally:
        pg.set_viewport_size({"width": 1600, "height": 1000})
    _queries(pg, shot)
    _python_libs(pg, shot)
    _dates(pg, shot)


def _datetime(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    node = pg.evaluate(
        """(steps) => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 160, { dataset: 'viagens.csv', __label: 'Viagens' }).id;
        const d = A.addNode('prep.datetime', 360, 160, { steps, __label: 'Tempos da viagem' }).id;
        A.connect(i, 'out', d, 'in'); return d; }""",
        [{**s, "_ui": {"collapsed": n != 3}} for n, s in enumerate(STEPS)],  # aberta: tirar a pausa
    )
    _run(pg)
    _configure(pg, node)
    pg.locator("#leftPanel .explainer .x-table").first.wait_for(timeout=15000)
    pg.wait_for_timeout(500)
    _quiet(pg)
    shot(pg.locator("#leftPanel .list-field").first, "datetime-operacoes")
    shot(pg.locator("#leftPanel .explainer").first, "datetime-duracao")


def _queries(pg: Any, shot: Shot) -> None:
    pg.evaluate(PUT, ["/api/connections/dw_vendas", {"connection": CONN}])
    for qid, (name, query) in QUERIES.items():
        pg.evaluate(PUT, [f"/api/queries/{qid}", {"id": qid, "name": name, "connection": "dw_vendas", "mode": "query", "query": query}])  # fmt: skip
    pg.evaluate("""async () => { const C = await import('/static/js/connections.js');
      await C.refreshConnections(); await C.refreshQueries(); }""")

    # o editor: a consulta barrada, com a linha e o motivo; prévia e salvar desligados
    pg.evaluate(
        "() => import('/static/js/connections.js').then((C) => C.openQueryEditor({ connectionId: 'dw_vendas' }))"
    )
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".segment", has_text="Consulta SQL").click()
    dialog.locator("input.input").first.fill("Vendas canceladas")
    dialog.locator("textarea.code").fill(
        "SELECT pedido, valor\nFROM vendas\nWHERE status = 'cancelado';\nDELETE FROM vendas"
    )
    dialog.locator(".qg-live .qg-seal").wait_for()
    pg.wait_for_timeout(600)
    _quiet(pg)
    shot(dialog, "consulta-selo")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)

    # a janela: as salvas com o selo, a com aviso aberta
    pg.evaluate("() => import('/static/js/query_guard.js').then((m) => m.openQueryGuard())")
    dialog = pg.locator("dialog[open]").last
    dialog.locator(".qg-row").first.wait_for()
    dialog.locator(".qg-row", has_text="Metas por loja").locator(".qg-row-head").click()
    pg.wait_for_timeout(300)
    _quiet(pg)
    shot(dialog.locator(".qg-window"), "consultas-seguranca")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)

    # os limites da conexão
    conn = pg.evaluate("() => window.__S.store.connections.find((c) => c.id === 'dw_vendas')")
    pg.evaluate("(c) => import('/static/js/connections.js').then((C) => C.openConnectionDialog(c))", conn)
    limits = pg.locator("dialog[open] .qg-limits")
    limits.wait_for()
    _quiet(pg)
    shot(limits, "conexao-limites")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)


def _python_libs(pg: Any, shot: Shot) -> None:
    _new_flow(pg)
    code = "import polars as pl\nimport pyjokes\n\nsaida[1] = entrada[1]\n"
    node = pg.evaluate("(code) => window.__A.addNode('code.python', 360, 200, { codigo: code }).id", code)
    _configure(pg, node)
    section = pg.locator("#leftPanel .py-libs-block")
    section.locator(".py-lib", has_text="pyjokes").wait_for(timeout=10000)
    section.locator(".py-libs-bundled", has_text="pandas").wait_for(timeout=10000)
    _quiet(pg)
    shot(section, "python-secao-bibliotecas")


KEEP = """() => { const keep = new Set(['id', 'aberto_em', 'fechado_em']);
  const table = document.querySelector('#results .data-table');
  const names = [...table.querySelectorAll('thead th')].map((th) => th.querySelector('.th-name')?.textContent ?? '#');
  table.querySelectorAll('tr').forEach((tr, r) => { if (r > 4) { tr.remove(); return; }
    [...tr.children].forEach((cell, i) => { if (names[i] !== '#' && !keep.has(names[i])) cell.remove(); }); });
  table.querySelectorAll('colgroup').forEach((c) => c.remove());
  table.querySelectorAll('th, td').forEach((c) => { c.style.width = 'auto'; c.style.minWidth = '0'; c.style.maxWidth = 'none'; });
  Object.assign(table.style, { width: 'auto', minWidth: '0', tableLayout: 'auto' }); }"""
STYLE = """(s) => Promise.all([import('/static/js/date_style.js'), import('/static/js/store.js')])
  .then(([d, st]) => { d.setDateStyle(s, false); st.emit('numbers'); })"""


def _dates(pg: Any, shot: Shot) -> None:
    """A mesma grade nos dois modelos de Exibir › Datas (spec 072)."""
    ids = _flow(pg)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", ids["d"])
    try:
        for style, name in (("br", "datas-brasil"), ("us", "datas-eua")):
            pg.evaluate(STYLE, style)
            pg.wait_for_timeout(400)
            pg.locator("#results .tabs .tab[data-tab=data]").click()
            pg.locator("#results .data-table tbody tr").first.wait_for(timeout=15000)
            pg.locator("#results button[title^='Expandir a tabela']").click()
            pg.wait_for_timeout(500)
            pg.evaluate(KEEP)
            _quiet(pg)
            shot(pg.locator("#results .data-table"), name)
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(400)
    finally:
        pg.evaluate(STYLE, "br")
