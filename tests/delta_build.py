"""Monta tabelas Delta Lake de verdade para os testes do leitor e para o Fabric falso (spec 064, RF-6451).

Grava os Parquet e o ``_delta_log`` como o Spark do Fabric grava: um commit por lote, estatísticas no ``add``,
partições, column mapping por nome, deletion vectors (em arquivo ou embutidos) e checkpoint em Parquet.
"""

from __future__ import annotations

import json
import struct
import uuid
import zlib
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

from prodata.connectors.delta_dv import serialize, z85_encode

T0 = 1_765_000_000_000  # 06/12/2025, em milissegundos


def delta_type(dtype: pl.DataType) -> Any:
    if isinstance(dtype, pl.Decimal):
        return f"decimal({dtype.precision},{dtype.scale})"
    if isinstance(dtype, pl.Datetime):
        return "timestamp" if dtype.time_zone else "timestamp_ntz"
    if isinstance(dtype, pl.Struct):
        return {
            "type": "struct",
            "fields": [
                {"name": f.name, "type": delta_type(f.dtype), "nullable": True, "metadata": {}}
                for f in dtype.fields
            ],
        }
    if isinstance(dtype, pl.List):
        return {"type": "array", "elementType": delta_type(dtype.inner), "containsNull": True}
    return {
        pl.String: "string",
        pl.Int64: "long",
        pl.Int32: "integer",
        pl.Int16: "short",
        pl.Int8: "byte",
        pl.Float32: "float",
        pl.Float64: "double",
        pl.Boolean: "boolean",
        pl.Date: "date",
        pl.Binary: "binary",
    }[type(dtype)]


