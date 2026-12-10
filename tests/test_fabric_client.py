"""Cliente do Fabric e do OneLake contra o Fabric falso (spec 064, RF-6411, RF-6441, RF-6451)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from fabric_fake import LH_ESQUEMAS, LH_VENDAS, TOKEN, WH_FIN, WS_RH, WS_VENDAS, FakeFabric
from prodata.connectors import fabric
from prodata.connectors.fabric import FabricClient, FabricError


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeFabric:
    f = FakeFabric(tmp_path / "onelake")
    monkeypatch.setattr(fabric, "_transport", httpx.MockTransport(f.handle))
    monkeypatch.delenv(fabric.TEST_BASE_ENV, raising=False)
    return f


@pytest.fixture
def client(fake: FakeFabric) -> FabricClient:
    return FabricClient(lambda _resource: TOKEN)


def test_workspaces_items_and_tables_through_the_pages(fake: FakeFabric, client: FabricClient) -> None:
    fake.workspaces.append({"id": "ws-3", "displayName": "Marketing", "type": "Workspace"})
    assert [w["nome"] for w in client.workspaces()] == ["Vendas", "RH", "Marketing"]  # 3 itens em 2 páginas
    items = client.items(WS_VENDAS)
    assert [(i["nome"], i["tipo"]) for i in items] == [
        ("lh_contabil", "Lakehouse"),
        ("lh_vendas", "Lakehouse"),
        ("wh_financeiro", "Warehouse"),
    ]
    for name in ("pedidos", "clientes", "produtos"):
        (fake.folder(WS_VENDAS, LH_VENDAS) / "Tables" / name / "_delta_log").mkdir(parents=True)
    assert [t["nome"] for t in client.lakehouse_tables(WS_VENDAS, LH_VENDAS)] == [
        "clientes",
        "pedidos",
        "produtos",
    ]
    lake = client.item(WS_VENDAS, LH_VENDAS, "Lakehouse")
    assert lake["sql"].endswith(".datawarehouse.fabric.microsoft.com") and lake["esquemas"] is False
    assert client.item(WS_VENDAS, LH_ESQUEMAS, "Lakehouse")["esquemas"] is True
    assert client.item(WS_VENDAS, WH_FIN, "Warehouse")["sql"]


def test_onelake_lists_reads_ranges_and_heads(fake: FakeFabric, client: FabricClient) -> None:
    files = fake.folder(WS_VENDAS, LH_VENDAS) / "Files"
    (files / "entrada").mkdir()
    (files / "entrada" / "notas.csv").write_bytes(b"0123456789")
    listed = client.list(WS_VENDAS, LH_VENDAS, "Files")
    assert [(p["nome"], p["pasta"]) for p in listed] == [("entrada", True)]
    deep = client.list(WS_VENDAS, LH_VENDAS, "Files", recursive=True)
    assert [p["caminho"] for p in deep] == ["Files/entrada", "Files/entrada/notas.csv"]
    assert deep[1]["tamanho"] == 10 and deep[1]["etag"]
    assert client.read(WS_VENDAS, LH_VENDAS, "Files/entrada/notas.csv", 2, 5) == b"234"
    assert client.read(WS_VENDAS, LH_VENDAS, "Files/entrada/notas.csv") == b"0123456789"
    assert client.head(WS_VENDAS, LH_VENDAS, "Files/entrada/notas.csv")["tamanho"] == 10
    assert b"".join(client.stream(WS_VENDAS, LH_VENDAS, "Files/entrada/notas.csv", chunk=4)) == b"0123456789"
    assert fake.calls[-1]["range"] == "bytes=8-9"


def test_only_reads(fake: FakeFabric, client: FabricClient) -> None:
    with pytest.raises(FabricError, match="só lê"):
        client._send("PUT", f"{fabric.ONELAKE}/{WS_VENDAS}/{LH_VENDAS}/Files/x.csv", "onelake")
    assert not any(c["metodo"] not in ("GET", "HEAD") for c in fake.calls)


@pytest.mark.parametrize(
    ("setup", "kind", "words"),
    [
        (lambda f: f.forbidden.add(WS_VENDAS), "permissao", "Sem permissão"),
        (lambda f: f.paused.add(WS_VENDAS), "capacidade", "pausada"),
        (lambda f: f.items.pop(WS_VENDAS), "nao_existe", "não existe mais"),
    ],
)
def test_common_errors_in_portuguese(
    fake: FakeFabric, client: FabricClient, setup: object, kind: str, words: str
) -> None:
    setup(fake)  # type: ignore[operator]
    with pytest.raises(FabricError) as info:
        client.items(WS_VENDAS)
    assert info.value.kind == kind and words in info.value.message
    assert TOKEN not in info.value.message and TOKEN not in info.value.details


def test_onelake_errors(fake: FakeFabric, client: FabricClient) -> None:
    with pytest.raises(FabricError) as info:
        client.read(WS_VENDAS, LH_VENDAS, "Files/sumiu.csv")
    assert info.value.kind == "nao_existe"
    fake.paused.add(WS_RH)
    with pytest.raises(FabricError) as info:
        client.list(WS_RH, "qualquer", "Files")
    assert info.value.kind == "capacidade"


def test_expired_token_and_no_internet(fake: FakeFabric, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(FabricError) as info:
        FabricClient(lambda _r: "token-velho").workspaces()
    assert info.value.kind == "login" and "token-velho" not in info.value.details

    def offline(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("getaddrinfo failed")

    monkeypatch.setattr(fabric, "_transport", httpx.MockTransport(offline))
    with pytest.raises(FabricError) as info:
        FabricClient(lambda _r: TOKEN).workspaces()
    assert info.value.kind == "rede" and "internet" in info.value.message


def test_busy_waits_for_retry_after(fake: FakeFabric, client: FabricClient) -> None:
    fake.busy = 2
    assert len(client.workspaces()) == 2
    fake.busy = 99
    with pytest.raises(FabricError) as info:
        client.workspaces()
    assert info.value.kind == "limite"


def test_names_work_like_ids_on_onelake(fake: FakeFabric, client: FabricClient) -> None:
    (fake.folder(WS_VENDAS, LH_VENDAS) / "Files" / "a.txt").write_text("oi", encoding="utf-8")
    assert client.read("Vendas", "lh_vendas.Lakehouse", "Files/a.txt") == b"oi"


def test_delta_table_read_through_onelake(fake: FakeFabric, client: FabricClient) -> None:
    import polars as pl

    from delta_build import DeltaTable
    from prodata.connectors.delta_log import snapshot
    from prodata.connectors.delta_read import Condition, read
    from prodata.connectors.fabric import TableFiles

    t = DeltaTable(
        fake.folder(WS_VENDAS, LH_VENDAS) / "Tables" / "pedidos", {"id": pl.Int64(), "uf": pl.String()}
    )
    t.write(pl.DataFrame({"id": [1, 2], "uf": ["SP", "RJ"]}))
    t.write(pl.DataFrame({"id": [3], "uf": ["SP"]}))
    files = TableFiles(client, WS_VENDAS, LH_VENDAS, "Tables/pedidos")
    snap = snapshot(files)
    df, _ = read(files, snap, ["id"], [Condition("uf", "==", "SP")])
    assert sorted(df["id"].to_list()) == [1, 3] and snap.version == 2
    assert all(c["metodo"] in ("GET", "HEAD") for c in fake.calls)
