from __future__ import annotations

import logging
from typing import Any

import fastexcel
from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from prodata.api.deps import Services, ServicesDep
from prodata.engine.serialize import json_rows
from prodata.errors import InvalidInputError, NotFoundError
from prodata.ingestion import DatasetInfo, ReadOptions, inspect_file
from prodata.ingestion.readers import read_table
from prodata.ingestion.sheets import SheetInfo, default_choice, sheet_summary

router = APIRouter(prefix="/api/datasets", tags=["datasets"])
log = logging.getLogger(__name__)


def _with_sheets(services: Services, info: DatasetInfo) -> DatasetInfo:
    """Excel: as abas do arquivo e as escolhidas (sem escolha feita, as visíveis com dados)."""
    if info.format != "excel" or info.missing:
        return info
    try:
        summary = sheet_summary(services.datasets.resolve(info.name))
    except (fastexcel.FastExcelError, OSError, NotFoundError) as exc:  # arquivo ilegível: o erro vem ao abrir
        log.warning("Abas de %s ilegíveis: %s", info.name, type(exc).__name__)
        return info
    names = [s.name for s in summary]
    chosen, decided = services.datasets.sheet_choices.get(info.name)
    kept = [s for s in (chosen or []) if s in names] or default_choice(summary)
    return info.model_copy(update={
        "sheets": names, "chosen": kept, "decided": decided,
        "sheet_sizes": {s.name: (s.rows, s.columns) for s in summary},
        "missing_sheets": [s for s in (chosen or []) if s not in names],
    })  # fmt: skip


def _used_sheets(services: Services, name: str, names: list[str]) -> dict[str, list[str]]:
    """Aba → fluxos que a leem (aba vazia na caixa = a primeira do arquivo)."""
    used: dict[str, list[str]] = {}
    for entry in services.usage.get().get(name, []):
        for reader in entry["readers"]:
            for sheet in reader.get("sheets") or names[:1]:
                flows = used.setdefault(sheet, [])
                if entry["workflow"] not in flows:
                    flows.append(entry["workflow"])
    return used


@router.get("")
def list_datasets(services: ServicesDep) -> list[DatasetInfo]:
    return [_with_sheets(services, info) for info in services.datasets.list()]


class SheetPreview(SheetInfo):
    head: list[dict[str, Any]] = Field(default_factory=list)
    used_by: list[str] = Field(default_factory=list)


class SheetsResponse(BaseModel):
    sheets: list[SheetPreview]
    chosen: list[str]
    decided: bool


class SheetsRequest(BaseModel):
    chosen: list[str] = Field(..., min_length=1, max_length=255)


@router.get("/{name}/sheets")
def dataset_sheets(name: str, services: ServicesDep) -> SheetsResponse:
    """Cada aba com linhas, colunas, as primeiras linhas e os fluxos que a usam (spec 056, RF-5602)."""
    path = services.datasets.resolve(name)
    summary = sheet_summary(path)
    names = [s.name for s in summary]
    used = _used_sheets(services, name, names)
    out = []
    for i, s in enumerate(summary):
        head: list[dict[str, Any]] = []
        if not s.empty and i < 40:  # prévia das primeiras linhas, para passar o mouse
            try:
                head = json_rows(read_table(path, ReadOptions(format="excel", sheet=s.name), n_rows=4))
            except InvalidInputError:
                head = []
        out.append(SheetPreview(**s.model_dump(), head=head, used_by=used.get(s.name, [])))
    chosen, decided = services.datasets.sheet_choices.get(name)
    kept = [c for c in (chosen or []) if c in names] or default_choice(summary)
    return SheetsResponse(sheets=out, chosen=kept, decided=decided)


@router.put("/{name}/sheets")
def choose_sheets(name: str, req: SheetsRequest, services: ServicesDep) -> DatasetInfo:
    """Grava as abas escolhidas. Aba que não existe é recusada; aba usada em fluxo não sai (RF-5606)."""
    path = services.datasets.resolve(name)
    names = [s.name for s in sheet_summary(path)]
    unknown = [c for c in req.chosen if c not in names]
    if unknown:
        raise InvalidInputError(f"Aba que não existe em {name}: {', '.join(unknown)}.")
    used = _used_sheets(services, name, names)
    dropped = [s for s in used if s not in req.chosen]
    if dropped:
        raise InvalidInputError(
            f"A aba {', '.join(dropped)} é usada em fluxos ({', '.join(sorted({f for s in dropped for f in used[s]}))}) "
            "e precisa continuar na lista."
        )
    services.datasets.sheet_choices.set(name, req.chosen)
    return _with_sheets(services, services.datasets.info_of(name))


@router.post("", status_code=201)
async def upload_dataset(
    services: ServicesDep,
    file: UploadFile = File(...),
    overwrite: bool = Form(False),
) -> DatasetInfo:
    if not file.filename:
        raise InvalidInputError("Arquivo sem nome.")
    return await run_in_threadpool(services.datasets.save, file.filename, file.file, overwrite=overwrite)


@router.post("/{name}/preview")
def preview_dataset(
    name: str,
    services: ServicesDep,
    options: ReadOptions | None = None,
    rows: int = Query(50, ge=1, le=500),
) -> dict[str, Any]:
    """Lê as primeiras linhas com as opções informadas (``auto`` é resolvido e devolvido)."""
    path = services.datasets.resolve(name)
    preview = inspect_file(path, options or ReadOptions(), rows=rows)
    preview["info"] = services.datasets.info_of(name).model_dump(mode="json")
    return preview


class LayoutRequest(BaseModel):
    texto: str = Field(..., max_length=200_000)


@router.post("/leiaute")
def fixed_layout(req: LayoutRequest) -> list[dict[str, Any]]:
    """Colar leiaute da largura fixa (spec 065, RF-6543): "nome, início, tamanho" por linha vira as colunas."""
    from prodata.ingestion.text_modes import parse_layout

    return [cut.model_dump() for cut in parse_layout(req.texto)]


@router.delete("/{name}", status_code=204)
def delete_dataset(name: str, services: ServicesDep) -> Response:
    services.datasets.delete(name)
    return Response(status_code=204)


class LinkRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)
    name: str | None = Field(None, max_length=200)


@router.post("/link", status_code=201)
def link_dataset(req: LinkRequest, services: ServicesDep) -> DatasetInfo:
    """Vincula um arquivo escolhido pelo usuário: lido onde está, sempre na versão atual (spec 017)."""
    return services.datasets.link(req.path, req.name)
