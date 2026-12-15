"""Leitura de bancos, sempre somente leitura: PostgreSQL pelo connectorx, SQL Server pelo mssql-python (spec 070,
RF-7032) e o resto por ODBC. Toda leitura passa pela trava, pela fila da conexão e pode ser cancelada no servidor."""

from __future__ import annotations

import logging
import re
import socket
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import polars as pl

from prodata.connectors import db_session, mssql, odbc, sql_guard
from prodata.connectors.models import Connection
from prodata.errors import InvalidInputError

log = logging.getLogger(__name__)
SYSTEM_SCHEMAS = ("pg_catalog", "information_schema", "sys", "INFORMATION_SCHEMA")


class DatabaseError(InvalidInputError):
    """Falha ao falar com o banco (mensagem já sem a senha)."""


CANCEL_TIMEOUT_MS = 10_000  # o pedido de cancelar nunca fica esperando
PREVIEW_TIMEOUT_SECONDS = 60  # a prévia nunca espera mais que isso, onde o banco permite (RF-7015)


class LimitError(DatabaseError):
    """A consulta passou de um limite de segurança da conexão (spec 070): tempo ou linhas."""


def _explain(found: sql_guard.Finding) -> str:
    where = f" (linha {found.line})" if found.line > 1 else ""
    reading = f" Lida como {found.reading}." if found.reading else ""
    return " ".join(
        x
        for x in (found.title + where, found.detail, found.fix if found.code == "aberto" else "", reading)
        if x
    )


def ensure_read_only(query: str, kind: str | None = None) -> str:
    """Devolve a consulta sem o ';' do fim, ou lança ``InvalidInputError`` se ela não for leitura pura (spec 070).

    ``kind``: o banco da conexão, que diz como ler textos e comentários. ``None`` vale para qualquer banco: a consulta
    precisa ser segura em todas as leituras."""
    report = sql_guard.check(query, kind)
    if found := report.blocked:
        raise InvalidInputError(_explain(found))
    return query.strip().rstrip(";").strip()


def guarded(conn: Connection, query: str, limit: int | None = None) -> str:
    """``ensure_read_only`` com a regra Exigir filtro ou limite da conexão (RF-7014)."""
    checked = ensure_read_only(query, conn.kind)
    if conn.require_filter and not limit and (heavy := sql_guard.check(checked, conn.kind).heavy):
        raise InvalidInputError(
            f"A conexão {conn.name} exige filtro ou limite. {heavy[0].title} {heavy[0].fix}"
        )
    return checked


def heavy_notes(kind: str, query: str, limit: int | None = None) -> list[str]:
    """Os avisos de peso da consulta, para a caixa mostrar ao executar (spec 070, RF-7035). Com limite pedido na
    caixa, ler a tabela inteira deixa de ser aviso."""
    skip = {"sem_filtro", "cruzamento"} if limit else set()
    return [
        f"Consulta pesada: {f.title} {f.fix}".strip()
        for f in sql_guard.check(query, kind).findings
        if f.level == "warn" and f.code not in skip
    ]


def _timeout(conn: Connection, preview: bool) -> int:
    """Segundos de tempo máximo (0 = sem limite). A prévia nunca passa de 60 s."""
    if preview:
        return min(conn.timeout_seconds or PREVIEW_TIMEOUT_SECONDS, PREVIEW_TIMEOUT_SECONDS)
    return conn.timeout_seconds


def _session(conn: Connection, seconds: int) -> list[str] | None:
    """Comandos de sessão antes da consulta. Só o Postgres aceita pelo driver: leitura e tempo encerrado no servidor."""
    if conn.kind != "postgres":
        return None
    pre = ["SET default_transaction_read_only = on"]
    if seconds:
        pre.append(f"SET statement_timeout = {int(seconds) * 1000}")
    return pre


def _too_many(conn: Connection) -> LimitError:
    n = f"{conn.max_rows:,}".replace(",", ".")
    return LimitError(
        f"{conn.name}: a consulta passou do máximo de {n} linhas desta conexão, e a leitura parou ali. "
        "Filtre a consulta ou aumente o máximo em Limites de segurança."
    )


_TIMEOUT_WORDS = ("statement timeout", "query timeout", "timeout expired", "hyt00", "hyt01")


def _failure(conn: Connection, exc: Exception, password: str, uri: str, seconds: int) -> DatabaseError:
    text = _sanitize(str(exc), password, uri)
    if seconds and any(w in text.lower() for w in _TIMEOUT_WORDS):
        return LimitError(
            f"{conn.name}: a consulta passou do tempo máximo de {seconds} s e o banco a encerrou. "
            "Filtre a consulta ou aumente o tempo em Limites de segurança."
        )
    return DatabaseError(f"{conn.name}: {text}")


def build_uri(conn: Connection, password: str, tag: str = "") -> str:
    """``tag``: o nome da sessão no PostgreSQL (``application_name``), para Parar cancelar só esta leitura."""
    auth = quote(conn.user, safe="") + (f":{quote(password, safe='')}" if password else "")
    base = f"{auth}@{conn.host}:{conn.effective_port}/{quote(conn.database, safe='')}"
    if conn.kind == "postgres":
        params: dict[str, Any] = {"sslmode": conn.ssl_mode, "connect_timeout": 10}
        if tag:
            params["application_name"] = tag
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


