"""Onde cada fonte é usada (spec 028, RF-2811..2815) e o uso das abas abertas (spec 061, RF-6152)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.services.usage import uses_of_workflow

router = APIRouter(prefix="/api/usage", tags=["dados"])


@router.get("")
def usage(services: ServicesDep) -> dict[str, list[dict[str, Any]]]:
    """``{fonte: [{workflow_id, workflow, readers, downstream}]}``, só com os fluxos da biblioteca."""
    return services.usage.get()


class OpenWorkflows(BaseModel):
    workflows: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


@router.post("/workflows")
def usage_of_open(body: OpenWorkflows) -> list[dict[str, Any]]:
    """O uso de cada fluxo das abas, do jeito que está agora (sem salvar). Não grava nada."""
    return [{"workflow_id": str(wf.get("id") or ""), "uses": uses_of_workflow(wf)} for wf in body.workflows]
