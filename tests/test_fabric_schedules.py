"""Agendamentos com o Fabric (spec 064, T08, RF-6403): login vencido registrado e o aviso do painel."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from prodata import cli
from prodata.api.routes.schedules import fabric_notice
from prodata.domain.execution import ExecutionReport, NodeResult
from prodata.domain.workflow import Workflow
from prodata.scheduling.model import ScheduleIn
from prodata.scheduling.service import SchedulingService
from prodata.scheduling.store import ScheduleStore
from prodata.scheduling.windows import TaskScheduler
from prodata.services.trust import TrustRegistry
from prodata.services.workflows import WorkflowRepository
from test_scheduling import FakeWindows

NOW = datetime(2026, 12, 10, 9, 0)
FABRIC_FLOW = {"id": "fab", "name": "Do Fabric", "edges": [],
               "nodes": [{"id": "i", "type": "io.input_data", "config": {"dataset": "fabric:t"}}]}  # fmt: skip


@pytest.fixture
def service(tmp_path: Path) -> SchedulingService:
    workflows = WorkflowRepository(tmp_path / "workflows")
    workflows.save(Workflow.model_validate(FABRIC_FLOW))
    workflows.save(Workflow.model_validate({"id": "outro", "name": "Outro", "nodes": [], "edges": []}))
    trust = TrustRegistry(tmp_path / "confianca.json")
    trust.start([workflows.get("fab"), workflows.get("outro")])
    store = ScheduleStore(tmp_path / "agendamentos.json", tmp_path / "logs" / "agendamentos.jsonl")
    return SchedulingService(
        store, workflows, trust, TaskScheduler(FakeWindows()), clock=lambda: NOW, windows=lambda: True
    )


class Account:
    def __init__(self, shown: dict[str, Any] | None) -> None:
        self.shown = shown

    def account(self) -> dict[str, Any] | None:
        return self.shown


def _services(service: SchedulingService, shown: dict[str, Any] | None) -> Any:
    return SimpleNamespace(
        schedules=service, workflows=service.workflows, fabric=SimpleNamespace(account=Account(shown))
    )


def _stopped(service: SchedulingService, schedule_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    args = cli.parser().parse_args(["run", "fab", "--agendamento", schedule_id])
    monkeypatch.setenv("PRODATA_STORAGE_DIR", str(service.store.path.parent))
    result = NodeResult(status="error", error="O acesso ao Fabric venceu.", extra={"fabric_login": True})
    report = ExecutionReport(workflow_id="fab", total_elapsed_ms=1, node_results={"i": result}, edge_telemetry={},
                             bi_widgets=[], logs=[])  # fmt: skip
    cli._record(args, NOW, "failed", "Do Fabric", "O acesso ao Fabric venceu.", report)


def test_no_notice_without_a_schedule_that_reads_the_fabric(service: SchedulingService) -> None:
    service.create(ScheduleIn(workflow_id="outro", name="Outro"))
    assert fabric_notice(_services(service, None)) is None


def test_notice_after_75_days_without_use(service: SchedulingService) -> None:
    item = service.create(ScheduleIn(workflow_id="fab", name="Do Fabric"))
    fresh = {"forma": "pessoa", "dias_sem_uso": 3, "vencendo": False}
    assert fabric_notice(_services(service, fresh))["aviso"] == ""
    old = {"forma": "pessoa", "dias_sem_uso": 80, "vencendo": True}
    notice = fabric_notice(_services(service, old))
    assert "80 dias" in notice["aviso"] and notice["agendamentos"] == [item["id"]]
    assert "conta conectada" in fabric_notice(_services(service, None))["aviso"]


def test_stopped_run_is_recorded_and_shown(
    service: SchedulingService, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = service.create(ScheduleIn(workflow_id="fab", name="Do Fabric"))
    _stopped(service, item["id"], monkeypatch)
    assert service.items()[0]["last"]["fabric_login"] is True
    app = {"forma": "aplicativo", "dias_sem_uso": 0, "vencendo": False}
    notice = fabric_notice(_services(service, app))
    assert notice["parados"] == [item["id"]] and "parou" in notice["aviso"]
