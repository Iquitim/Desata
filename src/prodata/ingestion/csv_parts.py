"""CSV lido em blocos de verdade, para o grande volume (spec 053, RF-5312).

O ``pl.scan_csv`` do Polars 2.1, no Windows, cresce com o arquivo (medido pela memória privada: ~870 MB para um CSV
de 260 MB e ~1,6 GB para um de 800 MB, com ou sem ``low_memory``, com qualquer tamanho de pedaço). Aqui o arquivo é
lido em blocos de bytes cortados numa quebra de linha fora das aspas, e cada bloco é lido pelo mesmo ``read_csv`` com
as mesmas opções do modo memória e o esquema fixado pela inferência: a mesma tabela, um bloco por vez. O Polars recebe
os blocos por uma fonte própria, só com as colunas pedidas e com o filtro aplicado em cada bloco.
"""

from __future__ import annotations

import io
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import polars as pl
from polars.io.plugins import register_io_source

from prodata.ingestion import mixed as mixed_types

# Blocos de 4 MB (medido em 2026-12-03, ler → filtrar → resumir pelo executor, memória privada): com 16 MB, o fluxo
# subia ~580 MB com 10 mi de linhas e ~900 MB com 30 mi (o Polars retém memória a cada bloco lido, e blocos grandes
# retêm mais); com 4 MB, ~110 MB e ~170 MB, lendo ~20% mais devagar. Com 8 MB, ainda crescia ~40% de 10 para 30 mi.
BLOCK_BYTES = 4 * 2**20

# Só para a conferência de tela (scripts/conferir_tela_097.py): uma pausa a cada lote lido, como num disco lento,
# para a barra do progresso ficar visível num computador rápido (onde milhões de linhas leem em décimos de segundo).
# Sem a variável, nada muda.
PAUSE_S = float(os.environ.get("PRODATA_CONFERIR_LOTE_MS") or 0) / 1000


def pace() -> None:
    if PAUSE_S:
        time.sleep(PAUSE_S)


def scan(path: Path, kwargs: dict[str, Any], schema_overrides: dict[str, Any] | None = None) -> pl.LazyFrame:
    """O CSV como plano lido em blocos. O esquema é o da inferência do Polars (as primeiras linhas, como no modo
    memória), com as trocas de tipo pedidas."""
    schema = pl.scan_csv(path, **kwargs, schema_overrides=schema_overrides).collect_schema()

    def source(
        with_columns: list[str] | None, predicate: pl.Expr | None, n_rows: int | None, _batch_size: int | None
    ) -> Iterator[pl.DataFrame]:
        left = n_rows
        for frame in _blocks(path, kwargs, schema, with_columns):
            if predicate is not None:
                frame = frame.filter(predicate)
            if left is not None:
                frame = frame.head(left)
                left -= frame.height
            yield frame
            if left is not None and left <= 0:
                return

    return register_io_source(source, schema=schema)


def _blocks(
    path: Path,
    kwargs: dict[str, Any],
    schema: pl.Schema | dict[str, Any],
    columns: list[str] | None,
    mixed: dict[str, str] | None = None,
) -> Iterator[pl.DataFrame]:
    """``mixed``: na passada que confere os tipos (spec 058), uma coluna com valor de outro tipo num bloco passa a
    texto dali em diante, e o exemplo fica em ``mixed``; sem ele, o erro sobe."""
    schema = dict(schema)
    names = list(schema)
    # pela posição: os blocos depois do primeiro não têm cabeçalho
    wanted = None if columns is None else [names.index(c) for c in columns]
    first = True
    for block in _byte_blocks(path):
        options = dict(kwargs)
        options.pop("infer_schema_length", None)
        options.pop("try_parse_dates", None)  # o tipo já vem no esquema
        if not first:  # o cabeçalho e as linhas puladas estão só no primeiro bloco
            options["has_header"] = False
            options["skip_rows"] = 0
        while True:
            try:
                frame = pl.read_csv(io.BytesIO(block), **options, schema=pl.Schema(schema), columns=wanted)
                break
            except pl.exceptions.ComputeError as exc:
                if mixed is None or not mixed_types.retry_as_text(exc, schema, mixed):
                    raise
        first = False
        pace()
        yield frame


def _byte_blocks(path: Path) -> Iterator[bytes]:
    """Blocos de ~16 MB terminados numa quebra de linha que não está dentro de aspas (o CSV padrão duplica as aspas
    de dentro do texto, então as aspas até o corte somam um número par)."""
    carry = b""
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(BLOCK_BYTES)
            if not chunk:
                break
            data = carry + chunk
            cut = _cut(data)
            if cut is None:  # nenhuma quebra de linha fora das aspas ainda: lê mais
                carry = data
                continue
            yield data[:cut]
            carry = data[cut:]
    if carry.strip():
        yield carry


def _cut(data: bytes) -> int | None:
    """A posição logo depois da última quebra de linha fora das aspas, ou ``None``."""
    end = len(data)
    while True:
        newline = data.rfind(b"\n", 0, end)
        if newline < 0:
            return None
        if data.count(b'"', 0, newline) % 2 == 0:
            return newline + 1
        end = newline
