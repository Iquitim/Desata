"""Leitura das fontes do Input Data: arquivo, pasta, consulta de banco, API, PDF e Jira.

Cada fonte estima a memória antes de ler (spec 053, RF-5301..5303, ``memory_guard``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from prodata.connectors import jira_read
from prodata.connectors.api import read_api
from prodata.connectors.api_model import source_api_id
from prodata.connectors.fabric_model import source_fabric_id
from prodata.connectors.jira_model import source_jira_id
from prodata.connectors.queries import count_definition, heavy_definition, read_definition, source_query_id
from prodata.documents.sources import source_pdf_ref
from prodata.engine import constants as constants_engine
from prodata.errors import NotFoundError
from prodata.ingestion.estimate import Estimate
from prodata.ingestion.folders import read_source, source_folder_id
from prodata.ingestion.readers import read_table_noted
from prodata.nodes import memory_guard
from prodata.nodes.base import NodeContext, NodeOutput


def read_input(ctx: NodeContext, cfg: Any) -> NodeOutput:
    if not cfg.dataset:
        raise ValueError("Escolha uma fonte no campo 'Fonte'.")
    guess = memory_guard.decide(ctx, estimate_input(ctx, cfg))  # antes de ler (spec 053, RF-5301)
    out = _read(ctx, cfg)
    if guess and not guess.get("rapida"):  # a rápida (sem amostra) não entra no relatório
        out.extra["estimativa"] = guess
    return out


def estimate_input(ctx: NodeContext, cfg: Any) -> Estimate | None:
    """Quanto a leitura deve ocupar na memória (RF-5301), sem ler e sem perguntar: a caixa compara com o que cabe
    antes de ler, e o modo Automático decide o modo do fluxo por ela. ``None``: sem estimativa (API, PDF, Jira, o
    CNPJ, a leitura com limite de linhas, a fonte que não está neste computador). Feita uma vez por execução."""
    memo = ctx.estimates
    if memo is not None and ctx.node_id in memo:
        found: Estimate | None = memo[ctx.node_id]
        # A rápida é só o limite de cima: se o que cabe diminuiu desde então, mede de verdade.
        if found is None or not found.quick or found.bytes < ctx.memory_budget:
            return found
    found = _estimate_input(ctx, cfg)
    if memo is not None:
        memo[ctx.node_id] = found
    return found


def _estimate_input(ctx: NodeContext, cfg: Any) -> Estimate | None:
    dataset = cfg.dataset
    if source_fabric_id(dataset) is not None:  # spec 064, RF-6424
        from prodata.nodes import fabric_read

        return fabric_read.estimate(ctx, dataset, cfg.limit)
    if (
        not dataset
        or cfg.limit
        or source_jira_id(dataset)
        or source_pdf_ref(dataset)
        or source_api_id(dataset)
    ):
        return None
    folder_id = source_folder_id(dataset)
    if folder_id is not None:
        source = ctx.datasets.folders.get(folder_id)
        if source.layout:  # o CNPJ tem a pergunta própria, com o filtro na leitura (spec 049)
            return None
        return memory_guard.estimate_files(ctx, source.files(), source, cfg.limit)
    query_id = source_query_id(dataset)
    if query_id is not None:
        if ctx.queries is None or ctx.connections is None:
            return None
        query = ctx.queries.get(query_id)
        connections = ctx.connections
        return memory_guard.estimate_query(
            ctx,
            cfg.limit,
            sample=lambda n: read_definition(query, connections, limit=n, preview=True),
            count=lambda: count_definition(query, connections),
            parts=connections.get(query.connection).kind != "odbc",  # o grande volume lê em lotes
        )
    try:
        path = ctx.datasets.resolve(dataset)
    except NotFoundError:  # a amostra que veio no fluxo (spec 040)
        return None
    return memory_guard.estimate_file(ctx, path, cfg, cfg.limit)


def _read(ctx: NodeContext, cfg: Any) -> NodeOutput:
    if source_jira_id(cfg.dataset) is not None:
        return _read_jira(ctx, cfg)
    if source_fabric_id(cfg.dataset) is not None:
        return _read_fabric(ctx, cfg)
    folder_id = source_folder_id(cfg.dataset)
    if folder_id is not None:
        source = ctx.datasets.folders.get(folder_id)  # pasta de arquivos da aba Dados (spec 035)
        table, said = read_source(
            source, cfg.limit, ctx.report, now_iso(), ctx.datasets.folders.get, ctx.memory_ok
        )
        return NodeOutput(tables={"out": table}, extra=said)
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
        df = read_definition(query, ctx.connections, limit=cfg.limit or None)
        read: dict[str, Any] = {"source": query.name, "source_read_at": now_iso()}
        if heavy := heavy_definition(query, ctx.connections, cfg.limit or None):
            read["warnings"] = heavy  # spec 070, RF-7035
        return NodeOutput(tables={"out": df}, extra=read)
    path = ctx.datasets.resolve(cfg.dataset)
    info = ctx.datasets.info_of(cfg.dataset)
    df, notes = read_table_noted(path, cfg, n_rows=cfg.limit or None)
    # Quando o arquivo foi modificado e se é vinculado: o Configurar mostra de quando são os dados (spec 017).
    extra = {
        "source_modified": info.modified_at.isoformat() if info.modified_at else None,
        "source_read_at": now_iso(),
    }
    if info.linked_path:
        extra["source_linked"] = info.linked_path
    if notes:  # colunas protegidas como texto (zeros à esquerda, spec 049)
        extra["warnings"] = notes
    return NodeOutput(tables={"out": df}, extra=extra)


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


def _read_fabric(ctx: NodeContext, cfg: Any) -> NodeOutput:
    """Microsoft Fabric (spec 064): tabela e consulta pelo Parquet do cache; arquivo e pasta pela cópia local."""
    import polars as pl

    from prodata.nodes import fabric_read

    if fabric_read.source_of(ctx, cfg.dataset).tipo in ("arquivo", "pasta"):
        frame, extra = fabric_read.read_files(ctx, cfg.dataset, cfg.limit)
    else:
        path, extra = fabric_read.read_table(ctx, cfg.dataset, cfg.limit)
        frame = pl.read_parquet(path)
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
