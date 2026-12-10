"""Agendamentos (spec 044, RF-4431..4438): camada fina sobre o ``SchedulingService``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.scheduling.model import ScheduleIn
from prodata.scheduling.windows import supported

router = APIRouter(prefix="/api/schedules", tags=["agendamentos"])


@router.get("")
def list_schedules(services: ServicesDep) -> dict[str, Any]:
    return {
        "supported": supported(),
        "max_concurrent": services.schedules.max_concurrent(),
        "items": services.schedules.items(),
        "fabric": fabric_notice(services),
    }


def _uses_fabric(services: Any, workflow_id: str) -> bool:
    try:
        workflow = services.workflows.get(workflow_id)
    except Exception:  # fluxo apagado, do espaço ou ilegível: sem aviso por ele
        return False
    return any(str(n.config.get("dataset") or "").startswith("fabric:") for n in workflow.nodes)


def fabric_notice(services: Any) -> dict[str, Any] | None:
    """O aviso do Fabric no painel (spec 064, RF-6403): só quando algum agendamento lê do Fabric. A Microsoft não diz
    quando o acesso de uma pessoa vence: o aviso vem com mais de 75 dias sem uso, ou quando uma execução parou."""
    schedules = [
        s for s in services.schedules.store.list() if not s.space_id and _uses_fabric(services, s.workflow_id)
    ]
    if not schedules:
        return None
    last = services.schedules.store.last_runs()
    stopped = [s.id for s in schedules if s.id in last and last[s.id].fabric_login]
    account = services.fabric.account.account()
    text = ""
    if stopped:
        text = "Uma execução agendada parou porque o acesso ao Microsoft Fabric venceu. Entre de novo."
    elif account is None:
        text = "Os agendamentos que leem do Microsoft Fabric precisam de uma conta conectada. Entre na conta."
    elif account.get("vencendo"):
        text = (
            f"O acesso ao Microsoft Fabric está há {account['dias_sem_uso']} dias sem uso e cai por volta dos 90. "
            "Entre de novo ou use o aplicativo da organização."
        )
    return {"agendamentos": [s.id for s in schedules], "parados": stopped, "conta": account, "aviso": text}


class ScheduleConfigIn(BaseModel):
    max_concurrent: int = Field(1, ge=1, le=4)


@router.put("/config")
def update_config(req: ScheduleConfigIn, services: ServicesDep) -> dict[str, int]:
    """Quantos agendamentos podem rodar ao mesmo tempo neste computador (spec 052, RF-5251)."""
    return {"max_concurrent": services.schedules.set_max_concurrent(req.max_concurrent)}


@router.post("/preview")
def preview(data: ScheduleIn, services: ServicesDep) -> dict[str, Any]:
    return services.schedules.preview(data)


@router.post("")
def create(data: ScheduleIn, services: ServicesDep) -> dict[str, Any]:
    return services.schedules.create(data)


@router.put("/{schedule_id}")
def update(schedule_id: str, data: ScheduleIn, services: ServicesDep) -> dict[str, Any]:
    return services.schedules.update(schedule_id, data)


@router.post("/{schedule_id}/pause")
def pause(schedule_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.schedules.set_paused(schedule_id, True)


@router.post("/{schedule_id}/resume")
def resume(schedule_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.schedules.set_paused(schedule_id, False)


@router.post("/{schedule_id}/run")
def run_now(schedule_id: str, services: ServicesDep) -> dict[str, bool]:
    services.schedules.run_now(schedule_id)
    return {"ok": True}


@router.post("/{schedule_id}/recreate")
def recreate(schedule_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.schedules.recreate(schedule_id)


@router.delete("/{schedule_id}")
def delete(schedule_id: str, services: ServicesDep) -> dict[str, bool]:
    services.schedules.delete(schedule_id)
    return {"ok": True}


@router.get("/failures/unseen")
def failures(services: ServicesDep) -> list[dict[str, Any]]:
    return services.schedules.failures()


@router.post("/failures/seen")
def seen(services: ServicesDep) -> dict[str, bool]:
    services.schedules.mark_seen()
    return {"ok": True}


class AssumeRequest(BaseModel):
    space_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    schedule_id: str = Field(pattern=r"^[a-f0-9]{8}$")


@router.post("/assumir")
def assume(req: AssumeRequest, services: ServicesDep) -> dict[str, Any]:
    """Assumir este agendamento (spec 047, RF-4753): cria a tarefa aqui e o computador anterior deixa de rodar."""
    return services.schedules.assume(req.space_id, req.schedule_id)
