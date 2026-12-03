"""DuckDB e Polars dão a mesma tabela (spec 054, T05: RF-5421, RF-5422)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from prodata.domain.workflow import Workflow
from prodata.engine import duck
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext


def _data(n: int = 3000, seed: int = 1) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    valor = rng.normal(100, 40, n)
    valor[::53] = np.nan
    return pl.DataFrame(
        {
            "id": range(n),
            "uf": [None if i % 41 == 0 else ("SP", "RJ", "MG", "BA", "AM")[i % 5] for i in range(n)],
            "loja": [int(x) for x in rng.integers(0, 30, n)],
            "valor": [None if i % 37 == 0 else float(v) for i, v in enumerate(valor)],
            "quantidade": [None if i % 29 == 0 else int(i % 17) for i in range(n)],
            "dia": [date(2026, 1 + i % 12, 1 + i % 27) for i in range(n)],
            "ativo": [i % 3 == 0 for i in range(n)],
        }
    ).with_columns(  # o grupo AM só tem vazios aqui: a soma dele é 0 no Polars (e NULL no SQL puro)
        pl.when(pl.col("uf") == "AM").then(None).otherwise(pl.col("quantidade")).alias("parcial")
    )


def _both(tool: str, config: dict[str, Any], inputs: dict[str, pl.DataFrame], tmp: Path) -> None:
    spec = REGISTRY[tool]
    cfg = spec.config.model_validate(config)
    expected = spec.run(NodeContext(inputs, {}, None, tmp), cfg)  # type: ignore[arg-type]
    got = duck.run(tool, NodeContext(inputs, {}, None, tmp), cfg, spec.run, tmp / "duck", 512)  # type: ignore[arg-type]
    assert got is not None, (tool, config)
    assert got.extra["motor"]["nome"] == "DuckDB"
    assert set(got.tables) == set(expected.tables)
    for port, table in expected.tables.items():
        assert_frame_equal(got.tables[port], table, check_exact=False, rel_tol=1e-9), (tool, config, port)


@pytest.mark.parametrize(
    "sorts",
    [
        [{"column": "valor"}],
        [{"column": "uf", "descending": True}, {"column": "valor"}],
        [{"column": "dia"}, {"column": "uf"}],
    ],
)
def test_sort(sorts: list[dict[str, Any]], tmp_path: Path) -> None:
    _both("prep.sort", {"sorts": sorts}, {"in": _data()}, tmp_path)


@pytest.mark.parametrize("keys", [["uf"], ["uf", "loja"], [], ["ativo", "uf"]])
def test_unique(keys: list[str], tmp_path: Path) -> None:
    data = _data()
    _both("prep.unique", {"keys": keys}, {"in": pl.concat([data, data.head(500)])}, tmp_path)


AGGS = [
    {"column": "valor", "agg": "sum", "alias": "soma"},
    {"column": "quantidade", "agg": "sum", "alias": "qtd"},
    {"column": "parcial", "agg": "sum", "alias": "parcial_soma"},
    {"column": "valor", "agg": "mean", "alias": "media"},
    {"column": "quantidade", "agg": "median", "alias": "mediana"},
    {"column": "valor", "agg": "std", "alias": "desvio"},
    {"column": "uf", "agg": "min", "alias": "menor_uf"},
    {"column": "dia", "agg": "max", "alias": "ultimo_dia"},
    {"column": "valor", "agg": "count", "alias": "preenchidos"},
    {"agg": "count_all", "alias": "linhas"},
    {"column": "uf", "agg": "n_unique", "alias": "ufs"},
    {"column": "valor", "agg": "first", "alias": "primeiro"},
    {"column": "uf", "agg": "last", "alias": "ultima_uf"},
]


@pytest.mark.parametrize("group_by", [["uf"], ["loja", "ativo"], []])
def test_summarize(group_by: list[str], tmp_path: Path) -> None:
    _both("transform.summarize", {"group_by": group_by, "aggregations": AGGS}, {"in": _data()}, tmp_path)


def test_summarize_keeps_mode_and_concat_in_polars(tmp_path: Path) -> None:
    spec = REGISTRY["transform.summarize"]
    for agg in ("mode", "concat"):
        cfg = spec.config.model_validate(
            {"group_by": ["uf"], "aggregations": [{"column": "loja", "agg": agg}]}
        )
        assert duck.run("transform.summarize", NodeContext({"in": _data()}, {}, None, tmp_path), cfg, spec.run,  # type: ignore[arg-type]
                        tmp_path / "duck", 512) is None  # fmt: skip


@pytest.mark.parametrize(
    "config",
    [
        {"keys": [{"left": "uf", "right": "uf"}]},
        {"keys": [{"left": "uf", "right": "uf"}, {"left": "loja", "right": "loja"}], "keys_mode": "left"},
        {
            "keys": [{"left": "loja", "right": "loja"}],
            "keys_mode": "right",
            "stack": "LJR",
            "stack_column": "lado",
        },
    ],
)
def test_join(config: dict[str, Any], tmp_path: Path) -> None:
    left = _data(2000, seed=1)
    right = _data(300, seed=2).select("uf", "loja", (pl.col("valor") * 2).alias("meta"), "dia")
    _both("transform.join", config, {"L": left, "R": right}, tmp_path)


def test_join_previous_and_mixed_key_types_stay_in_polars(tmp_path: Path) -> None:
    spec = REGISTRY["transform.join"]
    left, right = _data(200), _data(50).with_columns(pl.col("loja").cast(pl.String))
    mixed = spec.config.model_validate({"keys": [{"left": "loja", "right": "loja"}]})
    assert duck.run("transform.join", NodeContext({"L": left, "R": right}, {}, None, tmp_path), mixed, spec.run,  # type: ignore[arg-type]
                    tmp_path / "duck", 512) is None  # fmt: skip


def test_the_runner_uses_duckdb_in_high_performance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RF-5421, RF-5423: no perfil Alta performance, a caixa grande roda no DuckDB e o relatório diz."""
    monkeypatch.setattr(duck, "MIN_ROWS", 100)
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    buf = _data().write_csv(separator=";").encode()
    import io

    store.save("vendas.csv", io.BytesIO(buf))
    (tmp_path / "exp").mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, tmp_path / "exp")

    def flow(profile: str) -> Workflow:
        return Workflow.model_validate({
            "id": f"duck_{profile}", "name": "DuckDB", "execution": {"profile": profile, "mode": "memory"},
            "nodes": [{"id": "ler", "type": "io.input_data", "config": {"dataset": "vendas.csv"}},
                      {"id": "resumo", "type": "transform.summarize",
                       "config": {"group_by": ["uf"], "aggregations": AGGS}}],
            "edges": [{"id": "e", "source": "ler", "sourceHandle": "out", "target": "resumo", "targetHandle": "in"}],
        })  # fmt: skip

    high = runner.run(flow("high")).node_results["resumo"]
    balanced = runner.run(flow("balanced")).node_results["resumo"]
    assert high.extra["motor"]["nome"] == "DuckDB" and "motor" not in balanced.extra
    assert high.anchors["out"].row_count == balanced.anchors["out"].row_count
    assert_frame_equal(runner.cache.table("duck_high", "resumo", "out"), runner.cache.table("duck_balanced", "resumo", "out"),  # type: ignore[arg-type]
                       check_exact=False, rel_tol=1e-9)  # fmt: skip


