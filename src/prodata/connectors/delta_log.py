"""Log de uma tabela Delta Lake (spec 064, seção D do plano): quais arquivos Parquet formam a tabela agora.

Lê ``_delta_log``: o último checkpoint em Parquet (inteiro ou em partes, achado pelo ``_last_checkpoint`` ou pela
listagem) e os commits JSON depois dele. Aplica ``add``/``remove``, ``metaData`` e ``protocol``. Não sabe de onde vêm os
bytes: ``DeltaFiles`` é o OneLake na vida real e uma pasta nos testes.

Recursos do leitor aceitos: deletion vectors, column mapping (nome e id) e ``timestampNtz``. Tabela com outro recurso
levanta ``DeltaUnsupportedError`` com o motivo, e a fonte vai pelo SQL endpoint (RF-6422).
"""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import unquote

import polars as pl
import pyarrow.parquet as pq

from prodata.errors import ProdataError

SUPPORTED_FEATURES = frozenset({"deletionVectors", "columnMapping", "timestampNtz"})
_COMMIT = re.compile(r"^(\d{20})\.json$")
_CHECKPOINT = re.compile(r"^(\d{20})\.checkpoint\.parquet$")
_CHECKPOINT_PART = re.compile(r"^(\d{20})\.checkpoint\.(\d{10})\.(\d{10})\.parquet$")
_DECIMAL = re.compile(r"^decimal\((\d+),\s*(\d+)\)$")
SIMPLE_TYPES: dict[str, pl.DataType] = {
    "string": pl.String(),
    "long": pl.Int64(),
    "integer": pl.Int32(),
    "short": pl.Int16(),
    "byte": pl.Int8(),
    "float": pl.Float32(),
    "double": pl.Float64(),
    "boolean": pl.Boolean(),
    "binary": pl.Binary(),
    "date": pl.Date(),
    "timestamp": pl.Datetime("us", "UTC"),
    "timestamp_ntz": pl.Datetime("us"),
}


