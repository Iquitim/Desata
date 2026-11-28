"""Cópias de recuperação das abas não salvas (spec 055, RF-5531..5540). Só a pasta de dados deste computador."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel

from prodata.api.deps import ServicesDep
from prodata.domain.workflow import Workflow
from prodata.services.recovery import KEY_PATTERN, CopyFull, CopyIn, CopyInfo, Listing, digest
from prodata.services.versions import Changes

router = APIRouter(prefix="/api/recovery", tags=["recuperação"])
Key = Annotated[str, Path(pattern=KEY_PATTERN)]


class ChangesRequest(BaseModel):
    current: Workflow | None = None


class DigestRequest(BaseModel):
    workflow: Workflow


@router.get("")
def list_copies(services: ServicesDep) -> Listing:
    """As cópias guardadas, sem o fluxo (apaga as que passaram de 14 dias)."""
    return services.recovery.list()


@router.delete("")
def delete_all(services: ServicesDep) -> dict[str, int]:
    """Recuperação desligada: apaga todas as cópias."""
    return {"deleted": services.recovery.delete_all()}


@router.post("/digest")
def workflow_digest(req: DigestRequest) -> dict[str, str]:
    """Impressão do conteúdo salvo de uma aba: ao recuperar, diz se a origem mudou depois da cópia (RF-5537)."""
    return {"digest": digest(req.workflow)}


@router.get("/{key}")
def get_copy(key: Key, services: ServicesDep) -> CopyFull:
    return services.recovery.get(key)


@router.put("/{key}")
def save_copy(key: Key, data: CopyIn, services: ServicesDep) -> CopyInfo:
    return services.recovery.save(key, data)


@router.post("/{key}/changes")
def copy_changes(key: Key, req: ChangesRequest, services: ServicesDep) -> Changes | None:
    """O que a cópia tem de diferente do conteúdo salvo agora (a tela manda o conteúdo atual da origem)."""
    return services.recovery.changes(key, req.current)


@router.delete("/{key}")
def delete_copy(key: Key, services: ServicesDep) -> dict[str, bool]:
    services.recovery.delete(key)
    return {"ok": True}
