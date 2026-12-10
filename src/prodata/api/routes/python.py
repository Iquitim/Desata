"""Caixa Python (spec 065): aprovação do código neste computador (RF-6511..6516).

Quem decide é o servidor: a tela pede, e a loja de aprovações confere o encadeamento (o que foi escrito aqui) ou
grava a aprovação dada na janela Aprovar o código. Nada daqui vai para o fluxo, a equipe ou as versões.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.domain.workflow import ID_PATTERN, Workflow
from prodata.engine import limits, python_run
from prodata.errors import InvalidInputError
from prodata.services import python_approvals as pa
from prodata.services import python_libs, python_try

router = APIRouter(prefix="/api/python", tags=["python"])


class BoxRequest(BaseModel):
    fluxo: str = Field(pattern=ID_PATTERN)
    caixa: str = Field(min_length=1, max_length=200)
    config: dict[str, Any] = Field(default_factory=dict)


class WrittenRequest(BoxRequest):
    anterior: dict[str, Any] | None = None  # a configuração da caixa antes da mudança feita no editor


class ReviewRequest(BaseModel):
    workflow: Workflow
    caixa: str


class RevokeRequest(BaseModel):
    fluxo: str = Field(pattern=ID_PATTERN)
    caixa: str
    resumo: str | None = None


def _box_state(services: Any, fluxo: str, caixa: str, config: dict[str, Any]) -> dict[str, Any]:
    return {
        "aprovado": services.python_approvals.is_approved(fluxo, caixa, config),
        "resumo": pa.digest(config),
    }


@router.post("/escrito")
def written(req: WrittenRequest, services: ServicesDep) -> dict[str, Any]:
    """O editor mudou a caixa aqui: aprova só se o código de antes já era aprovado (RF-6511, RF-6536, RF-6557)."""
    services.python_approvals.written(req.fluxo, req.caixa, req.config, req.anterior)
    return _box_state(services, req.fluxo, req.caixa, req.config)


@router.post("/estado")
def box_state(req: BoxRequest, services: ServicesDep) -> dict[str, Any]:
    return _box_state(services, req.fluxo, req.caixa, req.config)


@router.post("/pendentes")
def pending(req: ReviewRequest, services: ServicesDep) -> dict[str, Any]:
    """As caixas do fluxo aguardando aprovação (o selo na tela). ``caixa`` não é usado aqui."""
    return {"pendentes": services.python_approvals.pending(req.workflow)}


@router.post("/revisao")
def review(req: ReviewRequest, services: ServicesDep) -> dict[str, Any]:
    """O que a janela Aprovar o código mostra (RF-6512): código, origem, diferença, pontos, bibliotecas e arquivos."""
    node = next((n for n in req.workflow.nodes if n.id == req.caixa and n.type == pa.TOOL_TYPE), None)
    if node is None:
        raise InvalidInputError("Caixa Python não encontrada neste fluxo.")
    from prodata.nodes.python_box import PythonConfig

    cfg = PythonConfig.model_validate(node.config or {})
    last = services.python_approvals.last(req.workflow.id, node.id)
    space = services.trust.space_of(req.workflow.id)
    return {
        "codigo": cfg.codigo,
        "resumo": pa.digest(node.config),
        "aprovado": services.python_approvals.is_approved(req.workflow.id, node.id, node.config),
        "ultimo": {"quando": last.quando, "origem": last.origem, "trecho": last.trecho} if last else None,
        "origem": {
            "fluxo": req.workflow.name,
            "espaco": space,
            "protegido": services.trust.is_blocked(req.workflow.id),
        },
        "pontos": pa.attention_points(cfg.codigo),
        "bibliotecas": [lib.model_dump() for lib in cfg.bibliotecas],
        "arquivos": cfg.arquivos,
        "por_arquivo": cfg.por_arquivo,
    }


@router.post("/aprovar")
def approve(req: BoxRequest, services: ServicesDep) -> dict[str, Any]:
    """A pessoa conferiu na janela Aprovar o código e aprovou este código exato, nesta caixa."""
    services.python_approvals.approve(req.fluxo, req.caixa, req.config, "aprovado")
    return _box_state(services, req.fluxo, req.caixa, req.config)


@router.get("/aprovacoes")
def approvals(services: ServicesDep) -> list[dict[str, Any]]:
    """A aba Códigos aprovados da janela Python… (RF-6515), com o nome do fluxo quando ele está na biblioteca."""
    names = {w.id: w.name for w in services.workflows.list()}
    return [
        {**vars(item), "nome_fluxo": names.get(item.fluxo, "")} for item in services.python_approvals.items()
    ]


@router.post("/revogar")
def revoke(req: RevokeRequest, services: ServicesDep) -> dict[str, Any]:
    """Revogar faz a caixa voltar a Aguardando aprovação (RF-6515)."""
    return {"revogados": services.python_approvals.revoke(req.fluxo, req.caixa, req.resumo)}


class TryRequest(BaseModel):
    workflow: Workflow
    caixa: str
    teste: str = Field("", max_length=64)  # identifica o teste para o Parar


class TextRequest(BaseModel):
    workflow: Workflow
    caixa: str
    caminho: str = Field(min_length=1, max_length=4000)
    linhas: int = Field(2000, ge=1, le=2000)


@router.post("/testar")
def try_box(req: TryRequest, services: ServicesDep) -> dict[str, Any]:
    """Testar com uma amostra (RF-6505, RF-6534): as saídas, as mensagens e, com arquivos, o que virou registro."""
    try:
        return python_try.try_box(services, req.workflow, req.caixa, req.teste)
    except pa.PythonNotApprovedError as exc:
        return {"ready": True, "aprovacao": False, "erro": exc.message}
    except python_libs.MissingLibraryError as exc:
        return {"ready": True, "erro": exc.message, **exc.extra_dict()}
    except python_run.PythonStopped:
        return {"ready": True, "parado": True}
    except python_run.PythonBoxError as exc:
        return {"ready": True, "erro": exc.message, "detalhe": exc.detail}
    except limits.LimitExceededError as exc:
        return {"ready": True, "erro": exc.message, **exc.extra_dict()}


@router.post("/testar/parar")
def stop_try(req: dict[str, str]) -> dict[str, bool]:
    return {"parado": python_try.stop(str(req.get("teste") or ""))}


@router.post("/texto")
def file_text(req: TextRequest) -> dict[str, Any]:
    """Painel Texto do arquivo (RF-6533): as primeiras linhas, a codificação e o tamanho."""
    return python_try.file_text(req.workflow, req.caixa, req.caminho, req.linhas)