class DeltaUnsupportedError(ProdataError):
    """A tabela usa algo do Delta que o programa não lê; ``reason`` vai para a nota da caixa."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Esta tabela usa {reason}, que a leitura direta do OneLake não entende.")
        self.reason = reason


class DeltaFiles(Protocol):
    """Os arquivos de uma tabela, com caminhos relativos à pasta dela."""

    def list(self, directory: str) -> list[dict[str, Any]]: ...  # {"nome", "tamanho", "pasta", "modificado"}
    def read(self, path: str, start: int | None = None, end: int | None = None) -> bytes: ...


@dataclass
class Column:
    name: str
    physical: str
    type: Any  # o tipo como vem no esquema do Delta (texto ou dicionário)
    nullable: bool = True

    @property
    def dtype(self) -> pl.DataType:
        return polars_type(self.type)

    @property
    def as_text(self) -> bool:
        """Tipo sem equivalente no programa (struct, array, map): vira texto em JSON (RF-6427)."""
        return not isinstance(self.type, str) or (
            self.type not in SIMPLE_TYPES and not _DECIMAL.match(self.type)
        )


@dataclass
class DeltaFile:
    path: str
    size: int
    partition: dict[str, str | None] = field(default_factory=dict)  # pelo nome lógico da coluna
    stats: dict[str, Any] | None = None
    dv: dict[str, Any] | None = None

    @property
    def rows(self) -> int | None:
        return None if self.stats is None else self.stats.get("numRecords")


@dataclass
class Snapshot:
    version: int
    timestamp_ms: int | None
    columns: list[Column]
    partition_columns: list[str]
    files: list[DeltaFile]
    mapping: str = "none"

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def rows(self) -> int | None:
        counts = [f.rows for f in self.files]
        if any(c is None for c in counts):
            return None
        return sum(c for c in counts if c is not None) - sum(
            int(f.dv.get("cardinality") or 0) for f in self.files if f.dv
        )

    @property
    def schema(self) -> dict[str, pl.DataType]:
        return {c.name: (pl.String() if c.as_text else c.dtype) for c in self.columns}


def polars_type(kind: Any) -> pl.DataType:
    if isinstance(kind, str):
        if kind in SIMPLE_TYPES:
            return SIMPLE_TYPES[kind]
        if m := _DECIMAL.match(kind):
            return pl.Decimal(int(m.group(1)), int(m.group(2)))
    return pl.String()


def _protocol(proto: dict[str, Any]) -> None:
    reader = int(proto.get("minReaderVersion") or 1)
    if reader > 3:
        raise DeltaUnsupportedError(f"a versão {reader} do leitor do Delta")
    if reader == 3:
        missing = sorted(set(proto.get("readerFeatures") or []) - SUPPORTED_FEATURES)
        if missing:
            raise DeltaUnsupportedError(f"o recurso do Delta {', '.join(missing)}")


def _columns(meta: dict[str, Any]) -> tuple[list[Column], str]:
    schema = json.loads(meta.get("schemaString") or '{"fields": []}')
    mode = str(_map(meta.get("configuration")).get("delta.columnMapping.mode") or "none")
    out = []
    for f in schema.get("fields") or []:
        physical = (
            (f.get("metadata") or {}).get("delta.columnMapping.physicalName") if mode != "none" else None
        )
        out.append(Column(f["name"], physical or f["name"], f.get("type"), bool(f.get("nullable", True))))
    return out, mode


def _rows_of(table: Any, name: str) -> list[dict[str, Any]]:
    if name not in table.column_names:
        return []
    return [r for r in table.column(name).to_pylist() if r is not None]


def _map(value: Any) -> dict[str, Any]:
    """``partitionValues`` vem como dicionário do JSON e como lista de pares do Parquet."""
    if isinstance(value, dict):
        return value
    return dict(value or [])


def _key(add: dict[str, Any]) -> tuple[str, str]:
    dv = add.get("deletionVector") or {}
    unique = f"{dv.get('storageType', '')}{dv.get('pathOrInlineDv', '')}@{dv.get('offset', '')}" if dv else ""
    return unquote(str(add["path"])), unique


class _State:
    def __init__(self) -> None:
        self.files: dict[tuple[str, str], dict[str, Any]] = {}
        self.meta: dict[str, Any] | None = None
        self.protocol: dict[str, Any] | None = None
        self.timestamp_ms: int | None = None

    def apply(self, action: dict[str, Any]) -> None:
        if add := action.get("add"):
            path = unquote(str(add["path"]))
            for key in [k for k in self.files if k[0] == path]:  # o mesmo arquivo com outro deletion vector
                del self.files[key]
            self.files[_key(add)] = add
        elif remove := action.get("remove"):
            self.files.pop(_key(remove), None)
        elif meta := action.get("metaData"):
            self.meta = meta
        elif proto := action.get("protocol"):
            self.protocol = proto
        elif info := action.get("commitInfo"):
            self.timestamp_ms = info.get("timestamp") or self.timestamp_ms


def _checkpoint(files: DeltaFiles, names: list[str]) -> tuple[int, list[str]]:
    """A versão do último checkpoint e os arquivos dele (um ou vários)."""
    single = {int(m.group(1)): [n] for n in names if (m := _CHECKPOINT.match(n))}
    parts: dict[int, list[str]] = {}
    totals: dict[int, int] = {}
    for n in names:
        if m := _CHECKPOINT_PART.match(n):
            parts.setdefault(int(m.group(1)), []).append(n)
            totals[int(m.group(1))] = int(m.group(3))
    complete = {
        v: sorted(p) for v, p in parts.items() if len(p) == totals[v]
    }  # checkpoint em partes, todas lá
    found = {**complete, **single}
    if "_last_checkpoint" in names:
        try:
            hint = json.loads(files.read("_delta_log/_last_checkpoint"))
        except ValueError:
            hint = {}
        if int(hint.get("version", -1)) in found:
            version = int(hint["version"])
            return version, found[version]
    if not found:
        return -1, []
    version = max(found)
    return version, found[version]


def _modified_ms(listed: list[dict[str, Any]], name: str) -> int | None:

    for e in listed:
        if e.get("nome") == name and e.get("modificado"):
            try:
                return int(datetime.fromisoformat(str(e["modificado"])).timestamp() * 1000)
            except ValueError:
                return None
    return None


def snapshot(files: DeltaFiles) -> Snapshot:
    listed = files.list("_delta_log")
    names = [str(e["nome"]) for e in listed if not e.get("pasta")]
    if not names:
        raise DeltaUnsupportedError("uma pasta sem o log do Delta (_delta_log)")
    cp_version, cp_files = _checkpoint(files, names)
    state = _State()
    for name in cp_files:
        table = pq.read_table(io.BytesIO(files.read(f"_delta_log/{name}")))
        for col in ("protocol", "metaData", "add", "remove"):
            for row in _rows_of(table, col):
                if col in ("add", "remove") and row.get("path") is None:
                    continue
                if col == "remove":
                    continue  # remoções do checkpoint são lápides para o VACUUM: não mudam a tabela
                state.apply({col: row})
    commits = sorted(
        (int(m.group(1)), n) for n in names if (m := _COMMIT.match(n)) and int(m.group(1)) > cp_version
    )
    expected = cp_version + 1
    for version, name in commits:
        if version != expected:
            raise DeltaUnsupportedError(f"um log do Delta com commits faltando (falta a versão {expected})")
        for line in files.read(f"_delta_log/{name}").decode("utf-8").splitlines():
            if line.strip():
                state.apply(json.loads(line))
        expected += 1
    version = expected - 1
    if version < 0 or state.meta is None or state.protocol is None:
        raise DeltaUnsupportedError("um log do Delta incompleto")
    _protocol(state.protocol)
    if state.timestamp_ms is None:  # sem commit depois do checkpoint: a data do arquivo do checkpoint
        state.timestamp_ms = _modified_ms(listed, cp_files[-1] if cp_files else "")
    columns, mode = _columns(state.meta)
    by_physical = {c.physical: c.name for c in columns}
    partition_columns = list(state.meta.get("partitionColumns") or [])
    out = []
    for add in state.files.values():
        path = unquote(str(add["path"]))
        if "://" in path:
            raise DeltaUnsupportedError("arquivos fora da pasta da tabela")
        stats = add.get("stats")
        values = _map(add.get("partitionValues"))
        out.append(
            DeltaFile(
                path=path,
                size=int(add.get("size") or 0),
                partition={by_physical.get(k, k): v for k, v in values.items()},
                stats=json.loads(stats) if isinstance(stats, str) and stats else None,
                dv=add.get("deletionVector") or None,
            )
        )
    out.sort(key=lambda f: f.path)
    return Snapshot(version, state.timestamp_ms, columns, partition_columns, out, mode)
