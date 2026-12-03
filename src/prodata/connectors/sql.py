"""Leitura de bancos via connectorx (PostgreSQL e SQL Server) ou ODBC, sempre somente leitura."""

from __future__ import annotations

import logging
import re
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import polars as pl

from prodata.connectors import odbc
from prodata.connectors.models import Connection
from prodata.errors import InvalidInputError

_STRINGS = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|\[[^\]]*\]")
_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|UPSERT|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|EXEC|EXECUTE|CALL|"
    r"INTO|COPY|VACUUM|REINDEX|LOCK|SET|DECLARE|BACKUP|RESTORE|SHUTDOWN)\b",
    re.IGNORECASE,
)

log = logging.getLogger(__name__)
SYSTEM_SCHEMAS = ("pg_catalog", "information_schema", "sys", "INFORMATION_SCHEMA")


class DatabaseError(InvalidInputError):
    """Falha ao falar com o banco (mensagem já sem a senha)."""


def ensure_read_only(query: str) -> str:
    """Devolve a consulta normalizada ou lança ``InvalidInputError`` se não for leitura pura."""
    masked = _COMMENTS.sub(" ", _STRINGS.sub("''", query or ""))
    stripped = masked.strip().rstrip(";").strip()
    if not stripped:
        raise InvalidInputError("Escreva uma consulta SQL.")
    if ";" in stripped:
        raise InvalidInputError("Use uma única instrução SQL (sem ';' no meio).")
    if not re.match(r"(?is)^(SELECT|WITH)\b", stripped):
        raise InvalidInputError(
            "Somente consultas SELECT ou WITH são permitidas (conexões são somente leitura)."
        )
    if match := _FORBIDDEN.search(stripped):
        raise InvalidInputError(f"Comando não permitido em conexão somente leitura: {match.group(1).upper()}")
    return query.strip().rstrip(";").strip()


def build_uri(conn: Connection, password: str) -> str:
    auth = quote(conn.user, safe="") + (f":{quote(password, safe='')}" if password else "")
    base = f"{auth}@{conn.host}:{conn.effective_port}/{quote(conn.database, safe='')}"
    if conn.kind == "postgres":
        params: dict[str, Any] = {"sslmode": conn.ssl_mode, "connect_timeout": 10}
        return f"postgresql://{base}?{urlencode(params)}"
    params = {
        "encrypt": str(conn.encrypt).lower(),
        "trust_server_certificate": str(conn.trust_server_certificate).lower(),
    }
    return f"mssql://{base}?{urlencode(params)}"


def quote_table(conn: Connection, schema: str, table: str) -> str:
    if conn.kind == "mssql":
        return f"[{schema.replace(']', ']]')}].[{table.replace(']', ']]')}]"
    return '"{}"."{}"'.format(schema.replace('"', '""'), table.replace('"', '""'))


def limited(conn: Connection, query: str, limit: int | None) -> str:
    if not limit:
        return query
    if conn.kind == "mssql":
        return f"SELECT TOP {int(limit)} * FROM ({query}) AS _q"
    return f"SELECT * FROM ({query}) AS _q LIMIT {int(limit)}"


def _execute(uri: str, query: str, pre_execution: list[str] | None) -> pl.DataFrame:
    """Único ponto que toca o driver (substituído nos testes). Importado sob demanda: só quem
    usa bancos paga o custo de carregar o connectorx."""
    import connectorx

    table = connectorx.read_sql(uri, query, return_type="arrow", pre_execution_query=pre_execution)
    df = pl.from_arrow(table)
    if not isinstance(df, pl.DataFrame):
        raise TypeError("O driver não devolveu uma tabela.")
    return df


def _sanitize(message: str, password: str, uri: str) -> str:
    for secret in {password, quote(password, safe=""), uri} - {""}:
        message = message.replace(secret, "***")
    return re.sub(r"://[^@\s/]+@", "://***@", message).strip()


def ensure_reachable(conn: Connection, timeout: float = 5.0) -> None:
    """Checagem rápida de rede antes do driver: o pool do connectorx insiste por ~30 s
    antes de desistir de um servidor inacessível; aqui a resposta vem em segundos."""
    try:
        socket.create_connection((conn.host, conn.effective_port), timeout=timeout).close()
    except OSError as exc:
        reason = "tempo esgotado" if isinstance(exc, TimeoutError) else (exc.strerror or str(exc))
        raise DatabaseError(
            f"{conn.name}: servidor {conn.host}:{conn.effective_port} inacessível ({reason}). "
            "Confira host, porta, VPN e firewall."
        ) from exc


def read_sql(conn: Connection, password: str, query: str, limit: int | None = None) -> pl.DataFrame:
    if conn.kind == "odbc":
        checked = ensure_read_only(query)
        try:
            # Cada banco limita linhas de um jeito: aqui o limite é quantas linhas buscar do resultado.
            return odbc.read(conn, password, checked, limit)
        except InvalidInputError:
            raise
        except Exception as exc:  # o driver lança erros próprios, com a mensagem do banco
            raise DatabaseError(f"{conn.name}: {_sanitize(str(exc), password, '')}") from exc
    sql = limited(conn, ensure_read_only(query), limit)
    ensure_reachable(conn)
    uri = build_uri(conn, password)
    pre = ["SET default_transaction_read_only = on"] if conn.kind == "postgres" else None
    try:
        return _execute(uri, sql, pre)
    except Exception as exc:  # o driver lança RuntimeError/ValueError genéricos com a mensagem do banco
        raise DatabaseError(f"{conn.name}: {_sanitize(str(exc), password, uri)}") from exc


