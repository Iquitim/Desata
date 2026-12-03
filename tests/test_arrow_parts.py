"""O Arrow do cache lido lote a lote pelo plano do grande volume (spec 053, ``ingestion/arrow_parts``)."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pyarrow as pa
from polars.testing import assert_frame_equal

from prodata.ingestion import arrow_parts


def _write(path: Path, df: pl.DataFrame, chunk: int = 1000) -> Path:
    table = df.to_arrow()
    with pa.ipc.new_file(
        str(path), table.schema, options=pa.ipc.IpcWriteOptions(compression="zstd")
    ) as writer:
        writer.write_table(table, max_chunksize=chunk)
    return path


def test_same_as_reading_it_whole(tmp_path: Path) -> None:
    df = pl.DataFrame(
        {
            "id": range(5500),
            "uf": [("SP", "RJ")[i % 2] for i in range(5500)],
            "v": [i / 3 for i in range(5500)],
        }
    )
    path = _write(tmp_path / "a.arrow", df)
    lf = arrow_parts.scan(path)
    assert_frame_equal(lf.collect(), df)
    assert_frame_equal(lf.select("v").collect(), df.select("v"))  # só a coluna pedida
    assert_frame_equal(
        lf.filter(pl.col("uf") == "RJ").select("id").collect(), df.filter(pl.col("uf") == "RJ").select("id")
    )
    assert_frame_equal(lf.head(1234).collect(), df.head(1234))
    assert_frame_equal(lf.slice(4990, 20).collect(), df.slice(4990, 20))
    summary = lf.group_by("uf").agg(pl.col("v").sum()).sort("uf").collect(engine="streaming")
    assert_frame_equal(summary, df.group_by("uf").agg(pl.col("v").sum()).sort("uf"))


def test_empty_result_keeps_the_columns(tmp_path: Path) -> None:
    empty = pl.DataFrame({"id": [], "uf": []}, schema={"id": pl.Int64, "uf": pl.String})
    lf = arrow_parts.scan(_write(tmp_path / "vazio.arrow", empty))
    got = lf.collect()
    assert got.height == 0 and got.schema == empty.schema
