"""Perguntar antes de doer (spec 053, RF-5301..5303): cada fonte estima a memória antes de ler.

Passando do que cabe (``NodeContext.memory_budget``), a caixa para antes de ler com a pergunta Parar ou Continuar
assim mesmo; sem ninguém olhando, a mesma mensagem é o erro. A estimativa fica no relatório da caixa
(``extra["estimativa"]``). Com um limite de linhas na fonte, ou depois de Continuar assim mesmo, não pergunta.
"""

from __future__ import annotations

from collections.abc import Callable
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


def _decide(ctx: NodeContext, found: estimate.Estimate | None) -> dict[str, Any] | None:
    if found is None:
        return None
    if found.bytes > ctx.memory_budget and not ctx.memory_ok:
        raise estimate.memory_question(found, ctx.memory_budget, _total_memory())
    return found.report()


def _active(ctx: NodeContext, limit: int) -> bool:
    return not limit and ctx.memory_budget > 0


def check_file(ctx: NodeContext, path: Path, options: ReadOptions, limit: int) -> dict[str, Any] | None:
    """Arquivo (CSV, Excel, Parquet, Arrow, JSON): devolve a estimativa para o relatório, ou para com a pergunta."""
    if not _active(ctx, limit):
        return None
    return _decide(ctx, estimate.estimate_file(path, options, budget=ctx.memory_budget))


def check_files(
    ctx: NodeContext, files: list[Path], options: ReadOptions, limit: int
) -> dict[str, Any] | None:
    """Pasta de arquivos (a do CNPJ tem a pergunta própria, com o filtro na leitura)."""
    if not _active(ctx, limit):
        return None
    return _decide(ctx, estimate.estimate_files(files, options, budget=ctx.memory_budget))


def check_query(
    ctx: NodeContext,
    limit: int,
    sample: Callable[[int], pl.DataFrame],
    count: Callable[[], int | None],
) -> dict[str, Any] | None:
    """Banco (RF-5301): o tamanho da execução anterior (sem custo) ou a contagem × a largura de uma amostra."""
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
    return _decide(ctx, found)


def budget(cache: Any) -> int:
    """O que cabe para a leitura (RF-5302): o limite da memória para os resultados menos o que ela já usa. O que já
    está lá vai para o disco quando falta espaço, então nunca menos que a metade do limite."""
    limit = int(cache.memory_limit)
    return max(limit - int(cache.memory_used()), limit // 2)


def previous_bytes(cache: Any, workflow_id: str, node_id: str) -> int:
    """Quanto o resultado da caixa ocupou na execução anterior (spec 051): a estimativa do banco."""
    entry = cache.get(workflow_id, node_id)
    return sum(entry.port_bytes.values()) if entry is not None else 0
