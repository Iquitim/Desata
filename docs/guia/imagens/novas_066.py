"""Capturas da spec 066 (vista Dados com muitas fontes), para o guia.

- ``dados-lista``: a Lista ampliada, sem fonte aberta: colunas, subpastas, a série recolhida e a faixa Recentes;
- ``dados-lista-lado``: uma fonte aberta e a Lista estreita ao lado, com a divisória;
- ``dados-serie``: a série aberta, com os meses, o buraco e o menu da série;
- ``dados-filtros``: a busca por coluna, com o destaque, um filtro em etiqueta e a contagem;
- ``dados-arquivadas``: o menu da fonte com Arquivar e o grupo Arquivadas aberto no fim.

Roda por último em ``gerar_imagens.py``: as fontes que ele cria ficam na biblioteca do exemplo.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Shot = Callable[..., None]

MONTHS = [f"2026-{m:02d}" for m in range(1, 13) if m != 7]  # sem julho: o buraco que a série mostra

# nome do arquivo, cabeçalho e quantas linhas (tamanhos diferentes, para as colunas Tamanho e Linhas)
FILES = [
    ("titulos_receber.csv", "cliente,vencimento,valor_titulo,situacao", 420),
    ("titulos_pagar.csv", "fornecedor,vencimento,valor_titulo,situacao", 310),
    ("extrato_bancario.csv", "data,historico,valor,saldo", 980),
    ("plano_de_contas.csv", "conta,descricao,natureza", 140),
    ("centros_de_custo.csv", "centro,descricao,responsavel", 36),
    ("impostos_retidos.csv", "nota,imposto,base,valor", 260),
    ("despesas_viagem.csv", "colaborador,data,categoria,valor", 190),
    ("pedidos_abertos.csv", "pedido,cliente,valor_pedido,previsao", 540),
    ("comissoes_vendedores.csv", "vendedor,mes,comissao", 72),
    ("devolucoes.csv", "nota,produto,motivo,valor", 88),
    ("tabela_precos.csv", "produto,preco,vigencia", 650),
    ("fornecedores.csv", "cnpj,razao_social,uf,prazo_medio", 230),
    ("produtos.csv", "codigo,descricao,familia,unidade", 870),
    ("filiais.csv", "filial,cidade,uf,gerente", 14),
    ("estoque_posicao.csv", "produto,filial,quantidade,custo_medio", 1240),
    ("contratos_servico.csv", "contrato,cliente,inicio,valor_mensal", 64),
    ("folha_2024.csv", "matricula,mes,salario,encargos", 1500),
    ("orcamento_2025.csv", "conta,mes,orcado", 300),
    ("projetos_encerrados.csv", "projeto,cliente,fim,receita", 45),
]

SEED = """async (files) => {
  const up = async (name, text) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
    fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); };
  const body = (head, n) => head + '\\n' + Array.from({ length: n }, (_, i) => head.split(',').map((c, j) => j ? String((i * 37 + j * 11) % 997) : c + '_' + i).join(',')).join('\\n') + '\\n';
  for (let i = 0; i < files.length; i += 8) await Promise.all(files.slice(i, i + 8).map(([n, head, rows]) => up(n, body(head, rows))));
  await (await import('/static/js/datasets.js')).refreshDatasets();
  const api = window.__API;
  let org = await api.addFolder('Financeiro', 'azul');
  const fin = org.folders.at(-1).id;
  org = await api.addFolder('Fechamento', 'verde', fin);
  const fech = org.folders.at(-1).id;
  org = await api.addFolder('2026', 'ambar', fech);
  const y26 = org.folders.at(-1).id;
  org = await api.addFolder('Contas a pagar e receber', 'roxo', fin);
  const contas = org.folders.at(-1).id;
  org = await api.addFolder('Comercial', 'vermelho');
  const com = org.folders.at(-1).id;
  org = await api.addFolder('Cadastros', 'cinza');
  const cad = org.folders.at(-1).id;
  const keys = (re) => window.__S.store.datasets.map((d) => d.name).filter((n) => re.test(n)).map((n) => 'file:' + n);
  await api.changeSources(keys(/^fechamento_2026/), { folder: y26 });
  await api.changeSources(keys(/^(plano_de_contas|centros_de_custo|impostos_retidos|despesas_viagem)\\.csv$/), { folder: fech });
  await api.changeSources(keys(/^(titulos_|extrato_bancario)/), { folder: contas });
  await api.changeSources(keys(/^(pedidos_abertos|comissoes|devolucoes|tabela_precos)/), { folder: com });
  await api.changeSources(keys(/^(fornecedores|produtos|filiais|estoque_posicao|contratos_servico)\\.csv$/), { folder: cad });
  await api.changeSources(keys(/^(folha_2024|orcamento_2025|projetos_encerrados)\\.csv$/), { archived: true });
  await (await import('/static/js/organization.js')).refreshOrganization();
  const P = await import('/static/js/data_prefs.js');
  Object.assign(P.prefs, { view: null, mode: 'folders', sort: 'name', series: true, tipDone: true });
  P.prefs.expanded = []; P.prefs.collapsed = [];
  for (const k of ['file:extrato_bancario.csv', 'file:titulos_receber.csv', 'file:fechamento_2026-12.csv', 'file:pedidos_abertos.csv']) P.markOpened(k);
}"""

FECHAMENTO = "cfop,conta,debito,credito"

CATALOG = """async () => {
  for (let i = 0; i < 60; i += 1) {
    const s = await (await fetch('/api/sources/catalog/scan', { method: 'POST' })).json();
    if (!s.pending) break;
    await new Promise((ok) => setTimeout(ok, 1000));
  }
  await (await import('/static/js/data_catalog.js')).refreshCatalog();
}"""


def part_066(pg: Any, shot: Shot) -> None:
    files = FILES + [(f"fechamento_{m}.csv", FECHAMENTO, 120 + i * 9) for i, m in enumerate(MONTHS)]
    pg.evaluate(SEED, [list(f) for f in files])
    pg.evaluate(CATALOG)  # as colunas e as linhas de cada arquivo, para a coluna Linhas e a busca por coluna
    _clean_list(pg)
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.evaluate(
        "() => import('/static/js/data_view.js').then((m) => { m.openInData(null); m.renderDataView(); })"
    )
    pg.locator(".data-view.dv-wide .dl-body .dl-row").first.wait_for(timeout=15000)
    pg.wait_for_timeout(700)
    _quiet(pg)
    shot(pg, "dados-lista")

    _series(pg, shot)
    _filters(pg, shot)
    _archived(pg, shot)

    # uma fonte aberta: a Lista vai para o lado, estreita, com a divisória
    pg.locator(".dv-list input[type=search]").fill("")
    pg.wait_for_timeout(300)
    pg.locator('.dl-body .dl-item[data-key="file:titulos_receber.csv"]').click()
    pg.wait_for_selector(".dv-quality", timeout=15000)
    pg.wait_for_timeout(700)
    _quiet(pg)
    shot(pg, "dados-lista-lado")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.wait_for_timeout(300)


def _clean_list(pg: Any) -> None:
    """Sem marcadas, sem filtro e sem busca de um passo anterior."""
    pg.evaluate("() => import('/static/js/data_pick.js').then((m) => m.unpick?.())")


def _close_menu(pg: Any) -> None:
    # sem Esc: fora do menu, o Esc tira a lista do modo ampliado
    pg.evaluate("() => import('/static/js/menu.js').then((m) => m.closeMenu())")
    pg.wait_for_timeout(150)


def _quiet(pg: Any) -> None:
    pg.mouse.move(2, 2)
    pg.evaluate("() => document.querySelectorAll('.toast').forEach((t) => t.remove())")


def _list_box(pg: Any, rows: int) -> dict[str, float]:
    """A lista do topo até a linha ``rows`` da tela (contando a cabeça e os filtros)."""
    return dict(
        pg.evaluate(
            """(rows) => { const l = document.querySelector('.dv-list').getBoundingClientRect();
              const r = [...document.querySelectorAll('.dl-body > .dl-row')].map((e) => e.getBoundingClientRect())
                .sort((a, b) => a.top - b.top).slice(0, rows).at(-1);
              const menu = document.querySelector('.menu')?.getBoundingClientRect();
              const bottom = Math.max(r ? r.bottom : l.bottom, menu ? menu.bottom : 0) + 8;
              return { x: l.left, y: l.top, width: l.width, height: Math.min(bottom, l.bottom) - l.top }; }""",
            rows,
        )
    )


def _series(pg: Any, shot: Shot) -> None:
    row = pg.locator(".dl-body .dl-series").first
    row.click()
    pg.wait_for_timeout(400)
    row = pg.locator(".dl-body .dl-series").first
    row.scroll_into_view_if_needed()
    box = row.bounding_box()
    row.click(
        button="right", position={"x": 370, "y": box["height"] - 1}
    )  # o menu abaixo do resumo, à direita dos nomes
    pg.locator(".menu .menu-item").first.wait_for(timeout=5000)
    pg.wait_for_timeout(300)
    clip = pg.evaluate(
        """() => { const s = document.querySelector('.dl-body .dl-series').getBoundingClientRect();
          const rows = [...document.querySelectorAll('.dl-body > .dl-row')].map((e) => e.getBoundingClientRect())
            .filter((r) => r.top >= s.top).sort((a, b) => a.top - b.top).slice(0, 12);
          const l = document.querySelector('.dv-list').getBoundingClientRect();
          const m = document.querySelector('.menu').getBoundingClientRect();
          const top = s.top - 36, bottom = Math.max(rows.at(-1).bottom, m.bottom) + 8;
          // os nomes e o menu: a coluna Tipo, mais à direita, fica de fora
          const head = s.right, right = Math.max(m.right, document.querySelector('.dl-body .dl-series .dl-series-meta').getBoundingClientRect().right) + 12;
          return { x: l.left, y: top, width: Math.min(right, head) - l.left, height: bottom - top }; }"""
    )
    _quiet(pg)
    shot(pg, "dados-serie", clip=clip)
    _close_menu(pg)
    pg.wait_for_timeout(200)
    pg.locator(".dl-body .dl-series").first.click()  # recolhe de novo
    pg.wait_for_timeout(300)


def _filters(pg: Any, shot: Shot) -> None:
    pg.locator('.dl-filter[data-filter="kinds"]').click()
    pg.locator(".menu .menu-item", has_text="Arquivo").first.click()
    _close_menu(pg)
    pg.locator(".dv-list input[type=search]").fill("vencimento")
    pg.wait_for_timeout(700)
    _quiet(pg)
    shot(pg, "dados-filtros", clip=_list_box(pg, 6))
    pg.locator(".dl-count .link-btn", has_text="Limpar filtros").click()
    pg.locator(".dv-list input[type=search]").fill("")
    pg.wait_for_timeout(400)


def _archived(pg: Any, shot: Shot) -> None:
    # as pastas recolhidas: Sem pasta e, no fim, o grupo Arquivadas aberto; o menu de uma fonte com Arquivar
    pg.evaluate(
        """() => import('/static/js/data_prefs.js').then((P) => {
            const top = [...document.querySelectorAll('.dl-body .dl-group.is-folder')].filter((g) => g.getAttribute('aria-level') === '1');
            P.setAllClosed(top.map((g) => g.dataset.group), true);
            if (P.isClosed('archived', true)) P.toggleGroup('archived', true);
          }).then(() => import('/static/js/data_view.js')).then((m) => m.renderDataView())"""
    )
    # A Lista só desenha as linhas da área visível: com as fontes das etapas anteriores, Arquivadas fica lá embaixo.
    pg.evaluate(
        """() => { let sc = document.querySelector('.dl-body');
          while (sc && !(sc.scrollHeight > sc.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(sc).overflowY))) sc = sc.parentElement;
          if (sc) { sc.scrollTop = sc.scrollHeight; sc.dispatchEvent(new Event('scroll')); } }"""
    )
    pg.locator('.dl-body .dl-group[data-group="archived"]').wait_for(timeout=5000)
    pg.wait_for_timeout(400)
    key = pg.evaluate(
        """() => { const rows = [...document.querySelectorAll('.dl-body > .dl-row')].sort((a, b) => a.offsetTop - b.offsetTop);
          const at = rows.findIndex((r) => r.dataset.group === 'archived');
          return rows.slice(0, at).filter((r) => (r.dataset.key || '').startsWith('file:')).at(-2)?.dataset.key; }"""
    )
    item = pg.locator(f'.dl-body .dl-item[data-key="{key}"]')
    item.scroll_into_view_if_needed()
    item.click(button="right", position={"x": 330, "y": 14})
    try:
        pg.locator(".menu .menu-item", has_text="Arquivar").wait_for(timeout=5000)
    except Exception:  # a linha mais estreita que 330 px (lista com outras colunas): o clique no meio dela
        _close_menu(pg)
        item.click(button="right")
        pg.locator(".menu .menu-item", has_text="Arquivar").wait_for(timeout=5000)
    pg.wait_for_timeout(300)
    clip = pg.evaluate(
        """() => { const l = document.querySelector('.dv-list').getBoundingClientRect();
          const m = document.querySelector('.menu').getBoundingClientRect();
          const rows = [...document.querySelectorAll('.dl-body > .dl-row')].map((e) => e.getBoundingClientRect())
            .sort((a, b) => a.top - b.top);
          const first = document.querySelector('.dl-body .dl-group.is-folder').getBoundingClientRect(), last = rows.at(-1);
          const top = Math.min(first.top + 2, m.top - 8); // a faixa Recentes, logo acima, fica de fora
          return { x: l.left, y: top, width: m.right + 12 - l.left, height: Math.max(last.bottom, m.bottom) + 8 - top }; }"""
    )
    _quiet(pg)
    shot(pg, "dados-arquivadas", clip=clip)
    _close_menu(pg)
    pg.evaluate(
        """() => import('/static/js/data_prefs.js').then((P) => { P.prefs.collapsed = []; P.prefs.expanded = []; })
          .then(() => import('/static/js/data_view.js')).then((m) => m.renderDataView())"""
    )
    pg.wait_for_timeout(300)
