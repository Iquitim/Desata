"""Conferências da tela da spec 066 (vista Dados com muitas fontes), com o servidor do ``conferir_tela.py``.

uv run --with playwright python scripts/conferir_tela_066.py            # todas
uv run --with playwright python scripts/conferir_tela_066.py lista      # só algumas

Cada conferência povoa a vista com 300 fontes de exemplo: séries de arquivos (fechamento_jan … dez, sem junho;
vendas_2026-01 … 08), nomes sem número, constantes, pastas e subpastas (Financeiro › Fechamento › 2026), fixadas e
arquivadas. Os prints ficam na pasta temporária, nos dois temas.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

check = base.check

MONTHS = ["jan", "fev", "mar", "abr", "mai", "jul", "ago", "set", "out", "nov", "dez"]  # sem junho: o buraco
SUBJECTS = [
    "clientes",
    "fornecedores",
    "produtos",
    "pedidos",
    "notas",
    "titulos",
    "contratos",
    "filiais",
    "centros",
    "contas",
    "estoque",
    "metas",
    "devolucoes",
    "comissoes",
    "frete",
    "impostos",
    "bancos",
    "caixa",
    "despesas",
    "receitas",
    "orcamento",
    "projetos",
    "ativos",
    "folha",
]
QUALIFIERS = [
    "ativos",
    "inativos",
    "regiao",
    "resumo",
    "detalhe",
    "consolidado",
    "ajustes",
    "pendentes",
    "historico",
    "auditoria",
    "base",
]

SEED = """async ({ files, constants }) => {
  const up = async (name, text) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
    fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); };
  for (let i = 0; i < files.length; i += 12) await Promise.all(files.slice(i, i + 12).map((n) => up(n, 'cnpj,valor\\n1,2\\n')));
  for (const c of constants) await fetch('/api/constants', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ constant: { name: c, type: 'text', value: 'x' } }) });
}"""

ORGANIZE = """async () => {
  const post = (url, body, method = 'POST') => fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json());
  let org = await post('/api/organization/folders', { name: 'Financeiro', color: 'azul' });
  const fin = org.folders.at(-1).id;
  org = await post('/api/organization/folders', { name: 'Fechamento', color: 'verde', parent: fin });
  const fech = org.folders.at(-1).id;
  org = await post('/api/organization/folders', { name: '2026', color: 'ambar', parent: fech });
  const y26 = org.folders.at(-1).id;
  org = await post('/api/organization/folders', { name: 'Vendas', color: 'roxo' });
  const vendas = org.folders.at(-1).id;
  org = await post('/api/organization/folders', { name: 'Cadastros', color: 'cinza' });
  const cad = org.folders.at(-1).id;
  const keys = (re) => window.__S.store.datasets.map((d) => d.name).filter((n) => re.test(n)).map((n) => 'file:' + n);
  await post('/api/organization/sources', { keys: keys(/^fechamento_/), changes: { folder: y26 } }, 'PUT');
  await post('/api/organization/sources', { keys: keys(/^(titulos|contas|bancos|caixa)_/), changes: { folder: fin } }, 'PUT');
  await post('/api/organization/sources', { keys: keys(/^(impostos|despesas)_/), changes: { folder: fech } }, 'PUT');
  await post('/api/organization/sources', { keys: keys(/^(vendas_|pedidos_|metas_)/), changes: { folder: vendas } }, 'PUT');
  await post('/api/organization/sources', { keys: keys(/^(clientes|fornecedores|produtos)_/), changes: { folder: cad } }, 'PUT');
  await post('/api/organization/sources', { keys: keys(/^(metas_resumo|clientes_ativos)\\.csv$/), changes: { pinned: true } }, 'PUT');
  await post('/api/organization/sources', { keys: keys(/^(folha|ativos)_/), changes: { archived: true } }, 'PUT');
  return { fin, fech, y26, vendas, cad };
}"""


def _names() -> list[str]:
    files = [f"fechamento_{m}.csv" for m in MONTHS] + [f"vendas_2026-{m:02d}.csv" for m in range(1, 9)]
    files += [f"{s}_{q}.csv" for s in SUBJECTS for q in QUALIFIERS]
    return files[:285]


def _shots(pg: Page, name: str, target: str | None = None) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-{name}-{theme}.png"
        (pg.locator(target).first if target else pg).screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


_SEEDED: dict[str, str] = {}


def _seed(pg: Page) -> dict[str, str]:
    """As 300 fontes de exemplo, uma vez por servidor (as conferências seguintes reaproveitam)."""
    pg.evaluate("async () => { window.__DS = await import('/static/js/datasets.js'); }")
    if not _SEEDED:
        consts = [
            f"constante_{w}"
            for w in (
                "meta",
                "mes",
                "ano",
                "taxa",
                "limite",
                "corte",
                "moeda",
                "filial",
                "regiao",
                "teto",
                "piso",
                "fator",
                "alvo",
                "prazo",
                "margem",
            )
        ]
        pg.evaluate(SEED, {"files": _names(), "constants": consts})
        pg.evaluate("() => window.__DS.refreshDatasets()")
        _SEEDED.update(pg.evaluate(ORGANIZE))
    pg.evaluate(
        """async () => { await window.__DS.refreshDatasets(); const C = await import('/static/js/constants.js'); await C.refreshConstants();
        const O = await import('/static/js/organization.js'); await O.refreshOrganization(); }"""
    )
    return _SEEDED


def _data_view(pg: Page) -> None:
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".org-list").first.wait_for(timeout=10000)
    pg.wait_for_timeout(400)


def _rows(pg: Page) -> list[dict[str, str]]:
    return list(
        pg.evaluate(
            """() => [...document.querySelectorAll('.dl-body > .dl-row')].sort((a, b) => parseFloat(a.style.top) - parseFloat(b.style.top))
            .map((r) => ({ key: r.dataset.key || '', group: r.dataset.group || '', text: r.innerText.replace(/\\s+/g, ' ').trim() }))"""
        )
    )


def lista(pg: Page) -> None:
    """RF-6601..6605: a Lista com 300 fontes (sozinha a partir de 30), ampliada sem fonte aberta, colunas e ordem."""
    _seed(pg)
    _data_view(pg)
    mode = pg.evaluate("() => document.querySelector('.org-list').classList.contains('dl-list-mode')")
    check("com 300 fontes, a lista abre na Lista", mode, mode)
    wide = pg.evaluate("() => document.querySelector('.data-view').classList.contains('dv-wide')")
    check("sem fonte aberta e com 20 ou mais, a lista abre ampliada", wide, wide)
    heads = pg.locator(".dl-head .dl-head-cell").all_inner_texts()
    check("ampliada, todas as colunas aparecem", len(heads) == 7, heads)
    _shots(pg, "066-lista-ampliada")
    pg.locator(".dl-head-cell", has_text="Atualizada").click()
    pg.wait_for_timeout(200)
    on = pg.locator(".dl-head-cell.on").inner_text()
    check("um clique em Atualizada ordena por ela", "atualizada" in on.lower(), on)
    pg.locator(".dl-body .dl-item").first.click()
    pg.wait_for_timeout(400)
    narrow = pg.evaluate("() => !document.querySelector('.data-view').classList.contains('dv-wide')")
    check("clicar numa fonte volta ao detalhe com a lista estreita", narrow, narrow)
    _shots(pg, "066-lista-estreita")
    pg.locator('.dv-list-head [data-action="wide"]').click()
    pg.wait_for_timeout(300)
    pg.locator(".dl-body .dl-item").first.focus()
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    back = pg.evaluate("() => !document.querySelector('.data-view').classList.contains('dv-wide')")
    check("Ampliar a lista e Esc volta", back, back)
    before = pg.locator(".dv-list").bounding_box()
    split = pg.locator(".dv-divider").bounding_box()
    assert before and split
    pg.mouse.move(split["x"] + 3, split["y"] + 300)
    pg.mouse.down()
    pg.mouse.move(split["x"] + 150, split["y"] + 300, steps=4)
    pg.mouse.move(split["x"] + 330, split["y"] + 300, steps=4)
    pg.mouse.up()
    pg.wait_for_timeout(400)
    after = pg.locator(".dv-list").bounding_box()
    heads = pg.locator(".dl-head .dl-head-cell").all_inner_texts()
    saved = pg.evaluate("() => JSON.parse(localStorage.getItem('prodata.dados.lista')).width")
    check(
        "arrastar a divisória alarga a lista, lembra a largura e mostra colunas",
        after and after["width"] > before["width"] + 250 and saved > 500 and len(heads) >= 4,
        (before["width"], after and after["width"], saved, heads),
    )
    _shots(pg, "066-divisoria")
    pg.locator(".dv-divider").dblclick()
    pg.wait_for_timeout(300)


def sugestao(pg: Page) -> None:
    """RF-6643: com 10 ou mais paradas, a linha discreta; Revisar filtra Sem uso e Há mais de 90 dias; uma vez por semana."""
    _seed(pg)
    pg.evaluate("() => import('/static/js/data_prefs.js').then((P) => { P.prefs.suggestedAt = 0; })")
    _data_view(pg)
    line = pg.locator(".dl-suggest")
    text = line.inner_text() if line.count() else ""
    check("15 constantes sem uso e nunca lidas: a sugestão aparece", "15 fontes" in text, text)
    line.locator("button", has_text="Revisar").click()
    pg.wait_for_timeout(300)
    on = pg.evaluate(
        "() => [document.querySelector('.org-chip-unused')?.getAttribute('aria-checked'), document.querySelector('.dl-tag[data-filter=\"updated\"]')?.innerText]"
    )
    check(
        "Revisar mostra as paradas: Sem uso e Há mais de 90 dias",
        on[0] == "true" and "90" in (on[1] or ""),
        on,
    )
    check("a sugestão some depois de Revisar", pg.locator(".dl-suggest").count() == 0, "")
    pg.locator(".dl-count .link-btn", has_text="Limpar filtros").click()
    when = pg.evaluate("() => JSON.parse(localStorage.getItem('prodata.dados.lista')).suggestedAt")
    check("a data da sugestão fica guardada (a próxima, só daqui a uma semana)", when > 0, when)


def _menu(pg: Page, text: str) -> None:
    pg.locator(".menu .menu-item", has_text=text).first.click()
    pg.wait_for_timeout(250)


def _group(pg: Page, title: str):
    return pg.locator(".dl-body .dl-group", has=pg.locator("strong", has_text=title)).first


def _catalog_done(pg: Page) -> None:
    """Espera o servidor terminar de ler os arquivos para o catálogo (até 60 s)."""
    pg.evaluate(
        """async () => { for (let i = 0; i < 60; i += 1) {
          const s = await (await fetch('/api/sources/catalog/scan', { method: 'POST' })).json();
          if (!s.pending) return; await new Promise((ok) => setTimeout(ok, 1000)); } throw new Error('catálogo não terminou'); }"""
    )


def _narrow(pg: Page) -> None:
    """Fecha a Lista ampliada e a sugestão, para a lista ficar ao lado do detalhe."""
    if pg.evaluate("() => document.querySelector('.data-view').classList.contains('dv-wide')"):
        pg.locator('.dv-list-head [data-action="wide"]').click()
        pg.wait_for_timeout(300)
    if pg.locator(".dl-suggest").count():
        pg.locator(".dl-suggest button[title='Agora não']").click()
        pg.wait_for_timeout(200)


def filtros(pg: Page) -> None:
    """RF-6631..6633: a busca por coluna com contagem e destaque, os filtros Tipo e Atualizada em etiquetas, Limpar."""
    _seed(pg)
    _catalog_done(pg)
    _data_view(pg)
    box = pg.locator(".dv-list input[type=search]")
    box.fill("coluna:cnpj")
    pg.wait_for_timeout(300)
    count = pg.locator(".dl-count").inner_text()
    check(
        "coluna:cnpj acha as fontes pela coluna, com a contagem", "de" in count and "fontes" in count, count
    )
    note = pg.locator(".dl-body .dl-hit").first.inner_text()
    check(
        "a linha diz onde achou: coluna, com o trecho em destaque",
        note.startswith("coluna") and pg.locator(".dl-body .dl-hit mark").count() > 0,
        note,
    )
    box.fill("despesas")
    pg.wait_for_timeout(300)
    marks = pg.locator(".dl-body .dl-title mark").all_inner_texts()
    check(
        "achou no nome: o trecho fica destacado no nome",
        bool(marks) and all(m.lower() == "despesas" for m in marks),
        marks[:3],
    )
    _shots(pg, "066-busca", ".dv-list")
    box.fill("")
    pg.wait_for_timeout(300)
    pg.locator('.dl-filter[data-filter="kinds"]').click()
    _menu(pg, "Constante")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    tag = pg.locator('.dl-tag[data-filter="kinds"]').inner_text()
    check("o filtro Tipo ativo vira etiqueta", "Constante" in tag, tag)
    shown = pg.evaluate("() => [...document.querySelectorAll('.dl-body .dl-item')].map((r) => r.dataset.key)")
    check("só as constantes aparecem", bool(shown) and all(k.startswith("const:") for k in shown), shown[:4])
    pg.locator('.dl-filter[data-filter="updated"]').click()
    _menu(pg, "Hoje")
    tags = pg.locator(".dl-tag").count()
    check("os filtros se combinam (duas etiquetas)", tags == 2, tags)
    _shots(pg, "066-filtros", ".dv-list")
    pg.locator('.dl-tag[data-filter="kinds"] .dl-tag-x').click()
    pg.wait_for_timeout(200)
    check("o × tira só aquele filtro", pg.locator(".dl-tag").count() == 1, pg.locator(".dl-tag").count())
    pg.locator(".dl-count .link-btn", has_text="Limpar filtros").click()
    pg.wait_for_timeout(200)
    check(
        "Limpar filtros tira todos",
        pg.locator(".dl-tag").count() == 0 and not pg.locator(".dl-count").count(),
        "",
    )


def catalogo(pg: Page) -> None:
    """RF-6632: um arquivo enviado com a vista aberta ganha linhas e colunas sozinho, sem reabrir o programa."""
    _seed(pg)
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.wait_for_timeout(300)
    _data_view(pg)  # abrir a vista pede a leitura dos arquivos; ela termina antes do envio
    # o arquivo novo não pode pegar carona na leitura de quando a vista abriu
    _catalog_done(pg)
    pg.wait_for_timeout(8000)
    pg.evaluate(
        """async () => { const fd = new FormData();
          const text = 'bandeira_cartao,valor\\n' + Array.from({ length: 57 }, (_, i) => `visa,${i}`).join('\\n') + '\\n';
          fd.append('file', new File([text], 'conciliacao_cartao.csv', { type: 'text/csv' })); fd.append('overwrite', 'true');
          await fetch('/api/datasets', { method: 'POST', body: fd }); await window.__DS.refreshDatasets(); }"""
    )
    box = pg.locator(".dv-list input[type=search]")
    box.fill("coluna:bandeira_cartao")
    found = pg.wait_for_function(
        "() => document.querySelector('.dl-body .dl-item[data-key=\"file:conciliacao_cartao.csv\"]')",
        timeout=20000,
    )
    check("o arquivo enviado agora é achado pela coluna", bool(found), "conciliacao_cartao.csv")
    rows = pg.evaluate(
        """() => [...document.querySelectorAll('.dl-body .dl-item[data-key="file:conciliacao_cartao.csv"] .dl-cell')]
          .map((c) => c.textContent.trim())"""
    )
    check("e a coluna Linhas mostra quantas tem", "57" in rows, rows)
    box.fill("")
    pg.wait_for_timeout(300)


def subpastas(pg: Page) -> None:
    """RF-6611..6613: arrastar uma pasta para dentro de outra, Ver só esta pasta com o caminho e excluir contando tudo."""
    ids = _seed(pg)
    _data_view(pg)
    pg.locator(".dl-options").click()
    _menu(pg, "Recolher tudo")
    _group(pg, "Cadastros").drag_to(_group(pg, "Vendas"))
    pg.wait_for_timeout(600)
    parent = pg.evaluate(
        "id => window.__S.store.organization.folders.find((f) => f.id === id).parent", ids["cad"]
    )
    check("arrastar Cadastros sobre Vendas a põe dentro", parent == ids["vendas"], parent)
    if _group(pg, "Vendas").get_attribute("aria-expanded") == "false":
        _group(pg, "Vendas").click()
        pg.wait_for_timeout(200)
    depth = pg.evaluate(
        "() => getComputedStyle([...document.querySelectorAll('.dl-group')].find((g) => g.innerText.includes('Cadastros'))).getPropertyValue('--depth')"
    )
    check("a subpasta aparece recuada", depth.strip() == "1", depth)
    _group(pg, "Financeiro").click(button="right")
    _menu(pg, "Ver só esta pasta")
    path = pg.locator(".dl-scope .dl-path").inner_text()
    check("Ver só esta pasta mostra o caminho", "Financeiro" in path, path)
    keys = pg.evaluate("() => [...document.querySelectorAll('.dl-body .dl-item')].map((r) => r.dataset.key)")
    check(
        "só o que está dentro dela aparece", bool(keys) and not any("clientes" in k for k in keys), keys[:3]
    )
    if _group(pg, "Fechamento").get_attribute("aria-expanded") == "false":
        _group(pg, "Fechamento").click()
        pg.wait_for_timeout(200)
    _group(pg, "2026").click(button="right")
    _menu(pg, "Ver só esta pasta")
    path = pg.locator(".dl-scope .dl-path").inner_text().replace("\n", " ")
    check(
        "o caminho mostra os três níveis",
        "Financeiro" in path and "Fechamento" in path and "2026" in path,
        path,
    )
    todas = pg.locator(".org-chip-all b").inner_text()
    check("a busca e os filtros valem só dentro dela: Todas conta 11", todas == "11", todas)
    _shots(pg, "066-ver-so-pasta", ".dv-list")
    pg.locator(".dl-scope button", has_text="Voltar").click()
    pg.wait_for_timeout(300)
    check("Voltar mostra a lista toda", not pg.locator(".dl-scope").count(), "")
    pg.locator(".dl-options").click()
    _menu(pg, "Recolher tudo")
    _group(pg, "Financeiro").click(button="right")
    _menu(pg, "Excluir pasta")
    dlg = pg.locator("dialog[open]")
    dlg.wait_for()
    text = dlg.inner_text()
    check(
        "excluir Financeiro conta as fontes dos três níveis e as subpastas",
        "77 fontes" in text and "subpastas" in text,
        text[:160],
    )
    dlg.locator("button", has_text="Cancelar").click()
    _group(pg, "Vendas").locator("button[title^='Opções']").click(force=True)
    _menu(pg, "Nova subpasta")
    dlg = pg.locator("dialog[open]")
    title = dlg.locator("h2, .dialog-title").first.inner_text()
    check("Nova subpasta diz onde ela fica", "Vendas" in title, title)
    dlg.locator("input").fill("Metas 2026")
    dlg.locator("input").press("Enter")
    pg.wait_for_timeout(500)
    made = pg.evaluate(
        "id => window.__S.store.organization.folders.filter((f) => f.parent === id).map((f) => f.name)",
        ids["vendas"],
    )
    check("a subpasta é criada dentro de Vendas", "Metas 2026" in made, made)
    _shots(pg, "066-subpastas", ".dv-list")


def series(pg: Page) -> None:
    """RF-6621..6623: a série numa linha, os meses na ordem do calendário com o buraco, Separar e juntar de novo."""
    _seed(pg)
    _data_view(pg)
    row = pg.locator(".dl-body .dl-series", has_text="fechamento_*.csv")
    text = row.inner_text().replace("\n", " ")
    check(
        "doze arquivos menos junho viram uma linha",
        "11 arquivos" in text and "jan a dez" in text and "falta: jun" in text,
        text,
    )
    row.click()
    pg.wait_for_timeout(300)
    parts = pg.locator(".dl-body .dl-part").all_inner_texts()
    rows = sorted(
        pg.evaluate(
            "() => [...document.querySelectorAll('.dl-body .dl-item .dl-part')].map((p) => [parseFloat(p.closest('.dl-row').style.top), p.innerText])"
        )
    )
    order = [p for _, p in rows]
    check(
        "aberta, mostra os meses na ordem do calendário",
        order[:6] == ["jan", "fev", "mar", "abr", "mai", "jul"],
        order,
    )
    check("as linhas da série são 11", len(parts) == 11, len(parts))
    _shots(pg, "066-serie", ".dv-list")
    row.click(button="right")
    _menu(pg, "Separar esta série")
    alone = pg.locator(".dl-body .dl-series", has_text="fechamento_*.csv").count()
    check("Separar desfaz a série", alone == 0, alone)
    pg.locator(".dl-options").click()
    _menu(pg, "Juntar arquivos em séries")
    pg.locator(".dl-options").click()
    _menu(pg, "Juntar arquivos em séries")
    back = pg.locator(".dl-body .dl-series", has_text="fechamento_*.csv").count()
    check("desligar e ligar de novo junta as séries separadas", back == 1, back)


def arquivadas(pg: Page) -> None:
    """RF-6642: Arquivar uma fonte usada por um fluxo a tira da lista, o fluxo executa igual; o grupo no fim; Desarquivar."""
    _seed(pg)
    base.new_flow(pg)
    node = pg.evaluate(
        "() => window.__A.addNode('io.input_data', 120, 120, { dataset: 'receitas_base.csv' }).id"
    )
    base.save_named(pg, "Fluxo 066 arquivar")
    _data_view(pg)
    box = pg.locator(".dv-list input[type=search]")
    box.fill("receitas_base")
    pg.wait_for_timeout(300)
    pg.locator('.dl-body .dl-item[data-key="file:receitas_base.csv"]').click(button="right")
    _menu(pg, "Arquivar")
    box.fill("")
    pg.wait_for_timeout(300)
    pg.wait_for_timeout(500)
    gone = pg.locator('.dl-body .dl-item[data-key="file:receitas_base.csv"]').count()
    check("arquivada, ela sai da lista", gone == 0, gone)
    box.fill("receitas_base")
    pg.wait_for_timeout(300)
    check(
        "a busca não acha a arquivada",
        pg.locator(".dl-body .dl-item").count() == 0,
        pg.locator(".dl-body .dl-item").count(),
    )
    pg.locator(".dl-archived-chip").click()
    pg.wait_for_timeout(300)
    found = pg.evaluate(
        """() => [...document.querySelectorAll('.dl-body .dl-row')].sort((a, b) => parseFloat(a.style.top) - parseFloat(b.style.top))
        .map((r) => r.dataset.key || r.dataset.group)"""
    )
    check(
        "com Incluir arquivadas, acha, só dentro de Arquivadas (aberta)",
        found == ["archived", "file:receitas_base.csv"],
        found,
    )
    box.fill("")
    pg.locator(".dl-archived-chip").click()
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.wait_for_timeout(300)
    base.run(pg)
    status = pg.evaluate("id => window.__S.store.execution?.node_results?.[id]?.status", node)
    check("o fluxo que lê a arquivada executa igual", status in ("success", "executed"), status)
    _data_view(pg)
    pg.locator(".dl-options").click()
    _menu(pg, "Recolher tudo")
    last = pg.evaluate(
        "() => { const g = [...document.querySelectorAll('.dl-body .dl-group')].sort((a, b) => parseFloat(a.style.top) - parseFloat(b.style.top)).at(-1); return [g?.innerText.replace(/\\s+/g, ' '), g?.getAttribute('aria-expanded')]; }"
    )
    check(
        "o grupo Arquivadas fica no fim, recolhido, com a contagem",
        "arquivadas" in last[0].lower() and "23" in last[0] and last[1] == "false",
        last,
    )
    _group(pg, "Arquivadas").click()
    pg.wait_for_timeout(200)
    _shots(pg, "066-arquivadas", ".dv-list")
    pg.locator('.dl-body .dl-item[data-key="file:receitas_base.csv"]').click(button="right")
    _menu(pg, "Desarquivar")
    pg.wait_for_timeout(500)
    archived = pg.evaluate("() => window.__S.store.organization.sources['file:receitas_base.csv']?.archived")
    check("Desarquivar devolve a fonte", not archived, archived)


def recentes(pg: Page) -> None:
    """RF-6641: as abertas por último na faixa Recentes, a mais nova primeiro; recolher é lembrado."""
    _seed(pg)
    _data_view(pg)
    pg.evaluate("""() => import('/static/js/data_prefs.js').then((P) => {
      P.markOpened('file:bancos_base.csv'); P.markUsed('file:frete_resumo.csv'); })""")
    first = pg.locator(".dl-body .dl-item").first
    clicked = first.get_attribute("data-key")
    first.click()
    pg.wait_for_timeout(300)
    chips = pg.evaluate("() => [...document.querySelectorAll('.dl-recent-chip')].map((c) => c.dataset.key)")
    check(
        "Recentes: a aberta por último primeiro, e a posta num fluxo também entra",
        chips[:3] == [clicked, "file:frete_resumo.csv", "file:bancos_base.csv"],
        chips,
    )
    _shots(pg, "066-recentes", ".dv-list")
    pg.locator(".dl-recent-head").click()
    pg.wait_for_timeout(200)
    kept = pg.evaluate("() => JSON.parse(localStorage.getItem('prodata.dados.lista')).recentClosed")
    check("recolher a faixa é lembrado", kept is True, kept)
    pg.locator(".dl-recent-head").click()


def cartoes(pg: Page) -> None:
    """RF-6601, RF-6604: Cartões e Lista, a escolha lembrada; as subpastas e as séries também nos Cartões."""
    _seed(pg)
    _data_view(pg)
    _narrow(pg)
    pg.locator(".dl-view-btn[aria-label='Cartões']").click()
    pg.wait_for_timeout(400)
    check(
        "Cartões mostra os cartões",
        pg.locator(".org-list .dv-card-item").count() > 10,
        pg.locator(".org-list .dv-card-item").count(),
    )
    nested = pg.locator(".org-group.org-sub").count()
    check("as subpastas aparecem dentro da pasta", nested >= 2, nested)
    check("a série aparece nos Cartões", pg.locator(".org-group.org-series").count() >= 1, "")
    _shots(pg, "066-cartoes", ".dv-list")
    kept = pg.evaluate("() => JSON.parse(localStorage.getItem('prodata.dados.lista')).view")
    check("a escolha é lembrada", kept == "cards", kept)
    pg.locator(".dl-view-btn[aria-label='Lista']").click()


def marcar(pg: Page) -> None:
    """RF-6604: na Lista, Ctrl+clique, Shift+clique, Ctrl+A e a barra das marcadas com Arquivar."""
    _seed(pg)
    _data_view(pg)
    items = pg.locator(".dl-body .dl-item")
    items.nth(2).click(modifiers=["Control"])
    items.nth(5).click(modifiers=["Shift"])
    n = pg.locator(".dl-body .dl-item.picked").count()
    check("Ctrl+clique e Shift+clique marcam um trecho na Lista", n == 4, n)
    check(
        "a barra das marcadas aparece, com Arquivar",
        pg.locator('.org-picked [data-action="archive"]').count() == 1,
        "",
    )
    items.nth(2).focus()
    pg.keyboard.press("Control+a")
    total = pg.evaluate("() => document.querySelector('.org-picked strong').innerText")
    check("Ctrl+A marca todas as que aparecem, mesmo as fora da tela", int(total.split()[0]) > 40, total)
    pg.keyboard.press("Escape")
    check("Esc desmarca", pg.locator(".org-picked").count() == 0, "")
    a = items.nth(1).locator(".dl-icon").bounding_box()
    c = items.nth(3).locator(".dl-icon").bounding_box()
    assert a and c
    pg.mouse.move(a["x"] + 6, a["y"] + 6)
    pg.mouse.down()
    pg.mouse.move(a["x"] + 12, a["y"] + 20, steps=4)
    pg.mouse.move(c["x"] + 10, c["y"] + 10, steps=8)
    pg.mouse.up()
    n = pg.locator(".dl-body .dl-item.picked").count()
    check("o retângulo pela coluna dos ícones marca na Lista", n == 3, n)
    pg.keyboard.press("Escape")
    items.nth(1).focus()
    pg.keyboard.press("Shift+ArrowDown")
    pg.keyboard.press("Shift+ArrowDown")
    n = pg.locator(".dl-body .dl-item.picked").count()
    check("Shift+↓ marca na Lista", n == 3, n)
    pg.keyboard.press("Escape")


def rolagem(pg: Page) -> None:
    """RF-6605 e critério 1: 2.000 fontes falsas rolam leves; uma tela cheia mostra pelo menos 25 fontes."""
    pg.set_viewport_size({"width": 1920, "height": 1080})
    _seed(pg)
    _data_view(pg)
    pg.locator(".dl-body .dl-item").first.click()
    pg.wait_for_timeout(300)
    _narrow(pg)
    seen = pg.evaluate("""() => { const box = document.querySelector('.dv-list').getBoundingClientRect();
      return [...document.querySelectorAll('.dl-body .dl-row')].filter((r) => { const b = r.getBoundingClientRect(); return b.top >= box.top && b.bottom <= box.bottom; }).length; }""")
    check("numa tela cheia (1920×1080), a lista estreita mostra pelo menos 25 linhas", seen >= 25, seen)
    _shots(pg, "066-tela-cheia")
    took = pg.evaluate("""async () => {
      const S = await import('/static/js/store.js');
      const alpha = (i) => [0, 1, 2].map((k) => String.fromCharCode(97 + (Math.floor(i / 26 ** k) % 26))).join(''); // sem número: nada de série
      const fake = Array.from({ length: 2000 }, (_, i) => ({ ...S.store.datasets[0], name: `falsa_${alpha(i)}_${['norte', 'sul', 'leste'][i % 3]}.csv` }));
      S.store.datasets = [...S.store.datasets, ...fake];
      const V = await import('/static/js/data_view.js');
      let t = performance.now(); V.renderDataView(); const render = performance.now() - t;
      const list = document.querySelector('.dv-list');
      const frames = [];
      for (let i = 0; i < 40; i += 1) {
        t = performance.now(); list.scrollTop += 900; list.dispatchEvent(new Event('scroll'));
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); frames.push(performance.now() - t);
      }
      const drawn = document.querySelectorAll('.dl-body .dl-row').length;
      const total = parseFloat(document.querySelector('.dl-body').style.height) / 28;
      const box = document.querySelector('.dv-list input[type=search]');
      t = performance.now(); box.value = 'sul'; box.dispatchEvent(new Event('input')); const search = performance.now() - t;
      return { render, worst: Math.max(...frames), search, drawn, total };
    }""")
    check("2.000 fontes: a vista desenha em menos de 1,5 s", took["render"] < 1500, took)
    check("2.000 fontes: cada passo da rolagem leva menos de 100 ms", took["worst"] < 100, took)
    check("2.000 fontes: a busca responde em menos de 700 ms", took["search"] < 700, took)
    check("só as linhas visíveis existem na tela", took["total"] > 2000 and took["drawn"] < 120, took)


def seletor(pg: Page) -> None:
    """RF-6614: as subpastas como árvore na janela Escolher a fonte e no painel Fontes do Designer; Arquivadas à parte."""
    ids = _seed(pg)
    pg.evaluate(
        "() => import('/static/js/source_picker.js').then((P) => P.openSourcePicker({ onPick: () => {} }))"
    )
    dialog = pg.locator(".dialog", has_text="Escolher a fonte")
    dialog.wait_for(timeout=5000)
    sub = dialog.locator(".sp-nav-item", has_text="2026")
    pad = sub.evaluate("(e) => parseFloat(e.style.paddingLeft || '0')")
    check(
        "na janela Escolher a fonte, a subpasta aparece recuada, com o caminho",
        pad > 30 and "Fechamento" in (sub.get_attribute("title") or ""),
        (pad, sub.get_attribute("title")),
    )
    fin = dialog.locator(".sp-nav-item", has_text="Financeiro").locator("small").inner_text()
    check("a pasta conta as fontes das subpastas", fin == "77", fin)
    check(
        "as arquivadas ficam num item próprio",
        dialog.locator(".sp-nav-item", has_text="Arquivadas").count() == 1,
        "",
    )
    dialog.locator(".sp-nav-item", has_text="Financeiro").click()
    pg.wait_for_timeout(300)
    inside = dialog.locator(".sp-item", has_text="fechamento_jan.csv").count()
    check("escolher a pasta mostra também as fontes das subpastas", inside == 1, inside)
    _shots(pg, "066-seletor", ".dialog")
    pg.keyboard.press("Escape")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.wait_for_timeout(300)
    titles = pg.evaluate(
        "() => [...document.querySelectorAll('.dataset-list .panel-subtitle')].map((e) => e.innerText)"
    )
    check(
        "o painel Fontes mostra as subpastas pelo caminho",
        "Financeiro › Fechamento › 2026" in titles,
        titles[:6],
    )
    keys = pg.evaluate(
        "() => [...document.querySelectorAll('.dataset-list [data-key]')].map((e) => e.dataset.key)"
    )
    check(
        "o painel não mostra as arquivadas",
        not any(k.startswith("file:folha_") for k in keys),
        [k for k in keys if "folha" in k][:3],
    )
    del ids


CHECKS_066 = {
    "seletor": seletor,
    "sugestao": sugestao,
    "lista": lista,
    "filtros": filtros,
    "catalogo": catalogo,
    "subpastas": subpastas,
    "series": series,
    "arquivadas": arquivadas,
    "recentes": recentes,
    "cartoes": cartoes,
    "marcar": marcar,
    "rolagem": rolagem,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_066)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_066)
    sys.argv = [sys.argv[0], *chosen]
    started = time.time()
    code = base.main()
    print(f"({time.time() - started:.0f} s)")
    return code


if __name__ == "__main__":
    sys.exit(main())
