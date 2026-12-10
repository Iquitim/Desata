"""Leitura de uma tabela Delta direto dos arquivos (spec 064, RF-6422, RF-6423, RF-6427; seção D do plano).

- **Colunas sob demanda:** cada Parquet é aberto pelo ``pyarrow`` sobre um arquivo virtual que lê por faixas, em
  blocos de 1 MB. Só o rodapé e os pedaços das colunas pedidas são baixados. Arquivo pequeno vai num pedido só.
- **Pular o que não serve:** as partições e as estatísticas mín./máx./nulos do log pulam arquivos; as do rodapé do
  Parquet pulam grupos de linhas. O que sobra é filtrado com polars, ainda na leitura.
- **Deletion vectors:** as linhas apagadas saem pela posição.
- **Tipos:** os do Delta viram os do programa; struct, array e map viram texto em JSON, e a nota diz quais.
"""

from __future__ import annotations

import io
import json
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from prodata.connectors.delta_dv import deleted_rows
from prodata.connectors.delta_log import Column, DeltaFile, DeltaFiles, Snapshot

BLOCK = 2**20
WHOLE_FILE = 8 * 2**20  # até aqui, o arquivo vem num pedido só
WORKERS = 8
OPS = ("==", "!=", "<", "<=", ">", ">=", "in", "is_null", "not_null")


@dataclass
class Condition:
    """Uma condição simples sobre uma coluna; várias são ligadas por E."""

    column: str
    op: str
    value: Any = None


@dataclass
class ReadInfo:
    arquivos: int = 0
    lidos: int = 0
    pulados: int = 0
    grupos_pulados: int = 0
    bytes_lidos: int = 0
    convertidas: list[str] = field(default_factory=list)

    def add_bytes(self, n: int) -> None:
        with _LOCK:
            self.bytes_lidos += n


_LOCK = threading.Lock()


