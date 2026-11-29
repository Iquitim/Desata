"""Gravação atômica (spec 052, RF-5223): grava num arquivo temporário na mesma pasta e troca só no fim.

Parar a execução ou uma falha no meio nunca deixa o arquivo de saída pela metade nem sobrescreve um arquivo
anterior com conteúdo truncado.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import polars as pl


@contextmanager
def atomic_path(target: Path) -> Iterator[Path]:
    """Entrega um caminho temporário na mesma pasta de ``target`` e faz ``os.replace`` só se tudo der certo.

    Mantém a extensão original no fim do nome temporário para bibliotecas que a conferem. Se ocorrer qualquer erro
    antes da troca, o temporário é apagado e ``target`` não muda.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.tmp{target.suffix}")
    try:
        yield tmp
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_table_atomic(df: pl.DataFrame, path: Path, fmt: str, *, decimal_comma: bool = False) -> None:
    """Grava CSV, JSON, Arrow IPC ou Parquet de forma atômica (RF-5223)."""
    with atomic_path(path) as tmp:
        match fmt:
            case "csv":
                df.write_csv(tmp, separator=";", decimal_comma=decimal_comma)
            case "json":
                df.write_json(tmp)
            case "arrow":
                df.write_ipc(tmp, compression="zstd")
            case _:
                df.write_parquet(tmp)
