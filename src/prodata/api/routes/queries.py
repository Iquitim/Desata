"""Consultas de banco da aba Dados (spec 009). Nada aqui envolve senha."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field

from prodata.api.deps import ServicesDep
from prodata.connectors import sql, sql_guard
from prodata.connectors.fabric_sql import FabricLimits
from prodata.connectors.models import Connection
from prodata.connectors.queries import QueryDefinition, SavedQuery, read_definition
from prodata.domain.workflow import ID_PATTERN
from prodata.engine.profiling import schema_of
from prodata.engine.serialize import json_rows
from prodata.errors import ProdataError

router = APIRouter(prefix="/api/queries", tags=["consultas"])
QueryId = Annotated[str, Path(pattern=ID_PATTERN)]


@router.get("")
def list_queries(services: ServicesDep) -> list[SavedQuery]:
    return services.queries.list()


@router.put("/{query_id}")
def save_query(query_id: QueryId, query: SavedQuery, services: ServicesDep) -> SavedQuery:
    query = query.model_copy(update={"id": query_id})
    query.to_sql(services.connections)  # valida conexão, tabela e somente-leitura antes de salvar
    return services.queries.save(query)


@router.delete("/{query_id}", status_code=204)
def delete_query(query_id: QueryId, services: ServicesDep) -> Response:
    services.queries.delete(query_id)
    return Response(status_code=204)


class CheckRequest(BaseModel):
    query: str = Field("", max_length=200_000)
    # O banco: o da conexão escolhida, ou um tipo (postgres, mssql, fabric, odbc). Vazio: qualquer banco.
    connection: str = ""
    kind: str = ""


DIALECT_NAMES = {
    "postgres": "PostgreSQL",
    "mssql": "SQL Server",
    "fabric": "Microsoft Fabric",
    "odbc": "qualquer banco (ODBC)",
}


def _limits(limits: Connection | FabricLimits) -> dict[str, Any]:
    return {
        "timeout_seconds": limits.timeout_seconds,
        "max_rows": limits.max_rows,
        "require_filter": limits.require_filter,
        "max_parallel": limits.max_parallel,
    }


def _checked(
    query: str, conn: Connection | None, kind: str, fabric: FabricLimits | None = None
) -> dict[str, Any]:
    """O relatório da consulta. Com a conexão (ou os limites do Fabric), diz também se a regra Exigir filtro ou limite
    a barraria (RF-7014, RF-7042)."""
    report = sql_guard.check(query, conn.kind if conn else (kind or None))
    out = report.as_json()
    out["dialect"] = DIALECT_NAMES.get(conn.kind if conn else kind, DIALECT_NAMES["odbc"])
    limits = conn if conn is not None else fabric
    if limits is not None:
        out["limits"] = _limits(limits)
        out["required"] = limits.require_filter and bool(report.heavy) and report.level != "block"
    return out


@router.post("/check")
def check_query(req: CheckRequest, services: ServicesDep) -> dict[str, Any]:
    """Confere a consulta sem tocar no banco (spec 070, RF-7021/7022): o que barra, o que pesa, linha a linha."""
    conn = services.connections.get(req.connection) if req.connection else None
    fabric = services.fabric.limits() if conn is None and req.kind == "fabric" else None
    return _checked(req.query, conn, req.kind, fabric)


@router.get("/check")
def check_saved(services: ServicesDep) -> list[dict[str, Any]]:
    """Cada consulta salva com o seu selo (RF-7022). Nada aqui lê o banco."""
    out = []
    for saved in services.queries.list():
        item: dict[str, Any] = {
            "id": saved.id,
            "name": saved.name,
            "mode": saved.mode,
            "connection": saved.connection,
        }
        try:
            conn = services.connections.get(saved.connection)
            query = sql.table_query(conn, saved.table) if saved.mode == "table" else saved.query
            item |= {"connection_name": conn.name, "query": query, **_checked(query, conn, "")}
        except ProdataError as exc:
            item |= {"level": "block", "findings": [], "error": exc.message, "query": saved.query}
        out.append(item)
    fabric = services.fabric.limits()
    for source in services.fabric.sources():  # as consultas escritas no Fabric também (RF-7044)
        if source.tipo == "consulta":
            out.append({
                "id": source.id,
                "name": source.nome,
                "mode": "fabric",
                "connection": "",
                "connection_name": f"Fabric · {source.item.nome or source.item.id}",
                "query": source.consulta,
                **_checked(source.consulta, None, "fabric", fabric),
            })  # fmt: skip
    return out


@router.post("/preview")
def preview_query(
    definition: QueryDefinition, services: ServicesDep, rows: int = Query(100, ge=1, le=500)
) -> dict[str, Any]:
    """Prévia de uma definição ainda não salva (editor da aba Dados)."""
    df = read_definition(definition, services.connections, limit=rows, preview=True)
    return {"columns": schema_of(df), "rows": json_rows(df)}
