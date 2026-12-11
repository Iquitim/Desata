"""Input Data do Fabric no fluxo (spec 064, T07): caminho, colunas e filtro na leitura, sem mudanças, arquivos."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
from fastapi.testclient import TestClient

from delta_build import DeltaTable
from fabric_fake import LH_VENDAS, TOKEN, WH_FIN, WS_VENDAS, FakeFabric
from prodata.connectors import fabric

PEDIDOS = pl.DataFrame(
    {"id": [1, 2, 3, 4], "uf": ["SP", "RJ", "SP", "MG"], "valor": [10.0, 20.0, 30.0, 40.0]}
)


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeFabric:
    f = FakeFabric(tmp_path / "onelake")
    monkeypatch.setattr(fabric, "_transport", httpx.MockTransport(f.handle))
    monkeypatch.setenv(fabric.TEST_BASE_ENV, "http://fabric.falso")

    def get(url: str, timeout: float | None = None) -> httpx.Response:
        request = httpx.Request("GET", url)
        res = f.handle(request)
        res.request = request
        return res

    monkeypatch.setattr(httpx, "get", get)
    return f


@pytest.fixture
def table(fake: FakeFabric) -> DeltaTable:
    t = DeltaTable(fake.folder(WS_VENDAS, LH_VENDAS) / "Tables" / "pedidos", dict(PEDIDOS.schema))
    t.write(PEDIDOS.head(2))
    t.write(PEDIDOS.tail(2))
    return t


@pytest.fixture
def api(client: TestClient, fake: FakeFabric) -> TestClient:
    assert client.post("/api/fabric/entrar").status_code == 200
    return client


def _source(api: TestClient, sid: str = "t", **kw: Any) -> None:
    body = {
        "id": sid,
        "nome": "Pedidos",
        "tipo": "tabela",
        "workspace": {"id": WS_VENDAS, "nome": "Vendas"},
        "item": {"id": LH_VENDAS, "nome": "lh_vendas", "tipo": "Lakehouse"},
        "tabela": "pedidos",
        **kw,
    }
    res = api.put(f"/api/fabric/fontes/{sid}", json=body)
    assert res.status_code == 200, res.text


def _flow(source: str = "t", filter_cfg: dict[str, Any] | None = None, f_too: bool = False,
          mode: str = "memory") -> dict[str, Any]:  # fmt: skip
    nodes = [{"id": "i", "type": "io.input_data", "config": {"dataset": f"fabric:{source}"}}]
    edges = []
    if filter_cfg is not None:
        nodes += [
            {"id": "f", "type": "prep.filter", "config": filter_cfg},
            {"id": "s", "type": "prep.select", "config": {"fields": [{"name": "id", "keep": True},
                                                                   {"name": "uf", "keep": False},
                                                                   {"name": "valor", "keep": False}]}},
        ]  # fmt: skip
        edges += [
            {"id": "e1", "source": "i", "sourceHandle": "out", "target": "f", "targetHandle": "in"},
            {"id": "e2", "source": "f", "sourceHandle": "T", "target": "s", "targetHandle": "in"},
        ]
        if f_too:
            nodes.append({"id": "g", "type": "prep.select", "config": {}})
            edges.append(
                {"id": "e3", "source": "f", "sourceHandle": "F", "target": "g", "targetHandle": "in"}
            )
    return {"id": "fab", "name": "Fabric", "nodes": nodes, "edges": edges, "execution": {"mode": mode}}


def _run(api: TestClient, flow: dict[str, Any]) -> dict[str, Any]:
    res = api.post("/api/execute", json={"workflow": flow})
    assert res.status_code == 200, res.text
    results: dict[str, Any] = res.json()["node_results"]
    for node, result in results.items():
        assert result["status"] in ("executed", "cached"), (node, result.get("error"))
    return results


SP = {"mode": "simple", "column": "uf", "operator": "==", "value": "SP"}


def test_reads_only_used_columns_and_filters_in_the_read(api: TestClient, table: DeltaTable) -> None:
    table.write(pl.DataFrame({"id": [9], "uf": ["BA"], "valor": [5.0]}))  # um arquivo sem SP: nem é aberto
    _source(api)
    out = _run(api, _flow(filter_cfg=SP))
    info = out["i"]["extra"]["fabric"]
    assert info["caminho"] == "onelake" and info["colunas_lidas"] == 2 and info["filtro_na_leitura"]
    assert out["i"]["anchors"]["out"]["row_count"] == 2 and out["s"]["anchors"]["out"]["row_count"] == 2
    assert info["arquivos_pulados"] == 1 and info["arquivos_lidos"] == 2
    assert out["i"]["extra"]["source"] == "Pedidos"


def test_same_version_uses_what_was_read_until_read_again(
    api: TestClient, table: DeltaTable, fake: FakeFabric
) -> None:
    _source(api)
    _run(api, _flow())
    again = _run(api, _flow())["i"]["extra"]
    assert again["fabric"]["sem_mudancas"] and again["fabric"]["lido_em"]
    assert not again.get("warnings")  # boa notícia: o painel da caixa diz "sem mudanças desde", não é aviso
    table.write(pl.DataFrame({"id": [5], "uf": ["BA"], "valor": [1.0]}))
    changed = _run(api, _flow())["i"]
    assert not changed["extra"]["fabric"].get("sem_mudancas") and changed["anchors"]["out"]["row_count"] == 5
    assert api.post("/api/fabric/fontes/t/ler-de-novo").status_code == 204
    assert not _run(api, _flow())["i"]["extra"]["fabric"].get("sem_mudancas")


def test_filter_with_f_connected_stays_in_the_box(api: TestClient, table: DeltaTable) -> None:
    _source(api)
    out = _run(api, _flow(filter_cfg=SP, f_too=True))
    info = out["i"]["extra"]["fabric"]
    assert not info["filtro_na_leitura"] and "saída F" in info["filtro_nota"]
    assert out["i"]["anchors"]["out"]["row_count"] == 4 and out["f"]["anchors"]["F"]["row_count"] == 2


def test_operator_that_does_not_go_to_the_read(api: TestClient, table: DeltaTable) -> None:
    _source(api)
    contains = {"mode": "simple", "column": "uf", "operator": "contains", "value": "s"}
    out = _run(api, _flow(filter_cfg=contains))
    assert (
        not out["i"]["extra"]["fabric"]["filtro_na_leitura"] and out["s"]["anchors"]["out"]["row_count"] == 2
    )


def test_sql_endpoint_path_with_filter_and_expression(api: TestClient, table: DeltaTable) -> None:
    _source(api, caminho_leitura="sql")
    out = _run(api, _flow(filter_cfg=SP))
    info = out["i"]["extra"]["fabric"]
    assert info["caminho"] == "sql" and info["motivo"] == "escolhido na caixa" and info["filtro_na_leitura"]
    assert out["i"]["anchors"]["out"]["row_count"] == 2 and out["s"]["anchors"]["out"]["row_count"] == 2
    expression = {"mode": "expression", "expression": "[valor] >= 30"}
    out = _run(api, _flow(filter_cfg=expression))
    assert out["i"]["extra"]["fabric"]["filtro_na_leitura"] and out["i"]["anchors"]["out"]["row_count"] == 2
    _source(api)  # no OneLake, a expressão fica na caixa Filter
    out = _run(api, _flow(filter_cfg=expression))
    assert (
        not out["i"]["extra"]["fabric"]["filtro_na_leitura"] and out["s"]["anchors"]["out"]["row_count"] == 2
    )


def test_warehouse_and_written_query(api: TestClient, fake: FakeFabric, table: DeltaTable) -> None:
    caixa = fake.folder(WS_VENDAS, WH_FIN) / "Tables" / "dbo" / "caixa"
    DeltaTable(caixa, {"dia": pl.Int64()}).write(pl.DataFrame({"dia": [1, 2, 3]}))
    _source(api, "w", item={"id": WH_FIN, "nome": "wh_financeiro", "tipo": "Warehouse"}, tabela="caixa")
    out = _run(api, _flow("w"))["i"]
    assert out["extra"]["fabric"]["caminho"] == "sql" and out["anchors"]["out"]["row_count"] == 3
    _source(api, "c", tipo="consulta", consulta="SELECT uf, SUM(valor) AS total FROM dbo.pedidos GROUP BY uf")
    assert _run(api, _flow("c"))["i"]["anchors"]["out"]["row_count"] == 3


def test_renamed_item_is_found_by_id(api: TestClient, table: DeltaTable, fake: FakeFabric) -> None:
    _source(api)
    fake.items[WS_VENDAS][0]["displayName"] = "lh_vendas_2026"
    out = _run(api, _flow())["i"]
    assert any("lh_vendas_2026" in w for w in out["extra"]["warnings"])
    assert api.get("/api/fabric/fontes/t").json()["item"]["nome"] == "lh_vendas_2026"


def test_files_and_folders_download_only_what_changed(api: TestClient, fake: FakeFabric) -> None:
    folder = fake.folder(WS_VENDAS, LH_VENDAS) / "Files" / "entrada"
    folder.mkdir(parents=True)
    (folder / "jan.csv").write_text("uf;meta\nSP;9\nRJ;4\n", encoding="utf-8")
    (folder / "fev.csv").write_text("uf;meta\nSP;7\n", encoding="utf-8")
    (folder / "leia.txt").write_text("nada", encoding="utf-8")
    _source(api, "a", tipo="arquivo", caminho="entrada/jan.csv", tabela="")
    first = _run(api, _flow("a"))["i"]
    assert first["anchors"]["out"]["row_count"] == 2 and first["extra"]["fabric"]["baixados"] == 1
    again = _run(api, _flow("a"))["i"]["extra"]
    assert again["fabric"]["baixados"] == 0 and not again.get("warnings")
    _source(api, "p", tipo="pasta", caminho="entrada", tabela="", opcoes={"pattern": "*.csv"})
    out = _run(api, _flow("p"))["i"]
    assert out["anchors"]["out"]["row_count"] == 3 and out["extra"]["fabric"]["arquivos"] == 2
    assert all(c["metodo"] in ("GET", "HEAD") for c in fake.calls)


def test_large_volume_reads_in_parts_and_matches(api: TestClient, table: DeltaTable) -> None:
    _source(api)
    memory = _run(api, _flow(filter_cfg=SP))
    large = _run(api, {**_flow(filter_cfg=SP, mode="large"), "id": "fab2"})
    assert large["s"]["anchors"]["out"]["row_count"] == memory["s"]["anchors"]["out"]["row_count"] == 2


def test_without_login_the_box_says_to_sign_in(
    client: TestClient, fake: FakeFabric, table: DeltaTable
) -> None:
    assert client.post("/api/fabric/entrar").status_code == 200
    _source(client)
    client.post("/api/fabric/sair")
    result = client.post("/api/execute", json={"workflow": _flow()}).json()["node_results"]["i"]
    assert result["status"] == "error" and "Entre" in result["error"] and result["extra"]["fabric_login"]


def test_opening_the_flow_does_not_call_the_fabric(
    api: TestClient, table: DeltaTable, fake: FakeFabric
) -> None:
    _source(api)
    fake.calls.clear()
    report = api.post("/api/execute", json={"workflow": _flow(), "hold_exports": True}).json()
    assert report["node_results"]["i"]["status"] != "executed" and not fake.calls


def test_team_source_wins_and_is_not_renamed_locally(tmp_path: Path) -> None:
    from prodata.connectors.fabric_model import FabricSource
    from prodata.connectors.fabric_store import FabricStore
    from prodata.connectors.secrets import MemorySecretStore
    from prodata.team.overlay import OverlayFabric

    base = {
        "tipo": "tabela",
        "workspace": {"id": WS_VENDAS},
        "item": {"id": LH_VENDAS, "nome": "lh"},
        "tabela": "t",
    }
    local = FabricStore(tmp_path / "fabric", MemorySecretStore(), tmp_path / "cache")
    local.save_source(FabricSource.model_validate({**base, "id": "s", "nome": "Local"}))
    team_source = FabricSource.model_validate({**base, "id": "s", "nome": "Da equipe", "tabela": "outra"})

    class Defs:
        def get(self, kind: str, key: str) -> FabricSource | None:
            return team_source if (kind, key) == ("fabric", "s") else None

    overlay = OverlayFabric(local, Defs())  # type: ignore[arg-type]
    assert overlay.source("s").nome == "Da equipe"
    assert overlay.rename_seen(team_source, "Vendas", "novo") == team_source
    assert local.source("s").nome == "Local" and overlay.cache_dir == local.cache_dir


def test_token_never_in_the_flow_files_logs_or_answers(
    api: TestClient, table: DeltaTable, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Critério 5 da spec 064: o token não aparece no fluxo salvo, em arquivo nenhum, no log nem nas respostas."""
    caplog.set_level(logging.DEBUG)
    _source(api)
    _source(api, "q", caminho_leitura="sql")
    answers = [json.dumps(_run(api, _flow(filter_cfg=SP))), json.dumps(_run(api, _flow("q", filter_cfg=SP)))]
    flow = _flow(filter_cfg=SP)
    assert api.put("/api/workflows/fabric_token", json=flow).status_code == 200
    for url in ("/api/fabric/conta", "/api/fabric/fontes", "/api/fabric/workspaces", "/api/workflows/fabric_token",
                f"/api/fabric/workspaces/{WS_VENDAS}/itens"):  # fmt: skip
        answers.append(api.get(url).text)
    secret = TOKEN.encode()
    assert not any(TOKEN in a for a in answers)
    assert TOKEN not in caplog.text
    leaked = [p for p in tmp_path.rglob("*") if p.is_file() and not p.is_relative_to(tmp_path / "onelake")
              and (secret in (data := p.read_bytes()) or TOKEN.encode("utf-16-le") in data)]  # fmt: skip
    assert leaked == []
