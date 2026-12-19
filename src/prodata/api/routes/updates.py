"""Atualização do programa (spec 075). Na marca sem repositório, tudo responde "não encontrado"."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from prodata.services import updates


def _manager(request: Request) -> updates.UpdateManager:
    updates.repository()  # a marca sem [atualizacao] para aqui (RF-7521)
    manager: updates.UpdateManager = request.app.state.updates
    return manager


ManagerDep = Annotated[updates.UpdateManager, Depends(_manager)]
router = APIRouter(prefix="/api/atualizacao", tags=["atualização"])


class InstallRequest(BaseModel):
    instalar: bool


@router.post("/buscar")
def check(manager: ManagerDep) -> dict[str, Any]:
    """Consulta o GitHub. É POST de propósito: nada que a tela leia sozinha chega aqui (RF-7522)."""
    return manager.check()


@router.get("/download")
def status(manager: ManagerDep) -> dict[str, Any]:
    return manager.status()


@router.post("/download")
def start(manager: ManagerDep) -> dict[str, Any]:
    return manager.start()


@router.delete("/download")
def cancel(manager: ManagerDep) -> dict[str, Any]:
    return manager.cancel()


@router.post("/instalar")
def install(req: InstallRequest, manager: ManagerDep) -> dict[str, bool]:
    return manager.request_install(req.instalar)
