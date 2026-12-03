"""Estimativa da memória antes de ler (spec 053, RF-5301..5304): cada formato, a estimativa rápida, a pergunta."""

from __future__ import annotations

import io
import json
from pathlib import Path

import polars as pl
import pytest

from prodata.connectors import sql
from prodata.connectors.models import Connection
from prodata.domain.workflow import Workflow
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore, estimate
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import read_table
from prodata.nodes import memory_guard
from prodata.nodes.base import NodeContext

ROWS = 150_000


def _reference() -> pl.DataFrame:
    """Dados de referência: texto curto e longo, inteiro, decimal, data e vazios, como uma planilha de vendas."""
    n = ROWS
    return pl.DataFrame(
        {
            "id": range(n),
            "cliente": [f"Cliente {i % 997} da Silva" for i in range(n)],
            "uf": [("SP", "RJ", "MG", "BA", "RS")[i % 5] for i in range(n)],
            "valor": [round(i * 1.37 % 10_000, 2) for i in range(n)],
            "obs": [None if i % 3 else f"observação longa número {i} com mais texto" for i in range(n)],
        }
    ).with_columns(pl.date(2026, 1, 1).dt.offset_by(pl.format("{}d", pl.col("id") % 300)).alias("data"))


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("estimativa")
    df = _reference()
    out = {
        "csv": folder / "vendas.csv",
        "csv1252": folder / "vendas_latin.csv",
        "parquet": folder / "vendas.parquet",
        "arrow": folder / "vendas.arrow",
        "ndjson": folder / "vendas.jsonl",
        "json": folder / "vendas.json",
        "json_grande": folder / "vendas_grande.json",
        "excel": folder / "vendas.xlsx",
    }
    df.write_csv(out["csv"], separator=";")
    out["csv1252"].write_bytes(out["csv"].read_text(encoding="utf-8").encode("cp1252"))
    df.write_parquet(out["parquet"])
    df.write_ipc(out["arrow"], compression="zstd")
    df.write_ndjson(out["ndjson"])
    out["json"].write_text(json.dumps(df.head(20_000).to_dicts(), default=str), encoding="utf-8")
    out["json_grande"].write_text(json.dumps(df.to_dicts(), default=str), encoding="utf-8")  # > 4 MB: amostra
    df.head(20_000).write_excel(out["excel"])
    return out


@pytest.mark.parametrize(
    "kind", ["csv", "csv1252", "parquet", "arrow", "ndjson", "json", "json_grande", "excel"]
)
def test_each_format_is_within_half(files: dict[str, Path], kind: str) -> None:
    """RF-5301 e a meta do plano: a estimativa erra no máximo pela metade nos dados de referência."""
    path = files[kind]
    found = estimate.estimate_file(path, ReadOptions())
    assert found is not None and not found.quick
    real = read_table(path, ReadOptions()).estimated_size()
    assert 0.5 * real <= found.bytes <= 1.5 * real, (kind, found, real)
    assert found.method
    if kind == "json_grande":
        assert found.method.startswith("amostra")
    if kind in ("csv", "csv1252", "ndjson"):
        assert found.factor and found.rows and abs(found.rows - ROWS) < ROWS * 0.2  # linhas pela amostra


