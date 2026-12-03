"""Desempenho (spec 051): a memória do programa agora e o histórico das execuções de cada fluxo (só local)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.domain.workflow import ID_PATTERN
from prodata.engine.cache import total_memory
from prodata.engine.metrics import process_memory

router = APIRouter(tags=["desempenho"])
WorkflowId = Annotated[str, Path(pattern=ID_PATTERN)]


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