STREAM_BATCH_ROWS = 50_000


def _execute_stream(uri: str, query: str, pre_execution: list[str] | None) -> Any:
    """Como ``_execute``, mas o resultado chega em lotes (``RecordBatchReader``), sem montar a tabela inteira."""
    import connectorx

    return connectorx.read_sql(
        uri,
        query,
        return_type="arrow_stream",
        pre_execution_query=pre_execution,
        batch_size=STREAM_BATCH_ROWS,
    )


def read_sql_to_file(
    conn: Connection,
    password: str,
    query: str,
    target: Path,
    on_batch: Callable[[int], None] | None = None,
) -> bool:
    """Grande volume (spec 053, RF-5312): grava o resultado da consulta num Arrow, lote a lote, para o plano ler em
    partes; a memória fica no tamanho de um lote. Mesma consulta, mesmas travas de só leitura e mesmo driver de
    ``read_sql``. Devolve ``False`` quando a conexão não lê em lotes (ODBC): quem chama lê como no modo memória."""
    if conn.kind == "odbc":
        return False
    import pyarrow as pa

    sql = ensure_read_only(query)
    ensure_reachable(conn)
    uri = build_uri(conn, password)
    pre = ["SET default_transaction_read_only = on"] if conn.kind == "postgres" else None
    try:
        reader = _execute_stream(uri, sql, pre)
        written = 0
        with pa.ipc.new_file(str(target), reader.schema) as writer:
            for batch in reader:
                writer.write_batch(batch)
                written += batch.num_rows
                if on_batch is not None:
                    on_batch(written)  # o progresso (spec 053, RF-5331)
    except Exception as exc:  # o driver lança erros genéricos com a mensagem do banco
        raise DatabaseError(f"{conn.name}: {_sanitize(str(exc), password, uri)}") from exc
    return True


COUNT_TIMEOUT_MS = 5000


def count_rows(conn: Connection, password: str, query: str) -> int | None:
    """Quantas linhas a consulta devolve, para estimar a memória antes de ler (spec 053, RF-5301).

    Só no Postgres, onde ``statement_timeout`` encerra a contagem no servidor depois de 5 s. Nos outros bancos não há
    um limite de tempo seguro pelo driver (a contagem continuaria rodando no servidor), então fica sem estimativa.
    Qualquer falha também fica sem estimativa: estimar nunca impede de ler.
    """
    if conn.kind != "postgres":
        return None
    sql = f"SELECT COUNT(*) AS n FROM ({ensure_read_only(query)}) AS _q"
    pre = ["SET default_transaction_read_only = on", f"SET statement_timeout = {COUNT_TIMEOUT_MS}"]
    try:
        ensure_reachable(conn)
        df = _execute(build_uri(conn, password), sql, pre)
        return int(df.item()) if df.height else None
    except Exception:  # tempo esgotado, permissão, driver: a leitura segue sem estimativa (e fica no log)
        log.info("Sem contagem de linhas para estimar a memória em %s", conn.name)
        return None


def table_query(conn: Connection, qualified: str) -> str:
    if conn.kind == "odbc":
        return odbc.table_query(qualified)
    schema, _, table = qualified.rpartition(".")
    return f"SELECT * FROM {quote_table(conn, schema or default_schema(conn), table)}"


def default_schema(conn: Connection) -> str:
    return "dbo" if conn.kind == "mssql" else "public"


def list_tables(conn: Connection, password: str) -> list[dict[str, str]]:
    if conn.kind == "odbc":
        try:
            return odbc.list_tables(conn, password)
        except InvalidInputError:
            raise
        except Exception as exc:
            raise DatabaseError(f"{conn.name}: {_sanitize(str(exc), password, '')}") from exc
    excluded = ", ".join(f"'{s}'" for s in SYSTEM_SCHEMAS)
    query = (
        "SELECT table_schema, table_name, table_type FROM information_schema.tables "
        f"WHERE table_schema NOT IN ({excluded}) AND table_schema NOT LIKE 'pg_%' "
        "ORDER BY table_schema, table_name"
    )
    df = read_sql(conn, password, query)
    return [
        {
            "schema": s,
            "name": n,
            "type": "view" if "VIEW" in str(t).upper() else "table",
            "qualified": f"{s}.{n}",
        }
        for s, n, t in df.rows()
    ]


def check_connection(conn: Connection, password: str) -> None:
    if conn.kind == "odbc":
        # "SELECT 1" não vale em todo banco (o Oracle pede FROM DUAL): abrir e fechar já prova a conexão.
        try:
            odbc.connect(conn, password).close()
        except InvalidInputError:
            raise
        except Exception as exc:
            raise DatabaseError(f"{conn.name}: {_sanitize(str(exc), password, '')}") from exc
        return
    read_sql(conn, password, "SELECT 1 AS ok")
