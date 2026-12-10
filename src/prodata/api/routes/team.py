"""Espaço da equipe (spec 047): espaços, identidade e fluxos do espaço. Camada fina sobre ``prodata.team``."""

from __future__ import annotations

import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field, ValidationError

from prodata.api.deps import Services, ServicesDep
from prodata.catalog.holidays import TeamHolidayEdits
from prodata.connectors.api_model import SavedApi
from prodata.connectors.models import Connection
from prodata.connectors.queries import SavedQuery
from prodata.domain.constants import Constant
from prodata.domain.workflow import ID_PATTERN, Workflow
from prodata.errors import InvalidInputError, NotFoundError
from prodata.team.definitions import KINDS, key_of
from prodata.team.merge import apply, merge
from prodata.team.repository import SpaceFlow
from prodata.team.runtime import runner_for, used_sources
from prodata.team.signing import Role
from prodata.team.versions import SpaceVersionInfo, content_sha
from prodata.team.workspaces import SPACE_ID

router = APIRouter(prefix="/api/equipe", tags=["equipe"])
SpaceId = Annotated[str, Path(pattern=SPACE_ID)]
WorkflowId = Annotated[str, Path(pattern=ID_PATTERN)]
VersionId = Annotated[str, Path(pattern=r"^\d{8}-\d{6}-\d{6}-[a-z]+-[A-Za-z0-9._-]{1,64}$")]


class NameRequest(BaseModel):
    nome: str = Field(min_length=1, max_length=80)


class SpaceRequest(BaseModel):
    acao: Literal["criar", "entrar"]
    caminho: str = Field(min_length=1, max_length=1024)
    nome: str = Field("", max_length=80)


class MoveRequest(BaseModel):
    workflow_id: str = Field(pattern=ID_PATTERN)


@router.get("")
def overview(services: ServicesDep) -> dict[str, Any]:
    return services.team.overview()


@router.post("/identidade")
def set_name(req: NameRequest, services: ServicesDep) -> dict[str, Any]:
    me = services.team.identity.set_name(req.nome)
    return {"usuario": me.usuario, "nome": me.nome, "tem_nome": True}


class MembersRequest(BaseModel):
    acao: Literal["aceitar", "recusar", "papel", "remover"]
    usuario: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")
    papel: Role = "leitor"


@router.post("/espacos")
def add_space(req: SpaceRequest, services: ServicesDep) -> dict[str, Any]:
    team = services.team
    return team.create(req.caminho, req.nome) if req.acao == "criar" else team.join(req.caminho)


@router.get("/espacos/{space_id}/membros")
def list_members(space_id: SpaceId, services: ServicesDep) -> dict[str, Any]:
    return services.team.members_view(space_id)


@router.post("/espacos/{space_id}/membros")
def change_members(space_id: SpaceId, req: MembersRequest, services: ServicesDep) -> dict[str, Any]:
    return services.team.change_members(space_id, req.acao, req.usuario, req.papel)


@router.delete("/espacos/{space_id}", status_code=204)
def leave_space(space_id: SpaceId, services: ServicesDep) -> Response:
    services.team.workspaces.leave(space_id)
    return Response(status_code=204)


@router.get("/espacos/{space_id}/fluxos")
def list_flows(space_id: SpaceId, services: ServicesDep) -> list[SpaceFlow]:
    return services.team.flows(space_id)


def _open(space_id: str, workflow_id: str, services: Services) -> dict[str, Any]:
    workflow, reason = services.team.get(space_id, workflow_id)
    info = services.team.opened(space_id, workflow, reason)
    # a assinatura decide (RF-4715); com assinatura válida, só pede conferência do que mudou de sensível (RF-4741)
    services.trust.space_flow(
        workflow, reason or info["motivo"], space=space_id, only=info["conferir"] or None
    )
    return {"fluxo": workflow, **info}


@router.get("/espacos/{space_id}/fluxos/{workflow_id}")
def get_flow(space_id: SpaceId, workflow_id: WorkflowId, services: ServicesDep) -> Workflow:
    flow: Workflow = _open(space_id, workflow_id, services)["fluxo"]
    return flow


@router.get("/espacos/{space_id}/fluxos/{workflow_id}/abrir")
def open_flow(space_id: SpaceId, workflow_id: WorkflowId, services: ServicesDep) -> dict[str, Any]:
    """O fluxo e o que a tela mostra ao abrir: a base para o Salvar, quem salvou por último e "Atualizado por"."""
    return _open(space_id, workflow_id, services)


