"""Leitura em partes de verdade de um Arrow do cache (spec 053, RF-5315, RF-5316).

O ``pl.scan_ipc`` do Polars, num Arrow comprimido, descomprime as colunas inteiras: contar os nulos de um resultado
de 8 mi de linhas subia ~350 MB (medido pela memória privada do processo). Aqui o arquivo é lido lote a lote (os lotes
que a gravação em partes já deixou no arquivo), só com as colunas pedidas, e o Polars recebe um lote por vez: a
memória fica no tamanho de um lote. O plano que sai daqui é um ``LazyFrame`` como qualquer outro.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import polars as pl
import pyarrow as pa
from polars.io.plugins import register_io_source

from prodata.ingestion import csv_parts


def scan(path: Path) -> pl.LazyFrame:
    """O Arrow como plano lido lote a lote. O esquema é lido já (um arquivo que não abre dá erro aqui)."""
    with pa.OSFile(str(path), "rb") as handle:
        schema = pl.from_arrow(pa.ipc.open_file(handle).schema.empty_table())
    assert isinstance(schema, pl.DataFrame)

    def source(
        with_columns: list[str] | None, predicate: pl.Expr | None, n_rows: int | None, _batch_size: int | None
    ) -> Iterator[pl.DataFrame]:
        left = n_rows
        with pa.OSFile(str(path), "rb") as handle:
            reader = pa.ipc.open_file(handle)
            for i in range(reader.num_record_batches):
                if left is not None and left <= 0:
                    return
                batch = reader.get_batch(i)
                if with_columns is not None:
                    batch = batch.select(with_columns)
                frame = pl.from_arrow(batch)
                assert isinstance(frame, pl.DataFrame)
                if predicate is not None:
                    frame = frame.filter(predicate)
                if left is not None:
                    frame = frame.head(left)
                    left -= frame.height
                csv_parts.pace()
                yield frame

    return register_io_source(source, schema=schema.schema)
