"""Catálogo das fontes da vista Dados (spec 066): colunas, linhas e quando cada fonte foi lida."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from prodata.api.deps import ServicesDep

router = APIRouter(prefix="/api/sources/catalog", tags=["dados"])


@router.get("")
def get_catalog(services: ServicesDep) -> dict[str, Any]:
    entries = services.sources.get()
    return {"entries": {k: v.model_dump() for k, v in entries.items()}}


@router.post("/scan")
def scan_files(services: ServicesDep) -> dict[str, Any]:
    """Pede a leitura, em segundo plano, dos arquivos que ainda não estão no catálogo ou mudaram. Responde na hora."""
    pending = len(services.sources.stale_files())
    started = services.sources.scan_in_background() if pending else False
    return {"pending": pending, "started": started}
