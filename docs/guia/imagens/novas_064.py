"""Capturas da spec 064 (Microsoft Fabric), para o guia, com o Fabric falso (``tests/fabric_fake.py``).

- ``fabric-navegador``: o navegador do Fabric depois de colar o link do portal: a conta, a árvore aberta até a tabela e
  a prévia, com o caminho (OneLake);
- ``fabric-arquivos``: uma pasta da área Files, com o padrão dos arquivos e Adicionar como fonte;
- ``fabric-caixa``: o painel da caixa Input Data depois de executar com um Filter: o caminho e o motivo, as colunas
  lidas e o filtro aplicado no Fabric.

A conta do Fabric falso é de exemplo (``ana@exemplo.com.br``): nenhum nome de organização, tenant ou e-mail real.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from delta_build import DeltaTable
from fabric_fake import LH_VENDAS, WH_FIN, WS_VENDAS, FakeFabric

Shot = Callable[..., None]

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


def seed(root: Path) -> None:
    """As tabelas e os arquivos do Fabric falso: pedidos (Lakehouse), lancamentos (Warehouse) e metas (Files)."""
    fake = FakeFabric(root)
    table = DeltaTable(fake.folder(WS_VENDAS, LH_VENDAS) / "Tables" / "pedidos", dict(PEDIDOS.schema))
    table.write(PEDIDOS.head(6))
    table.write(PEDIDOS.tail(6))
    lanc = pl.DataFrame({"conta": ["1.1", "2.1", "3.1"], "valor": [1000.0, -250.0, 75.5]})
    DeltaTable(fake.folder(WS_VENDAS, WH_FIN) / "Tables" / "dbo" / "lancamentos", dict(lanc.schema)).write(
        lanc
    )
    files = fake.folder(WS_VENDAS, LH_VENDAS) / "Files" / "metas"
    files.mkdir(parents=True, exist_ok=True)
    for year, base in (("2025", 900), ("2026", 1000)):
        (files / f"metas_{year}.csv").write_text(f"uf,meta\nSP,{base}\nRJ,{base // 2}\n", encoding="utf-8")


def _browser(pg: Any) -> Any:
    pg.locator("#viewSwitch .segment[data-view=data]").click()
    pg.locator(".dv-list-head button", has_text="Adicionar").click()
    pg.locator(".menu .menu-item", has_text="Microsoft Fabric").click()
    dlg = pg.locator("dialog.fab-dialog[open]")
    dlg.wait_for(timeout=10000)
    login = dlg.locator("button", has_text="Entrar com a conta Microsoft")
    dlg.locator(".fab-who").wait_for(timeout=10000)
    if login.count():
        login.click()
    dlg.locator(".fab-node", has_text="Vendas").first.wait_for(timeout=20000)
    return dlg


def part_064(pg: Any, shot: Shot) -> None:
    dlg = _browser(pg)
    link = f"https://app.fabric.microsoft.com/groups/{WS_VENDAS}/lakehouses/{LH_VENDAS}?experience=fabric-developer&tableName=pedidos"
    dlg.locator("input[aria-label='Colar endereço do Fabric']").fill(link)
    dlg.locator("input[aria-label='Colar endereço do Fabric']").press("Enter")
    dlg.locator(".fab-preview .data-table").wait_for(timeout=20000)
    dlg.locator("input[aria-label='Colar endereço do Fabric']").fill(link)  # o link colado aparece no print
    pg.wait_for_timeout(800)
    shot(dlg, "fabric-navegador")

    dlg.locator(".fab-node", has_text="Files").first.click()
    pg.wait_for_timeout(800)
    dlg.locator(".fab-node", has_text="metas").first.click()  # escolhe a pasta e abre os arquivos dela
    dlg.locator(".fab-node", has_text="metas_2026.csv").wait_for(timeout=10000)
    pg.wait_for_timeout(500)
    shot(dlg, "fabric-arquivos")

    dlg.locator(".fab-node", has_text="pedidos").first.click()
    dlg.locator(".fab-preview .data-table").wait_for(timeout=20000)
    dlg.locator("button", has_text="Adicionar como fonte").click()
    pg.wait_for_function("() => (window.__S.store.fabricSources || []).some((s) => s.id === 'pedidos')")
    pg.wait_for_timeout(500)

    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)
    ids = pg.evaluate(
        """() => { const A = window.__A;
        const i = A.addNode('io.input_data', 120, 200, { dataset: 'fabric:pedidos', __label: 'pedidos' }).id;
        const f = A.addNode('prep.filter', 420, 200, { mode: 'simple', column: 'uf', operator: '==', value: 'SP' }).id;
        const s = A.addNode('prep.select', 700, 160, { fields: [{ name: 'cliente', keep: true }, { name: 'id', keep: false },
          { name: 'uf', keep: false }, { name: 'valor', keep: true }] }).id;
        A.connect(i, 'out', f, 'in'); A.connect(f, 'T', s, 'in'); return { i, f, s }; }"""
    )
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.evaluate("id => window.__S.select(id)", ids["i"])
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.locator(".inspector .banner", has_text="OneLake").first.wait_for(timeout=10000)
    pg.wait_for_timeout(500)
    shot(pg.locator("#leftPanel"), "fabric-caixa")
    # a fonte sai e a conta também: as etapas seguintes (a lista da vista Dados, spec 066) contam as fontes
    pg.evaluate(
        """async () => { await fetch('/api/fabric/fontes/pedidos', { method: 'DELETE' });
        await fetch('/api/fabric/sair', { method: 'POST' });
        const F = await import('/static/js/fabric_ui.js'); await F.refreshFabric(); }"""
    )