class RangeFile(io.RawIOBase):
    """Arquivo só de leitura sobre ``read(início, fim)``, com blocos de 1 MB guardados enquanto ele existe."""

    def __init__(self, read: Callable[[int, int], bytes], size: int, info: ReadInfo | None = None) -> None:
        super().__init__()
        self._read, self._size, self._pos, self._info = read, size, 0, info
        self._blocks: dict[int, bytes] = {}
        if size <= WHOLE_FILE:
            data = read(0, size) if size else b""
            self._count(len(data))
            for i in range(0, size, BLOCK):
                self._blocks[i // BLOCK] = data[i : i + BLOCK]

    def _count(self, n: int) -> None:
        if self._info is not None:
            self._info.add_bytes(n)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self._pos, 2: self._size}[whence]
        self._pos = max(0, base + offset)
        return self._pos

    def size(self) -> int:
        return self._size

    def _block(self, n: int) -> bytes:
        if n not in self._blocks:
            start = n * BLOCK
            data = self._read(start, min(start + BLOCK, self._size))
            self._count(len(data))
            self._blocks[n] = data
        return self._blocks[n]

    def read(self, n: int = -1) -> bytes:
        end = self._size if n is None or n < 0 else min(self._size, self._pos + n)
        out = bytearray()
        while self._pos < end:
            block = self._block(self._pos // BLOCK)
            inner = self._pos % BLOCK
            take = block[inner : inner + (end - self._pos)]
            if not take:
                break
            out += take
            self._pos += len(take)
        return bytes(out)

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


# ---------------------------------------------------------------------- valores para comparar


def _typed(value: Any, column: Column) -> Any:
    """O valor (da condição, das estatísticas ou da partição) no tipo do Python da coluna; ``None`` se não der."""
    if value is None:
        return None
    kind = column.type if isinstance(column.type, str) else ""
    try:
        if kind == "date":
            return (
                value
                if isinstance(value, date) and not isinstance(value, datetime)
                else date.fromisoformat(str(value)[:10])
            )
        if kind in ("timestamp", "timestamp_ntz"):
            if isinstance(value, datetime):
                moment = value
            else:
                moment = datetime.fromisoformat(str(value).replace(" ", "T"))
            if kind == "timestamp":
                return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
            return moment.replace(tzinfo=None)
        if kind.startswith("decimal"):
            return Decimal(str(value))
        if kind in ("long", "integer", "short", "byte"):
            return int(value)
        if kind in ("float", "double"):
            return float(value)
        if kind == "boolean":
            return value if isinstance(value, bool) else str(value).lower() == "true"
        if kind == "string":
            return str(value)
    except ValueError, TypeError, InvalidOperation:
        return None
    return None


def _may_match(cond: Condition, low: Any, high: Any, nulls: int | None, count: int | None) -> bool:
    """Pode haver linha que passe, dadas as estatísticas? Na dúvida, sim."""
    if cond.op == "is_null":
        return nulls is None or nulls > 0
    if cond.op == "not_null":
        return nulls is None or count is None or nulls < count
    if count is not None and nulls is not None and count > 0 and nulls == count:
        return False  # só nulos: nenhuma comparação passa
    if low is None or high is None:
        return True
    try:
        if cond.op == "==":
            return bool(low <= cond.value <= high)
        if cond.op == "!=":
            return not (low == high == cond.value)
        if cond.op == "<":
            return bool(low < cond.value)
        if cond.op == "<=":
            return bool(low <= cond.value)
        if cond.op == ">":
            return bool(high > cond.value)
        if cond.op == ">=":
            return bool(high >= cond.value)
        if cond.op == "in":
            return any(low <= v <= high for v in cond.value if v is not None)
    except TypeError:
        return True
    return True


def _expr(cond: Condition) -> pl.Expr:
    col = pl.col(cond.column)
    if cond.op == "is_null":
        return col.is_null()
    if cond.op == "not_null":
        return col.is_not_null()
    if cond.op == "in":
        return col.is_in(list(cond.value))
    return {
        "==": col == cond.value,
        "!=": col != cond.value,
        "<": col < cond.value,
        "<=": col <= cond.value,
        ">": col > cond.value,
        ">=": col >= cond.value,
    }[cond.op]


# ---------------------------------------------------------------------- escolher arquivos e grupos de linhas


def _normalized(snap: Snapshot, conditions: list[Condition]) -> list[Condition]:
    by_name = {c.name: c for c in snap.columns}
    out = []
    for cond in conditions:
        column = by_name.get(cond.column)
        if column is None or cond.op not in OPS or column.as_text:
            continue
        if cond.op == "in":
            out.append(Condition(cond.column, "in", [_typed(v, column) for v in cond.value]))
        elif cond.op in ("is_null", "not_null"):
            out.append(Condition(cond.column, cond.op))
        else:
            value = _typed(cond.value, column)
            if value is not None:
                out.append(Condition(cond.column, cond.op, value))
    return out


def _file_may_match(snap: Snapshot, f: DeltaFile, conditions: list[Condition]) -> bool:
    by_name = {c.name: c for c in snap.columns}
    stats = f.stats or {}
    count = stats.get("numRecords")
    for cond in conditions:
        column = by_name[cond.column]
        if cond.column in snap.partition_columns:
            value = _typed(f.partition.get(cond.column), column)
            if not _may_match(cond, value, value, 1 if value is None else 0, 1):
                return False
            continue
        low = _typed((stats.get("minValues") or {}).get(column.physical), column)
        high = _typed((stats.get("maxValues") or {}).get(column.physical), column)
        null_count = (stats.get("nullCount") or {}).get(column.physical)
        if not _may_match(cond, low, high, null_count if isinstance(null_count, int) else None, count):
            return False
    return True


def _row_groups(meta: Any, snap: Snapshot, conditions: list[Condition]) -> list[int]:
    by_name = {c.name: c for c in snap.columns}
    names = [meta.schema.column(i).path for i in range(meta.num_columns)]
    keep = []
    for g in range(meta.num_row_groups):
        group = meta.row_group(g)
        ok = True
        for cond in conditions:
            column = by_name[cond.column]
            if column.physical not in names:
                continue
            stats = group.column(names.index(column.physical)).statistics
            if stats is None or not stats.has_min_max:
                continue
            low, high = _typed(stats.min, column), _typed(stats.max, column)
            if not _may_match(
                cond, low, high, stats.null_count if stats.has_null_count else None, group.num_rows
            ):
                ok = False
                break
        if ok:
            keep.append(g)
    return keep


# ---------------------------------------------------------------------- ler


def _as_polars(
    table: pa.Table, snap: Snapshot, wanted: list[Column], f: DeltaFile, info: ReadInfo
) -> pl.DataFrame:
    cols: dict[str, pl.Series] = {}
    height = table.num_rows
    for column in wanted:
        if column.name in snap.partition_columns:
            value = _typed(f.partition.get(column.name), column)
            cols[column.name] = pl.Series(column.name, [value] * height).cast(column.dtype, strict=False)
        elif column.physical not in table.column_names:  # coluna nova: os arquivos antigos não têm
            cols[column.name] = pl.Series(
                column.name, [None] * height, dtype=pl.String() if column.as_text else column.dtype
            )
        elif column.as_text:
            values = table.column(column.physical).to_pylist()
            cols[column.name] = pl.Series(
                column.name,
                [None if v is None else json.dumps(v, ensure_ascii=False, default=str) for v in values],
            )
            if column.name not in info.convertidas:
                info.convertidas.append(column.name)
        else:
            series = pl.Series(column.name, table.column(column.physical))
            cols[column.name] = series.cast(column.dtype, strict=False)
    return pl.DataFrame(cols, height=height) if cols else pl.DataFrame(height=height)


def _read_file(
    files: DeltaFiles,
    snap: Snapshot,
    f: DeltaFile,
    wanted: list[Column],
    conditions: list[Condition],
    info: ReadInfo,
) -> pl.DataFrame:
    source = RangeFile(lambda a, b: files.read(f.path, a, b), f.size, info)
    parquet = pq.ParquetFile(source)
    groups = _row_groups(parquet.metadata, snap, conditions)
    with _LOCK:
        info.grupos_pulados += parquet.metadata.num_row_groups - len(groups)
    physical = [c.physical for c in wanted if c.name not in snap.partition_columns]
    present = set(parquet.schema_arrow.names)
    to_read = [p for p in physical if p in present]
    if groups:
        table = parquet.read_row_groups(groups, columns=to_read)
    else:
        table = parquet.schema_arrow.empty_table().select(to_read)
    if f.dv and table.num_rows:
        deleted = deleted_rows(f.dv, files.read)
        starts = np.cumsum(
            [0] + [parquet.metadata.row_group(g).num_rows for g in range(parquet.metadata.num_row_groups)]
        )
        positions = (
            np.concatenate([np.arange(starts[g], starts[g + 1], dtype=np.int64) for g in groups])
            if groups
            else np.empty(0, dtype=np.int64)
        )
        mask = ~np.isin(positions, deleted)
        table = table.filter(pc.cast(pa.array(mask), pa.bool_()))
    frame = _as_polars(table, snap, wanted, f, info)
    for cond in conditions:
        frame = frame.filter(_expr(cond))
    return frame


def read(
    files: DeltaFiles,
    snap: Snapshot,
    columns: list[str] | None = None,
    conditions: list[Condition] | None = None,
    limit: int | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> tuple[pl.DataFrame, ReadInfo]:
    """A tabela, só com ``columns`` (todas, se ``None``) e só as linhas que passam em ``conditions``."""
    info = ReadInfo(arquivos=len(snap.files))
    conds = _normalized(snap, conditions or [])
    filter_cols = {c.column for c in conds}
    names = [c.name for c in snap.columns]
    asked = names if columns is None else [n for n in names if n in set(columns)]
    wanted = [c for c in snap.columns if c.name in set(asked) | filter_cols]
    chosen = [f for f in snap.files if _file_may_match(snap, f, conds)]
    info.pulados = len(snap.files) - len(chosen)
    empty = pl.DataFrame({c.name: pl.Series([], dtype=pl.String() if c.as_text else c.dtype) for c in wanted})
    frames: list[pl.DataFrame] = []
    if limit is not None:  # prévia: um arquivo de cada vez, até ter linhas bastantes
        got = 0
        for i, f in enumerate(chosen):
            frame = _read_file(files, snap, f, wanted, conds, info)
            frames.append(frame)
            info.lidos += 1
            got += frame.height
            if progress:
                progress(i + 1, len(chosen))
            if got >= limit:
                break
    else:
        done = 0

        def one(f: DeltaFile) -> pl.DataFrame:
            nonlocal done
            frame = _read_file(files, snap, f, wanted, conds, info)
            with _LOCK:
                done += 1
                if progress:
                    progress(done, len(chosen))
            return frame

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            frames = list(pool.map(one, chosen))
        info.lidos = len(chosen)
    out = pl.concat([empty, *frames], how="vertical_relaxed") if frames else empty
    out = out.select(asked)
    return (out.head(limit) if limit is not None else out), info
