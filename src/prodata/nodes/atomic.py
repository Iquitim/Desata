"""Gravação atômica (spec 052, RF-5223): grava num arquivo temporário na mesma pasta e troca só no fim.

Parar a execução ou uma falha no meio nunca deixa o arquivo de saída pela metade nem sobrescreve um arquivo
anterior com conteúdo truncado.
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import polars as pl

# No Windows, a troca é negada enquanto alguém lê o arquivo (a tela lendo uma página do resultado em partes, spec 053;
# um antivírus): tenta de novo por até ~2 s antes de desistir. Um arquivo aberto no Excel continua dando o erro.
REPLACE_WAITS = (0.05, 0.1, 0.2, 0.4, 0.6, 0.7)


def _replace(tmp: Path, target: Path) -> None:
    for wait in REPLACE_WAITS:
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, target)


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
        _replace(tmp, target)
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
