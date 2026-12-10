"""SQL endpoint do Fabric (spec 064, RF-6422, RF-6426, RF-6427): consultas em T-SQL, só leitura, lotes e erros."""

from __future__ import annotations

import struct
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import polars as pl
import pyarrow.parquet as pq
import pytest

from prodata.connectors import fabric_sql
from prodata.connectors.delta_read import Condition
from prodata.connectors.fabric import FabricError
from prodata.connectors.fabric_sql import FabricSql, LakeRunner, SqlTarget, select, token_struct
from prodata.errors import InvalidInputError

TOKEN = "token-sql-que-nao-pode-vazar"
PEDIDOS = pl.DataFrame(
    {
        "id": [1, 2, 3, 4],
        "uf": ["SP", "RJ", "SP", None],
        "valor": [Decimal("10.50"), Decimal("2.00"), Decimal("7.25"), Decimal("1.00")],
        "dia": [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)],
    },
    schema={"id": pl.Int64, "uf": pl.String, "valor": pl.Decimal(10, 2), "dia": pl.Date},
)


@pytest.fixture
def lake(monkeypatch: pytest.MonkeyPatch) -> LakeRunner:
    runner = LakeRunner(
        lambda _t: {("dbo", "pedidos"): PEDIDOS, ("vendas", "metas"): pl.DataFrame({"uf": ["SP"]})}
    )
    monkeypatch.setattr(fabric_sql, "_runner", runner)
    return runner


@pytest.fixture
def sql() -> FabricSql:
    return FabricSql(lambda _r: TOKEN, SqlTarget("x.datawarehouse.fabric.microsoft.com", "wh_financeiro"))


def test_token_goes_as_utf16_with_the_length_in_front() -> None:
    blob = token_struct("abc")
    assert struct.unpack("<I", blob[:4])[0] == 6 and blob[4:] == "abc".encode("utf-16-le")


def test_select_with_columns_filter_and_top() -> None:
    query = select(
        "dbo",
        "pedidos",
        ["id", "uf]x"],
        [
            Condition("uf", "==", "O'Neil"),
            Condition("dia", ">=", date(2026, 12, 2)),
            Condition("quando", "<", datetime(2026, 12, 2, 8, 30)),
            Condition("id", "in", [1, 2, None]),
            Condition("obs", "is_null"),
            Condition("ativo", "!=", True),
        ],
        100,
    )
    assert query == (
        "SELECT TOP 100 [id], [uf]]x] FROM [dbo].[pedidos] WHERE [uf] = N'O''Neil' AND [dia] >= CAST('2026-12-02' AS DATE)"
        " AND [quando] < CAST('2026-12-02 08:30:00' AS DATETIME2) AND [id] IN (1, 2) AND [obs] IS NULL AND [ativo] <> 1"
    )


def test_reads_only_the_columns_and_rows_asked(lake: LakeRunner, sql: FabricSql) -> None:
    frame, notes = sql.frame(select("dbo", "pedidos", ["id", "valor"], [Condition("uf", "==", "SP")], None))
    assert frame.sort("id").to_dicts() == [
        {"id": 1, "valor": Decimal("10.50")},
        {"id": 3, "valor": Decimal("7.25")},
    ]
    assert notes == [] and lake.queries[-1].startswith("SELECT [id], [valor] FROM [dbo].[pedidos] WHERE")
    assert sql.count("dbo", "pedidos", [Condition("uf", "not_null")]) == 3


def test_written_query_is_read_only_and_gets_a_top(lake: LakeRunner, sql: FabricSql) -> None:
    with pytest.raises(InvalidInputError, match="SELECT ou WITH"):
        sql.frame("DELETE FROM dbo.pedidos", written=True)
    frame, _ = sql.frame(
        "WITH x AS (SELECT * FROM dbo.pedidos) SELECT id FROM x ORDER BY id", limit=2, written=True
    )
    assert frame.height == 2 and lake.queries[-1].startswith("SELECT TOP 2 * FROM (WITH")


def test_result_in_parts_to_a_file(
    lake: LakeRunner, sql: FabricSql, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fabric_sql, "BATCH", 1)
    rows, _ = sql.to_file(select("dbo", "pedidos", None, [], None), tmp_path / "r.parquet")
    assert rows == 4 and pq.read_table(tmp_path / "r.parquet").num_rows == 4


