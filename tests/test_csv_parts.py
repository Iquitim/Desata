"""CSV lido em blocos no grande volume (spec 053, ``ingestion/csv_parts``): a mesma tabela do modo memória."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from prodata.ingestion import csv_parts
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import read_table
from prodata.ingestion.scan import scan_table


def _same_as_memory(path: Path, options: ReadOptions) -> None:
    lf, _ = scan_table(path, options, [])
    assert_frame_equal(lf.collect(), read_table(path, options))


@pytest.fixture(autouse=True)
def small_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(csv_parts, "BLOCK_BYTES", 97)  # muitos blocos, cortes em todo lugar


def test_quoted_line_breaks_and_doubled_quotes_across_blocks(tmp_path: Path) -> None:
    rows = ["id;texto;valor"]
    rows += [f'{i};"linha {i}\ncom quebra e ""aspas"" {i}";{i},5' for i in range(300)]
    path = tmp_path / "aspas.csv"
    path.write_bytes(("\n".join(rows) + "\n").encode("utf-8"))  # sem a troca por \r\n do Windows
    _same_as_memory(path, ReadOptions(delimiter=";", decimal=","))
    assert scan_table(path, ReadOptions(delimiter=";", decimal=","), [])[0].collect()["texto"][7] == (
        'linha 7\ncom quebra e "aspas" 7'
    )


def test_bom_crlf_skipped_rows_and_nulls(tmp_path: Path) -> None:
    body = "relatório gerado em 01/12\r\n\r\nid,uf,codigo,nota\r\n"
    body += "".join(
        f"{i},{('SP', 'RJ', 'NA')[i % 3]},{i % 50:04d},{'' if i % 7 == 0 else i / 4}\r\n" for i in range(400)
    )
    path = tmp_path / "windows.csv"
    path.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))
    options = ReadOptions(delimiter=",", skip_rows=2, null_values="NA")
    _same_as_memory(path, options)
    lf, notes = scan_table(path, options, [])
    assert lf.collect_schema()["codigo"] == pl.String and notes  # os zeros à esquerda, como no modo memória


def test_only_the_columns_asked_and_the_filter(tmp_path: Path) -> None:
    path = tmp_path / "simples.csv"
    path.write_text("a,b,c\n" + "".join(f"{i},x{i},{i * 2}\n" for i in range(500)), encoding="utf-8")
    lf = csv_parts.scan(path, {"separator": ",", "has_header": True})
    got = lf.filter(pl.col("a") % 10 == 0).select("c").collect()
    assert got["c"].to_list() == [i * 2 for i in range(0, 500, 10)]
    assert lf.head(7).collect().height == 7


def test_cut_never_falls_inside_quotes() -> None:
    data = b'1,"a\nb"\n2,"c"\n3,"d\n'
    assert (
        data[: csv_parts._cut(data)] == b'1,"a\nb"\n2,"c"\n'
    )  # a última quebra está dentro das aspas abertas


def test_last_line_without_line_break(tmp_path: Path) -> None:
    path = tmp_path / "sem_quebra.csv"
    path.write_bytes(("a,b\n" + "\n".join(f"{i},{i * 3}" for i in range(400))).encode())  # sem \n no fim
    _same_as_memory(path, ReadOptions(delimiter=","))
    assert scan_table(path, ReadOptions(delimiter=","), [])[0].collect()["b"][-1] == 399 * 3