@router.put("/espacos/{space_id}/fluxos/{workflow_id}")
def save_flow(space_id: SpaceId, workflow_id: WorkflowId, workflow: Workflow, services: ServicesDep,
              base: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None, forcar: bool = False,
              origem: Literal["manual", "auto", "restore"] = "manual") -> dict[str, Any]:  # fmt: skip
    """Grava no espaço. ``base``: a versão que estava aberta; se outra pessoa salvou depois dela, responde 409 e as duas
    versões ficam guardadas (RF-4761). ``adiado``: a sincronização segurou o arquivo e o envio ficou para depois."""
    workflow = workflow.model_copy(update={"id": workflow_id})
    res = services.team.save(
        space_id, runner_for(services, space_id).snapshot(workflow), base=base, force=forcar, origin=origem
    )
    services.trust.saved(res["fluxo"])
    return res


class SpaceVersionRequest(BaseModel):
    current: Workflow | None = None


class RecordRequest(BaseModel):
    workflow: Workflow
    origin: Literal["restore"] = "restore"


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/versoes/comparar")
def list_versions(space_id: SpaceId, workflow_id: WorkflowId, req: SpaceVersionRequest,
                  services: ServicesDep) -> list[SpaceVersionInfo]:  # fmt: skip
    """Versões anteriores do fluxo do espaço, com o autor (RF-4731), comparadas com o que está aberto."""
    return services.team.history(space_id, workflow_id, req.current)


@router.get("/espacos/{space_id}/fluxos/{workflow_id}/versoes/{version_id}")
def get_version(
    space_id: SpaceId, workflow_id: WorkflowId, version_id: VersionId, services: ServicesDep
) -> Workflow:
    return services.team.version(space_id, workflow_id, version_id)


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/versoes", status_code=204)
def record_version(
    space_id: SpaceId, workflow_id: WorkflowId, req: RecordRequest, services: ServicesDep
) -> Response:
    services.team.record_version(space_id, req.workflow.model_copy(update={"id": workflow_id}), req.origin)
    return Response(status_code=204)


@router.post("/espacos/{space_id}/mover")
def move_to_space(space_id: SpaceId, req: MoveRequest, services: ServicesDep) -> Workflow:
    saved = services.team.move_from_library(space_id, req.workflow_id)
    services.trust.saved(saved)
    return saved


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/copia")
def copy_to_library(space_id: SpaceId, workflow_id: WorkflowId, services: ServicesDep) -> Workflow:
    copy = services.team.copy_to_library(space_id, workflow_id, f"wf_{secrets.token_hex(4)}")
    services.trust.saved(copy)
    return copy


class EditingRequest(BaseModel):
    acao: Literal["abrir", "renovar", "soltar", "estado"]
    forcar: bool = False


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/edicao")
def editing(
    space_id: SpaceId, workflow_id: WorkflowId, req: EditingRequest, services: ServicesDep
) -> dict[str, Any]:
    """Quem está editando (spec 047, RF-4721..4723): abrir, renovar, soltar ou consultar a marca de edição."""
    return services.team.editing(space_id, workflow_id, req.acao, force=req.forcar)


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/oficial")
def publish_official(
    space_id: SpaceId, workflow_id: WorkflowId, services: ServicesDep
) -> dict[str, Any] | None:
    """Publicar como oficial (RF-4751): a versão de trabalho, assinada por um Publicador. É o que os agendamentos rodam."""
    return services.team.publish(space_id, workflow_id)


@router.get("/espacos/{space_id}/agendamentos")
def team_schedules(space_id: SpaceId, services: ServicesDep) -> dict[str, Any]:
    """Os agendamentos dos fluxos do espaço, de todos os computadores (RF-4753)."""
    return services.team.team_schedules(space_id)


# ---------------------------------------------------------------- definições da equipe (spec 048)

DefKindPath = Annotated[Literal["constantes", "conexoes", "consultas", "apis", "feriados", "fabric"], Path()]
DefKey = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class ShareRequest(BaseModel):
    tipo: Literal["constantes", "conexoes", "consultas", "apis", "feriados", "fabric"]
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


