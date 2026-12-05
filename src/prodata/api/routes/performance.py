"""Desempenho (spec 051): a memória do programa agora e o histórico das execuções de cada fluxo (só local)."""

from __future__ import annotations

import gc
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.domain.workflow import ID_PATTERN
from prodata.engine.cache import total_memory
from prodata.engine.cache_report import breakdown
from prodata.engine.metrics import available_memory, process_memory
from prodata.errors import NotFoundError
from prodata.nodes import REGISTRY

router = APIRouter(tags=["desempenho"])
WorkflowId = Annotated[str, Path(pattern=ID_PATTERN)]
REGISTRY_NAMES = {t: spec.name for t, spec in REGISTRY.items()}


def _folder_size(services: Any) -> int:
    total = 0
    for f in services.settings.cache_dir.rglob("*.arrow"):
        try:
            total += f.stat().st_size
        except OSError:
            continue
    return total


@router.get("/api/performance")
def performance(services: ServicesDep) -> dict[str, int]:
    """Memória do programa (RAM) e dos resultados: na RAM e fora dela (no disco), o limite e a memória do computador."""
    return {
        "programa_ram": process_memory(),
        "resultados_ram": services.cache.memory_used(),
        "resultados_disco": _folder_size(services),
        "limite_resultados": services.cache.memory_limit,
        "memoria_computador": total_memory(),
        "memoria_livre": available_memory(),
    }


class PerfUpdate(BaseModel):
    perfil: Literal["balanced", "high", "low"] | None = None
    memoria_resultados_mb: int | None = Field(None, ge=1)
    voltar_ao_perfil: bool = False


@router.get("/api/desempenho")
def program_performance(services: ServicesDep) -> dict[str, Any]:
    """Desempenho do programa (spec 054): o perfil, a memória para os resultados e o efeito de cada perfil aqui."""
    return services.perf.describe()


@router.put("/api/desempenho")
def update_program_performance(req: PerfUpdate, services: ServicesDep) -> dict[str, Any]:
    """Muda o perfil do programa e a memória para os resultados; vale na hora, sem reiniciar (RF-5435)."""
    services.perf.update(req.perfil, req.memoria_resultados_mb, clear_custom=req.voltar_ao_perfil)
    services.cache.set_limit(services.perf.results_memory())
    return services.perf.describe()


@router.get("/api/workflows/{workflow_id}/historico")
def history(workflow_id: WorkflowId, services: ServicesDep) -> list[dict[str, Any]]:
    """As execuções do fluxo neste computador, da mais nova para a mais antiga (RF-5154)."""
    return services.history.runs(workflow_id)


@router.get("/api/workflows/{workflow_id}/historico/exportar")
def export_history(
    workflow_id: WorkflowId,
    services: ServicesDep,
    formato: Annotated[Literal["json", "csv"], Query()] = "csv",
) -> Response:
    """O histórico em JSON ou CSV, para guardar ou mandar ao suporte (RF-5155)."""
    content = services.history.export(workflow_id, formato)
    media = "application/json" if formato == "json" else "text/csv"
    return Response(
        content=content.encode("utf-8-sig" if formato == "csv" else "utf-8"),
        media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="historico-{workflow_id}.{formato}"'},
    )


@router.delete("/api/workflows/{workflow_id}/historico", status_code=204)
def clear_history(workflow_id: WorkflowId, services: ServicesDep) -> Response:
    services.history.clear(workflow_id)
    return Response(status_code=204)


def _names(services: Any, workflow_id: str) -> dict[str, Any]:
    """O nome do fluxo e das caixas, quando o fluxo está salvo na biblioteca (spec 061, RF-6122)."""
    try:
        wf = services.workflows.get(workflow_id)
    except NotFoundError, ValueError, OSError:  # não salvo, apagado ou ilegível: a tela usa o que tiver
        return {"name": None, "node_names": {}}
    labels = {n.id: n.label or REGISTRY_NAMES.get(n.type, n.type) for n in wf.nodes}
    return {"name": wf.name, "node_names": labels}


@router.get("/api/performance/breakdown")
def memory_breakdown(services: ServicesDep) -> dict[str, Any]:
    """Os resultados guardados por fluxo e por caixa, na RAM e no disco (spec 061, RF-6121..6124)."""
    flows = breakdown(services.cache)
    for item in flows:
        item.update(_names(services, item["workflow_id"]))
    return {"fluxos": flows, "executando": services.cache.running()}


class ClearRequest(BaseModel):
    manter_pontos_de_cache: bool = True


@router.post("/api/performance/clear")
def clear_memory(req: ClearRequest, services: ServicesDep) -> dict[str, int]:
    """Apaga os resultados guardados de todos os fluxos (spec 061, RF-6131..6133) e mede o que o programa devolveu."""
    if services.cache.running():
        raise HTTPException(409, "Espere a execução terminar para limpar a memória.")
    before = process_memory()
    ram = services.cache.memory_used() + (
        0 if req.manter_pontos_de_cache else sum(services.cache.frozen_ram_by_node().values())
    )
    disk_before = _folder_size(services)
    services.cache.clear_results(keep_frozen=req.manter_pontos_de_cache)
    gc.collect()
    return {
        "programa_antes": before,
        "programa_depois": process_memory(),
        "resultados_ram_liberados": ram,
        "disco_liberado": max(0, disk_before - _folder_size(services)),
    }
