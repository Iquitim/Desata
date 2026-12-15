"""Conferências da tela da spec 064 (Microsoft Fabric), com o servidor do ``conferir_tela.py`` e o Fabric falso.

uv run --with playwright python scripts/conferir_tela_064.py              # todas
uv run --with playwright python scripts/conferir_tela_064.py navegador    # só algumas

O Fabric falso (``tests/fabric_fake.py``) sobe numa porta local com duas tabelas Delta (``pedidos`` no Lakehouse e
``lancamentos`` no Warehouse) e um CSV na área Files; o programa aponta para ele com ``PRODATA_FABRIC_TESTE``.

navegador: sem conta, Entrar, a árvore (workspaces › itens › Tabelas e Files), a prévia e Adicionar como fonte;
endereco: colar o link do portal vai direto à tabela; consulta: Escrever a consulta com a lista das tabelas e a
prévia; caixa: o Input Data com Filter mostra no painel o caminho, as colunas lidas e o filtro no Fabric, e na
segunda execução "sem mudanças"; janela: Arquivo › Microsoft Fabric… com a conta e o aplicativo da organização;
agendamentos: o aviso do acesso vencido na janela Agendamentos;
dados: o cartão Conectar ao Fabric na vista Dados. Os prints ficam na pasta temporária, nos dois temas.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import conferir_tela as base
import polars as pl
from playwright.sync_api import Page

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from delta_build import DeltaTable
from fabric_fake import LH_VENDAS, WH_FIN, WS_VENDAS, FakeFabric

check = base.check
FAKE_PORT = 8791
PEDIDOS = pl.DataFrame(
    {
        "id": list(range(1, 13)),
        "uf": ["SP", "RJ", "SP", "MG", "BA", "SP", "RJ", "PR", "SP", "MG", "RS", "SP"],
        "cliente": [
            "Ana",
            "Bia",
            "Caio",
            "Davi",
            "Eva",
            "Fábio",
            "Gil",
            "Hugo",
            "Iara",
            "João",
            "Kátia",
            "Lia",
        ],
        "valor": [120.0, 80.5, 310.0, 45.9, 99.0, 150.0, 72.3, 18.0, 560.0, 33.3, 210.0, 87.0],
    }
)


def _seed(root: Path) -> None:
    fake = FakeFabric(root)
    t = DeltaTable(fake.folder(WS_VENDAS, LH_VENDAS) / "Tables" / "pedidos", dict(PEDIDOS.schema))
    t.write(PEDIDOS.head(6))
    t.write(PEDIDOS.tail(6))
    lanc = pl.DataFrame({"conta": ["1.1", "2.1", "3.1"], "valor": [1000.0, -250.0, 75.5]})
    DeltaTable(fake.folder(WS_VENDAS, WH_FIN) / "Tables" / "dbo" / "lancamentos", dict(lanc.schema)).write(
        lanc
    )
    files = fake.folder(WS_VENDAS, LH_VENDAS) / "Files" / "metas"
    files.mkdir(parents=True, exist_ok=True)
    (files / "metas_2026.csv").write_text("uf,meta\nSP,1000\nRJ,600\n", encoding="utf-8")


def _shots(pg: Page, name: str, target: str | None = None) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-{name}-{theme}.png"
        (pg.locator(target).first if target else pg).screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _logout(pg: Page) -> None:
    pg.evaluate("() => fetch('/api/fabric/sair', { method: 'POST' })")


def _open_browser(pg: Page) -> None:
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Microsoft Fabric").click()
    pg.locator("dialog.fab-dialog[open]").wait_for(timeout=10000)
    pg.wait_for_timeout(500)


def _login(pg: Page) -> None:
    dlg = pg.locator("dialog.fab-dialog[open]")
    btn = dlg.locator("button", has_text="Entrar com a conta Microsoft")
    if btn.count():
        btn.click()
    dlg.locator(".fab-node", has_text="Vendas").first.wait_for(timeout=20000)


def _node(pg: Page, text: str) -> None:
    pg.locator("dialog.fab-dialog[open] .fab-node", has_text=text).first.click()
    pg.wait_for_timeout(700)


def _remove_sources(pg: Page) -> None:
    pg.evaluate(
        """async () => { const all = await fetch('/api/fabric/fontes').then((r) => r.json());
        for (const s of all) await fetch('/api/fabric/fontes/' + s.id, { method: 'DELETE' });
        const F = await import('/static/js/fabric_ui.js'); await F.refreshFabric(); }"""
    )


def navegador(pg: Page) -> None:
    _logout(pg)
    _open_browser(pg)
    dlg = pg.locator("dialog.fab-dialog[open]")
    check(
        "sem conta, o navegador pede para entrar com a conta da Microsoft",
        dlg.locator("button", has_text="Entrar com a conta Microsoft").count() == 1,
        "",
    )
    _shots(pg, "064-sem-conta", "dialog[open]")
    _login(pg)
    who = dlg.locator(".fab-who").inner_text()
    check(
        "depois de entrar, a conta aparece no topo", "Ana Souza" in who and "ana@exemplo.com.br" in who, who
    )
    check("o texto da tela não mostra token", "token-falso" not in dlg.inner_text(), "")
    _node(pg, "Vendas")
    items = dlg.locator(".fab-node").all_inner_texts()
    check("o workspace mostra os Lakehouses e o Warehouse", any("wh_financeiro" in i for i in items), items)
    _node(pg, "lh_vendas")
    _node(pg, "Tabelas")
    _node(pg, "pedidos")
    dlg.locator(".fab-preview .data-table").wait_for(timeout=20000)
    rows = dlg.locator(".fab-preview .data-table tbody tr").count()
    check("a prévia mostra as linhas da tabela", rows == 12, rows)
    facts = dlg.locator(".fab-facts").inner_text()
    check(
        "a prévia diz o caminho (OneLake) e o número de colunas",
        "OneLake" in facts and "4 colunas" in facts,
        facts,
    )
    _shots(pg, "064-navegador", "dialog[open]")
    _node(pg, "Files")
    _node(pg, "metas")
    check(
        "a pasta da área Files mostra o padrão dos arquivos",
        dlg.locator("input[aria-label='Padrão dos arquivos']").count() == 1,
        "",
    )
    _node(pg, "pedidos")
    dlg.locator(".fab-preview .data-table").wait_for(timeout=20000)
    _remove_sources(pg)
    dlg.locator("button", has_text="Adicionar como fonte").click()
    pg.locator(".dv-detail, .data-detail").first.wait_for(timeout=10000)
    pg.wait_for_timeout(600)
    text = pg.locator(".data-view").inner_text()
    check(
        "a fonte adicionada abre na vista Dados", "pedidos" in text and "Microsoft Fabric" in text, text[:200]
    )
    check(
        "o cadastro mostra o caminho de leitura",
        pg.locator("select[aria-label='Caminho de leitura']").count() >= 1,
        "",
    )
    _shots(pg, "064-fonte")


def endereco(pg: Page) -> None:
    _open_browser(pg)
    _login(pg)
    dlg = pg.locator("dialog.fab-dialog[open]")
    link = f"https://app.fabric.microsoft.com/groups/{WS_VENDAS}/lakehouses/{LH_VENDAS}?experience=fabric-developer&tableName=pedidos"
    dlg.locator("input[aria-label='Colar endereço do Fabric']").fill(link)
    dlg.locator("input[aria-label='Colar endereço do Fabric']").press("Enter")
    dlg.locator(".fab-preview .data-table").wait_for(timeout=20000)
    crumbs = dlg.locator(".fab-crumbs").first.inner_text()
    check("colar o link do portal vai direto à tabela", "pedidos" in crumbs and "lh_vendas" in crumbs, crumbs)
    selected = dlg.locator(".fab-node.selected").all_inner_texts()
    check("a árvore abre até a tabela e a marca", any("pedidos" in s for s in selected), selected)
    dlg.locator("input[aria-label='Buscar no Fabric']").fill("pedi")
    pg.wait_for_timeout(1200)
    found = dlg.locator(".fab-tree").inner_text()
    check("a busca acha a tabela pelo nome", "resultado" in found.lower() and "pedidos" in found, found[:200])
    _shots(pg, "064-endereco", "dialog[open]")
    pg.keyboard.press("Escape")


def consulta(pg: Page) -> None:
    _open_browser(pg)
    _login(pg)
    dlg = pg.locator("dialog.fab-dialog[open]")
    _node(pg, "Vendas")
    _node(pg, "wh_financeiro")
    dlg.locator("button", has_text="Escrever a consulta").click()
    dlg.locator(".fab-chip").first.wait_for(timeout=20000)
    chips = dlg.locator(".fab-chip").all_inner_texts()
    check("a lista das tabelas do Warehouse aparece para inserir", "dbo.lancamentos" in chips, chips)
    area = dlg.locator("textarea.fab-sql")
    area.fill("SELECT conta, valor\nFROM ")
    area.press("End")
    dlg.locator(".fab-chip", has_text="dbo.lancamentos").click()
    value = area.input_value()
    check("clicar na tabela insere o nome no cursor", value.endswith("[dbo].[lancamentos]"), value)
    dlg.locator("button", has_text="Prévia").click()
    dlg.locator(".fab-preview .data-table").wait_for(timeout=30000)
    rows = dlg.locator(".fab-preview .data-table tbody tr").count()
    check("a prévia da consulta roda no SQL endpoint", rows == 3, rows)
    _shots(pg, "064-consulta", "dialog[open]")
    seal = dlg.locator(".qg-live .qg-seal")
    pg.wait_for_timeout(700)
    check(
        "o selo confere a consulta do Fabric: sem WHERE, Atenção (spec 070)",
        seal.inner_text().strip() == "Atenção",
        seal.inner_text(),
    )
    area.fill("DELETE FROM [dbo].[lancamentos]")
    pg.wait_for_timeout(700)
    check("comando que não é SELECT fica Barrada", seal.inner_text().strip() == "Barrada", seal.inner_text())
    check("e desliga a prévia", dlg.locator("button", has_text="Prévia").is_disabled())
    check("e o Adicionar", dlg.locator("button", has_text="Adicionar como fonte").is_disabled())
    _shots(pg, "070-fabric-selo", "dialog[open]")
    pg.keyboard.press("Escape")


def caixa(pg: Page) -> None:
    pg.evaluate(
        """async ([ws, lh]) => { await fetch('/api/fabric/entrar', { method: 'POST' });
        await fetch('/api/fabric/fontes/pedidos_caixa', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: 'pedidos_caixa', nome: 'Pedidos', tipo: 'tabela',
            workspace: { id: ws, nome: 'Vendas' }, item: { id: lh, nome: 'lh_vendas', tipo: 'Lakehouse' }, tabela: 'pedidos' }) });
        const F = await import('/static/js/fabric_ui.js'); await F.refreshFabric(); }""",
        [WS_VENDAS, LH_VENDAS],
    )
    base.new_flow(pg)
    ids = pg.evaluate(
        """() => { const A = window.__A;
        const i = A.addNode('io.input_data', 120, 200, { dataset: 'fabric:pedidos_caixa' }).id;
        const f = A.addNode('prep.filter', 420, 200, { mode: 'simple', column: 'uf', operator: '==', value: 'SP' }).id;
        const s = A.addNode('prep.select', 700, 160, { fields: [{ name: 'cliente', keep: true }, { name: 'id', keep: false }, { name: 'uf', keep: false }, { name: 'valor', keep: false }] }).id;
        A.connect(i, 'out', f, 'in'); A.connect(f, 'T', s, 'in'); return { i, f, s }; }"""
    )
    base.configure(pg, ids["i"])
    before = pg.locator(".inspector .banner", has_text="Microsoft Fabric").first.inner_text()
    check("antes de executar, a caixa diz que só lê ao executar", "Execute para ler" in before, before)
    base.run(pg)
    base.configure(pg, ids["i"])
    text = pg.locator(".inspector .banner", has_text="OneLake").first.inner_text()
    check("o painel diz o caminho e o motivo", "OneLake" in text, text)
    check("o painel diz que só leu as colunas usadas", "2 colunas lidas" in text, text)
    check("o painel diz que o filtro foi aplicado no Fabric", "filtro aplicado no Fabric" in text, text)
    _shots(pg, "064-caixa", "#leftPanel")
    rows = pg.evaluate("id => window.__S.store.execution.node_results[id].anchors.T.row_count", ids["f"])
    check("o Filter continua certo depois da leitura filtrada", rows == 5, rows)
    base.run(pg)
    base.configure(pg, ids["i"])
    again = pg.locator(".inspector .banner", has_text="OneLake").first.inner_text()
    check("a segunda execução usa o que já leu (sem mudanças)", "Sem mudanças desde" in again, again)
    _shots(pg, "064-caixa-sem-mudancas", "#leftPanel")
    pg.locator(".inspector select[aria-label='Caminho de leitura']").select_option("sql")
    pg.wait_for_timeout(800)
    path = pg.evaluate(
        "() => window.__S.store.fabricSources.find((s) => s.id === 'pedidos_caixa').caminho_leitura"
    )
    check("trocar o caminho no painel fica na fonte", path == "sql", path)
    base.run(pg)
    base.configure(pg, ids["i"])
    sql = pg.locator(".inspector .banner", has_text="SQL endpoint").first.inner_text()
    check("pelo SQL endpoint, o painel diz o caminho escolhido", "SQL endpoint" in sql, sql)


def janela(pg: Page) -> None:
    pg.evaluate("() => fetch('/api/fabric/entrar', { method: 'POST' })")
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Microsoft Fabric…").click()
    dlg = pg.locator("dialog[open]").last
    dlg.locator(".fab-window").wait_for(timeout=10000)
    text = dlg.inner_text()
    check("a janela mostra a conta", "Ana Souza" in text, text[:200])
    check("a janela oferece o aplicativo da organização", dlg.locator(".fab-choice").count() == 2, "")
    check("a janela não mostra token nem segredo guardado", "token-falso" not in text, "")
    limits = dlg.locator(".qg-limits")
    check("a janela tem os limites do SQL endpoint (spec 070)", "Limites de segurança" in limits.inner_text())
    timeout = limits.locator("select[aria-label='Tempo máximo']")
    check("o Fabric vem com 10 minutos", timeout.input_value() == "600", timeout.input_value())
    check("a nota fala do SQL endpoint", "SQL endpoint" in limits.locator(".qg-kind-note").inner_text())
    _shots(pg, "064-janela", "dialog[open]")
    limits.locator("select[aria-label='Máximo de linhas']").select_option("1000000")
    dlg.get_by_role("button", name="Salvar").click()
    pg.wait_for_timeout(800)
    saved = pg.evaluate("async () => (await fetch('/api/fabric/limites')).json()")
    check(
        "Salvar guarda os limites do Fabric",
        saved["max_rows"] == 1_000_000 and saved["timeout_seconds"] == 600,
        saved,
    )


SCHEDULES = """() => {
  const now = new Date().toISOString();
  const item = (id, name, last) => ({ id, name, workflow_id: id, sentence: 'Todo dia às 07:00', next_text: 'amanhã, 07:00',
    paused: false, task: 'active', last, queue: null });
  const real = window.fetch;
  window.fetch = (url, opts) => String(url).startsWith('/api/schedules') && (!opts || !opts.method || opts.method === 'GET')
    ? Promise.resolve(new Response(JSON.stringify({ supported: true, max_concurrent: 1, items: [
        item('vendas', 'Vendas do dia', { status: 'failed', started_at: now, finished_at: now, message: 'O acesso ao Fabric venceu.', fabric_login: true }),
        item('metas', 'Metas por UF', { status: 'ok', started_at: now, finished_at: now, message: '' })],
      fabric: { agendamentos: ['vendas', 'metas'], parados: ['vendas'], conta: null,
        aviso: 'Uma execução agendada parou porque o acesso ao Microsoft Fabric venceu. Entre de novo.' } }),
      { headers: { 'Content-Type': 'application/json' } }))
    : real(url, opts);
  return import('/static/js/schedules_list.js').then((m) => m.openSchedulesList());
}"""


def agendamentos(pg: Page) -> None:
    """RF-6403: o aviso no topo da lista e o motivo na última execução, com Entrar de novo."""
    pg.evaluate(SCHEDULES)
    dlg = pg.locator("dialog[open]").last
    dlg.locator(".sch-fabric").wait_for(timeout=10000)
    notice = dlg.locator(".sch-fabric").inner_text()
    check(
        "o aviso do Fabric aparece no topo da lista",
        "venceu" in notice and "2 agendamentos" in notice,
        notice,
    )
    stopped = dlg.locator(".sch-item", has_text="Vendas do dia").inner_text()
    check("a execução parada diz o motivo e oferece Entrar de novo", "Entrar de novo" in stopped, stopped)
    _shots(pg, "064-agendamentos", "dialog[open]")
    dlg.locator(".sch-fabric button", has_text="Entrar na conta").click()
    pg.locator("dialog.fab-dialog[open]").wait_for(timeout=10000)
    check("Entrar abre o navegador do Fabric", True)
    pg.keyboard.press("Escape")


def dados(pg: Page) -> None:
    _remove_sources(pg)
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.wait_for_timeout(600)
    card = pg.locator(".data-view", has_text="Conectar ao Fabric")
    check("a vista Dados oferece Conectar ao Fabric", card.count() >= 1, "")


CHECKS_064 = {
    "navegador": navegador,
    "endereco": endereco,
    "consulta": consulta,
    "caixa": caixa,
    "janela": janela,
    "agendamentos": agendamentos,
    "dados": dados,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_064)
    with tempfile.TemporaryDirectory(prefix="conferir-fabric-") as folder:
        root = Path(folder) / "onelake"
        _seed(root)
        uv = shutil.which("uv") or "uv"
        fake = subprocess.Popen(  # noqa: S603
            [uv, "run", "python", "tests/fabric_fake.py", str(root), str(FAKE_PORT)],
            cwd=Path(__file__).resolve().parents[1],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(60):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{FAKE_PORT}/teste/conta", timeout=2)
                    break
                except OSError:
                    time.sleep(1)
            os.environ["PRODATA_FABRIC_TESTE"] = f"http://127.0.0.1:{FAKE_PORT}"
            base.CHECKS.clear()
            base.CHECKS.update(CHECKS_064)
            sys.argv = [sys.argv[0], *chosen]
            started = time.time()
            code = base.main()
            print(f"({time.time() - started:.0f} s)")
            return code
        finally:
            base.stop_server(fake)


if __name__ == "__main__":
    sys.exit(main())