class SecretRequest(BaseModel):
    valores: dict[str, str] = Field(default_factory=dict, max_length=20)


class MissingRequest(BaseModel):
    workflow: Workflow


def _local(services: Services, kind: str, key: str) -> BaseModel:
    if kind == "feriados":  # as edições de feriados deste computador (spec 049, RF-4948)
        return TeamHolidayEdits(id=key, edicoes=services.catalog.holiday_edits().to_json())
    if kind == "constantes":
        found = services.constants.all().get(key)
        if found is None:
            raise NotFoundError(f"Constante não encontrada: {key}")
        return found
    if kind == "fabric":  # spec 064: vai a fonte, nunca a conta
        return services.fabric.source(key)
    store: Any = {"conexoes": services.connections, "consultas": services.queries, "apis": services.apis}[
        kind
    ]
    item: BaseModel = store.get(key)
    return item


@router.get("/espacos/{space_id}/definicoes")
def list_definitions(space_id: SpaceId, services: ServicesDep) -> dict[str, Any]:
    """As constantes, conexões, consultas e APIs da equipe (RF-4801), sem segredo nenhum."""
    return services.team.definitions(space_id)


@router.post("/espacos/{space_id}/definicoes/compartilhar")
def share_definition(space_id: SpaceId, req: ShareRequest, services: ServicesDep) -> dict[str, Any]:
    """Compartilhar com a equipe (RF-4802): vai uma cópia sem segredo; a consulta leva junto a conexão dela."""
    item = _local(services, req.tipo, req.id)
    if req.tipo == "consultas":
        connection = str(getattr(item, "connection", ""))
        services.team.save_definition(space_id, "conexoes", _local(services, "conexoes", connection))
    services.team.save_definition(space_id, req.tipo, item)
    return services.team.definitions(space_id)


@router.put("/espacos/{space_id}/definicoes/{kind}/{key}")
def save_definition(space_id: SpaceId, kind: DefKindPath, key: DefKey, body: dict[str, Any],
                    services: ServicesDep) -> dict[str, Any]:  # fmt: skip
    """Cria ou edita uma definição no espaço (Editor ou acima), assinada por quem salvou."""
    try:
        item = KINDS[kind].model_validate(body)
    except ValidationError as exc:
        raise InvalidInputError(f"Definição inválida: {exc.errors()[0].get('msg', '')}") from exc
    if key_of(kind, item) != key:
        raise InvalidInputError("O identificador não corresponde ao endereço.")
    services.team.save_definition(space_id, kind, item)
    return services.team.definitions(space_id)


@router.delete("/espacos/{space_id}/definicoes/{kind}/{key}")
def delete_definition(
    space_id: SpaceId, kind: DefKindPath, key: DefKey, services: ServicesDep
) -> dict[str, Any]:
    services.team.delete_definition(space_id, kind, key)
    return services.team.definitions(space_id)


@router.post("/espacos/{space_id}/definicoes/{kind}/{key}/segredo", status_code=204)
def set_secret(space_id: SpaceId, kind: DefKindPath, key: DefKey, req: SecretRequest,
               services: ServicesDep) -> Response:  # fmt: skip
    """A minha senha (ou token) para uma conexão ou API da equipe: fica só no cofre deste computador (RF-4804)."""
    services.team.set_secret(space_id, kind, key, req.valores)
    return Response(status_code=204)


@router.post("/espacos/{space_id}/segredos-faltando")
def missing_secrets(space_id: SpaceId, req: MissingRequest, services: ServicesDep) -> list[dict[str, Any]]:
    """As conexões e APIs da equipe que o fluxo usa e para as quais falta o meu segredo: a tela pede antes de executar."""
    connections, apis = used_sources(req.workflow, runner_for(services, space_id).queries)
    return services.team.missing_secrets(space_id, connections, apis)


