"""Spec 070: a segurança das consultas de banco. O que barra, o que avisa e os limites por conexão."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl
import pyarrow as pa
import pytest

from prodata.connectors import Connection, odbc, sql, sql_guard
from prodata.connectors import sql_text as st
from prodata.errors import InvalidInputError

PG = Connection(id="dw", name="DW", kind="postgres", host="db.local", database="vendas", user="ana")
MSSQL = Connection(id="erp", name="ERP", kind="mssql", host="erp.local", database="ERP", user="sa")
ODBC = Connection(id="od", name="OD", kind="odbc", odbc_dsn="ERP_PROD")
KINDS = ("postgres", "mssql", "fabric", "odbc", None)

# Cada uma passava pela conferência antiga (o texto escondia o comando, ou a palavra não estava na lista).
BYPASS = {
    "comentario_esconde_aspa": "SELECT 1 -- '\n; DROP TABLE x -- '",
    "bloco_esconde_aspa": "SELECT 1 /* ' */; DROP TABLE x -- '",
    "terminate": "SELECT pg_terminate_backend(42)",
    "openquery": "SELECT * FROM OPENQUERY(srv, 'DELETE FROM x')",
    "kill": "SELECT 1 KILL 53",
    "waitfor": "SELECT 1 WAITFOR DELAY '01:00:00'",
    "dbcc": "SELECT 1 DBCC FREEPROCCACHE",
    "tablockx": "SELECT a FROM t WITH (TABLOCKX) WHERE a = 1",
    "nextval": "SELECT nextval('seq')",
    "for_share": "SELECT a FROM t WHERE a = 1 FOR SHARE",
    "for_update": "SELECT a FROM t WHERE a = 1 FOR UPDATE",
    "xp": "SELECT * FROM t WHERE a = 1 AND xp_cmdshell('dir') = 0",
    "dblink_exec": "SELECT dblink_exec('x', 'DROP TABLE t')",
    "begin_tran": "WITH a AS (SELECT 1 AS x) SELECT x FROM a BEGIN TRAN",
    "sleep": "SELECT pg_sleep(600)",
    "set_config": "SELECT set_config('statement_timeout', '0', false)",
    "oracle": "SELECT dbms_scheduler.run_job('x') FROM dual",
    "sem_fechar": "SELECT 'abc FROM t",
    "next_value": "SELECT NEXT VALUE FOR seq",
}

# Valem em qualquer banco: o comando está dentro de um texto, de um nome ou de um comentário de verdade.
SAFE = [
    "SELECT * FROM vendas",
    "  with t as (select 1 as x) select * from t;",
    "SELECT 'DELETE FROM x' AS texto",
    'SELECT "update" FROM t',
    "SELECT 1 -- DROP TABLE x",
    "SELECT t.lock, t.set FROM t",
    "SELECT a FROM t /* DELETE ; */ WHERE b = 'it''s'",
    "SELECT * FROM OPENQUERY(srv, 'SELECT a FROM x WHERE b = 1')",
    "SELECT dbms_random.value FROM dual",
    "SELECT * FROM OPENROWSET(BULK 'C:/dados.csv', SINGLE_CLOB) AS x",
    "SELECT sleep_minutes, deleted FROM t",
]


@pytest.mark.parametrize("query", BYPASS.values(), ids=BYPASS.keys())
@pytest.mark.parametrize("kind", KINDS)
def test_barra_o_que_passava(query: str, kind: str | None) -> None:
    with pytest.raises(InvalidInputError):
        sql.ensure_read_only(query, kind)


@pytest.mark.parametrize("query", SAFE)
@pytest.mark.parametrize("kind", KINDS)
def test_aceita_o_que_e_leitura(query: str, kind: str | None) -> None:
    assert sql.ensure_read_only(query, kind) == query.strip().rstrip(";").strip()


@pytest.mark.parametrize(
    ("query", "barra", "aceita"),
    [
        ("SELECT $$'$$; DROP TABLE x --'", ("postgres", "odbc"), ("mssql",)),  # $$ é texto só no Postgres
        (
            "SELECT E'\\''; DROP TABLE x --'",
            ("postgres", "odbc"),
            ("mssql",),
        ),  # \' escapa no Postgres e no MySQL
        ("SELECT 1 /*!; DROP TABLE x */", ("odbc",), ("postgres", "mssql")),  # o MySQL roda /*! … */
        (
            "SELECT a AS [set] FROM t WHERE a = 1",
            ("odbc", "postgres"),
            ("mssql", "fabric"),
        ),  # [ ] é nome no SQL Server
    ],
)
def test_cada_banco_le_do_seu_jeito(query: str, barra: tuple[str, ...], aceita: tuple[str, ...]) -> None:
    for kind in barra:
        assert sql_guard.check(query, kind).level == "block", kind
    for kind in aceita:
        assert sql_guard.check(query, kind).level != "block", kind


def test_odbc_diz_em_que_leitura_barrou() -> None:
    found = sql_guard.check("SELECT 1 /*!; DROP TABLE x */", "odbc").blocked
    assert found is not None
    assert found.code == "comentario_executavel"
    assert found.reading == "MySQL"
    with pytest.raises(InvalidInputError, match="Lida como MySQL"):
        sql.ensure_read_only("SELECT 1 /*!; DROP TABLE x */", "odbc")


def test_texto_sem_fechar_nao_esconde_nada() -> None:
    for dialect in (st.POSTGRES, st.MSSQL, st.MYSQL, st.ANSI):
        kinds = [t.kind for t in st.tokens("SELECT 'abc FROM t", dialect)]
        assert kinds[-1] == st.OPEN


def test_comentario_aninhado_do_postgres() -> None:
    # No Postgres e no SQL Server o /* */ aninha: o DROP fica dentro. No MySQL o primeiro */ fecha, e ele aparece.
    query = "SELECT 1 /* a /* b */ ; DROP TABLE x */"
    assert sql_guard.check(query, "postgres").level == "ok"
    assert sql_guard.check(query, "mssql").level == "ok"
    assert sql_guard.check(query, "odbc").level == "block"


def test_update_sem_where_explica_o_risco() -> None:
    found = sql_guard.check("UPDATE vendas SET valor = 0", "postgres").findings
    detail = next(f.detail for f in found if f.code == "comando")
    assert "TODAS as linhas" in detail
    found = sql_guard.check("DELETE FROM vendas WHERE id = 1", "postgres").findings
    assert all("TODAS" not in f.detail for f in found)


def test_coluna_com_nome_de_comando_ensina_a_escrever() -> None:
    found = sql_guard.check("SELECT lock FROM t WHERE a = 1", "postgres").blocked
    assert found is not None
    assert '"lock"' in found.fix and "t.lock" in found.fix
    assert sql_guard.check('SELECT "lock" FROM t WHERE a = 1', "postgres").level == "ok"
    found = sql_guard.check("SELECT a FROM t WHERE a = 1 DELETE FROM t", "postgres").blocked
    assert found is not None
    assert found.fix == ""  # um comando de verdade não ganha a dica de coluna


def test_linha_e_coluna_de_cada_achado() -> None:
    found = sql_guard.check("SELECT a\nFROM t\nWHERE a = 1\n  DELETE FROM t", "mssql").blocked
    assert found is not None
    assert (found.line, found.column) == (4, 3)
    with pytest.raises(InvalidInputError, match="linha 4"):
        sql.ensure_read_only("SELECT a\nFROM t\nWHERE a = 1\n  DELETE FROM t", "mssql")


# ------------------------------------------------------------------ mensagens antigas (spec 009)


@pytest.mark.parametrize(
    ("query", "reason"),
    [
        ("DELETE FROM vendas", "SELECT ou WITH"),
        ("SELECT 1; DROP TABLE vendas", "única instrução"),
        ("WITH x AS (SELECT 1) DELETE FROM vendas", "somente leitura: DELETE"),
        ("SELECT * INTO copia FROM vendas", "somente leitura: INTO"),
        ("", "Escreva"),
        ("   ;  ", "Escreva"),
    ],
)
def test_mensagens_de_sempre(query: str, reason: str) -> None:
    with pytest.raises(InvalidInputError, match=reason):
        sql.ensure_read_only(query, "postgres")


# ------------------------------------------------------------------ avisos (RF-7011)


def _codes(query: str, kind: str = "postgres") -> set[str]:
    return {f.code for f in sql_guard.check(query, kind).findings}


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("SELECT a FROM vendas", "sem_filtro"),
        ("SELECT a FROM a CROSS JOIN b WHERE a.x = 1", "cruzamento"),
        ("SELECT a FROM a, b", "cruzamento"),
        ("SELECT * FROM t WHERE a = 1", "todas_colunas"),
        ("SELECT t.* FROM t WHERE a = 1", "todas_colunas"),
        ("SELECT a FROM t WHERE nome LIKE '%silva'", "curinga"),
        ("SELECT a FROM t WHERE YEAR(dia) = 2026", "funcao_no_filtro"),
        ("SELECT a FROM t WHERE b = 1 ORDER BY a", "ordem"),
        (
            "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 5) SELECT n FROM r",
            "recursao",
        ),
        ("SELECT a FROM t WITH (NOLOCK) WHERE a = 1", "leitura_suja"),
        ("SELECT a FROM t WITH (HOLDLOCK) WHERE a = 1", "trava_longa"),
    ],
)
def test_avisa_o_que_pesa(query: str, code: str) -> None:
    assert code in _codes(query, "mssql" if "WITH (" in query else "postgres")


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("SELECT a FROM vendas WHERE dia >= '2026-01-01'", "sem_filtro"),
        ("SELECT a FROM vendas LIMIT 10", "sem_filtro"),
        ("SELECT TOP 10 a FROM vendas", "sem_filtro"),
        ("SELECT a FROM a, b WHERE a.id = b.id", "cruzamento"),
        ("SELECT a FROM a JOIN b ON a.id = b.id WHERE a.x = 1", "cruzamento"),
        ("SELECT count(*) FROM t WHERE a = 1", "todas_colunas"),
        ("SELECT a FROM t WHERE nome LIKE 'silva%'", "curinga"),
        ("SELECT YEAR(dia) FROM t WHERE dia >= '2026-01-01'", "funcao_no_filtro"),
        ("SELECT a FROM t ORDER BY a LIMIT 5", "ordem"),
        ("SELECT 1 AS um", "sem_filtro"),
        ("SELECT 1 AS um", "cruzamento"),
    ],
)
def test_nao_avisa_o_que_esta_certo(query: str, code: str) -> None:
    assert code not in _codes(query)


def test_niveis() -> None:
    assert sql_guard.check("SELECT a FROM t WHERE a = 1", "postgres").level == "ok"
    assert sql_guard.check("SELECT * FROM t WHERE a = 1", "postgres").level == "ok"  # dica não muda o selo
    assert sql_guard.check("SELECT a FROM t", "postgres").level == "warn"
    assert sql_guard.check("SELECT a FROM t; DROP TABLE t", "postgres").level == "block"
    report = sql_guard.check("SELECT a FROM t", "postgres").as_json()
    assert report["level"] == "warn"
    assert report["findings"][0]["code"] == "sem_filtro"


# ------------------------------------------------------------------ limites por conexão (RF-7012..7016)


@pytest.fixture
def driver(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    seen: list[tuple[str, Any]] = []
    table = pa.table({"n": list(range(25))})

    def whole(uri: str, query: str, pre: list[str] | None) -> pl.DataFrame:
        seen.append((query, pre))
        out = pl.from_arrow(table)
        assert isinstance(out, pl.DataFrame)
        return out

    def stream(uri: str, query: str, pre: list[str] | None) -> pa.RecordBatchReader:
        seen.append((query, pre))
        return pa.RecordBatchReader.from_batches(table.schema, table.to_batches(max_chunksize=10))

    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)
    monkeypatch.setattr(sql, "_execute", whole)
    monkeypatch.setattr(sql, "_execute_stream", stream)
    return seen


def test_conexao_sem_os_campos_ganha_dez_minutos(driver: list[tuple[str, Any]]) -> None:
    old = Connection.model_validate({"id": "dw", "name": "DW", "host": "h", "database": "d", "user": "u"})
    assert (old.timeout_seconds, old.max_rows, old.require_filter, old.max_parallel) == (600, 0, False, 2)
    assert sql.read_sql(old, "", "SELECT n FROM t").height == 25
    assert driver[-1][1] == ["SET default_transaction_read_only = on", "SET statement_timeout = 600000"]
    free = old.model_copy(update={"timeout_seconds": 0})  # Sem limite continua possível, escolhido à mão
    sql.read_sql(free, "", "SELECT n FROM t")
    assert driver[-1][1] == ["SET default_transaction_read_only = on"]


def test_tempo_maximo_no_postgres(driver: list[tuple[str, Any]]) -> None:
    conn = PG.model_copy(update={"timeout_seconds": 600})
    sql.read_sql(conn, "", "SELECT n FROM t")
    assert driver[-1][1] == ["SET default_transaction_read_only = on", "SET statement_timeout = 600000"]
    sql.read_sql(conn, "", "SELECT n FROM t", limit=50, preview=True)
    assert driver[-1][1][-1] == "SET statement_timeout = 60000"  # a prévia nunca passa de 60 s
    sql.read_sql(PG, "", "SELECT n FROM t", limit=50, preview=True)
    assert driver[-1][1][-1] == "SET statement_timeout = 60000"  # nem sem limite na conexão
    short = PG.model_copy(update={"timeout_seconds": 5})
    sql.read_sql(short, "", "SELECT n FROM t", limit=50, preview=True)
    assert driver[-1][1][-1] == "SET statement_timeout = 5000"


def test_maximo_de_linhas_e_erro_nunca_corte(driver: list[tuple[str, Any]]) -> None:
    with pytest.raises(sql.LimitError, match="máximo de 24 linhas"):
        sql.read_sql(PG.model_copy(update={"max_rows": 24}), "", "SELECT n FROM t")
    assert sql.read_sql(PG.model_copy(update={"max_rows": 25}), "", "SELECT n FROM t").height == 25
    # Com limite pedido dentro do máximo, nem precisa contar.
    assert sql.read_sql(PG.model_copy(update={"max_rows": 24}), "", "SELECT n FROM t", limit=10).height == 25


def test_maximo_de_linhas_mostra_milhar() -> None:
    error = sql._too_many(PG.model_copy(update={"max_rows": 1_000_000}))
    assert "1.000.000 linhas" in error.message


def test_maximo_de_linhas_no_grande_volume(driver: list[tuple[str, Any]], tmp_path: Path) -> None:
    with pytest.raises(sql.LimitError):
        sql.read_sql_to_file(
            PG.model_copy(update={"max_rows": 15}), "", "SELECT n FROM t", tmp_path / "a.arrow"
        )
    assert sql.read_sql_to_file(
        PG.model_copy(update={"max_rows": 30}), "", "SELECT n FROM t", tmp_path / "b.arrow"
    )


def test_exigir_filtro(driver: list[tuple[str, Any]]) -> None:
    strict = PG.model_copy(update={"require_filter": True})
    with pytest.raises(InvalidInputError, match="exige filtro ou limite"):
        sql.read_sql(strict, "", "SELECT n FROM t")
    with pytest.raises(InvalidInputError, match="exige filtro ou limite"):
        sql.read_sql(strict, "", "SELECT n FROM a CROSS JOIN b WHERE a.n = 1")
    assert sql.read_sql(strict, "", "SELECT n FROM t WHERE n > 0").height == 25
    assert sql.read_sql(strict, "", "SELECT n FROM t LIMIT 5").height == 25
    assert sql.read_sql(strict, "", "SELECT n FROM t", limit=50).height == 25  # a prévia já limita


def test_tempo_esgotado_vira_mensagem_clara(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(uri: str, query: str, pre: list[str] | None) -> pl.DataFrame:
        raise RuntimeError("db error: ERROR: canceling statement due to statement timeout")

    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)
    monkeypatch.setattr(sql, "_execute", slow)
    with pytest.raises(sql.LimitError, match="tempo máximo de 30 s"):
        sql.read_sql(PG.model_copy(update={"timeout_seconds": 30}), "", "SELECT n FROM t")
    with pytest.raises(sql.DatabaseError, match="statement timeout") as info:
        sql.read_sql(
            PG.model_copy(update={"timeout_seconds": 0}), "", "SELECT n FROM t"
        )  # sem limite: do banco
    assert not isinstance(info.value, sql.LimitError)


class _Cursor:
    description = (("n", int),)

    def __init__(self, log: list[Any]) -> None:
        self.log = log

    def execute(self, query: str) -> None:
        self.log.append(query)

    def fetchall(self) -> list[tuple[int]]:
        return [(i,) for i in range(25)]

    def fetchmany(self, n: int) -> list[tuple[int]]:
        self.log.append(("fetchmany", n))
        return [(i,) for i in range(min(n, 25))]

    def cancel(self) -> None:
        self.log.append("cancel")

    def close(self) -> None:
        pass


class _Connection:
    def __init__(self, log: list[Any], refuse: bool = False) -> None:
        self.log, self.refuse = log, refuse

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "timeout":
            if self.refuse:
                raise AttributeError("timeout")
            self.log.append(("timeout", value))
        object.__setattr__(self, name, value)

    def cursor(self) -> _Cursor:
        return _Cursor(self.log)

    def close(self) -> None:
        pass


@pytest.mark.parametrize("refuse", [False, True])
def test_odbc_tempo_e_linhas(monkeypatch: pytest.MonkeyPatch, refuse: bool) -> None:
    log: list[Any] = []
    monkeypatch.setattr(odbc, "connect", lambda conn, password: _Connection(log, refuse))
    conn = ODBC.model_copy(update={"timeout_seconds": 120, "max_rows": 24})
    with pytest.raises(sql.LimitError):
        sql.read_sql(conn, "", "SELECT n FROM t")
    assert ("fetchmany", 25) in log  # busca só uma linha além do máximo
    assert (("timeout", 120) in log) is not refuse  # o driver que recusa fica sem tempo, e a leitura segue
    log.clear()
    assert (
        sql.read_sql(
            conn.model_copy(update={"max_rows": 0}), "", "SELECT n FROM t", limit=10, preview=True
        ).height
        == 10
    )
    assert ("timeout", 60) in log or refuse


# ------------------------------------------------------------------ API (RF-7021/7022): conferir sem acessar o banco


def test_api_confere_sem_acessar_o_banco(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*a: Any, **k: Any) -> None:
        raise AssertionError("conferir não acessa o banco")

    monkeypatch.setattr(sql, "_execute", never)
    monkeypatch.setattr(sql, "_execute_stream", never)
    monkeypatch.setattr(sql, "ensure_reachable", never)
    strict = PG.model_copy(update={"require_filter": True, "timeout_seconds": 600})
    assert client.put("/api/connections/dw", json={"connection": strict.model_dump()}).status_code == 200
    res = client.post("/api/queries/check", json={"query": "SELECT a FROM vendas", "connection": "dw"}).json()
    assert res["level"] == "warn"
    assert res["dialect"] == "PostgreSQL"
    assert res["required"] is True
    assert res["limits"] == {"timeout_seconds": 600, "max_rows": 0, "require_filter": True, "max_parallel": 2}
    res = client.post(
        "/api/queries/check", json={"query": "SELECT 1 /*!; DROP TABLE x */", "kind": "odbc"}
    ).json()
    assert res["level"] == "block"
    assert res["findings"][0]["reading"] == "MySQL"
    assert (
        client.post(
            "/api/queries/check", json={"query": "SELECT 1 /*!; DROP TABLE x */", "kind": "mssql"}
        ).json()["level"]
        == "ok"
    )


def test_api_lista_as_consultas_salvas_com_o_selo(client: Any) -> None:
    client.put("/api/connections/dw", json={"connection": PG.model_dump()})
    for qid, query in (
        ("boa", "SELECT a FROM vendas WHERE dia > '2026-01-01'"),
        ("pesada", "SELECT a FROM vendas"),
    ):
        body = {"id": qid, "name": qid, "connection": "dw", "mode": "query", "query": query}
        assert client.put(f"/api/queries/{qid}", json=body).status_code == 200
    body = {"id": "tabela", "name": "tabela", "connection": "dw", "mode": "table", "table": "public.vendas"}
    assert client.put("/api/queries/tabela", json=body).status_code == 200
    items = {i["id"]: i for i in client.get("/api/queries/check").json()}
    assert items["boa"]["level"] == "ok"
    assert items["pesada"]["level"] == "warn"
    assert items["tabela"]["level"] == "warn"  # a tabela inteira também pesa
    assert items["tabela"]["query"] == 'SELECT * FROM "public"."vendas"'
    assert items["boa"]["connection_name"] == "DW"