def test_quick_estimate_does_not_open_the_file(
    files: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Arquivo que claramente cabe: só o tamanho, sem ler amostra (nada de custo nos arquivos comuns)."""

    def no_read(*_a: object, **_k: object) -> None:
        raise AssertionError("não devia ler a amostra")

    monkeypatch.setattr("prodata.ingestion.readers.read_table", no_read)
    found = estimate.estimate_file(files["csv"], ReadOptions(), budget=8 * 2**30)
    assert found is not None and found.quick and found.report()["rapida"] is True


def test_folder_is_the_sum(files: dict[str, Path], tmp_path: Path) -> None:
    copies = []
    for i in range(3):
        copy = tmp_path / f"vendas_{i}.csv"
        copy.write_bytes(files["csv"].read_bytes())
        copies.append(copy)
    one = estimate.estimate_file(files["csv"], ReadOptions())
    three = estimate.estimate_files(copies, ReadOptions())
    assert one is not None and three is not None
    assert abs(three.bytes - 3 * one.bytes) < one.bytes * 0.1


def test_odd_file_has_no_estimate_and_never_blocks(tmp_path: Path) -> None:
    broken = tmp_path / "quebrado.parquet"
    broken.write_bytes(b"isto nao e parquet")
    assert estimate.estimate_file(broken, ReadOptions(format="parquet")) is None


# ------------------------------------------------------------------ a pergunta, na execução


def _flow(dataset: str, limit: int = 0, mode: str = "memory") -> Workflow:
    """No modo memória, a pergunta (no Automático, o fluxo passaria para o grande volume: ``test_run_mode``)."""
    return Workflow.model_validate(
        {
            "id": "est",
            "name": "Estimativa",
            "nodes": [{"id": "in", "type": "io.input_data", "config": {"dataset": dataset, "limit": limit}}],
            "edges": [],
            "execution": {"mode": mode},
        }
    )


@pytest.fixture
def small_runner(tmp_path: Path, files: dict[str, Path]) -> WorkflowRunner:
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    store.save("vendas.csv", io.BytesIO(files["csv"].read_bytes()))
    (tmp_path / "exp").mkdir()
    # Memória para os resultados de 2 MB: o CSV de referência (dezenas de MB na memória) não cabe.
    return WorkflowRunner(ResultCache(tmp_path / "cache", memory_bytes=2 * 2**20), store, tmp_path / "exp")


def test_source_that_does_not_fit_asks_before_reading(small_runner: WorkflowRunner) -> None:
    """RF-5302: para antes de ler, com a estimativa, o que cabe e a memória do computador."""
    result = small_runner.run(_flow("vendas.csv")).node_results["in"]
    assert result.status == "error"
    ask = result.extra["pergunta_memoria"]
    assert ask["estimado"] > ask["limite"] > 0 and ask["memoria"] > ask["limite"]
    assert ask["metodo"].startswith("amostra") and ask["titulo"] == estimate.TITLE
    assert "Continuar assim mesmo" in (result.error or "") and "limite de linhas" in (result.error or "")
    assert ask["grande_volume"] is True and "modo grande volume" in (result.error or "")  # o CSV lê em partes
    assert small_runner.cache.get("est", "in") is None  # não leu


def test_continue_anyway_reads_and_keeps_the_estimate(small_runner: WorkflowRunner) -> None:
    """Continuar assim mesmo vale para a execução: lê, e a estimativa fica no relatório (RF-5301)."""
    runner = small_runner.with_stores(memory_ok=frozenset({"in"}))
    result = runner.run(_flow("vendas.csv")).node_results["in"]
    assert result.status == "executed", result.error
    assert result.extra["estimativa"]["bytes"] > 0 and result.extra["estimativa"]["fator"]
    again = small_runner.run(_flow("vendas.csv")).node_results["in"]  # na próxima execução, pergunta de novo
    assert "pergunta_memoria" in again.extra or again.status == "cached"


def test_row_limit_never_asks(small_runner: WorkflowRunner) -> None:
    result = small_runner.run(_flow("vendas.csv", limit=100)).node_results["in"]
    assert result.status == "executed", result.error


def test_unattended_stops_with_the_suggestion(small_runner: WorkflowRunner) -> None:
    """RF-5303: agendada ou pela linha de comando, para sem ler, com a estimativa e a sugestão."""
    result = small_runner.run(_flow("vendas.csv"), unattended=True).node_results["in"]
    assert result.status == "error" and "deve ocupar cerca de" in (result.error or "")


def test_file_that_fits_has_no_question_nor_noise(tmp_path: Path, files: dict[str, Path]) -> None:
    """Com a memória normal, o mesmo arquivo lê sem perguntar e sem pagar a amostra (estimativa rápida)."""
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    store.save("vendas.csv", io.BytesIO(files["csv"].read_bytes()))
    (tmp_path / "exp").mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, tmp_path / "exp")
    result = runner.run(_flow("vendas.csv")).node_results["in"]
    assert result.status == "executed" and "estimativa" not in result.extra


# ------------------------------------------------------------------ banco


def _ctx(store: DatasetStore, tmp_path: Path, budget: int, previous: int = 0) -> NodeContext:
    return NodeContext({}, {}, store, tmp_path, memory_budget=budget, previous_bytes=previous)


def test_database_uses_the_previous_run_first(store: DatasetStore, tmp_path: Path) -> None:
    calls: list[str] = []
    sample = pl.DataFrame({"a": range(1000)})

    def count() -> int:
        calls.append("count")
        return 10

    ctx = _ctx(store, tmp_path, budget=2**30, previous=5 * 2**30)
    with pytest.raises(Exception, match="tamanho na execução anterior"):
        memory_guard.check_query(ctx, 0, sample=lambda _n: sample, count=count)
    assert calls == []  # sem custo: nem contou


def test_database_counts_rows_times_the_sample(store: DatasetStore, tmp_path: Path) -> None:
    sample = pl.DataFrame({"texto": ["x" * 100] * 1000})
    per_row = sample.estimated_size() / 1000
    ctx = _ctx(store, tmp_path, budget=2**40)
    report = memory_guard.check_query(ctx, 0, sample=lambda _n: sample, count=lambda: 1_000_000)
    assert report is not None and abs(report["bytes"] - per_row * 1_000_000) < per_row * 10
    assert (
        memory_guard.check_query(ctx, 0, sample=lambda _n: sample, count=lambda: None) is None
    )  # sem estimativa


def test_count_rows_only_on_postgres() -> None:
    """Sem um limite de tempo seguro pelo driver, os outros bancos ficam sem estimativa (não conta)."""
    mssql = Connection(id="c1", name="SQL Server", kind="mssql", host="h", database="d", user="u")
    assert sql.count_rows(mssql, "", "SELECT * FROM t") is None


def test_count_rows_on_postgres_is_read_only_with_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake(uri: str, query: str, pre: list[str] | None) -> pl.DataFrame:
        seen.update(query=query, pre=pre)
        return pl.DataFrame({"n": [42]})

    monkeypatch.setattr(sql, "_execute", fake)
    monkeypatch.setattr(sql, "ensure_reachable", lambda _c: None)
    pg = Connection(id="c2", name="Postgres", kind="postgres", host="h", database="d", user="u")
    assert sql.count_rows(pg, "", "SELECT * FROM vendas") == 42
    assert "COUNT(*)" in str(seen["query"])
    pre = seen["pre"]
    assert isinstance(pre, list) and "SET default_transaction_read_only = on" in pre
    assert any("statement_timeout" in p for p in pre)
    with pytest.raises(Exception, match="SELECT"):
        sql.count_rows(pg, "", "DELETE FROM vendas")  # só leitura, sempre


def test_folder_that_does_not_fit_asks(tmp_path: Path, files: dict[str, Path]) -> None:
    """Pasta de arquivos (RF-5301): a soma dos arquivos, com a mesma pergunta."""
    from prodata.ingestion.folders import FOLDER_PREFIX, FolderSource

    folder = tmp_path / "vendas"
    folder.mkdir()
    for i in range(2):
        (folder / f"vendas_{i}.csv").write_bytes(files["csv"].read_bytes())
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    saved = store.folders.save(
        FolderSource(name="Vendas", folder=str(folder), pattern="*.csv", delimiter=";")
    )
    (tmp_path / "exp").mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache", memory_bytes=2 * 2**20), store, tmp_path / "exp")
    result = runner.run(_flow(FOLDER_PREFIX + saved.id)).node_results["in"]
    assert result.status == "error" and result.extra["pergunta_memoria"]["metodo"].startswith("2 arquivos")
    ok = (
        runner.with_stores(memory_ok=frozenset({"in"}))
        .run(_flow(FOLDER_PREFIX + saved.id))
        .node_results["in"]
    )
    assert ok.status == "executed", ok.error
    assert ok.extra["estimativa"]["bytes"] > 0
