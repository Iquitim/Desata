"""Bibliotecas extras da caixa Python (spec 065, RF-6551..6556): a aba Bibliotecas da janela Python….

Instalar é sempre em dois passos: ``plano`` (o que vem, com as dependências) e ``instalar`` (só a lista conferida).
Os dois rodam numa tarefa, e a tela acompanha o andamento por ``tarefa/{id}``. A rede só é usada nesses dois passos.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.services import python_libs as libs

router = APIRouter(prefix="/api/python/bibliotecas", tags=["python"])


class Wanted(BaseModel):
    nome: str = Field("", max_length=200)
    arquivo: str = Field("", max_length=4000)  # um .whl do computador


class Item(BaseModel):
    nome: str = Field(max_length=200)
    versao: str = Field(max_length=60)


class InstallRequest(Wanted):
    itens: list[Item] = Field(max_length=200)


class IndexRequest(BaseModel):
    url: str = Field("", max_length=2000)
    usuario: str = Field("", max_length=200)
    senha: str | None = Field(None, max_length=500)  # vazio apaga; ausente mantém a que está no cofre


class CodeRequest(BaseModel):
    codigo: str = Field(max_length=2_000_000)


@router.get("")
def overview(services: ServicesDep) -> dict[str, Any]:
    return services.python_libs.overview()


@router.put("/indice")
def set_index(req: IndexRequest, services: ServicesDep) -> dict[str, Any]:
    """PyPI (vazio) ou o índice interno da organização; a senha vai para o cofre (RF-6553)."""
    return services.python_libs.set_index(req.url, req.usuario, req.senha)


@router.post("/plano")
def plan(req: Wanted, services: ServicesDep) -> dict[str, str]:
    return {"tarefa": services.python_libs.plan(req.nome, req.arquivo)}


@router.post("/instalar")
def install(req: InstallRequest, services: ServicesDep) -> dict[str, str]:
    items = [i.model_dump() for i in req.itens]
    return {"tarefa": services.python_libs.install(req.nome, req.arquivo, items)}


@router.get("/tarefa/{task_id}")
def task(task_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.python_libs.task(task_id)


@router.post("/tarefa/{task_id}/parar")
def stop(task_id: str, services: ServicesDep) -> dict[str, bool]:
    services.python_libs.stop(task_id)
    return {"ok": True}


@router.post("/remover")
def remove(req: Wanted, services: ServicesDep) -> dict[str, Any]:
    services.python_libs.remove(req.nome)
    return services.python_libs.overview()


@router.post("/do-codigo")
def required(req: CodeRequest, services: ServicesDep) -> dict[str, Any]:
    """O que o código importa além da biblioteca padrão e do pacote, e o que falta aqui (RF-6556). ``usadas``: tudo
    o que o código usa, com o estado, para a seção Bibliotecas do painel (spec 071, RF-7101)."""
    folder = services.python_libs.folder
    wanted = libs.required(req.codigo, folder)
    absent = libs.missing(folder, [Item(**w) for w in wanted])
    return {"bibliotecas": wanted, "faltam": absent, "usadas": libs.used(req.codigo, folder)}