def _stat(value: Any) -> Any:
    if isinstance(value, datetime):
        moment = value if value.tzinfo is None else value.astimezone(UTC)
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _part_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class DeltaTable:
    """Uma tabela em construção. ``mapping``: column mapping por nome (nomes físicos ``col-…``)."""

    def __init__(
        self,
        folder: Path,
        schema: dict[str, pl.DataType],
        partition_by: list[str] | None = None,
        mapping: bool = False,
        features: list[str] | None = None,
    ) -> None:
        self.folder = folder
        self.log = folder / "_delta_log"
        self.log.mkdir(parents=True, exist_ok=True)
        self.schema = dict(schema)
        self.partition_by = list(partition_by or [])
        self.mapping = mapping
        self.physical = {n: (f"col-{uuid.uuid4()}" if mapping else n) for n in schema}
        self.version = -1
        self.adds: list[dict[str, Any]] = []  # os arquivos ativos, na ordem em que entraram
        self.features = list(features or ([] if not mapping else ["columnMapping"]))
        self.protocol = {
            "minReaderVersion": 3 if self.features else 1,
            "minWriterVersion": 7 if self.features else 2,
            **({"readerFeatures": self.features, "writerFeatures": self.features} if self.features else {}),
        }
        self._commit([{"protocol": self.protocol}, {"metaData": self._meta()}])

    def _meta(self) -> dict[str, Any]:
        fields = []
        for name, dtype in self.schema.items():
            metadata = (
                {
                    "delta.columnMapping.physicalName": self.physical[name],
                    "delta.columnMapping.id": len(fields) + 1,
                }
                if self.mapping
                else {}
            )
            fields.append({"name": name, "type": delta_type(dtype), "nullable": True, "metadata": metadata})
        config = {"delta.columnMapping.mode": "name"} if self.mapping else {}
        if "deletionVectors" in self.features:
            config["delta.enableDeletionVectors"] = "true"
        return {
            "id": "tabela-teste",
            "format": {"provider": "parquet", "options": {}},
            "schemaString": json.dumps({"type": "struct", "fields": fields}),
            "partitionColumns": self.partition_by,
            "configuration": config,
            "createdTime": T0,
        }

    def _commit(self, actions: list[dict[str, Any]]) -> int:
        self.version += 1
        info = {"commitInfo": {"timestamp": T0 + self.version * 60_000, "operation": "WRITE"}}
        lines = [json.dumps(a) for a in [*actions, info]]
        (self.log / f"{self.version:020d}.json").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.version

    def add_column(self, name: str, dtype: pl.DataType) -> None:
        """Evolução do esquema: a coluna nova não existe nos arquivos antigos."""
        self.schema[name] = dtype
        self.physical[name] = f"col-{uuid.uuid4()}" if self.mapping else name
        self._commit([{"metaData": self._meta()}])

    def write(self, frame: pl.DataFrame, row_group_size: int | None = None) -> int:
        """Um commit com o lote (um arquivo por partição)."""
        groups = frame.partition_by(self.partition_by, as_dict=True) if self.partition_by else {(): frame}
        actions = []
        for key, part in groups.items():
            values = dict(zip(self.partition_by, key, strict=True))
            data = part.drop(self.partition_by)
            prefix = "/".join(f"{self.physical[k]}={_part_value(v)}" for k, v in values.items())
            name = f"part-{len(self.adds):05d}-{uuid.uuid4()}.parquet"
            rel = f"{prefix}/{name}" if prefix else name
            path = self.folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(
                data.rename({c: self.physical[c] for c in data.columns}).to_arrow(),
                path,
                row_group_size=row_group_size,
            )
            stats = {
                "numRecords": data.height,
                "minValues": {
                    self.physical[c]: _stat(data[c].min())
                    for c in data.columns
                    if not isinstance(data[c].dtype, pl.Struct | pl.List | pl.Binary)
                },
                "maxValues": {
                    self.physical[c]: _stat(data[c].max())
                    for c in data.columns
                    if not isinstance(data[c].dtype, pl.Struct | pl.List | pl.Binary)
                },
                "nullCount": {self.physical[c]: data[c].null_count() for c in data.columns},
            }
            add = {
                "path": rel.replace(" ", "%20"),
                "partitionValues": {self.physical[k]: _part_value(v) for k, v in values.items()},
                "size": path.stat().st_size,
                "modificationTime": T0,
                "dataChange": True,
                "stats": json.dumps(stats),
            }
            self.adds.append(add)
            actions.append({"add": add})
        return self._commit(actions)

    def delete(self, file_index: int, positions: list[int], inline: bool = False) -> int:
        """Apaga linhas de um arquivo por deletion vector (sem reescrever o Parquet)."""
        old = self.adds[file_index]
        blob = serialize(positions)
        if inline:
            padded = blob + b"\0" * (-len(blob) % 4)
            dv = {
                "storageType": "i",
                "pathOrInlineDv": z85_encode(padded),
                "sizeInBytes": len(blob),
                "cardinality": len(set(positions)),
            }
        else:
            ident = uuid.uuid4()
            file = self.folder / f"deletion_vector_{ident}.bin"
            file.write_bytes(
                b"\x01" + struct.pack(">I", len(blob)) + blob + struct.pack(">I", zlib.crc32(blob))
            )
            dv = {
                "storageType": "u",
                "pathOrInlineDv": z85_encode(ident.bytes),
                "offset": 1,
                "sizeInBytes": len(blob),
                "cardinality": len(set(positions)),
            }
        new = {**old, "deletionVector": dv}
        self.adds[file_index] = new
        return self._commit(
            [
                {
                    "remove": {
                        "path": old["path"],
                        "dataChange": True,
                        "deletionVector": old.get("deletionVector"),
                    }
                },
                {"add": new},
            ]
        )

    def remove(self, file_index: int) -> int:
        old = self.adds.pop(file_index)
        return self._commit([{"remove": {"path": old["path"], "dataChange": True}}])

    def checkpoint(self) -> None:
        """Checkpoint em Parquet da versão atual, como o Spark grava, e o ``_last_checkpoint``."""
        dv_type = pa.struct(
            [
                ("storageType", pa.string()),
                ("pathOrInlineDv", pa.string()),
                ("offset", pa.int32()),
                ("sizeInBytes", pa.int32()),
                ("cardinality", pa.int64()),
            ]
        )
        add_type = pa.struct(
            [
                ("path", pa.string()),
                ("partitionValues", pa.map_(pa.string(), pa.string())),
                ("size", pa.int64()),
                ("modificationTime", pa.int64()),
                ("dataChange", pa.bool_()),
                ("stats", pa.string()),
                ("deletionVector", dv_type),
            ]
        )
        meta_type = pa.struct(
            [
                ("id", pa.string()),
                ("format", pa.struct([("provider", pa.string())])),
                ("schemaString", pa.string()),
                ("partitionColumns", pa.list_(pa.string())),
                ("configuration", pa.map_(pa.string(), pa.string())),
                ("createdTime", pa.int64()),
            ]
        )
        proto_type = pa.struct(
            [
                ("minReaderVersion", pa.int32()),
                ("minWriterVersion", pa.int32()),
                ("readerFeatures", pa.list_(pa.string())),
                ("writerFeatures", pa.list_(pa.string())),
            ]
        )
        meta = self._meta()
        rows: list[dict[str, Any]] = [
            {
                "protocol": {**{"readerFeatures": None, "writerFeatures": None}, **self.protocol},
                "metaData": None,
                "add": None,
            },
            {
                "protocol": None,
                "metaData": {
                    **meta,
                    "format": {"provider": "parquet"},
                    "configuration": list(meta["configuration"].items()),
                },
                "add": None,
            },
        ]
        for add in self.adds:
            rows.append(
                {
                    "protocol": None,
                    "metaData": None,
                    "add": {
                        **add,
                        "partitionValues": list(add["partitionValues"].items()),
                        "deletionVector": add.get("deletionVector"),
                    },
                }
            )
        table = pa.Table.from_pylist(
            rows, schema=pa.schema([("protocol", proto_type), ("metaData", meta_type), ("add", add_type)])
        )
        pq.write_table(table, self.log / f"{self.version:020d}.checkpoint.parquet")
        (self.log / "_last_checkpoint").write_text(
            json.dumps({"version": self.version, "size": len(rows)}), encoding="utf-8"
        )


class LocalFiles:
    """``DeltaFiles`` sobre uma pasta: o que o OneLake serve, sem rede."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.reads: list[tuple[str, int | None, int | None]] = []

    def list(self, directory: str) -> list[dict[str, Any]]:
        base = self.folder / directory
        return [
            {
                "nome": f.name,
                "tamanho": f.stat().st_size,
                "pasta": f.is_dir(),
                "modificado": datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat(),
            }
            for f in sorted(base.iterdir())
        ]

    def read(self, path: str, start: int | None = None, end: int | None = None) -> bytes:
        self.reads.append((path, start, end))
        data = (self.folder / path).read_bytes()
        return data if start is None or end is None else data[start:end]
