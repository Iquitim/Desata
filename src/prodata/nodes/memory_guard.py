"""Perguntar antes de doer (spec 053, RF-5301..5303): cada fonte estima a memória antes de ler.

Passando do que cabe (``NodeContext.memory_budget``), a caixa para antes de ler com a pergunta Parar, Continuar
assim mesmo ou Usar o modo grande volume (quando ajuda); sem ninguém olhando, a mesma mensagem é o erro. A estimativa fica no relatório da caixa
(``extra["estimativa"]``). Com um limite de linhas na fonte, ou depois de Continuar assim mesmo, não pergunta.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import polars as pl

from prodata.ingestion import estimate
from prodata.ingestion.options import ReadOptions
from prodata.nodes.base import NodeContext

# Sem execução anterior, o banco conta as linhas da consulta (só onde há um limite de tempo seguro) e mede a
# largura de uma amostra deste tamanho.
DB_SAMPLE_ROWS = 1000


def _total_memory() -> int:
    from prodata.engine.cache import total_memory

    return total_memory()


def decide(ctx: NodeContext, found: estimate.Estimate | None) -> dict[str, Any] | None:
    """Passando do que cabe, para antes de ler com a pergunta; senão, a estimativa para o relatório. O botão Usar o
    modo grande volume só aparece quando ajuda: a fonte lê em partes e o fluxo ainda não está no grande volume."""
    if found is None:
        return None
    if found.bytes > ctx.memory_budget and not ctx.memory_ok:
        large = found.parts and not ctx.large_mode
        raise estimate.memory_question(found, ctx.memory_budget, _total_memory(), large=large)
    return found.report()


def _active(ctx: NodeContext, limit: int) -> bool:
    return not limit and ctx.memory_budget > 0


def scannable(path: Path, options: ReadOptions) -> bool:
    """O arquivo lê em partes no grande volume (CSV, Parquet, Arrow, JSON Lines)."""
    from prodata.ingestion.readers import resolve_options
    from prodata.ingestion.scan import SCANNABLE

    try:
        return resolve_options(path, options).format in SCANNABLE
    except OSError, ValueError:
        return False


def estimate_file(ctx: NodeContext, path: Path, options: ReadOptions, limit: int) -> estimate.Estimate | None:
    """Arquivo (CSV, Excel, Parquet, Arrow, JSON), sem perguntar: o Automático decide o modo por ela."""
    if not _active(ctx, limit):
        return None
    found = estimate.estimate_file(path, options, budget=ctx.memory_budget)
    return replace(found, parts=scannable(path, options)) if found else None


def estimate_files(
    ctx: NodeContext, files: list[Path], options: ReadOptions, limit: int
) -> estimate.Estimate | None:
    """Pasta de arquivos (a do CNPJ tem a pergunta própria, com o filtro na leitura)."""
    if not _active(ctx, limit) or not files:
        return None
    found = estimate.estimate_files(files, options, budget=ctx.memory_budget)
    return replace(found, parts=all(scannable(f, options) for f in files)) if found else None


def estimate_query(
    ctx: NodeContext,
    limit: int,
    sample: Callable[[int], pl.DataFrame],
    count: Callable[[], int | None],
    *,
    parts: bool = False,
) -> estimate.Estimate | None:
    """Banco (RF-5301): o tamanho da execução anterior (sem custo) ou a contagem × a largura de uma amostra.
    ``parts``: a conexão lê em lotes no grande volume (todas, menos ODBC)."""
    if not _active(ctx, limit):
        return None
    if ctx.previous_bytes > 0:
        found: estimate.Estimate | None = estimate.Estimate(
            ctx.previous_bytes, None, "tamanho na execução anterior"
        )
    else:
        rows = count()
        found = estimate.estimate_rows(
            rows, sample(DB_SAMPLE_ROWS) if rows else pl.DataFrame(), "contagem de linhas × amostra"
        )
    return replace(found, parts=parts) if found else None


def check_file(ctx: NodeContext, path: Path, options: ReadOptions, limit: int) -> dict[str, Any] | None:
    """Devolve a estimativa para o relatório, ou para com a pergunta."""
    return decide(ctx, estimate_file(ctx, path, options, limit))


def check_files(
    ctx: NodeContext, files: list[Path], options: ReadOptions, limit: int
) -> dict[str, Any] | None:
    return decide(ctx, estimate_files(ctx, files, options, limit))


def check_query(
    ctx: NodeContext,
    limit: int,
    sample: Callable[[int], pl.DataFrame],
    count: Callable[[], int | None],
    *,
    parts: bool = False,
) -> dict[str, Any] | None:
    return decide(ctx, estimate_query(ctx, limit, sample, count, parts=parts))


def budget(cache: Any) -> int:
    """O que cabe para a leitura (RF-5302): o limite da memória para os resultados menos o que ela já usa. O que já
    está lá vai para o disco quando falta espaço, então nunca menos que a metade do limite."""
    limit = int(cache.memory_limit)
    return max(limit - int(cache.memory_used()), limit // 2)


def previous_bytes(cache: Any, workflow_id: str, node_id: str) -> int:
    """Quanto o resultado da caixa ocupou na execução anterior (spec 051): a estimativa do banco."""
    entry = cache.get(workflow_id, node_id)
    return sum(entry.port_bytes.values()) if entry is not None else 0
