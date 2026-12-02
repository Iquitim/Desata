"""Grande volume e memória dão a mesma tabela (spec 053, RF-5313, CA-05), caixa por caixa.

A entrada da versão em partes vem de um Parquet lido com ``scan_parquet`` e o plano roda no motor em partes do
Polars (``engine="streaming"``), como no modo grande volume. A comparação é exata: mesmas colunas, mesmos tipos, mesma
ordem de linhas.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from prodata.nodes.base import NotStreamableError

N = 3000


def _reference(n: int = N, offset: int = 0) -> pl.DataFrame:
    names = [
        "São Paulo",
        "  rio de janeiro ",
        "",
        None,
        "BELO   HORIZONTE",
        "Curitiba",
        "são luís",
        "Salvador",
    ]
    return pl.DataFrame(
        {
            "id": [i + offset for i in range(n)],
            "nome": [names[i % len(names)] for i in range(n)],
            "valor": [None if i % 11 == 0 else round((i * 37 % 1000) / 7, 3) for i in range(n)],
            "qtd": [None if i % 13 == 0 else i % 40 for i in range(n)],
            "data": [date(2026, 1 + i % 12, 1 + i % 28) for i in range(n)],
            "momento": [datetime(2026, 3, 1 + i % 10, i % 24, i % 60) for i in range(n)],
            "ativo": [None if i % 17 == 0 else i % 3 == 0 for i in range(n)],
            "codigo": [f"{i % 500:04d}" for i in range(n)],
            "partes": [
                None if i % 19 == 0 else ", ".join(f"p{j}" for j in range(i % 4 + 1)) for i in range(n)
            ],
        }
    )


@pytest.fixture
def parquet(tmp_path: Path) -> Path:
    path = tmp_path / "entrada.parquet"
    _reference().write_parquet(path, row_group_size=500)  # vários grupos: o motor lê em partes de verdade
    return path


def _both(
    store: DatasetStore, tmp_path: Path, tool: str, config: dict[str, Any], inputs: dict[str, Path]
) -> tuple[dict[str, pl.DataFrame], dict[str, pl.DataFrame]]:
    spec = REGISTRY[tool]
    assert spec.lazy is not None, f"{tool} não tem versão em partes"
    cfg = spec.config.model_validate(config)
    eager = spec.run(
        NodeContext({p: pl.read_parquet(f) for p, f in inputs.items()}, {}, store, tmp_path), cfg
    )
    ctx = NodeContext({}, {}, store, tmp_path, lazy_inputs={p: pl.scan_parquet(f) for p, f in inputs.items()})
    planned = spec.lazy(ctx, cfg)
    lazy = {p: lf.collect(engine="streaming") for p, lf in planned.tables.items()}
    for con in ctx.keep_alive:
        con.close()
    return eager.tables, lazy


def _same(eager: dict[str, pl.DataFrame], lazy: dict[str, pl.DataFrame]) -> None:
    assert set(eager) == set(lazy)
    for port, df in eager.items():
        assert_frame_equal(lazy[port], df, check_exact=True), port
        assert df.height or port in ("F", "D", "L", "R"), "o caso de teste devia ter linhas"


CASES: list[tuple[str, dict[str, Any]]] = [
    ("prep.filter", {"column": "valor", "operator": ">", "value": "50"}),
    ("prep.filter", {"column": "valor", "operator": "<=", "value": "12,5"}),
    ("prep.filter", {"column": "nome", "operator": "contains", "value": "SÃO"}),
    ("prep.filter", {"column": "nome", "operator": "starts_with", "value": "  rio"}),
    ("prep.filter", {"column": "nome", "operator": "is_empty"}),
    ("prep.filter", {"column": "nome", "operator": "is_not_null"}),
    ("prep.filter", {"column": "data", "operator": ">=", "value": "01/06/2026"}),
    ("prep.filter", {"column": "momento", "operator": "==", "value": "05/03/2026"}),
    ("prep.filter", {"column": "ativo", "operator": "==", "value": "sim"}),
    ("prep.filter", {"column": "codigo", "operator": "==", "value": "0042"}),
    ("prep.filter", {"mode": "expression", "expression": "[qtd] * 2 > 50 OR IsNull([valor])"}),
    ("prep.filter", {"mode": "expression", "expression": "Contains(Lowercase([nome]), 'são') AND [ativo]"}),
    ("prep.formula", {"formulas": [{"column": "total", "expression": "[valor] * [qtd]"}]}),
    (
        "prep.formula",
        {
            "formulas": [
                {"column": "maior", "expression": "Uppercase(Trim([nome]))"},
                {"target": "existing", "existing": "qtd", "type": "Float64", "expression": "[qtd] / 3"},
                {"column": "mes", "type": "Int64", "expression": "Month([data])"},
                {"column": "rotulo", "expression": "IIF([valor] > 100, Concat([maior], '!'), 'pequeno')"},
            ]
        },
    ),
    ("prep.formula", {"formulas": [{"column": "parte_do_total", "expression": "[valor] / Sum([valor])"}]}),
    ("prep.cleanse", {}),
    (
        "prep.cleanse",
        {
            "collapse_whitespace": True,
            "case_mode": "title",
            "replace_null_string": True,
            "replace_null_numeric": True,
            "numeric_default": 7,
        },
    ),
    ("prep.unique", {"keys": ["nome"]}),
    ("prep.unique", {"keys": ["nome", "ativo"]}),
    ("prep.unique", {}),
    ("prep.sort", {"sorts": [{"column": "valor", "descending": True}, {"column": "nome"}]}),
    ("prep.sort", {"sorts": [{"column": "ativo"}]}),  # muitos empates: a ordem de chegada se mantém
    ("prep.sample", {"mode": "first", "n": 10}),
    ("prep.sample", {"mode": "last", "n": 7}),
    ("prep.text_to_columns", {"column": "partes", "delimiter": ","}),
    ("prep.text_to_columns", {"column": "partes", "delimiter": ",", "max_parts": 2, "keep_original": True}),
    ("prep.text_to_columns", {"column": "partes", "delimiter": ",", "mode": "rows"}),
]


@pytest.mark.parametrize(("tool", "config"), CASES, ids=[f"{t}-{i}" for i, (t, _) in enumerate(CASES)])
def test_same_table_in_both_modes(
    store: DatasetStore, tmp_path: Path, parquet: Path, tool: str, config: dict[str, Any]
) -> None:
    _same(*_both(store, tmp_path, tool, config, {"in": parquet}))


@pytest.mark.parametrize(
    "config",
    [{}, {"source_column": "origem"}, {"mode": "by_position"}],
    ids=["nome", "origem", "posicao"],
)
def test_union_same_in_both_modes(
    store: DatasetStore, tmp_path: Path, parquet: Path, config: dict[str, Any]
) -> None:
    other = tmp_path / "outra.parquet"
    second = _reference(500, offset=10_000)
    if config.get("mode") != "by_position":
        second = second.drop("codigo").with_columns(pl.lit("x").alias("so_na_segunda"))
    second.write_parquet(other)
    _same(*_both(store, tmp_path, "transform.union", config, {"in1": parquet, "in2": other}))


def test_random_sample_says_it_needs_the_whole_table(
    store: DatasetStore, tmp_path: Path, parquet: Path
) -> None:
    """RF-5314: a configuração que precisa da tabela inteira diz por quê, para a tela mostrar antes de executar."""
    with pytest.raises(NotStreamableError, match="tabela inteira"):
        _both(store, tmp_path, "prep.sample", {"mode": "random", "n": 10}, {"in": parquet})


def test_errors_are_the_same_before_reading(store: DatasetStore, tmp_path: Path, parquet: Path) -> None:
    """Coluna que não existe: a mesma mensagem nos dois modos, já ao montar o plano."""
    for tool, config in [
        ("prep.filter", {"column": "nao_existe", "operator": "==", "value": "1"}),
        ("prep.sort", {"sorts": [{"column": "nao_existe"}]}),
        ("prep.unique", {"keys": ["nao_existe"]}),
        ("prep.formula", {"formulas": [{"column": "x", "expression": "[nao_existe] + 1"}]}),
    ]:
        spec = REGISTRY[tool]
        cfg = spec.config.model_validate(config)
        with pytest.raises(ValueError) as eager:
            spec.run(NodeContext({"in": pl.read_parquet(parquet)}, {}, store, tmp_path), cfg)
        lazy_ctx = NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": pl.scan_parquet(parquet)})
        with pytest.raises(ValueError) as lazy:
            spec.lazy(lazy_ctx, cfg)  # type: ignore[misc]
        assert str(lazy.value) == str(eager.value), tool


def test_catalog_marks_streaming_tools() -> None:
    """RF-5313: a lista das compatíveis fica no catálogo de cada ferramenta (``streaming``)."""
    described = {s.type: s.describe()["streaming"] for s in REGISTRY.values()}
    for tool in ("prep.filter", "prep.formula", "prep.sort", "transform.union"):
        assert described[tool] is True
    assert described["prep.multirow"] is False  # precisa da tabela inteira (RF-5314)


def test_uncommon_types_survive_the_trip_through_duckdb(store: DatasetStore, tmp_path: Path) -> None:
    """A Formula e o Filter por expressão passam a tabela pelo DuckDB: cada coluna volta com o tipo exato que tinha."""
    from datetime import time, timedelta
    from decimal import Decimal

    path = tmp_path / "tipos.parquet"
    pl.DataFrame(
        {
            "n": [1, 2, 3, 4],
            "hora": [time(8, 30), time(12), None, time(23, 59, 59)],
            "duracao": [timedelta(minutes=5), None, timedelta(hours=2), timedelta(seconds=1)],
            "preco": pl.Series(
                [Decimal("1.50"), Decimal("22.10"), None, Decimal("0.01")], dtype=pl.Decimal(10, 2)
            ),
            "quando": pl.Series(
                [datetime(2026, 1, 1, 10), None, datetime(2026, 6, 1, 9), datetime(2026, 12, 31, 23)]
            ).dt.replace_time_zone("America/Sao_Paulo"),
            "grupo": pl.Series(["a", "b", "a", None], dtype=pl.Categorical),
            "pequeno": pl.Series([1, 2, 3, 255], dtype=pl.UInt8),
            "lista": [["x", "y"], [], None, ["z"]],
        }
    ).write_parquet(path)
    for tool, config in [
        ("prep.formula", {"formulas": [{"column": "dobro", "expression": "[n] * 2"}]}),
        ("prep.filter", {"mode": "expression", "expression": "[n] >= 2"}),
    ]:
        _same(*_both(store, tmp_path, tool, config, {"in": path}))


def test_computed_columns_stay_on_their_rows_in_big_tables(store: DatasetStore, tmp_path: Path) -> None:
    """As colunas que o DuckDB calcula voltam ao lado das originais, linha a linha: com 300 mil linhas em 30 partes,
    cada linha fica com o próprio valor (a fórmula usa o id, então uma linha fora do lugar aparece)."""
    path = tmp_path / "grande.parquet"
    n = 300_000
    pl.DataFrame({"id": range(n), "texto": [f"linha {i}" for i in range(n)]}).write_parquet(
        path, row_group_size=10_000
    )
    double = {"formulas": [{"column": "dobro", "type": "Int64", "expression": "[id] * 2"}]}
    eager, lazy = _both(store, tmp_path, "prep.formula", double, {"in": path})
    _same(eager, lazy)
    out = lazy["out"]
    assert out.height == n and (out["dobro"] == out["id"] * 2).all()
    _same(
        *_both(
            store,
            tmp_path,
            "prep.filter",
            {"mode": "expression", "expression": "Mod([id], 7) = 3"},
            {"in": path},
        )
    )