@pytest.mark.lento
def test_big_join_spills_to_disk_and_gives_the_same_table(tmp_path: Path) -> None:
    """RF-5421, CA-05 (em escala menor): com pouca memória para o DuckDB, o Join transborda para o disco e dá a mesma
    tabela do Polars."""
    n = 1_500_000
    base = pl.DataFrame({"chave": pl.int_range(0, n, eager=True)})
    left = base.with_columns(pl.format("cliente {} " + "x" * 80, pl.col("chave")).alias("texto"))
    right = base.select(
        ((pl.col("chave") * 7919) % n).alias("chave"),
        pl.format("pedido {} " + "y" * 80, pl.col("chave")).alias("obs"),
    )
    spec = REGISTRY["transform.join"]
    cfg = spec.config.model_validate({"keys": [{"left": "chave", "right": "chave"}]})
    inputs = {"L": left, "R": right}
    got = duck.run(
        "transform.join", NodeContext(inputs, {}, None, tmp_path), cfg, spec.run, tmp_path / "duck", 512
    )  # type: ignore[arg-type]
    assert got is not None and got.extra["motor"]["disco"] > 0
    expected = spec.run(NodeContext(inputs, {}, None, tmp_path), cfg)  # type: ignore[arg-type]
    assert_frame_equal(got.tables["J"], expected.tables["J"])


@pytest.mark.lento
def test_a_result_bigger_than_the_limit_spills_or_gives_the_limit_message(tmp_path: Path) -> None:
    """Um resultado (~470 MB) maior que o limite (256 MB): o DuckDB transborda para o disco e devolve a tabela certa
    (no Linux, em geral) ou desiste; aí a mensagem é a do limite de memória (spec 052), nunca o erro do DuckDB."""
    from prodata.engine.limits import LimitExceededError

    n = 1_500_000
    base = pl.DataFrame({"chave": pl.int_range(0, n, eager=True)})
    left = base.with_columns(pl.format("cliente {} " + "x" * 300, pl.col("chave")).alias("texto"))
    spec = REGISTRY["prep.sort"]
    cfg = spec.config.model_validate({"sorts": [{"column": "texto", "descending": True}]})
    try:
        out = duck.run(
            "prep.sort", NodeContext({"in": left}, {}, None, tmp_path), cfg, spec.run, tmp_path / "duck", 256
        )  # type: ignore[arg-type]
    except LimitExceededError as exc:
        assert "Passou do limite de memória de 256 MB" in str(exc)
        return
    assert out is not None
    table = out.tables["out"]
    assert (
        table.height == n
        and table["texto"].to_list()[:3] == left.sort("texto", descending=True)["texto"].to_list()[:3]
    )


def test_duckdb_out_of_memory_becomes_the_memory_limit_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Quando o DuckDB desiste por memória, a caixa diz o limite (spec 052), com o mesmo texto em qualquer sistema."""
    import duckdb

    from prodata.engine.limits import LimitExceededError

    def out_of_memory(*_a: object, **_k: object) -> pl.DataFrame:
        raise duckdb.OutOfMemoryException("Out of Memory Error: could not allocate block")

    monkeypatch.setattr(duck.Engine, "run", out_of_memory)
    spec = REGISTRY["prep.sort"]
    cfg = spec.config.model_validate({"sorts": [{"column": "x", "descending": False}]})
    ctx = NodeContext({"in": pl.DataFrame({"x": [3, 1, 2]})}, {}, None, tmp_path)
    with pytest.raises(LimitExceededError, match="Passou do limite de memória de 512 MB"):
        duck.run("prep.sort", ctx, cfg, spec.run, tmp_path / "duck", 512)  # type: ignore[arg-type]
