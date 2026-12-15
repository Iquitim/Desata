"""SQL endpoint do Fabric (spec 064, RF-6422, RF-6426, RF-6427; seção E do plano).

- Conecta com o **mssql-python** (traz o driver ODBC 18) e o token da conta em ``attrs_before`` (``1256``,
  ``SQL_COPT_SS_ACCESS_TOKEN``: UTF-16-LE com o tamanho na frente). Nada de usuário e senha. ``ApplicationIntent=
  ReadOnly`` e só ``SELECT``/``WITH`` (``sql.ensure_read_only``).
- As consultas que o programa monta saem em T-SQL: colunas pedidas, ``WHERE`` com o filtro levado, ``TOP`` na prévia
  e ``COUNT_BIG(*)`` na estimativa.
- O resultado vem em lotes Arrow.

Fora do executável, com o Fabric falso ligado (prints e testes), o "SQL endpoint" é o DuckDB rodando a mesma consulta
traduzida pelo ``sqlglot``, sobre as tabelas Delta do item lidas pelo leitor do programa.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, Field

from prodata.connectors import db_session, sql_guard
from prodata.connectors.delta_read import Condition
from prodata.connectors.fabric import MESSAGES, FabricError, _test_base
from prodata.connectors.models import DEFAULT_TIMEOUT_S
from prodata.connectors.sql import _TIMEOUT_WORDS, PREVIEW_TIMEOUT_SECONDS, LimitError, ensure_read_only
from prodata.errors import InvalidInputError

ACCESS_TOKEN = 1256  # SQL_COPT_SS_ACCESS_TOKEN
BATCH = 50_000
LOGIN_TIMEOUT_S = 30
# Tipos do SQL Server sem equivalente no programa: chegam como texto (RF-6427).
_TEXT_TYPES = {pl.Object, pl.Null}


@dataclass
class SqlTarget:
    servidor: str
    banco: str  # o nome do item (Lakehouse ou Warehouse)
    workspace: str = ""
    item: str = ""  # ID do item: o modo de teste lê as tabelas por ele


class FabricLimits(BaseModel):
    """Os limites de segurança do SQL endpoint do Fabric (spec 070, RF-7042): os mesmos das conexões de banco."""

    timeout_seconds: int = Field(DEFAULT_TIMEOUT_S, ge=0, le=86_400)
    max_rows: int = Field(0, ge=0)
    require_filter: bool = False
    max_parallel: int = Field(2, ge=1, le=8)


class SqlRunner(Protocol):
    def batches(
        self, target: SqlTarget, query: str, token: str, seconds: int = 0
    ) -> Iterator[pa.RecordBatch]: ...


def token_struct(token: str) -> bytes:
    raw = token.encode("utf-16-le")
    return struct.pack("<I", len(raw)) + raw


def classify_sql(message: str) -> str:
    low = message.lower()
    if "capacity" in low and ("pause" in low or "not active" in low or "inactive" in low):
        return "capacidade"
    if "invalid object name" in low:
        return "sincronizando"
    if (
        "login failed" in low
        or "token is expired" in low
        or "token is invalid" in low
        or "token expired" in low
    ):
        return "login"
    if "permission was denied" in low or "not have permission" in low:
        return "permissao"
    if "tcp provider" in low or "timeout" in low or "tempo limite" in low or "network" in low:
        return "rede"
    return "outro"


SQL_MESSAGES = {
    **MESSAGES,
    "sincronizando": (
        "O SQL endpoint ainda não mostra esta tabela. Ele leva alguns minutos para acompanhar uma tabela nova ou "
        "mudada no Lakehouse: tente de novo daqui a pouco, ou leia pelo OneLake."
    ),
}


class MssqlRunner:
    """O SQL endpoint de verdade, pelo mssql-python."""

    def batches(
        self, target: SqlTarget, query: str, token: str, seconds: int = 0
    ) -> Iterator[pa.RecordBatch]:
        import mssql_python

        conn_str = (
            f"Server=tcp:{target.servidor},1433;Database={target.banco};Encrypt=yes;TrustServerCertificate=no;"
            "ApplicationIntent=ReadOnly"
        )
        conn = mssql_python.connect(
            conn_str, attrs_before={ACCESS_TOKEN: token_struct(token)}, timeout=LOGIN_TIMEOUT_S
        )
        try:
            if seconds:
                conn.timeout = int(seconds)  # o SQL endpoint encerra a consulta (RF-7042)
            cursor = conn.cursor()
            with db_session.cancellable(_name(target), cursor.cancel):  # Parar cancela no Fabric (RF-7043)
                cursor.execute(query)
                yield from cursor.arrow_reader(BATCH)
        finally:
            conn.close()


class LakeRunner:
    """O SQL endpoint do Fabric falso: a consulta em T-SQL traduzida para o DuckDB, sobre as tabelas Delta do item."""

    def __init__(self, tables: Callable[[SqlTarget], dict[tuple[str, str], pl.DataFrame]]) -> None:
        self._tables = tables
        self.queries: list[str] = []

    def batches(
        self, target: SqlTarget, query: str, token: str, seconds: int = 0
    ) -> Iterator[pa.RecordBatch]:
        import duckdb
        import sqlglot

        self.queries.append(query)
        con = duckdb.connect()
        try:
            for (schema, name), frame in self._tables(target).items():
                con.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
                data = frame.to_arrow()  # noqa: F841 - o DuckDB acha a variável pelo nome
                con.execute(f'CREATE TABLE "{schema}"."{name}" AS SELECT * FROM data')
            duck = sqlglot.transpile(query, read="tsql", write="duckdb")[0]
            with db_session.cancellable(_name(target), con.interrupt):
                try:
                    table: pa.Table = con.sql(duck).to_arrow_table()
                except duckdb.CatalogException as exc:
                    raise RuntimeError(f"Invalid object name: {exc}") from None
            yield from table.to_batches(BATCH)
        finally:
            con.close()


_runner: SqlRunner | None = None  # trocado nos testes


def runner() -> SqlRunner:
    if _runner is not None:
        return _runner
    if _test_base():
        return LakeRunner(_lake_tables)
    return MssqlRunner()


def _lake_tables(target: SqlTarget) -> dict[tuple[str, str], pl.DataFrame]:
    """As tabelas Delta do item no Fabric falso, para o modo de teste."""
    from prodata.connectors.delta_log import snapshot
    from prodata.connectors.delta_read import read
    from prodata.connectors.fabric import FabricClient, TableFiles

    out: dict[tuple[str, str], pl.DataFrame] = {}
    with FabricClient(lambda _r: _test_token()) as client:
        for entry in client.list(target.workspace, target.item, "Tables"):
            if not entry["pasta"]:
                continue
            inner = client.list(target.workspace, target.item, entry["caminho"])
            if any(e["nome"] == "_delta_log" for e in inner):
                files = TableFiles(client, target.workspace, target.item, entry["caminho"])
                out[("dbo", entry["nome"])] = read(files, snapshot(files))[0]
                continue
            for sub in inner:  # Lakehouse com esquemas e Warehouse: Tables/<esquema>/<tabela>
                if sub["pasta"]:
                    files = TableFiles(client, target.workspace, target.item, sub["caminho"])
                    out[(entry["nome"], sub["nome"])] = read(files, snapshot(files))[0]
    return out


def _test_token() -> str:
    import httpx

    return str(httpx.get(f"{_test_base()}/teste/conta", timeout=10).json()["token"])


# ---------------------------------------------------------------------- consultas em T-SQL


def quote(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int | float | Decimal):
        return str(value)
    if isinstance(value, datetime):
        return f"CAST('{value.replace(tzinfo=None).isoformat(sep=' ')}' AS DATETIME2)"
    if isinstance(value, date):
        return f"CAST('{value.isoformat()}' AS DATE)"
    return "N'" + str(value).replace("'", "''") + "'"


def where(conditions: list[Condition]) -> str:
    parts = []
    for c in conditions:
        col = quote(c.column)
        if c.op == "is_null":
            parts.append(f"{col} IS NULL")
        elif c.op == "not_null":
            parts.append(f"{col} IS NOT NULL")
        elif c.op == "in":
            values = [v for v in c.value if v is not None]
            parts.append(f"{col} IN ({', '.join(literal(v) for v in values)})" if values else "1 = 0")
        else:
            op = "<>" if c.op == "!=" else "=" if c.op == "==" else c.op
            parts.append(f"{col} {op} {literal(c.value)}")
    return " AND ".join(parts)


def select(
    schema: str,
    table: str,
    columns: list[str] | None,
    conditions: list[Condition],
    top: int | None,
    extra: str = "",
) -> str:
    """A consulta em T-SQL. ``extra``: uma condição a mais, já em T-SQL (a expressão do Filter, spec 064)."""
    cols = ", ".join(quote(c) for c in columns) if columns else "*"
    head = f"SELECT TOP {int(top)} " if top else "SELECT "
    sql = f"{head}{cols} FROM {quote(schema)}.{quote(table)}"
    parts = ([where(conditions)] if conditions else []) + ([f"({extra})"] if extra else [])
    return f"{sql} WHERE {' AND '.join(parts)}" if parts else sql


# ---------------------------------------------------------------------- ler


def _fail(exc: Exception) -> FabricError:
    text = str(exc)
    kind = classify_sql(text)
    message = SQL_MESSAGES.get(kind) or "O SQL endpoint do Fabric recusou a consulta."
    return FabricError(message, kind, re.sub(r"(?i)(token|bearer)\s*[:=]?\s*\S+", r"\1 ***", text)[:2000])


def _to_polars(table: pa.Table, notes: list[str]) -> pl.DataFrame:
    frame = pl.from_arrow(table)
    assert isinstance(frame, pl.DataFrame)
    for name, dtype in frame.schema.items():
        if type(dtype) in _TEXT_TYPES or isinstance(dtype, pl.Binary):
            frame = frame.with_columns(pl.col(name).cast(pl.String, strict=False))
            notes.append(name)
    return frame


def _name(target: SqlTarget) -> str:
    return f"Fabric {target.banco}".strip()


class FabricSql:
    """Toda consulta passa pela conferência de somente leitura, a escrita e a montada pelo programa (RF-7041), e
    pelos limites de segurança: tempo máximo, máximo de linhas, exigir filtro, fila e Parar (RF-7042, RF-7043)."""

    def __init__(
        self, token: Callable[[str], str], target: SqlTarget, limits: FabricLimits | None = None
    ) -> None:
        self._token = token
        self.target = target
        self.limits = limits or FabricLimits()

    def _checked(self, query: str, limit: int | None, meta: bool) -> str:
        sql = ensure_read_only(query, "fabric")
        heavy = (
            sql_guard.check(sql, "fabric").heavy if self.limits.require_filter and not (limit or meta) else []
        )
        if heavy:
            raise InvalidInputError(
                f"O Fabric exige filtro ou limite (Limites de segurança). {heavy[0].title} {heavy[0].fix}"
            )
        return sql

    def _seconds(self, preview: bool) -> int:
        seconds = self.limits.timeout_seconds
        if preview:
            return min(seconds or PREVIEW_TIMEOUT_SECONDS, PREVIEW_TIMEOUT_SECONDS)
        return seconds

    def _too_many(self) -> LimitError:
        n = f"{self.limits.max_rows:,}".replace(",", ".")
        return LimitError(
            f"{_name(self.target)}: a consulta passou do máximo de {n} linhas do Fabric, e a leitura parou ali. "
            "Filtre a consulta ou aumente o máximo em Limites de segurança."
        )

    def _batches(self, query: str, preview: bool = False, meta: bool = False) -> Iterator[pa.RecordBatch]:
        name, seconds = _name(self.target), self._seconds(preview)
        cap, rows = (0 if meta else self.limits.max_rows), 0
        key = f"fabric:{self.target.servidor}/{self.target.banco}"
        try:
            with db_session.slot(key, name, self.limits.max_parallel):
                for batch in runner().batches(self.target, query, self._token("sql"), seconds):
                    rows += batch.num_rows
                    if cap and rows > cap:
                        raise self._too_many()
                    yield batch
        except FabricError, LimitError, db_session.StoppedError:
            raise
        except (
            Exception
        ) as exc:  # o driver tem muitos tipos de erro; a mensagem diz qual dos casos do RF-6441
            if seconds and any(w in str(exc).lower() for w in _TIMEOUT_WORDS):
                raise LimitError(
                    f"{name}: a consulta passou do tempo máximo de {seconds} s e o Fabric a encerrou. "
                    "Filtre a consulta ou aumente o tempo em Limites de segurança."
                ) from None
            raise _fail(exc) from None

    def frame(
        self,
        query: str,
        limit: int | None = None,
        written: bool = False,
        preview: bool = False,
        meta: bool = False,
    ) -> tuple[pl.DataFrame, list[str]]:
        """O resultado na memória. ``written``: consulta escrita pela pessoa (ganha o ``TOP`` por fora);
        ``meta``: consulta do próprio programa sobre o catálogo ou a contagem, fora do máximo de linhas."""
        sql = self._checked(query, limit, meta)
        if written and limit:
            sql = f"SELECT TOP {int(limit)} * FROM ({sql}) AS consulta"
        batches = list(self._batches(sql, preview, meta))
        notes: list[str] = []
        if not batches:
            return pl.DataFrame(), notes
        return _to_polars(pa.Table.from_batches(batches), notes), notes

    def to_file(self, query: str, path: Path, written: bool = False) -> tuple[int, list[str]]:
        """O resultado gravado em Parquet, lote a lote (grande volume). Devolve as linhas e as colunas convertidas."""
        sql = self._checked(query, None, False)  # escrita ou montada: a mesma conferência (RF-7041)
        writer: pq.ParquetWriter | None = None
        rows, notes = 0, list[str]()
        try:
            for batch in self._batches(sql):
                part = _to_polars(pa.Table.from_batches([batch]), notes if writer is None else []).to_arrow()
                if writer is None:
                    writer = pq.ParquetWriter(path, part.schema)
                writer.write_table(part.cast(writer.schema))
                rows += batch.num_rows
        finally:
            if writer is not None:
                writer.close()
        return rows, notes

    def count(self, schema: str, table: str, conditions: list[Condition]) -> int:
        sql = f"SELECT COUNT_BIG(*) AS n FROM {quote(schema)}.{quote(table)}"
        if conditions:
            sql += f" WHERE {where(conditions)}"
        frame, _ = self.frame(sql, meta=True)
        return int(frame.item()) if frame.height else 0

    def tables(self) -> list[dict[str, str]]:
        frame, _ = self.frame(
            "SELECT TABLE_SCHEMA AS esquema, TABLE_NAME AS nome FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_TYPE IN ('BASE TABLE', 'VIEW') ORDER BY TABLE_SCHEMA, TABLE_NAME",
            meta=True,
        )
        return [
            {"esquema": str(r["esquema"]), "nome": str(r["nome"])}
            for r in frame.iter_rows(named=True)
            if str(r["esquema"]) not in ("sys", "INFORMATION_SCHEMA", "queryinsights")
        ]
