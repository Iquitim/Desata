from __future__ import annotations

from typing import Annotated, Any

import polars as pl
from fastapi import APIRouter, Path, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from prodata.api.deps import ServicesDep
from prodata.domain.execution import ExecutionReport
from prodata.domain.execution_settings import ExecutionMode
from prodata.domain.workflow import ID_PATTERN, Workflow
from prodata.engine import graph, large_mode, loops, results
from prodata.engine.loop_run import namespace
from prodata.engine.node_context import input_labels
from prodata.engine.perf_warnings import slower_than_usual
from prodata.errors import InvalidInputError, NotFoundError
from prodata.ingestion.datasets import resolve_inside
from prodata.nodes.base import in_group
from prodata.nodes.io import OutputDataConfig, export_path
from prodata.nodes.join_multi import MultiJoinConfig, estimate
from prodata.team.runtime import runner_for

router = APIRouter(prefix="/api", tags=["execução"])


class ExecuteRequest(BaseModel):
    workflow: Workflow
    target_node_id: str | None = None
    # Execução automática (ao abrir o fluxo): exportações em "Perguntar" com arquivo existente esperam.
    hold_exports: bool = False
    # Fluxo de um espaço da equipe (spec 048): usa as constantes, conexões, consultas e APIs da equipe.
    espaco: str | None = Field(None, pattern=r"^[a-f0-9]{16}$")
    # Caixas que a pessoa liberou para passar de 1/4 da memória, só nesta execução (spec 049, RF-4957).
    memoria_ok: list[str] = Field(default_factory=list, max_length=200)
    # Continuar de onde parou (spec 052, RF-5242): reaproveita caixas anteriores já concluídas.
    resume: bool = False
    # Usar o modo grande volume na pergunta de memória (spec 053, RF-5302): só nesta execução.
    modo: ExecutionMode | None = None


@router.post("/execute")
def execute(req: ExecuteRequest, services: ServicesDep) -> ExecutionReport:
    """Executa o fluxo inteiro ou apenas até ``target_node_id`` (o nó e seus ancestrais)."""
    services.trust.check_runnable(req.workflow.id)
    runner = runner_for(services, req.espaco)
    workflow = req.workflow
    if req.modo is not None:
        workflow = workflow.model_copy(
            update={"execution": workflow.execution.model_copy(update={"mode": req.modo})}
        )
    if req.memoria_ok:
        runner = runner.with_stores(memory_ok=frozenset(req.memoria_ok))
    report = runner.run(workflow, req.target_node_id, hold_exports=req.hold_exports, resume=req.resume)
    services.sources.record_run(workflow, report)  # o que cada Input Data leu, para a vista Dados (spec 066)
    if (
        not req.hold_exports and not req.target_node_id
    ):  # automática ao abrir e "até aqui" não entram (RF-5151)
        report.perf_warnings += slower_than_usual(report, services.history.totals(req.workflow.id))
        services.history.record(report, req.workflow, "manual")
    return report


class LargeCheckRequest(BaseModel):
    workflow: Workflow


@router.post("/execute/grande-volume")
def large_volume_check(req: LargeCheckRequest) -> dict[str, Any]:
    """As caixas que precisam da tabela inteira no grande volume, com o motivo (spec 053, RF-5314): o diálogo
    Execução do fluxo… mostra a lista antes de executar."""
    order = graph.topological_order(req.workflow)
    found = loops.find(req.workflow, order)
    return {"boxes": large_mode.check(req.workflow, order, found.members)}


@router.get("/execute/{workflow_id}/progress")
def execution_progress(
    workflow_id: Annotated[str, Path(pattern=ID_PATTERN)], services: ServicesDep
) -> dict[str, Any]:
    """Andamento da execução em curso (spec 018): caixa da vez e caixas concluídas."""
    return services.runner.progress(workflow_id)


@router.post("/execute/{workflow_id}/cancel")
def execution_cancel(
    workflow_id: Annotated[str, Path(pattern=ID_PATTERN)], services: ServicesDep
) -> dict[str, bool]:
    """Pede para parar a execução em curso (spec 041), ou sai da fila se ainda espera a vez (spec 052)."""
    return {"cancelled": services.runner.cancel(workflow_id)}


@router.get("/execute/fila")
def execution_queue(services: ServicesDep) -> dict[str, Any]:
    """O que executa agora e o que espera na fila, desde quando (spec 052, RF-5204)."""
    return services.runner.queue.snapshot()


@router.delete("/execute/fila/{workflow_id}")
def leave_execution_queue(
    workflow_id: Annotated[str, Path(pattern=ID_PATTERN)], services: ServicesDep
) -> dict[str, bool]:
    """Sair da fila de execução (spec 052, RF-5201)."""
    return {"left": services.runner.queue.leave(workflow_id)}


@router.get("/results/{workflow_id}/{node_id}/{anchor}")
def get_results(
    workflow_id: Annotated[str, Path(pattern=ID_PATTERN)],
    node_id: str,
    anchor: str,
    services: ServicesDep,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    search: str = "",
    sort_col: str | None = None,
    sort_desc: bool = False,
    filters: str = Query("", description="JSON: [{column, op, value, value2}] (filtros exploratórios)"),
    loop_end: str | None = Query(None, pattern=ID_PATTERN, description="Laço (spec 041): o Fim do loop"),
    turn: int | None = Query(None, ge=1, description="Laço (spec 041): a volta a mostrar"),
) -> dict[str, Any]:
    return results.page(
        services.cache,
        namespace(workflow_id, loop_end, turn) if loop_end and turn else workflow_id,
        node_id,
        anchor,
        offset=offset,
        limit=min(limit, services.settings.results_page_max),
        search=search,
        sort_col=sort_col,
        sort_desc=sort_desc,
        filters=_parse_filters(filters),
    )