def _capped(conn: Connection, limit: int | None) -> bool:
    """O máximo de linhas da conexão precisa ser conferido nesta leitura (o limite pedido não basta)."""
    return bool(conn.max_rows) and not (limit and limit <= conn.max_rows)


def _tag() -> str:
    """O nome da sessão no PostgreSQL, para Parar achar e cancelar só esta leitura (RF-7034)."""
    return f"prodata-{uuid.uuid4().hex[:16]}"


def _pg_cancel(conn: Connection, password: str, tag: str) -> None:
    """Cancela no servidor a consulta da sessão ``tag``. Cada pessoa pode cancelar as próprias sessões."""
    query = (
        "SELECT pg_cancel_backend(pid) AS cancelada FROM pg_stat_activity "
        f"WHERE application_name = '{tag}' AND pid <> pg_backend_pid()"
    )
    _execute(build_uri(conn, password), query, [f"SET statement_timeout = {CANCEL_TIMEOUT_MS}"])


@contextmanager
def _stream(conn: Connection, password: str, sql: str, seconds: int) -> Generator[Any]:
    """O resultado em lotes, dentro da leitura que Parar consegue cancelar no servidor."""
    if conn.kind == "mssql":
        with mssql.reader(conn, password, sql, seconds) as reader:
            yield reader
        return
    tag = _tag()
    with db_session.cancellable(conn.name, lambda: _pg_cancel(conn, password, tag)):
        yield _execute_stream(build_uri(conn, password, tag), sql, _session(conn, seconds))


def _from_reader(conn: Connection, reader: Any, capped: bool) -> pl.DataFrame:
    """Junta os lotes. Com máximo, para no primeiro que passa (RF-7013): nunca corta em silêncio."""
    import pyarrow as pa

    batches, rows = [], 0
    for batch in reader:
        rows += batch.num_rows
        if capped and rows > conn.max_rows:
            raise _too_many(conn)
        batches.append(batch)
    df = pl.from_arrow(pa.Table.from_batches(batches, schema=reader.schema))
    if not isinstance(df, pl.DataFrame):
        raise TypeError("O driver não devolveu uma tabela.")
    return df


def read_sql(
    conn: Connection, password: str, query: str, limit: int | None = None, preview: bool = False
) -> pl.DataFrame:
    """Lê a consulta (só leitura), na fila da conexão (RF-7033). ``preview``: a prévia, com no máximo 60 s."""
    checked = guarded(conn, query, limit)
    seconds = _timeout(conn, preview)
    with db_session.slot(conn.id, conn.name, conn.max_parallel):
        if conn.kind == "odbc":
            return _read_odbc(conn, password, checked, limit, seconds)
        sql = limited(conn, checked, limit)
        ensure_reachable(conn)
        uri = build_uri(conn, password)
        try:
            if conn.kind == "mssql" or _capped(conn, limit):
                with _stream(conn, password, sql, seconds) as reader:
                    return _from_reader(conn, reader, _capped(conn, limit))
            tag = _tag()
            with db_session.cancellable(conn.name, lambda: _pg_cancel(conn, password, tag)):
                return _execute(build_uri(conn, password, tag), sql, _session(conn, seconds))
        except LimitError, db_session.StoppedError:
            raise
        except Exception as exc:  # o driver lança erros genéricos com a mensagem do banco
            raise _failure(conn, exc, password, uri, seconds) from exc


def _read_odbc(
    conn: Connection, password: str, checked: str, limit: int | None, seconds: int
) -> pl.DataFrame:
    capped = _capped(conn, limit)
    try:
        # Cada banco limita linhas de um jeito: aqui o limite é quantas linhas buscar do resultado.
        df = odbc.read(conn, password, checked, conn.max_rows + 1 if capped else limit, seconds)
    except InvalidInputError:
        raise
    except Exception as exc:  # o driver lança erros próprios, com a mensagem do banco
        raise _failure(conn, exc, password, "", seconds) from exc
    if capped and df.height > conn.max_rows:
        raise _too_many(conn)
    return df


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
    partes; a memória fica no tamanho de um lote. Mesma consulta, mesmas travas, mesma fila e o mesmo Parar de
    ``read_sql``. Devolve ``False`` quando a conexão não lê em lotes (ODBC): quem chama lê como no modo memória."""
    if conn.kind == "odbc":
        return False
    import pyarrow as pa

    sql = guarded(conn, query)
    seconds = _timeout(conn, False)
    with db_session.slot(conn.id, conn.name, conn.max_parallel):
        ensure_reachable(conn)
        uri = build_uri(conn, password)
        try:
            with (
                _stream(conn, password, sql, seconds) as reader,
                pa.ipc.new_file(str(target), reader.schema) as writer,
            ):
                written = 0
                for batch in reader:
                    written += batch.num_rows
                    if conn.max_rows and written > conn.max_rows:
                        raise _too_many(conn)  # RF-7013: para no lote que passou
                    writer.write_batch(batch)
                    if on_batch is not None:
                        on_batch(written)  # o progresso (spec 053, RF-5331)
        except LimitError, db_session.StoppedError:
            raise
        except Exception as exc:  # o driver lança erros genéricos com a mensagem do banco
            raise _failure(conn, exc, password, uri, seconds) from exc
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
    sql = f"SELECT COUNT(*) AS n FROM ({ensure_read_only(query, conn.kind)}) AS _q"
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
