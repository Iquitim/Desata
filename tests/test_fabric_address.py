"""Endereço colado do Fabric (spec 064, RF-6414)."""

from __future__ import annotations

import pytest

from prodata.connectors.fabric_address import parse
from prodata.errors import InvalidInputError

WS = "6f1a2b3c-0000-4000-8000-000000000001"
LH = "7a8b9c0d-0000-4000-8000-000000000002"


def test_portal_link_of_a_lakehouse_and_of_a_table() -> None:
    a = parse(f"https://app.fabric.microsoft.com/groups/{WS}/lakehouses/{LH}?experience=fabric-developer")
    assert (a.forma, a.workspace, a.item, a.tipo, a.area) == ("portal", WS, LH, "Lakehouse", "")
    a = parse(f"app.fabric.microsoft.com/groups/{WS}/lakehouses/{LH}?tableName=vendas.pedidos")
    assert a.tabela == ("vendas", "pedidos")
    a = parse(f"https://app.powerbi.com/groups/me/warehouses/{LH}")
    assert (a.workspace, a.tipo) == ("me", "Warehouse")


def test_sql_endpoint_alone_or_in_a_connection_string() -> None:
    host = "x6eps4xrq2xudenlfv6naeo3i4-abcdefgh.datawarehouse.fabric.microsoft.com"
    assert parse(host).servidor == host
    a = parse(f"Server=tcp:{host.upper()},1433;Database=lh_vendas;Encrypt=True")
    assert (parse(f"{host};Database=wh").servidor, parse(f"{host};Database=wh").banco) == (host, "wh")
    assert (a.forma, a.servidor, a.banco) == ("sql", host, "lh_vendas")


def test_onelake_paths_with_names_or_ids() -> None:
    a = parse("abfss://Vendas@onelake.dfs.fabric.microsoft.com/lh_vendas.Lakehouse/Tables/dbo/pedidos")
    assert (a.forma, a.workspace, a.item, a.tipo, a.tabela) == (
        "onelake",
        "Vendas",
        "lh_vendas",
        "Lakehouse",
        ("dbo", "pedidos"),
    )
    a = parse(f"https://onelake.dfs.fabric.microsoft.com/{WS}/{LH}/Files/entrada/2026/notas%20dezembro.csv")
    assert (a.workspace, a.item, a.tipo, a.area, a.caminho) == (
        WS,
        LH,
        "",
        "Files",
        "entrada/2026/notas dezembro.csv",
    )
    a = parse("https://onelake.dfs.fabric.microsoft.com/Vendas/lh_vendas.Lakehouse/Tables/pedidos")
    assert a.tabela == ("dbo", "pedidos")  # Lakehouse sem esquemas


@pytest.mark.parametrize(
    "text",
    [
        "",
        "https://exemplo.com.br/relatorio",
        "abfss://dados@conta.dfs.core.windows.net/pasta",
        "https://onelake.dfs.fabric.microsoft.com/so_o_workspace",
        "https://onelake.dfs.fabric.microsoft.com/Vendas/lh.Lakehouse/Outra/x",
        "https://app.fabric.microsoft.com/home",
        "meu-servidor.database.windows.net",
    ],
)
def test_other_addresses_say_what_was_expected(text: str) -> None:
    with pytest.raises(InvalidInputError):
        parse(text)


def test_not_fabric_message_lists_the_accepted_forms() -> None:
    with pytest.raises(InvalidInputError, match=r"datawarehouse\.fabric\.microsoft\.com"):
        parse("https://exemplo.com.br/relatorio")