def test_tables_of_the_item(lake: LakeRunner, sql: FabricSql) -> None:
    assert sql.tables() == [{"esquema": "dbo", "nome": "pedidos"}, {"esquema": "vendas", "nome": "metas"}]


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        ("Invalid object name 'dbo.nova'.", "sincronizando"),
        ("Login failed for user '<token-identified principal>'. Token is expired.", "login"),
        ("The SELECT permission was denied on the object 'pedidos'.", "permissao"),
        ("The capacity of this workspace is paused.", "capacidade"),
        ("[Microsoft]TCP Provider: O tempo limite de espera foi atingido.", "rede"),
    ],
)
def test_driver_errors_in_portuguese(
    sql: FabricSql, monkeypatch: pytest.MonkeyPatch, error: str, kind: str
) -> None:
    class Broken:
        def batches(self, *_a: object) -> object:
            raise RuntimeError(f"{error} bearer {TOKEN}")

    monkeypatch.setattr(fabric_sql, "_runner", Broken())
    with pytest.raises(FabricError) as info:
        sql.frame("SELECT 1")
    assert info.value.kind == kind and TOKEN not in info.value.message and TOKEN not in info.value.details


def test_real_driver_without_answer_is_a_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """O driver de verdade (o que vai no pacote) carrega e diz "sem conexão" quando o servidor não responde."""
    monkeypatch.setattr(fabric_sql, "_runner", fabric_sql.MssqlRunner())
    monkeypatch.setattr(fabric_sql, "LOGIN_TIMEOUT_S", 2)
    sql = FabricSql(lambda _r: TOKEN, SqlTarget("127.0.0.1", "nada"))
    with pytest.raises(FabricError) as info:
        sql.frame("SELECT 1")
    assert info.value.kind == "rede" and TOKEN not in info.value.details


def test_test_mode_runs_tsql_over_the_delta_tables_of_the_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem Fabric de verdade, o SQL endpoint do falso executa a T-SQL sobre as tabelas Delta do item."""
    import httpx

    from delta_build import DeltaTable
    from fabric_fake import LH_ESQUEMAS, LH_VENDAS, WS_VENDAS, FakeFabric
    from fabric_fake import TOKEN as FAKE_TOKEN
    from prodata.connectors import fabric

    fake = FakeFabric(tmp_path / "onelake")
    monkeypatch.setattr(fabric, "_transport", httpx.MockTransport(fake.handle))
    monkeypatch.setenv(fabric.TEST_BASE_ENV, "http://fabric.falso")
    monkeypatch.setattr(fabric_sql, "_runner", None)
    monkeypatch.setattr(fabric_sql, "_test_token", lambda: FAKE_TOKEN)
    DeltaTable(fake.folder(WS_VENDAS, LH_VENDAS) / "Tables" / "pedidos", dict(PEDIDOS.schema)).write(PEDIDOS)
    metas = fake.folder(WS_VENDAS, LH_ESQUEMAS) / "Tables" / "vendas" / "metas"
    DeltaTable(metas, {"uf": pl.String(), "meta": pl.Int64()}).write(
        pl.DataFrame({"uf": ["SP"], "meta": [9]})
    )

    flat = FabricSql(lambda _r: FAKE_TOKEN, SqlTarget("x", "LH_VENDAS", WS_VENDAS, LH_VENDAS))
    frame, _ = flat.frame(select("dbo", "pedidos", ["id"], [Condition("uf", "==", "SP")], 10))
    assert sorted(frame["id"].to_list()) == [1, 3]
    nested = FabricSql(lambda _r: FAKE_TOKEN, SqlTarget("x", "LH_ESQUEMAS", WS_VENDAS, LH_ESQUEMAS))
    assert nested.tables() == [{"esquema": "vendas", "nome": "metas"}]
    with pytest.raises(FabricError) as info:
        nested.frame("SELECT * FROM dbo.pedidos")
    assert info.value.kind == "sincronizando"
    assert all(c["metodo"] in ("GET", "HEAD") for c in fake.calls)
