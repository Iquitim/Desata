"""Spec 070, seções D e E: a trava nativa contra sobrecarga (tempo máximo em toda conexão, fila por banco, Parar que
cancela no servidor, avisos de peso na caixa) e o Fabric com as mesmas regras."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow as pa
import pytest

from prodata.connectors import Connection, db_session, fabric_sql, mssql, odbc, sql
from prodata.connectors.fabric_sql import FabricLimits, FabricSql, LakeRunner, SqlTarget
from prodata.connectors.secrets import MemorySecretStore
from prodata.connectors.store import ConnectionStore
from prodata.errors import InvalidInputError

PG = Connection(id="dw", name="DW", kind="postgres", host="db.local", database="vendas", user="ana")
MSSQL = Connection(id="erp", name="ERP", kind="mssql", host="erp.local", database="ERP", user="sa")
ODBC = Connection(id="od", name="OD", kind="odbc", odbc_dsn="ERP_PROD")
TABLE = pa.table({"n": list(range(25))})


@pytest.fixture(autouse=True)
def fresh_run() -> Any:
    """Cada teste começa fora de uma execução, com as filas vazias."""
    token = db_session.CURRENT.set(db_session.Run())
    db_session._slots.clear()
    db_session._active.clear()
    yield
    db_session.CURRENT.reset(token)


# ------------------------------------------------------------------ fila por banco (RF-7033)


def test_fila_deixa_so_n_ao_mesmo_tempo_e_avisa_a_espera() -> None:
    said: list[str] = []
    inside = threading.Event()
    release = threading.Event()

    def hold() -> None:
        with db_session.slot("dw", "DW", 1):
            inside.set()
            release.wait(5)

    first = threading.Thread(target=hold)
    first.start()
    assert inside.wait(5)
    db_session.enter(db_session.Run("wf", said.append))
    threading.Timer(0.4, release.set).start()
    started = time.perf_counter()
    with db_session.slot("dw", "DW", 1):
        waited = time.perf_counter() - started
    first.join(5)
    assert waited >= 0.3
    assert said == ["Esperando a vez no banco DW (até 1 consulta ao mesmo tempo)", "Lendo de DW"]


def test_quem_cabe_na_fila_nao_espera_nem_avisa() -> None:
    said: list[str] = []
    db_session.enter(db_session.Run("wf", said.append))
    with db_session.slot("dw", "DW", 2), db_session.slot("dw", "DW", 2):
        pass
    assert said == []


def test_parar_durante_a_espera_desiste_sem_ir_ao_banco() -> None:
    stop = threading.Event()
    inside = threading.Event()
    release = threading.Event()

    def hold() -> None:
        with db_session.slot("dw", "DW", 1):
            inside.set()
            release.wait(5)

    first = threading.Thread(target=hold)
    first.start()
    assert inside.wait(5)
    db_session.enter(db_session.Run("wf", cancelled=stop.is_set))
    threading.Timer(0.3, stop.set).start()
    with pytest.raises(db_session.StoppedError, match="execução parada"), db_session.slot("dw", "DW", 1):
        raise AssertionError("não deveria entrar")
    release.set()
    first.join(5)


def test_leitura_de_verdade_passa_pela_fila(monkeypatch: pytest.MonkeyPatch) -> None:
    used: list[tuple[str, int]] = []
    real = db_session.slot

    def spy(key: str, name: str, limit: int = 2) -> Any:
        used.append((key, limit))
        return real(key, name, limit)

    monkeypatch.setattr(db_session, "slot", spy)
    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)
    monkeypatch.setattr(sql, "_execute", lambda uri, query, pre: pl.DataFrame({"n": [1]}))
    sql.read_sql(PG.model_copy(update={"max_parallel": 3}), "", "SELECT n FROM t")
    assert used == [("dw", 3)]


# ------------------------------------------------------------------ Parar cancela no servidor (RF-7034)


def test_parar_chama_o_cancelamento_de_cada_leitura_do_fluxo() -> None:
    called = threading.Event()
    db_session.enter(db_session.Run("wf"))
    with db_session.cancellable("DW", called.set):
        assert db_session.running("wf") == 1
        assert db_session.cancel("outro") == 0
        assert db_session.cancel("wf") == 1
        assert called.wait(5)
    assert db_session.running("wf") == 0


def test_erro_depois_do_parar_vira_mensagem_de_parada() -> None:
    stop = threading.Event()
    db_session.enter(db_session.Run("wf", cancelled=stop.is_set))
    with (
        pytest.raises(db_session.StoppedError, match="DW: execução parada"),
        db_session.cancellable("DW", lambda: None),
    ):
        stop.set()
        raise RuntimeError("canceling statement due to user request")


def test_postgres_marca_a_sessao_e_cancela_so_ela(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    cancels: list[str] = []
    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)

    def run(uri: str, query: str, pre: list[str] | None) -> pl.DataFrame:
        if "pg_cancel_backend" in query:
            cancels.append(query)
            return pl.DataFrame({"ok": [True]})
        seen.update(uri=uri)
        assert db_session.running("wf") == 1
        db_session.cancel("wf")
        time.sleep(0.3)  # o cancelamento roda à parte
        return pl.DataFrame({"n": [1]})

    monkeypatch.setattr(sql, "_execute", run)
    db_session.enter(db_session.Run("wf"))
    sql.read_sql(PG, "", "SELECT n FROM t")
    tag = seen["uri"].split("application_name=")[1].split("&")[0]
    assert tag.startswith("prodata-")
    assert len(cancels) == 1 and f"application_name = '{tag}'" in cancels[0].replace("='", " = '")
    assert "pg_backend_pid()" in cancels[0]


class _MsCursor:
    def __init__(self, log: list[Any]) -> None:
        self.log = log

    def execute(self, query: str) -> None:
        self.log.append(("execute", query, db_session.running("wf")))
        db_session.cancel("wf")  # o Parar chega durante a consulta: chama o cancel do cursor
        time.sleep(0.2)

    def arrow_reader(self, size: int) -> pa.RecordBatchReader:
        return pa.RecordBatchReader.from_batches(TABLE.schema, TABLE.to_batches(max_chunksize=10))

    def cancel(self) -> None:
        self.log.append("cancel")


class _MsConnection:
    def __init__(self, log: list[Any]) -> None:
        self.log = log

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "timeout":
            self.log.append(("timeout", value))
        object.__setattr__(self, name, value)

    def cursor(self) -> _MsCursor:
        return _MsCursor(self.log)

    def close(self) -> None:
        self.log.append("close")


def test_sql_server_pelo_driver_com_tempo_no_servidor(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[Any] = []
    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)
    monkeypatch.setattr(mssql, "connect", lambda conn, password: _MsConnection(log))
    db_session.enter(db_session.Run("wf"))
    assert sql.read_sql(MSSQL, "", "SELECT n FROM t").height == 25
    assert ("timeout", 600) in log  # o tempo máximo vale no servidor (RF-7031)
    assert ("execute", "SELECT n FROM t", 1) in log  # registrada para o Parar durante a consulta
    assert "cancel" in log  # e o Parar cancela no servidor (RF-7034)
    assert log[-1] == "close"
    log.clear()
    sql.read_sql(MSSQL, "", "SELECT n FROM t", limit=10, preview=True)
    assert ("timeout", 60) in log
    with pytest.raises(sql.LimitError, match="máximo de 24 linhas"):
        sql.read_sql(MSSQL.model_copy(update={"max_rows": 24}), "", "SELECT n FROM t")


def test_sql_server_so_leitura_na_cadeia_de_conexao() -> None:
    text = mssql.connection_string(MSSQL, "p;w}d")
    assert "ApplicationIntent=ReadOnly" in text
    assert "PWD={p;w}}d}" in text


def test_odbc_registra_o_cancelamento(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[Any] = []

    class Cursor:
        description = (("n", int),)

        def execute(self, query: str) -> None:
            log.append(("execute", db_session.running("wf")))
            db_session.cancel("wf")
            time.sleep(0.2)

        def fetchall(self) -> list[tuple[int]]:
            return [(1,)]

        def cancel(self) -> None:
            log.append("cancel")

        def close(self) -> None:
            pass

    class Conn:
        def cursor(self) -> Cursor:
            return Cursor()

        def close(self) -> None:
            pass

    monkeypatch.setattr(odbc, "connect", lambda conn, password: Conn())
    db_session.enter(db_session.Run("wf"))
    sql.read_sql(ODBC, "", "SELECT n FROM t")
    assert ("execute", 1) in log and "cancel" in log


def test_caixa_mostra_o_aviso_de_consulta_pesada(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from prodata.ingestion import DatasetStore
    from prodata.nodes import REGISTRY, NodeContext

    store = ConnectionStore(tmp_path / "conexoes.json", MemorySecretStore())
    store.save(PG, "x")
    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)
    monkeypatch.setattr(sql, "_execute", lambda uri, query, pre: pl.DataFrame({"n": [1]}))
    spec = REGISTRY["io.database_input"]
    ctx = NodeContext({}, {}, DatasetStore(tmp_path / "d", 10), tmp_path, store)
    out = spec.run(
        ctx,
        spec.config.model_validate({"connection": "dw", "mode": "query", "query": "SELECT * FROM vendas"}),
    )
    assert any(w.startswith("Consulta pesada: Lê as tabelas inteiras") for w in out.extra["warnings"])
    limited = spec.run(
        ctx,
        spec.config.model_validate(
            {"connection": "dw", "mode": "query", "query": "SELECT a FROM vendas", "limit": 5}
        ),
    )
    assert "warnings" not in limited.extra  # com limite na caixa, ler a tabela inteira deixa de ser aviso


def test_fabric_de_verdade_leva_tempo_e_parar_ao_driver(monkeypatch: pytest.MonkeyPatch) -> None:
    import mssql_python

    log: list[Any] = []
    monkeypatch.setattr(mssql_python, "connect", lambda *a, **k: _MsConnection(log))
    db_session.enter(db_session.Run("wf"))
    batches = list(
        fabric_sql.MssqlRunner().batches(SqlTarget("x.fabric", "wh"), "SELECT n FROM t", "tk", 120)
    )
    assert sum(b.num_rows for b in batches) == 25
    assert ("timeout", 120) in log and "cancel" in log and log[-1] == "close"


# ------------------------------------------------------------------ tempo máximo em toda conexão (RF-7031, RF-7032)


def test_conexao_antiga_ganha_o_tempo_e_o_aviso_uma_vez(tmp_path: Path) -> None:
    path = tmp_path / "conexoes.json"
    old = {"id": "dw", "name": "DW", "kind": "postgres", "host": "h", "database": "d", "user": "u"}
    free = {**old, "id": "lab", "name": "Lab", "timeout_seconds": 0}  # escolheu Sem limite: fica como está
    path.write_text(json.dumps([old, free]), encoding="utf-8")
    store = ConnectionStore(path, MemorySecretStore())
    got = {c.id: c for c in store.list()}
    assert got["dw"].timeout_seconds == 600 and got["lab"].timeout_seconds == 0
    assert store.limits_notice() == ["DW"]
    assert json.loads(path.read_text(encoding="utf-8"))[0]["timeout_seconds"] in (600, 0)
    store.ack_limits_notice()
    assert store.limits_notice() == []
    store.list()
    assert store.limits_notice() == []  # o arquivo já foi atualizado: o aviso não volta


def test_api_do_aviso(client: Any, tmp_path: Path) -> None:
    assert client.get("/api/connections/limits-notice").json() == {"names": []}
    assert client.post("/api/connections/limits-notice/ack").status_code == 204


# ------------------------------------------------------------------ avisos de peso na caixa (RF-7035)


def test_avisos_de_peso_ao_executar() -> None:
    notes = sql.heavy_notes("postgres", "SELECT * FROM vendas")
    assert notes and all(n.startswith("Consulta pesada:") for n in notes)
    assert not any("inteira" in n for n in sql.heavy_notes("postgres", "SELECT a FROM vendas", limit=10))
    assert sql.heavy_notes("postgres", "SELECT a FROM vendas WHERE dia > '2026-01-01'") == []


# ------------------------------------------------------------------ Fabric (seção E: RF-7041..7044)


@pytest.fixture
def lake(monkeypatch: pytest.MonkeyPatch) -> LakeRunner:
    runner = LakeRunner(
        lambda _t: {
            ("dbo", "pedidos"): pl.DataFrame({"id": list(range(30))}),
            ("dbo", "metas"): pl.DataFrame({"uf": ["SP"]}),
        }
    )
    monkeypatch.setattr(fabric_sql, "_runner", runner)
    return runner


def _fabric(**limits: Any) -> FabricSql:
    return FabricSql(lambda _r: "tk", SqlTarget("x.fabric", "wh"), FabricLimits(**limits))


@pytest.mark.usefixtures("lake")
def test_fabric_confere_ate_a_consulta_montada() -> None:
    with pytest.raises(InvalidInputError):
        _fabric().frame("SELECT 1; DROP TABLE dbo.pedidos")  # nem marcada como escrita passa (RF-7041)
    with pytest.raises(InvalidInputError):
        _fabric().to_file("DELETE FROM dbo.pedidos", Path("nao-cria.parquet"))


@pytest.mark.usefixtures("lake")
def test_fabric_maximo_de_linhas_e_erro(tmp_path: Path) -> None:
    with pytest.raises(sql.LimitError, match="máximo de 20 linhas do Fabric"):
        _fabric(max_rows=20).frame("SELECT id FROM dbo.pedidos")
    with pytest.raises(sql.LimitError):
        _fabric(max_rows=20).to_file("SELECT id FROM dbo.pedidos", tmp_path / "a.parquet")
    assert _fabric(max_rows=30).frame("SELECT id FROM dbo.pedidos")[0].height == 30
    assert _fabric(max_rows=1).count("dbo", "pedidos", []) == 30  # a contagem é do programa
    assert len(_fabric(max_rows=1).tables()) == 2  # e a lista das tabelas também


@pytest.mark.usefixtures("lake")
def test_fabric_exige_filtro() -> None:
    strict = _fabric(require_filter=True)
    with pytest.raises(InvalidInputError, match="O Fabric exige filtro ou limite"):
        strict.frame("SELECT id FROM dbo.pedidos")
    assert strict.frame("SELECT TOP 5 id FROM dbo.pedidos")[0].height == 5
    assert strict.frame("SELECT id FROM dbo.pedidos", 5, written=True)[0].height == 5  # a prévia já limita
    assert strict.count("dbo", "pedidos", []) == 30


def test_fabric_tempo_vai_ao_driver_e_a_previa_nao_passa_de_um_minuto(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[int] = []

    class Spy:
        def batches(self, target: SqlTarget, query: str, token: str, seconds: int = 0) -> Any:
            seen.append(seconds)
            yield from TABLE.to_batches()

    monkeypatch.setattr(fabric_sql, "_runner", Spy())
    _fabric().frame("SELECT n FROM t")
    _fabric().frame("SELECT n FROM t", 10, written=True, preview=True)
    _fabric(timeout_seconds=0).frame("SELECT n FROM t")
    assert seen == [600, 60, 0]


def test_fabric_tempo_esgotado_vira_mensagem_clara(monkeypatch: pytest.MonkeyPatch) -> None:
    class Slow:
        def batches(self, *_a: object) -> Any:
            raise RuntimeError("[HYT00] Query timeout expired")

    monkeypatch.setattr(fabric_sql, "_runner", Slow())
    with pytest.raises(sql.LimitError, match="tempo máximo de 600 s e o Fabric a encerrou"):
        _fabric().frame("SELECT n FROM t")


def test_fabric_fila_e_parar(monkeypatch: pytest.MonkeyPatch) -> None:
    used: list[tuple[str, int]] = []
    real = db_session.slot
    monkeypatch.setattr(
        db_session, "slot", lambda key, name, limit=2: used.append((key, limit)) or real(key, name, limit)
    )
    stop = threading.Event()

    class Stoppable:
        def batches(self, *_a: object) -> Any:
            with db_session.cancellable("Fabric wh", stop.set):
                db_session.cancel("wf")
                assert stop.wait(5)
                raise RuntimeError("Operation cancelled by user")
            yield  # pragma: no cover

    monkeypatch.setattr(fabric_sql, "_runner", Stoppable())
    db_session.enter(db_session.Run("wf", cancelled=stop.is_set))
    with pytest.raises(db_session.StoppedError):
        _fabric(max_parallel=1).frame("SELECT n FROM t")
    assert used == [("fabric:x.fabric/wh", 1)]


def test_fabric_limites_guardados(tmp_path: Path) -> None:
    from prodata.connectors.fabric_store import FabricStore

    store = FabricStore(tmp_path / "fabric", MemorySecretStore(), tmp_path / "cache")
    assert store.limits() == FabricLimits()
    assert store.limits().timeout_seconds == 600
    store.save_limits(FabricLimits(max_rows=1000, require_filter=True))
    assert store.limits().max_rows == 1000
    assert store.sql("w", "i", "srv", "wh").limits.require_filter is True
    (tmp_path / "fabric" / "limites.json").write_text("estragado", encoding="utf-8")
    assert store.limits() == FabricLimits()  # arquivo estragado: os padrões seguros


def test_api_limites_do_fabric_e_selo(client: Any) -> None:
    assert client.get("/api/fabric/limites").json()["timeout_seconds"] == 600
    body = {"timeout_seconds": 300, "max_rows": 0, "require_filter": True, "max_parallel": 2}
    assert client.put("/api/fabric/limites", json=body).json() == body
    res = client.post("/api/queries/check", json={"query": "SELECT a FROM vendas", "kind": "fabric"}).json()
    assert res["required"] is True and res["limits"] == body
    assert client.put("/api/fabric/limites", json={**body, "max_parallel": 99}).status_code == 422
