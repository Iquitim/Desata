"""Leitor do Delta (spec 064, RF-6422, RF-6423, RF-6427): log, checkpoint, partições, estatísticas, column mapping,
deletion vectors, leitura por faixas e tipos."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from delta_build import DeltaTable, LocalFiles
from prodata.connectors import delta_read
from prodata.connectors.delta_dv import roaring_array, serialize, z85_decode, z85_encode
from prodata.connectors.delta_log import DeltaUnsupportedError, snapshot
from prodata.connectors.delta_read import Condition, read

SCHEMA = {"id": pl.Int64(), "uf": pl.String(), "valor": pl.Float64()}


def _rows(start: int, n: int, uf: str) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "id": list(range(start, start + n)),
            "uf": [uf] * n,
            "valor": [float(i) for i in range(start, start + n)],
        }
    )


def _sorted(df: pl.DataFrame) -> pl.DataFrame:
    return df.sort(df.columns[0])


def test_commits_make_the_table(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA)
    t.write(_rows(0, 5, "SP"))
    t.write(_rows(5, 5, "RJ"))
    snap = snapshot(LocalFiles(t.folder))
    assert snap.version == 2 and len(snap.files) == 2 and snap.rows == 10
    assert snap.timestamp_ms is not None
    df, info = read(LocalFiles(t.folder), snap)
    assert _sorted(df)["id"].to_list() == list(range(10)) and df.schema == pl.Schema(SCHEMA)
    assert info.lidos == 2 and info.pulados == 0


def test_columns_and_filter_skip_files_by_statistics(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA)
    t.write(_rows(0, 100, "SP"))
    t.write(_rows(100, 100, "RJ"))
    t.write(_rows(200, 100, "SP"))
    files = LocalFiles(t.folder)
    df, info = read(files, snapshot(files), ["id"], [Condition("uf", "==", "RJ")])
    assert df.columns == ["id"] and _sorted(df)["id"].to_list() == list(range(100, 200))
    assert info.pulados == 2 and info.lidos == 1  # os dois arquivos só de SP nem foram abertos
    df, info = read(files, snapshot(files), ["id"], [Condition("valor", ">=", 250)])
    assert df.height == 50 and info.pulados == 2


def test_partitions_skip_files_and_come_back_as_columns(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", {**SCHEMA, "dia": pl.Date()}, partition_by=["uf", "dia"])
    frame = pl.concat([_rows(0, 3, "SP"), _rows(3, 3, "RJ")]).with_columns(dia=pl.lit(date(2026, 12, 1)))
    t.write(frame)
    files = LocalFiles(t.folder)
    snap = snapshot(files)
    assert sorted(f.partition["uf"] for f in snap.files) == ["RJ", "SP"]
    df, info = read(files, snap, None, [Condition("uf", "in", ["RJ", "MG"])])
    assert info.pulados == 1 and df["uf"].to_list() == ["RJ"] * 3
    assert df["dia"].to_list() == [date(2026, 12, 1)] * 3 and df["dia"].dtype == pl.Date


def test_row_groups_are_skipped_inside_a_file(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA)
    t.write(_rows(0, 1000, "SP"), row_group_size=100)
    files = LocalFiles(t.folder)
    df, info = read(files, snapshot(files), ["id"], [Condition("id", "<", 150)])
    assert df.height == 150 and info.grupos_pulados == 8


@pytest.mark.parametrize("inline", [False, True])
def test_deletion_vectors_remove_rows(tmp_path: Path, inline: bool) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA, features=["deletionVectors"])
    t.write(_rows(0, 10, "SP"), row_group_size=4)
    t.write(_rows(10, 5, "RJ"))
    t.delete(0, [0, 5, 9], inline=inline)
    t.delete(0, [0, 5, 9, 2], inline=inline)  # outro DELETE no mesmo arquivo troca o deletion vector
    files = LocalFiles(t.folder)
    snap = snapshot(files)
    assert snap.rows == 11
    df, _ = read(files, snap)
    assert sorted(df["id"].to_list()) == [1, 3, 4, 6, 7, 8, *range(10, 15)]
    df, _ = read(files, snap, ["id"], [Condition("id", ">=", 4)])  # grupos pulados e posições certas
    assert sorted(df["id"].to_list()) == [4, 6, 7, 8, *range(10, 15)]


def test_roaring_and_z85_round_trip() -> None:
    positions = [0, 1, 65535, 65536, 70000, (1 << 32) + 7]
    assert roaring_array(serialize(positions)).tolist() == positions
    data = bytes(range(16))
    assert z85_decode(z85_encode(data)) == data


def test_column_mapping_reads_physical_names(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA, partition_by=["uf"], mapping=True)
    t.write(_rows(0, 4, "SP"))
    t.add_column("obs", pl.String())  # coluna nova: o arquivo antigo não tem
    t.write(_rows(4, 2, "RJ").with_columns(obs=pl.lit("novo")))
    files = LocalFiles(t.folder)
    snap = snapshot(files)
    assert snap.mapping == "name" and all(c.physical.startswith("col-") for c in snap.columns)
    df, _ = read(files, snap, ["id", "uf", "obs"], [Condition("valor", ">", 1)])
    got = _sorted(df)
    assert got["id"].to_list() == [2, 3, 4, 5] and got["obs"].to_list() == [None, None, "novo", "novo"]
    assert got["uf"].to_list() == ["SP", "SP", "RJ", "RJ"]


def test_checkpoint_and_commits_after_it(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA, partition_by=["uf"], features=["deletionVectors"])
    for i in range(3):
        t.write(_rows(i * 10, 10, "SP" if i % 2 else "RJ"))
    t.delete(0, [1])
    t.checkpoint()
    t.write(_rows(30, 10, "MG"))
    t.remove(1)
    files = LocalFiles(t.folder)
    snap = snapshot(files)
    assert snap.version == t.version and len(snap.files) == 3
    assert not any(r[0].endswith("00000000000000000001.json") for r in files.reads)  # o checkpoint já resume
    df, _ = read(files, snap)
    assert sorted(df["id"].to_list()) == [0, *range(2, 10), *range(20, 40)]


def test_unknown_reader_feature_goes_to_the_sql_endpoint(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA, features=["v2Checkpoint"])
    t.write(_rows(0, 2, "SP"))
    with pytest.raises(DeltaUnsupportedError) as info:
        snapshot(LocalFiles(t.folder))
    assert "v2Checkpoint" in info.value.reason


def test_missing_commit_is_refused(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA)
    t.write(_rows(0, 2, "SP"))
    t.write(_rows(2, 2, "SP"))
    (t.log / "00000000000000000001.json").unlink()
    with pytest.raises(DeltaUnsupportedError, match="faltando"):
        snapshot(LocalFiles(t.folder))


def test_types_without_loss_and_nested_as_text(tmp_path: Path) -> None:
    schema = {
        "preco": pl.Decimal(18, 4),
        "dia": pl.Date(),
        "quando": pl.Datetime("us", "UTC"),
        "local": pl.Datetime("us"),
        "ativo": pl.Boolean(),
        "itens": pl.List(pl.String()),
        "endereco": pl.Struct({"cidade": pl.String(), "cep": pl.String()}),
    }
    t = DeltaTable(tmp_path / "t", schema)
    t.write(
        pl.DataFrame(
            {
                "preco": [Decimal("10.1234"), Decimal("0.5")],
                "dia": [date(2026, 12, 1), date(2026, 12, 2)],
                "quando": [datetime(2026, 12, 1, 8, tzinfo=UTC), datetime(2026, 12, 2, 9, tzinfo=UTC)],
                "local": [datetime(2026, 12, 1, 8), datetime(2026, 12, 2, 9)],
                "ativo": [True, False],
                "itens": [["caneta", "lápis"], []],
                "endereco": [{"cidade": "Recife", "cep": "50000-000"}, None],
            },
            schema=schema,
        )
    )
    files = LocalFiles(t.folder)
    df, info = read(files, snapshot(files), None, [Condition("quando", ">=", "2026-12-02T00:00:00Z")])
    assert df.schema["preco"] == pl.Decimal(18, 4) and df["preco"].to_list() == [Decimal("0.5000")]
    assert df.schema["quando"] == pl.Datetime("us", "UTC") and df.schema["local"] == pl.Datetime("us")
    assert df.schema["itens"] == pl.String and df["itens"].to_list() == ["[]"]
    assert sorted(info.convertidas) == ["endereco", "itens"]
    df, _ = read(files, snapshot(files), ["itens", "endereco"])
    assert [json.loads(v)["cidade"] for v in df["endereco"].drop_nulls()] == ["Recife"]


def test_only_the_needed_bytes_are_downloaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(delta_read, "WHOLE_FILE", 0)
    monkeypatch.setattr(delta_read, "BLOCK", 4096)
    wide = {f"c{i}": pl.String() for i in range(30)}
    t = DeltaTable(tmp_path / "t", {"id": pl.Int64(), **wide})
    t.write(
        pl.DataFrame(
            {"id": list(range(20000)), **{c: [f"{c}-{n}-texto-longo" for n in range(20000)] for c in wide}}
        )
    )
    files = LocalFiles(t.folder)
    snap = snapshot(files)
    df, info = read(files, snap, ["id"])
    assert df.height == 20000
    assert info.bytes_lidos < snap.size / 5  # uma coluna de 31: bem menos que o arquivo inteiro


def test_preview_stops_after_enough_rows(tmp_path: Path) -> None:
    t = DeltaTable(tmp_path / "t", SCHEMA)
    for i in range(5):
        t.write(_rows(i * 200, 200, "SP"))
    files = LocalFiles(t.folder)
    df, info = read(files, snapshot(files), limit=100)
    assert df.height == 100 and info.lidos == 1
