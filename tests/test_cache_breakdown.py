"""De onde vem cada resultado guardado e o Limpar (spec 061, RF-6121..6124 e RF-6131..6133)."""

from __future__ import annotations

from pathlib import Path

import polars as pl
from fastapi.testclient import TestClient

from prodata.engine.cache import NodeEntry, ResultCache
from prodata.engine.cache_report import breakdown


def table(n: int) -> pl.DataFrame:
    return pl.DataFrame({"a": list(range(n)), "b": [f"linha {i}" for i in range(n)]})


def entry(n: int) -> NodeEntry:
    return NodeEntry(fingerprint=f"f{n}", tables={"out": table(n)})


def arrow_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*.arrow"))


def filled(tmp_path: Path) -> ResultCache:
    cache = ResultCache(tmp_path / "cache")
    cache.put("vendas", "grande", entry(5000))
    cache.put("vendas", "pequena", entry(10))
    cache.put("vendas~fim~1", "volta", entry(300))  # laço: conta em "vendas"
    cache.put("metas", "m1", entry(800))
    cache.freeze("metas", "ponto", entry(200), "assinatura")
    return cache


def test_breakdown_by_flow_adds_up_to_the_program_totals(tmp_path: Path) -> None:
    cache = filled(tmp_path)
    flows = {f["workflow_id"]: f for f in breakdown(cache)}
    assert set(flows) == {"vendas", "metas"}, "o laço conta no fluxo de onde veio"
    assert sum(f["ram"] for f in flows.values()) == cache.memory_used()
    disk = sum(f["disk"] + f["frozen_disk"] for f in flows.values())
    assert disk == arrow_bytes(cache.cache_dir) and disk > 0
    vendas = flows["vendas"]
    assert vendas["nodes"][0]["node_id"] == "grande", "do que mais ocupa ao que menos"
    assert {n["node_id"] for n in vendas["nodes"]} >= {"grande", "pequena", "volta"}
    metas = flows["metas"]
    frozen = [n for n in metas["nodes"] if n["frozen"]]
    assert [n["node_id"] for n in frozen] == ["ponto"] and metas["frozen_disk"] > 0
    assert metas["frozen_ram"] > 0 and metas["ram"] == cache.ram_by_node()[("metas", "m1")]


def test_closed_flow_only_on_disk_still_appears(tmp_path: Path) -> None:
    filled(tmp_path)
    reopened = ResultCache(tmp_path / "cache")  # depois de reiniciar: nada na memória, tudo no disco
    flows = {f["workflow_id"]: f for f in breakdown(reopened)}
    assert set(flows) == {"vendas", "metas"}
    assert all(f["ram"] == 0 for f in flows.values()) and flows["vendas"]["disk"] > 0


def test_clear_results_keeps_cache_points_unless_asked(tmp_path: Path) -> None:
    cache = filled(tmp_path)
    cache.clear_results(keep_frozen=True)
    assert cache.memory_used() == 0 and cache.get("vendas", "grande") is None
    left = breakdown(cache)
    assert [f["workflow_id"] for f in left] == ["metas"]
    assert all(n["frozen"] for n in left[0]["nodes"]), "só o ponto de cache fica"
    assert cache.frozen("metas", "ponto") is not None and left[0]["frozen_disk"] > 0
    reopened = ResultCache(cache.cache_dir)  # o ponto de cache continua no disco, depois de reiniciar
    assert reopened.frozen("metas", "ponto") is not None
    cache.clear_results(keep_frozen=False)
    assert breakdown(cache) == [] and arrow_bytes(cache.cache_dir) == 0
    assert cache.frozen("metas", "ponto") is None


def test_routes_breakdown_and_clear(client: TestClient) -> None:
    wf = {"id": "memoria", "name": "Memória", "nodes": [
        {"id": "t", "type": "io.text_input", "label": "Clientes", "config": {"table": {"columns": ["a"], "rows": [["1"], ["2"]]}}}],
        "edges": []}  # fmt: skip
    client.put("/api/workflows/memoria", json=wf)
    client.post("/api/execute", json={"workflow": wf})
    data = client.get("/api/performance/breakdown").json()
    mine = next(f for f in data["fluxos"] if f["workflow_id"] == "memoria")
    assert mine["name"] == "Memória" and mine["node_names"]["t"] == "Clientes"
    assert data["executando"] is False
    freed = client.post("/api/performance/clear", json={}).json()
    assert freed["resultados_ram_liberados"] > 0 and freed["disco_liberado"] > 0
    assert freed["programa_antes"] >= 0 and freed["programa_depois"] >= 0
    assert all(
        f["workflow_id"] != "memoria" for f in client.get("/api/performance/breakdown").json()["fluxos"]
    )


def test_clear_waits_for_a_running_flow(client: TestClient) -> None:
    cache = client.app.state.services.cache  # type: ignore[attr-defined]
    cache.begin_run("rodando")
    try:
        res = client.post("/api/performance/clear", json={})
        assert res.status_code == 409 and "Espere a execução terminar" in res.json()["detail"]
    finally:
        cache.end_run("rodando")


def test_clear_never_touches_the_scheduled_runs_cache(tmp_path: Path) -> None:
    """RF-6134: o cache das execuções agendadas (outro processo, que pode estar rodando) só aparece, nunca é apagado."""
    cache = filled(tmp_path)
    scheduled = ResultCache(cache.cache_dir / "agendado")  # o mesmo que a execução agendada usa (cli.py)
    scheduled.put("noturno", "carga", entry(400))
    flows = {f["workflow_id"]: f for f in breakdown(cache)}
    assert flows["agendado"]["disk"] == arrow_bytes(cache.cache_dir / "agendado") > 0
    assert "noturno" not in flows, "o fluxo agendado conta dentro de Execuções agendadas"
    cache.clear_results(keep_frozen=False)
    assert arrow_bytes(cache.cache_dir / "agendado") > 0
    assert [f["workflow_id"] for f in breakdown(cache)] == ["agendado"]
