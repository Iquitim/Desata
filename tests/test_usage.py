"""Onde cada fonte é usada (spec 028, RF-2811..2815)."""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prodata.config import Settings


def flow(fid: str, name: str, dataset: str, extra: int = 0) -> dict[str, Any]:
    nodes = [
        {"id": "a", "type": "io.input_data", "label": "Entrada", "config": {"dataset": dataset}},
        {"id": "b", "type": "prep.sort", "label": "Ordena", "config": {}},
        {"id": "c", "type": "bi.chart", "label": "Gráfico", "config": {}},
    ]
    edges = [{"id": "e1", "source": "a", "target": "b"}, {"id": "e2", "source": "b", "target": "c"}]
    for i in range(extra):
        nodes.append({"id": f"x{i}", "type": "prep.sort", "config": {}})
    return {"id": fid, "name": name, "nodes": nodes, "edges": edges}


def test_lists_flows_readers_and_what_comes_after(client: TestClient) -> None:
    client.put("/api/workflows/f1", json=flow("f1", "Vendas", "clientes.csv"))
    client.put("/api/workflows/f2", json=flow("f2", "Relatório", "api:ibge"))
    usage = client.get("/api/usage").json()
    entry = usage["clientes.csv"][0]
    assert entry["workflow"] == "Vendas"
    assert [r["id"] for r in entry["readers"]] == ["a"]
    assert [d["id"] for d in entry["downstream"]] == ["b", "c"]
    assert usage["api:ibge"][0]["workflow_id"] == "f2"


def test_api_loop_counts_as_using_the_api(client: TestClient) -> None:
    loop = {
        "id": "f3",
        "name": "Loop",
        "nodes": [{"id": "l", "type": "io.api_loop", "config": {"source": "municipios"}}],
        "edges": [],
    }
    client.put("/api/workflows/f3", json=loop)
    assert client.get("/api/usage").json()["api:municipios"][0]["readers"][0]["type"] == "io.api_loop"


def test_index_follows_changes_in_the_library(client: TestClient) -> None:
    client.put("/api/workflows/f1", json=flow("f1", "Vendas", "clientes.csv"))
    assert "clientes.csv" in client.get("/api/usage").json()
    client.put("/api/workflows/f1", json=flow("f1", "Vendas", "outro.csv"))
    usage = client.get("/api/usage").json()
    assert "clientes.csv" not in usage and "outro.csv" in usage


@pytest.mark.lento
def test_fast_with_500_flows(client: TestClient, settings: Settings) -> None:
    folder = settings.workflows_dir
    for i in range(500):
        (folder / f"w{i}.prodata.json").write_text(
            json.dumps(flow(f"w{i}", f"Fluxo {i}", f"arquivo{i % 20}.csv", extra=10)), encoding="utf-8"
        )
    # A primeira abertura de um arquivo recém-gravado custa de 0,4 a 2 s no Windows (varia com a máquina e o antivírus).
    # Uma biblioteca de verdade já está no disco: o que este teste mede é o índice.
    for path in folder.glob("*.prodata.json"):
        path.read_bytes()
    start = time.perf_counter()
    usage = client.get("/api/usage").json()
    first = time.perf_counter() - start
    start = time.perf_counter()
    client.get("/api/usage")
    again = time.perf_counter() - start
    assert len(usage["arquivo0.csv"]) == 25
    assert first < 1.0, first
    assert again < 0.2, again


def test_broken_file_is_skipped(client: TestClient, settings: Settings) -> None:
    (Path(settings.workflows_dir) / "quebrado.prodata.json").write_text("{", encoding="utf-8")
    client.put("/api/workflows/f1", json=flow("f1", "Vendas", "clientes.csv"))
    assert "clientes.csv" in client.get("/api/usage").json()


def test_usage_of_open_tabs_uses_the_same_rule_and_saves_nothing(client: TestClient) -> None:
    """Spec 061, RF-6152: uma aba com mudanças não salvas conta como está agora, com as constantes."""
    tab = flow("aberto", "Aberto sem salvar", "metas.csv")
    tab["nodes"].append(
        {"id": "f", "type": "prep.filter", "label": "Filtro", "config": {"expression": "valor > [#meta_mes]"}}
    )
    tab["nodes"].append({"id": "l", "type": "io.api_loop", "label": "Laço", "config": {"source": "cep"}})
    res = client.post(
        "/api/usage/workflows", json={"workflows": [tab, {"id": "vazio", "nodes": [], "edges": []}]}
    )
    assert res.status_code == 200
    first, empty = res.json()
    assert first["workflow_id"] == "aberto" and empty == {"workflow_id": "vazio", "uses": {}}
    uses = first["uses"]
    assert set(uses) == {"metas.csv", "const:meta_mes", "api:cep"}
    assert uses["metas.csv"]["workflow"] == "Aberto sem salvar"
    assert [r["id"] for r in uses["const:meta_mes"]["readers"]] == ["f"]
    index = client.get("/api/usage").json()
    assert all(e["workflow_id"] != "aberto" for entries in index.values() for e in entries), (
        "nada foi gravado"
    )
    assert client.get("/api/workflows/aberto").status_code == 404
