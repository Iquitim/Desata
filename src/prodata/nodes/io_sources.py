"""Leitura das fontes do Input Data: arquivo, pasta, consulta de banco, API, PDF e Jira.

Cada fonte estima a memória antes de ler (spec 053, RF-5301..5303, ``memory_guard``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from prodata.connectors import jira_read
from prodata.connectors.api import read_api
from prodata.connectors.api_model import source_api_id
from prodata.connectors.jira_model import source_jira_id
from prodata.connectors.queries import count_definition, read_definition, source_query_id
from prodata.documents.sources import source_pdf_ref
from prodata.engine import constants as constants_engine
from prodata.ingestion.folders import read_source, source_folder_id
from prodata.ingestion.readers import read_table_noted
from prodata.nodes import memory_guard
from prodata.nodes.base import NodeContext, NodeOutput


def read_input(ctx: NodeContext, cfg: Any) -> NodeOutput:
    if not cfg.dataset:
        raise ValueError("Escolha uma fonte no campo 'Fonte'.")
    if source_jira_id(cfg.dataset) is not None:
        return _read_jira(ctx, cfg)
    folder_id = source_folder_id(cfg.dataset)
    if folder_id is not None:
        return _read_folder(ctx, folder_id, cfg.limit)
    pdf = source_pdf_ref(cfg.dataset)
    if pdf is not None:
        return _read_pdf(ctx, pdf, cfg.limit)
    api_id = source_api_id(cfg.dataset)
    if api_id is not None:
        if ctx.apis is None:
            raise ValueError("APIs não estão disponíveis neste ambiente.")
        api = with_constants(ctx.apis.get(api_id), ctx)
        frame, result = read_api(api, ctx.apis.secret_reader(api.id))
        extra: dict[str, Any] = {"source": api.name, "source_read_at": now_iso(), "api_pages": result.pages}
        if result.truncated:
            extra["warnings"] = [
                f"Parou no limite de {result.pages} páginas e ainda havia mais: aumente o limite na vista Dados."
            ]
        return NodeOutput(tables={"out": frame.head(cfg.limit) if cfg.limit else frame}, extra=extra)
    query_id = source_query_id(cfg.dataset)
    if query_id is not None:
        if ctx.queries is None or ctx.connections is None:
            raise ValueError("Consultas de banco não estão disponíveis neste ambiente.")
        query = ctx.queries.get(query_id)
        connections = ctx.connections
        guess = memory_guard.check_query(
            ctx,
            cfg.limit,
            sample=lambda n: read_definition(query, connections, limit=n),
            count=lambda: count_definition(query, connections),
        )
        df = read_definition(query, connections, limit=cfg.limit or None)
        extra = {"source": query.name, "source_read_at": now_iso()}
        return NodeOutput(tables={"out": df}, extra={**extra, **_estimate(guess)})
    path = ctx.datasets.resolve(cfg.dataset)
    info = ctx.datasets.info_of(cfg.dataset)
    guess = memory_guard.check_file(ctx, path, cfg, cfg.limit)  # antes de ler (spec 053, RF-5301)
    df, notes = read_table_noted(path, cfg, n_rows=cfg.limit or None)
    # Quando o arquivo foi modificado e se é vinculado: o Configurar mostra de quando são os dados (spec 017).
    extra = {
        "source_modified": info.modified_at.isoformat() if info.modified_at else None,
        "source_read_at": now_iso(),
        **_estimate(guess),
    }
    if info.linked_path:
        extra["source_linked"] = info.linked_path
    if notes:  # colunas protegidas como texto (zeros à esquerda, spec 049)
        extra["warnings"] = notes
    return NodeOutput(tables={"out": df}, extra=extra)


def _read_folder(ctx: NodeContext, folder_id: str, limit: int) -> NodeOutput:
    """Pasta de arquivos da aba Dados (spec 035): as opções de leitura são as do cadastro."""
    folders = ctx.datasets.folders
    source = folders.get(folder_id)
    guess = None
    if not source.layout:  # o CNPJ tem a pergunta própria, com o filtro na leitura (spec 049)
        files = source.files()
        guess = memory_guard.check_files(ctx, files, source, limit) if files else None
    table, extra = read_source(source, limit, ctx.report, now_iso(), folders.get, ctx.memory_ok)
    return NodeOutput(tables={"out": table}, extra={**extra, **_estimate(guess)})


def _estimate(guess: dict[str, Any] | None) -> dict[str, Any]:
    """A estimativa da memória no relatório da caixa (RF-5301); a rápida (sem amostra) não entra."""
    return {"estimativa": guess} if guess and not guess.get("rapida") else {}


def _read_pdf(ctx: NodeContext, ref: tuple[str, str], limit: int) -> NodeOutput:
    """Leitor de PDF da vista Dados (spec 037): a extração e a política de falha são as do cadastro."""
    frame, extra = ctx.datasets.pdfs.read(ref[0], ref[1], report=ctx.report)
    return NodeOutput(
        tables={"out": frame.head(limit) if limit else frame}, extra={**extra, "source_read_at": now_iso()}
    )


def _read_jira(ctx: NodeContext, cfg: Any) -> NodeOutput:
    if ctx.jira is None:
        raise ValueError("O Jira não está disponível neste ambiente.")
    query = ctx.jira.query(source_jira_id(cfg.dataset))
    frame, info = jira_read.load(query, ctx.jira, report=ctx.report)
    extra: dict[str, Any] = {
        "source": query.name,
        "source_read_at": now_iso(),
        "jira_calls": info["calls"],
        "jira_incremental": info["incremental"],
    }
    return NodeOutput(tables={"out": frame.head(cfg.limit) if cfg.limit else frame}, extra=extra)


def with_constants(api: Any, ctx: NodeContext) -> Any:
    """Constantes no endereço e nos parâmetros fixos da API (spec 028): entram com o valor de agora."""
    if not ctx.constants:
        return api
    fill = lambda text: constants_engine.fill_text(text, ctx.constants)  # noqa: E731
    return api.model_copy(
        update={
            "url": fill(api.url),
            "params": [p if p.secret else p.model_copy(update={"value": fill(p.value)}) for p in api.params],
            "headers": [
                h if h.secret else h.model_copy(update={"value": fill(h.value)}) for h in api.headers
            ],
        }
    )


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
