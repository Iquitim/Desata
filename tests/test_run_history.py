"""Histórico das execuções (spec 051, RF-5151..5155): só local, sem dados, com rotação, exportar e apagar."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata.config import Settings
from prodata.domain.workflow import Workflow
from prodata.engine.runner import WorkflowRunner
from prodata.errors import InvalidInputError
from prodata.services import run_history as rh
from prodata.services.run_history import RunHistory

SECRET_VALUE = "CPF-123.456.789-00"


def flow() -> Workflow:
    table = {"columns": ["documento_cliente", "valor"], "rows": [[SECRET_VALUE, "10"], ["outro", "20"]]}
    return Workflow.model_validate({"id": "hist", "name": "Histórico", "nodes": [
        {"id": "t", "type": "io.text_input", "label": "Clientes", "config": {"table": table}},
        {"id": "f", "type": "prep.formula", "config": {"formulas": [{"column": "dobro", "expression": "[valor] * 2", "type": "Float64"}]}},
    ], "edges": [{"id": "e", "source": "t", "sourceHandle": "out", "target": "f", "targetHandle": "in"}]})  # fmt: skip


def test_record_has_no_data_and_no_column_names(runner: WorkflowRunner, tmp_path: Path) -> None:
    """RF-5152: nomes de caixas, contagens e tempos; nunca valores nem nomes de colunas."""
    history = RunHistory(tmp_path / "historico")
    entry = history.record(runner.run(flow()), flow(), "manual")
    raw = (tmp_path / "historico" / "hist.jsonl").read_text(encoding="utf-8")
    assert SECRET_VALUE not in raw and "documento_cliente" not in raw and "dobro" not in raw
    assert entry["origem"] == "manual" and entry["situacao"] == "ok"
    boxes = {b["id"]: b for b in entry["caixas"]}
    assert (
        boxes["t"]["nome"] == "Clientes"
        and boxes["f"]["linhas_entrada"] == 2
        and boxes["f"]["linhas_saida"] == 2
    )


def test_newest_first_rotation_and_totals(
    runner: WorkflowRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5153: até 200 execuções; as mais antigas saem."""
    monkeypatch.setattr(rh, "MAX_RUNS", 3)
    history = RunHistory(tmp_path / "historico")
    report = runner.run(flow())
    for i in range(5):
        report.total_elapsed_ms = 100.0 + i
        history.record(report, flow(), "manual")
    runs = history.runs("hist")
    assert [r["duracao_ms"] for r in runs] == [104.0, 103.0, 102.0]
    assert history.totals("hist") == [102.0, 103.0, 104.0]


def test_size_limit_keeps_the_newest(
    runner: WorkflowRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rh, "MAX_BYTES", 10)
    history = RunHistory(tmp_path / "historico")
    report = runner.run(flow())
    history.record(report, flow(), "manual")
    history.record(report, flow(), "agendada")
    assert [r["origem"] for r in history.runs("hist")] == ["agendada"]


def test_export_and_clear(runner: WorkflowRunner, tmp_path: Path) -> None:
    history = RunHistory(tmp_path / "historico")
    history.record(runner.run(flow()), flow(), "linha_de_comando")
    assert json.loads(history.export("hist", "json"))[0]["origem"] == "linha_de_comando"
    csv_text = history.export("hist", "csv")
    assert (
        csv_text.splitlines()[0].startswith("quando;origem") and len(csv_text.splitlines()) == 3
    )  # 2 caixas
    history.clear("hist")
    assert history.runs("hist") == []


def test_bad_workflow_id_is_refused(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError):
        RunHistory(tmp_path).runs("../fora")


def test_api_records_manual_runs_only(client: TestClient, settings: Settings) -> None:
    """RF-5151: a execução pela tela entra; a automática ao abrir o fluxo e o "até aqui" não."""
    wf = flow().model_dump(mode="json", by_alias=True)
    assert client.post("/api/execute", json={"workflow": wf, "hold_exports": True}).status_code == 200
    assert client.post("/api/execute", json={"workflow": wf, "target_node_id": "t"}).status_code == 200
    assert client.get("/api/workflows/hist/historico").json() == []
    report = client.post("/api/execute", json={"workflow": wf}).json()
    assert "perf_warnings" in report
    runs = client.get("/api/workflows/hist/historico").json()
    assert len(runs) == 1 and runs[0]["origem"] == "manual"
    exported = client.get("/api/workflows/hist/historico/exportar?formato=csv")
    assert exported.status_code == 200 and "attachment" in exported.headers["content-disposition"]
    assert client.delete("/api/workflows/hist/historico").status_code == 204
    assert client.get("/api/workflows/hist/historico").json() == []


def test_deleting_the_flow_deletes_its_history(client: TestClient, settings: Settings) -> None:
    wf = flow().model_dump(mode="json", by_alias=True)
    assert client.put("/api/workflows/hist", json=wf).status_code == 200
    client.post("/api/execute", json={"workflow": wf})
    assert (settings.storage_dir / "historico" / "hist.jsonl").is_file()
    client.delete("/api/workflows/hist")
    assert not (settings.storage_dir / "historico" / "hist.jsonl").exists()


def test_program_memory_route(client: TestClient) -> None:
    got = client.get("/api/performance").json()
    assert got["programa_ram"] > 0 and got["memoria_computador"] > got["limite_resultados"] > 0
    assert {"resultados_ram", "resultados_disco"} <= got.keys()


def test_rows_out_does_not_count_the_join_stack_twice(runner: WorkflowRunner, tmp_path: Path) -> None:
    """A saída U do Join repete L, J e R empilhadas: o que saiu é L + J + R; a U não dobra a conta."""

    def table(*keys: str) -> dict[str, object]:
        return {"columns": ["k"], "rows": [[k] for k in keys]}

    wf = Workflow.model_validate({"id": "hist", "name": "Histórico", "nodes": [
        {"id": "a", "type": "io.text_input", "config": {"table": table("1", "2", "3")}},
        {"id": "b", "type": "io.text_input", "config": {"table": table("2", "3", "4")}},
        {"id": "j", "type": "transform.join", "config": {"keys": [{"left": "k", "right": "k"}], "stack": "LJR"}},
    ], "edges": [
        {"id": "e1", "source": "a", "sourceHandle": "out", "target": "j", "targetHandle": "L"},
        {"id": "e2", "source": "b", "sourceHandle": "out", "target": "j", "targetHandle": "R"},
    ]})  # fmt: skip
    entry = RunHistory(tmp_path / "historico").record(runner.run(wf), wf, "manual")
    join = next(b for b in entry["caixas"] if b["id"] == "j")
    assert (join["linhas_entrada"], join["linhas_saida"]) == (6, 4)  # L 1 + J 2 + R 1; a U (4) fica fora