@router.post("/espacos/{space_id}/definicoes/{kind}/{key}/trazer")
def bring_definition(
    space_id: SpaceId, kind: DefKindPath, key: DefKey, services: ServicesDep
) -> dict[str, bool]:
    """Trazer para este computador: uma cópia da definição da equipe na vista Dados daqui, para editar e depois
    atualizar na equipe. Segredo não vem (cada pessoa tem o seu)."""
    defs = services.team.space_definitions(space_id)
    item = defs.get(kind, key) if defs else None
    if defs is None or item is None:
        raise InvalidInputError(
            "Essa definição da equipe não pode ser usada agora (não confere ou não está no espaço)."
        )
    if isinstance(item, SavedQuery):
        here = {c.id for c in services.connections.list()}
        team_conn = defs.get("conexoes", item.connection)
        if item.connection not in here and isinstance(team_conn, Connection):
            services.connections.save(team_conn)
        services.queries.save(item)
    elif isinstance(item, Connection):
        services.connections.save(item)
    elif isinstance(item, SavedApi):
        services.apis.save(item)
    elif isinstance(item, TeamHolidayEdits):
        services.catalog.holiday_replace(item.edits())
    elif isinstance(item, Constant):
        exists = item.name in services.constants.all()
        services.constants.save(item, previous=item.name if exists else None)
    return {"ok": True}


# ---------------------------------------------------------------- comentários nas caixas (spec 048)


class CommentRequest(BaseModel):
    tipo: Literal["comentario", "resposta", "editar", "resolver", "reabrir", "apagar"]
    texto: str = Field("", max_length=2000)
    alvo: str = Field("", max_length=120)
    caixa: str = Field("", max_length=64)
    rotulo: str = Field("", max_length=120)


@router.get("/espacos/{space_id}/fluxos/{workflow_id}/comentarios")
def list_comments(
    space_id: SpaceId, workflow_id: WorkflowId, services: ServicesDep, visto: bool = False
) -> dict[str, Any]:
    """A conversa do fluxo. ``visto``: a pessoa abriu a conversa, o que chegou até agora deixa de ser novo."""
    return services.team.comments(space_id, workflow_id, mark_seen=visto)


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/comentarios")
def add_comment(
    space_id: SpaceId, workflow_id: WorkflowId, req: CommentRequest, services: ServicesDep
) -> dict[str, Any]:
    return services.team.comment(space_id, workflow_id, req.tipo, texto=req.texto, alvo=req.alvo, caixa=req.caixa,
                                 rotulo=req.rotulo)  # fmt: skip


# ---------------------------------------------------------------- juntar caixa por caixa (spec 048)


class MergeRequest(BaseModel):
    atual: Workflow
    outra: str = Field("trabalho", pattern=r"^(trabalho|\d{8}-\d{6}-\d{6}-[a-z]+-[A-Za-z0-9._-]{1,64})$")
    base: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    escolhas: dict[str, Literal["minha", "dele"]] = Field(default_factory=dict)


def _merge_inputs(
    space_id: str, workflow_id: str, req: MergeRequest, services: Services
) -> tuple[Any, Workflow, Workflow]:
    services.team.require(space_id, "leitor")
    if req.outra == "trabalho":
        theirs, _ = services.team.get(space_id, workflow_id)
    else:
        theirs = services.team.version(space_id, workflow_id, req.outra)
    mine = req.atual.model_copy(update={"id": workflow_id})
    return services.team.base_version(space_id, workflow_id, req.base), mine, theirs


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/juntar")
def merge_preview(
    space_id: SpaceId, workflow_id: WorkflowId, req: MergeRequest, services: ServicesDep
) -> dict[str, Any]:
    """O que entra sozinho e o que precisa de escolha, comparando com a versão de onde as duas partiram."""
    base, mine, theirs = _merge_inputs(space_id, workflow_id, req, services)
    plan = merge(base, mine, theirs)
    preview, dropped = apply(base, mine, theirs, req.escolhas)
    return {
        **plan.model_dump(mode="json"),
        "previa": preview.model_dump(mode="json", by_alias=True),
        "fios_descartados": dropped,
    }


@router.post("/espacos/{space_id}/fluxos/{workflow_id}/juntar/aplicar")
def merge_apply(
    space_id: SpaceId, workflow_id: WorkflowId, req: MergeRequest, services: ServicesDep
) -> dict[str, Any]:
    """O fluxo juntado com as escolhas (entra como mudança não salva na tela). ``base``: a nova base do Salvar,
    quando juntou com a versão de trabalho do espaço."""
    base, mine, theirs = _merge_inputs(space_id, workflow_id, req, services)
    joined, dropped = apply(base, mine, theirs, req.escolhas)
    return {"fluxo": joined.model_dump(mode="json", by_alias=True), "fios_descartados": dropped,
            "base": content_sha(theirs) if req.outra == "trabalho" else None}  # fmt: skip