class MultiJoinEstimateRequest(BaseModel):
    workflow: Workflow
    node_id: str = Field(pattern=ID_PATTERN)


@router.post("/join-multi/estimate")
def join_multi_estimate(req: MultiJoinEstimateRequest, services: ServicesDep) -> dict[str, Any]:
    """Spec 060, RF-6059: quantas linhas o Multiple Join vai dar, com as entradas já executadas, antes de executá-lo.
    Sem todas as entradas no cache, responde ``ready: false``; a tela diz que a conta vem depois de executá-las."""
    wf = req.workflow
    try:
        node = wf.node(req.node_id)
    except KeyError as exc:
        raise NotFoundError("Caixa não encontrada no fluxo.") from exc
    if node.type != "transform.join_multi":
        raise InvalidInputError("A conta de linhas antes de executar é do Multiple Join.")
    edges = {e.target_handle: e for e in wf.edges if e.target == node.id}
    ports = in_group(edges, "in")
    frames = [services.cache.frame(wf.id, edges[p].source, edges[p].source_handle) for p in ports]
    if len(ports) < 2 or any(f is None for f in frames):
        return {"ready": False}
    names = input_labels(wf, node.id)
    try:
        cfg = MultiJoinConfig.model_validate(node.config)
        found = estimate([f for f in frames if f is not None], [names.get(p, p) for p in ports], cfg)
    except (ValueError, ValidationError, pl.exceptions.PolarsError) as exc:
        return {"ready": False, "reason": str(exc).splitlines()[0] if str(exc) else ""}
    return {"ready": True, **found}


@router.post("/exports/pending")
def pending_exports(req: ExecuteRequest, services: ServicesDep) -> list[dict[str, Any]]:
    """Output Data em "Perguntar" que vão encontrar o arquivo já existente (spec 017, RF-1703).

    A interface pergunta o que fazer com cada um antes de executar.
    """
    wf = req.workflow
    scope = None
    if req.target_node_id:
        scope = graph.ancestors(wf, req.target_node_id) | {req.target_node_id}
    pending = []
    for node in wf.nodes:
        if node.type != "io.output_data" or node.disabled or (scope is not None and node.id not in scope):
            continue
        try:
            cfg = OutputDataConfig.model_validate(node.config)
            if "{" in cfg.filename:
                continue  # nome dinâmico: os nomes só se sabem ao gravar, e nunca sobrescreve sem perguntar (spec 041)
            path = export_path(services.settings.exports_dir, cfg)
        except ValidationError, InvalidInputError:
            continue  # configuração inválida: o erro aparece na execução
        if cfg.if_exists == "ask" and path.exists():
            pending.append(
                {
                    "node_id": node.id,
                    "label": node.label,
                    "file": path.name,
                    "path": str(path),
                    "format": cfg.format,
                }
            )
    return pending


@router.get("/results/{workflow_id}/{node_id}/{anchor}/values")
def get_distinct_values(
    workflow_id: Annotated[str, Path(pattern=ID_PATTERN)],
    node_id: str,
    anchor: str,
    services: ServicesDep,
    column: str = Query(..., min_length=1),
    limit: int = Query(500, ge=1, le=5000),
    search: str = Query("", max_length=200),
) -> dict[str, Any]:
    """Valores distintos de uma coluna com a contagem de linhas (ex.: grupos do Venn)."""
    return results.distinct_values(services.cache, workflow_id, node_id, anchor, column, limit, search)


@router.delete("/cache", status_code=204)
def clear_all_cache(services: ServicesDep) -> Response:
    """Limpar o cache inteiro: memória, arquivos Arrow e índices (spec 052, RF-5244)."""
    services.cache.clear_all()
    return Response(status_code=204)


@router.delete("/cache/{workflow_id}", status_code=204)
def clear_workflow_cache(
    workflow_id: Annotated[str, Path(pattern=ID_PATTERN)], services: ServicesDep
) -> Response:
    """Limpar o cache deste fluxo: memória, arquivos Arrow e indice.json (spec 052, RF-5244)."""
    services.cache.clear_workflow(workflow_id)
    return Response(status_code=204)


@router.delete("/cache/{workflow_id}/{node_id}", status_code=204)
def refresh_cache_point(workflow_id: str, node_id: str, services: ServicesDep) -> Response:
    """Descarta o resultado congelado de um ponto de cache: a próxima execução relê tudo (spec 012)."""
    services.cache.unfreeze(workflow_id, node_id)
    return Response(status_code=204)


@router.get("/exports/{name}")
def download_export(name: str, services: ServicesDep) -> FileResponse:
    path = resolve_inside(services.settings.exports_dir, name)
    if not path.is_file():
        raise NotFoundError(f"Arquivo exportado não encontrado: {name}")
    return FileResponse(path, filename=path.name)


def _parse_filters(raw: str) -> list[results.ExploreFilter]:
    if not raw.strip():
        return []
    try:
        return TypeAdapter(list[results.ExploreFilter]).validate_json(raw)
    except ValidationError as exc:
        raise InvalidInputError(f"Filtros inválidos: {exc.errors()[0]['msg']}") from exc
