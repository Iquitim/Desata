"""SQL Server pelo mssql-python (spec 070, RF-7032), o mesmo driver do Fabric.

Por quê: o driver anterior não oferecia tempo máximo nem cancelamento, então uma consulta pesada seguia rodando no
servidor. Aqui o tempo máximo vai para o próprio SQL Server (o servidor encerra a consulta), Parar cancela a consulta
em curso, e a conexão é aberta pedindo só leitura (``ApplicationIntent=ReadOnly``) e sem confirmar nada: ao fechar,
o que estiver aberto é desfeito. A senha só existe no texto de conexão montado aqui, em memória.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from prodata.connectors import db_session
from prodata.connectors.models import Connection

BATCH = 50_000
LOGIN_TIMEOUT_S = 15


def _braced(value: str) -> str:
    """Valor entre chaves: ``;`` e ``=`` dentro dele não viram outro atributo do texto de conexão."""
    return "{" + value.replace("}", "}}") + "}"


def connection_string(conn: Connection, password: str) -> str:
    parts = [f"Server=tcp:{conn.host},{conn.effective_port}", f"Database={_braced(conn.database)}"]
    if conn.user:
        parts.append(f"UID={_braced(conn.user)}")
    if password:
        parts.append(f"PWD={_braced(password)}")
    parts += [
        f"Encrypt={'yes' if conn.encrypt else 'no'}",
        f"TrustServerCertificate={'yes' if conn.trust_server_certificate else 'no'}",
        "ApplicationIntent=ReadOnly",
    ]
    return ";".join(parts)


def connect(conn: Connection, password: str) -> Any:
    """Único ponto que abre o driver (substituído nos testes). Importado sob demanda."""
    import mssql_python

    return mssql_python.connect(connection_string(conn, password), timeout=LOGIN_TIMEOUT_S)


@contextmanager
def reader(conn: Connection, password: str, query: str, seconds: int) -> Generator[Any]:
    """O resultado em lotes (``schema`` e iteração, como o ``RecordBatchReader``), com tempo máximo e Parar."""
    connection = connect(conn, password)
    try:
        if seconds:
            connection.timeout = int(seconds)  # o servidor encerra a consulta (RF-7031)
        cursor = connection.cursor()
        with db_session.cancellable(conn.name, cursor.cancel):
            cursor.execute(query)
            yield cursor.arrow_reader(BATCH)
    finally:
        connection.close()
