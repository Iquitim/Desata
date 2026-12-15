"""Fontes do Fabric (spec 064, T06): conta, navegação, endereço colado, busca, recentes, prévia, cadastro, equipe."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
from fastapi.testclient import TestClient

from delta_build import DeltaTable
from fabric_fake import LH_ESQUEMAS, LH_VENDAS, SQL_HOST, TOKEN, WH_FIN, WS_RH, WS_VENDAS, FakeFabric
from prodata import brand_migration
from prodata.connectors import fabric
from prodata.connectors.fabric_model import FabricSource
from prodata.domain.workflow import Workflow
from prodata.team.trust_diff import definition_prints, sensitive_parts

PEDIDOS = pl.DataFrame({"id": [1, 2, 3], "uf": ["SP", "RJ", "SP"]})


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
    DeltaTable(f.folder(WS_VENDAS, LH_VENDAS) / "Tables" / "pedidos", dict(PEDIDOS.schema)).write(PEDIDOS)
    metas = f.folder(WS_VENDAS, LH_ESQUEMAS) / "Tables" / "vendas" / "metas"
    DeltaTable(metas, {"uf": pl.String()}).write(pl.DataFrame({"uf": ["SP"]}))
    caixa = f.folder(WS_VENDAS, WH_FIN) / "Tables" / "dbo" / "caixa"
    DeltaTable(caixa, {"dia": pl.Int64()}).write(pl.DataFrame({"dia": [1, 2]}))
    files = f.folder(WS_VENDAS, LH_VENDAS) / "Files" / "entrada"
    files.mkdir(parents=True)
    (files / "metas_2026.csv").write_text("uf;meta\nSP;9\n", encoding="utf-8")
    return f


@pytest.fixture
def logged(client: TestClient, fake: FakeFabric) -> TestClient:
    res = client.post("/api/fabric/entrar")
    assert res.status_code == 200, res.text
    return client


def _table(item: str = LH_VENDAS, kind: str = "Lakehouse", **kw: Any) -> dict[str, Any]:
    return {
        "tipo": "tabela",
        "workspace": {"id": WS_VENDAS, "nome": "Vendas"},
        "item": {"id": item, "nome": "lh_vendas", "tipo": kind},
        "tabela": "pedidos",
        **kw,
    }


def test_without_login_says_what_to_do(client: TestClient, fake: FakeFabric) -> None:
    assert client.get("/api/fabric/conta").json()["conta"] is None
    res = client.get("/api/fabric/workspaces")
    assert res.status_code == 400 and res.json()["code"] == "fabric_login" and "Entre" in res.json()["detail"]


def test_login_browse_and_never_a_token(logged: TestClient, fake: FakeFabric) -> None:
    conta = logged.get("/api/fabric/conta").json()["conta"]
    assert conta["email"] == "ana@exemplo.com.br" and conta["organizacao"] == "exemplo.com.br"
    seen = [logged.get("/api/fabric/workspaces")]
    assert [w["nome"] for w in seen[0].json()] == ["RH", "Vendas"]
    seen.append(logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens"))
    assert [i["nome"] for i in seen[-1].json()] == ["lh_contabil", "lh_vendas", "wh_financeiro"]
    seen.append(logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{LH_VENDAS}/tabelas"))
    assert seen[-1].json()["tabelas"][0]["nome"] == "pedidos"
    seen.append(logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{LH_ESQUEMAS}/tabelas"))
    assert [(t["esquema"], t["nome"]) for t in seen[-1].json()["tabelas"]] == [("vendas", "metas")]
    seen.append(
        logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{WH_FIN}/tabelas", params={"tipo": "Warehouse"})
    )
    assert seen[-1].json()["tabelas"] == [{"esquema": "dbo", "nome": "caixa"}]
    seen.append(logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{LH_VENDAS}/arquivos"))
    assert [(e["nome"], e["pasta"]) for e in seen[-1].json()] == [("entrada", True)]
    seen.append(logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{LH_VENDAS}/arquivos?caminho=entrada"))
    assert seen[-1].json()[0]["nome"] == "metas_2026.csv"
    assert all(TOKEN not in r.text for r in seen)
    assert all(c["metodo"] in ("GET", "HEAD") for c in fake.calls)


def test_search_finds_what_was_opened_with_the_path(logged: TestClient, fake: FakeFabric) -> None:
    logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens")
    logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{LH_VENDAS}/tabelas")
    logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens/{LH_VENDAS}/arquivos?caminho=entrada")
    found = logged.get("/api/fabric/busca", params={"q": "PED"}).json()
    assert [f["caminho_tela"] for f in found] == ["Vendas › lh_vendas › dbo.pedidos"]
    found = logged.get("/api/fabric/busca", params={"q": "metas"}).json()
    assert found[0]["tipo"] == "arquivo" and found[0]["caminho"] == "entrada/metas_2026.csv"
    assert logged.get("/api/fabric/busca", params={"q": " "}).json() == []


def test_recent_on_top_without_repeating(logged: TestClient) -> None:
    for name in ("pedidos", "metas", "pedidos"):
        body = {"tipo": "tabela", "workspace": {"id": WS_VENDAS, "nome": "Vendas"},
                "item": {"id": LH_VENDAS, "nome": "lh_vendas"}, "esquema": "dbo", "tabela": name}  # fmt: skip
        assert logged.post("/api/fabric/recentes", json=body).status_code == 204
    assert [r["tabela"] for r in logged.get("/api/fabric/recentes").json()] == ["pedidos", "metas"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "https://onelake.dfs.fabric.microsoft.com/Vendas/lh_vendas.Lakehouse/Tables/pedidos",
            ("tabela", LH_VENDAS),
        ),
        (
            f"https://app.fabric.microsoft.com/groups/{WS_VENDAS}/warehouses/{WH_FIN}?experience=fabric",
            ("item", WH_FIN),
        ),
        (
            "abfss://Vendas@onelake.dfs.fabric.microsoft.com/lh_vendas.Lakehouse/Files/entrada",
            ("pasta", LH_VENDAS),
        ),
        (f"{SQL_HOST};Database=wh_financeiro", ("item", WH_FIN)),
    ],
)
def test_pasted_address_becomes_ids_and_names(
    logged: TestClient, text: str, expected: tuple[str, str]
) -> None:
    res = logged.post("/api/fabric/endereco", json={"texto": text})
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["tipo"], body["item"]["id"]) == expected and body["workspace"]["id"] == WS_VENDAS


def test_pasted_address_that_does_not_exist(logged: TestClient) -> None:
    res = logged.post(
        "/api/fabric/endereco",
        json={"texto": f"https://app.fabric.microsoft.com/groups/{WS_RH}/lakehouses/nada"},
    )
    assert res.status_code == 400 and res.json()["fabric_erro"] == "nao_existe"


def test_preview_and_info_by_the_path_the_read_would_use(logged: TestClient, fake: FakeFabric) -> None:
    res = logged.post("/api/fabric/previa", json=_table())
    assert res.status_code == 200, res.text
    body = res.json()
    assert (
        body["caminho"] == "onelake"
        and len(body["rows"]) == 3
        and [c["name"] for c in body["columns"]] == ["id", "uf"]
    )
    info = logged.post("/api/fabric/tabela", json=_table()).json()
    assert info["linhas"] == 3 and info["versao"] == 1 and info["caminho"] == "onelake"
    sql = logged.post("/api/fabric/previa", json=_table(caminho_leitura="sql")).json()
    assert sql["caminho"] == "sql" and sql["motivo"] == "escolhido na caixa" and len(sql["rows"]) == 3
    query = {
        **_table(),
        "tipo": "consulta",
        "consulta": "SELECT uf, COUNT(*) AS n FROM dbo.pedidos GROUP BY uf",
    }
    assert len(logged.post("/api/fabric/previa", json=query).json()["rows"]) == 2
    wh = logged.post("/api/fabric/tabela", json={**_table(WH_FIN, "Warehouse"), "tabela": "caixa"}).json()
    assert wh["caminho"] == "sql" and wh["linhas"] == 2


def test_sources_are_saved_without_token_and_only_read(logged: TestClient, settings: Any) -> None:
    body = {**_table(), "id": "f1", "nome": "Pedidos do Fabric"}
    assert logged.put("/api/fabric/fontes/f1", json=body).status_code == 200
    assert [s["nome"] for s in logged.get("/api/fabric/fontes").json()] == ["Pedidos do Fabric"]
    bad = {**body, "tipo": "consulta", "consulta": "DELETE FROM dbo.pedidos"}
    assert logged.put("/api/fabric/fontes/f1", json=bad).status_code == 422
    saved = (settings.storage_dir / "fabric" / "fontes.json").read_text(encoding="utf-8")
    assert TOKEN not in saved and "token" not in saved.lower()
    assert logged.post("/api/fabric/fontes/f1/ler-de-novo").status_code == 204
    assert logged.delete("/api/fabric/fontes/f1").status_code == 204


def test_consulta_escrita_aparece_na_seguranca_das_consultas(logged: TestClient) -> None:
    """Spec 070, RF-7044: a janela Segurança das consultas lista as consultas escritas no Fabric, com o selo."""
    body = {
        **_table(),
        "id": "q1",
        "nome": "Pedidos por UF",
        "tipo": "consulta",
        "consulta": "SELECT * FROM dbo.pedidos",
    }
    assert logged.put("/api/fabric/fontes/q1", json=body).status_code == 200
    item = next(i for i in logged.get("/api/queries/check").json() if i["id"] == "q1")
    assert item["mode"] == "fabric" and item["level"] == "warn" and item["dialect"] == "Microsoft Fabric"
    assert item["connection_name"].startswith("Fabric · ")
    assert item["limits"]["timeout_seconds"] == 600
    assert logged.get("/api/fabric/fontes/f1").status_code == 404


def test_logout_forgets_access_and_session(logged: TestClient, settings: Any) -> None:
    logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens")
    assert logged.post("/api/fabric/sair").status_code == 204
    assert logged.get("/api/fabric/conta").json()["conta"] is None
    assert logged.get("/api/fabric/busca", params={"q": "lh"}).json() == []
    assert not (settings.storage_dir / "fabric" / "acesso.bin").exists()


def test_errors_carry_the_kind_and_the_details(logged: TestClient, fake: FakeFabric) -> None:
    fake.paused.add(WS_VENDAS)
    res = logged.get(f"/api/fabric/workspaces/{WS_VENDAS}/itens")
    assert res.status_code == 400
    assert (
        res.json()["fabric_erro"] == "capacidade"
        and "pausada" in res.json()["detail"]
        and res.json()["detalhes"]
    )


# ---------------------------------------------------------------- equipe, confiança e outro computador


def _flow(dataset: str) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "w1",
            "name": "f",
            "nodes": [{"id": "n1", "type": "io.input_data", "config": {"dataset": dataset}}],
        }
    )


class _Defs:
    def __init__(self, source: FabricSource) -> None:
        self.source = source

    def get(self, kind: str, key: str) -> FabricSource | None:
        return self.source if kind == "fabric" and key == self.source.id else None


def test_changing_where_a_team_source_reads_asks_for_review() -> None:
    flow = _flow("fabric:f1")
    assert sensitive_parts(flow) == {"n1": "fabric|fabric:f1"}
    base = FabricSource.model_validate({**_table(), "id": "f1", "nome": "Pedidos"})
    before = definition_prints(flow, _Defs(base))
    renamed = base.model_copy(
        update={"nome": "Outro nome", "item": base.item.model_copy(update={"nome": "novo"})}
    )
    assert definition_prints(flow, _Defs(renamed)) == before
    for change in ({"tabela": "outra"}, {"workspace": base.workspace.model_copy(update={"id": WS_RH})}):
        assert definition_prints(flow, _Defs(base.model_copy(update=change))) != before


def test_other_computer_sees_the_fabric_source_missing(logged: TestClient) -> None:
    flow = _flow("fabric:f2").model_dump(mode="json", by_alias=True)
    res = logged.post("/api/portable/sources", json={"workflow": flow})
    item = res.json()["sources"][0]
    assert (
        item["kind"] == "fabric" and item["state"] == "missing" and item["kind_label"] == "Microsoft Fabric"
    )
    body = {**_table(), "id": "f2", "nome": "Pedidos do Fabric"}
    logged.put("/api/fabric/fontes/f2", json=body)
    item = logged.post("/api/portable/sources", json={"workflow": flow}).json()["sources"][0]
    assert item["state"] == "ok"


def test_brand_migration_takes_the_fabric_keys(tmp_path: Path) -> None:
    folder = tmp_path / "fabric"
    folder.mkdir()
    assert "fabric:chave" not in brand_migration.secret_keys(tmp_path)
    (folder / "acesso.bin").write_bytes(b"x")
    (folder / "conta.json").write_text('{"forma": "aplicativo"}', encoding="utf-8")
    keys = brand_migration.secret_keys(tmp_path)
    assert "fabric:chave" in keys and "fabric:app" in keys
