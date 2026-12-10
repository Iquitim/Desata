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

from prodata.engine.convert import duration_text_expr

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


def write_table_atomic(
    df: pl.DataFrame, path: Path, fmt: str, *, decimal_comma: bool = False, datetime_style: str = "iso"
) -> None:
    """Grava CSV, JSON, Arrow IPC ou Parquet de forma atômica (RF-5223). No CSV (spec 062, RF-6213), a duração vai
    como texto "26:30:00" (o Polars não grava duração em CSV) e a data, no estilo escolhido."""
    with atomic_path(path) as tmp:
        match fmt:
            case "csv":
                durations = [c for c, t in df.schema.items() if isinstance(t, pl.Duration)]
                table = df.with_columns(duration_text_expr(pl.col(c)).alias(c) for c in durations)
                br = datetime_style == "br"
                table.write_csv(
                    tmp,
                    separator=";",
                    decimal_comma=decimal_comma,
                    datetime_format="%d/%m/%Y %H:%M:%S" if br else None,
                    date_format="%d/%m/%Y" if br else None,
                    time_format="%H:%M:%S",  # sem os nanossegundos do Polars
                )
            case "json":
                df.write_json(tmp)
            case "arrow":
                df.write_ipc(tmp, compression="zstd")
            case _:
                df.write_parquet(tmp)
