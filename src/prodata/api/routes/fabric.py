"""Microsoft Fabric (spec 064): a conta, a navegação, o endereço colado, a busca, os recentes, a prévia e as fontes.

Nenhuma resposta leva token: a conta devolve nome, e-mail, organização e datas; o resto são IDs, nomes e dados lidos.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.connectors import fabric_browse
from prodata.connectors.fabric_model import REF_PATTERN, FabricRef, FabricSource, FabricSourceDefinition
from prodata.connectors.fabric_sql import FabricLimits
from prodata.domain.workflow import ID_PATTERN
from prodata.engine.profiling import schema_of
from prodata.engine.serialize import json_rows

router = APIRouter(prefix="/api/fabric", tags=["fabric"])
Ref = Annotated[str, Path(pattern=REF_PATTERN)]
ItemKind = Literal["Lakehouse", "Warehouse"]
SourceId = Annotated[str, Path(pattern=ID_PATTERN)]


class Settings(BaseModel):
    forma: Literal["pessoa", "aplicativo"] = "pessoa"
    client_id: str = Field("", max_length=60)
    app_id: str = Field("", max_length=60)
    tenant_id: str = Field("", max_length=260)
    segredo: str = Field("", max_length=2000)  # vai para o cofre e nunca volta


class Address(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)


class Recent(BaseModel):
    tipo: Literal["item", "tabela", "arquivo", "pasta"]
    workspace: FabricRef
    item: FabricRef
    esquema: str = Field("", max_length=128)
    tabela: str = Field("", max_length=256)
    caminho: str = Field("", max_length=2000)


@router.get("/conta")
def account(services: ServicesDep) -> dict[str, Any]:
    acc = services.fabric.account
    return {"conta": acc.account(), "ajustes": acc.settings()}


@router.put("/ajustes")
def save_settings(req: Settings, services: ServicesDep) -> dict[str, Any]:
    return services.fabric.account.save_settings(req.model_dump())


@router.get("/limites")
def limits(services: ServicesDep) -> FabricLimits:
    """Os limites de segurança do SQL endpoint (spec 070, RF-7042)."""
    return services.fabric.limits()


@router.put("/limites")
def save_limits(req: FabricLimits, services: ServicesDep) -> FabricLimits:
    return services.fabric.save_limits(req)


@router.post("/entrar")
def login(services: ServicesDep) -> dict[str, Any]:
    """Abre a página da Microsoft no navegador e espera a pessoa entrar (RF-6401)."""
    return services.fabric.account.login()


@router.post("/sair", status_code=204)
def logout(services: ServicesDep) -> Response:
    services.fabric.logout()
    return Response(status_code=204)


@router.get("/workspaces")
def workspaces(services: ServicesDep) -> list[dict[str, str]]:
    return fabric_browse.workspaces(services.fabric)


@router.get("/workspaces/{workspace}/itens")
def items(workspace: Ref, services: ServicesDep) -> list[dict[str, str]]:
    return fabric_browse.items(services.fabric, workspace)


@router.get("/workspaces/{workspace}/itens/{item}/tabelas")
def tables(workspace: Ref, item: Ref, services: ServicesDep, tipo: ItemKind = "Lakehouse") -> dict[str, Any]:
    return fabric_browse.tables(services.fabric, workspace, item, tipo)


@router.get("/workspaces/{workspace}/itens/{item}/arquivos")
def files(
    workspace: Ref, item: Ref, services: ServicesDep, caminho: Annotated[str, Query(max_length=2000)] = ""
) -> list[dict[str, Any]]:
    if any(p in (".", "..") for p in caminho.split("/")):
        caminho = ""
    return fabric_browse.files(services.fabric, workspace, item, caminho)


@router.post("/tabela")
def table_info(source: FabricSourceDefinition, services: ServicesDep) -> dict[str, Any]:
    return fabric_browse.table_info(services.fabric, source)


@router.post("/endereco")
def paste_address(req: Address, services: ServicesDep) -> dict[str, Any]:
    return fabric_browse.resolve(services.fabric, req.texto)


@router.get("/busca")
def search(services: ServicesDep, q: Annotated[str, Query(max_length=200)] = "") -> list[dict[str, Any]]:
    return services.fabric.search(q)


@router.get("/recentes")
def recent(services: ServicesDep) -> list[dict[str, Any]]:
    return services.fabric.recent()


@router.post("/recentes", status_code=204)
def add_recent(req: Recent, services: ServicesDep) -> Response:
    services.fabric.add_recent(req.model_dump(mode="json"))
    return Response(status_code=204)


@router.post("/previa")
def preview(source: FabricSourceDefinition, services: ServicesDep) -> dict[str, Any]:
    out = fabric_browse.preview(services.fabric, source)
    frame = out.pop("frame")
    return {**out, "columns": schema_of(frame), "rows": json_rows(frame)}


@router.get("/fontes")
def sources(services: ServicesDep) -> list[FabricSource]:
    return services.fabric.sources()


@router.get("/fontes/{source_id}")
def source(source_id: SourceId, services: ServicesDep) -> FabricSource:
    return services.fabric.source(source_id)


@router.put("/fontes/{source_id}")
def save_source(source_id: SourceId, body: FabricSource, services: ServicesDep) -> FabricSource:
    return services.fabric.save_source(body.model_copy(update={"id": source_id}))


@router.delete("/fontes/{source_id}", status_code=204)
def delete_source(source_id: SourceId, services: ServicesDep) -> Response:
    services.fabric.delete_source(source_id)
    return Response(status_code=204)


@router.post("/fontes/{source_id}/ler-de-novo", status_code=204)
def read_again(source_id: SourceId, services: ServicesDep) -> Response:
    """Ler de novo (RF-6425): o que já foi lido desta fonte deixa de valer."""
    services.fabric.source(source_id)
    services.fabric.forget(source_id)
    return Response(status_code=204)
