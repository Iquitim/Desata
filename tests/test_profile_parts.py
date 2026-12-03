"""O perfil por agregações (spec 053, RF-5316) dá o mesmo que o perfil de antes, para a tabela na memória e para a
que é lida do disco em partes."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

import perfil_referencia as reference
from prodata.engine import profiling, table_parts
from prodata.engine.table_parts import Parts


def _varied(n: int = 5000) -> pl.DataFrame:
    rng = np.random.default_rng(53)
    floats = rng.normal(100, 30, n)
    floats[::97] = np.nan
    floats[::211] = np.inf
    edges = np.linspace(0.0, 80.0, 9)  # valores exatamente nas bordas das faixas
    on_edges = np.concatenate([edges, rng.uniform(0, 80, n - edges.size)])
    # Faixa estreita: a conta (valor - mínimo) / largura × 8 cai na faixa de cima nas bordas, e o numpy corrige.
    narrow = np.linspace(23.64324940051347, 23.64424940051347, 9)
    narrow = np.concatenate([narrow, np.nextafter(narrow, -np.inf), np.nextafter(narrow, np.inf)])
    narrow = np.concatenate([narrow, rng.uniform(narrow.min(), narrow.max(), n - narrow.size)])
    # E o contrário: aqui a conta cai na faixa de baixo de quem está na borda.
    wide = np.linspace(-675.879493494218, 241.2882879818569, 9)
    wide = np.concatenate([wide, np.nextafter(wide, -np.inf), np.nextafter(wide, np.inf)])
    wide = np.concatenate([wide, rng.uniform(wide.min(), wide.max(), n - wide.size)])
    return pl.DataFrame(
        {
            "inteiro": rng.integers(-50, 50, n),
            "decimal": floats,
            "borda": on_edges,
            "estreita": narrow,
            "larga": wide,
            "uf": [("SP", "SP ", "  ", "", " RJ", None, "MG")[i % 7] for i in range(n)],
            "nome": [f"cliente {i % 13}" if i % 5 else None for i in range(n)],
            "data": [date(2026, 1 + i % 12, 1 + i % 28) for i in range(n)],
            "sim": [i % 3 == 0 for i in range(n)],
            "constante": [7.5] * n,
            "quase": [1.00001 + (i % 2) * 0.00001 for i in range(n)],  # iguais depois de arredondar
            "vazia": pl.Series([None] * n, dtype=pl.Float64),
            "texto_vazio": [None] * n,
        }
    ).with_columns(
        pl.Series("dinheiro", [Decimal(f"{i % 1000}.25") for i in range(n)], dtype=pl.Decimal(10, 2))
    )


def _same(new: dict[str, Any], old: dict[str, Any]) -> None:
    assert new.keys() == old.keys()
    for key in new:
        a, b = new[key], old[key]
        if isinstance(a, float) and isinstance(b, float):
            assert math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-4), key  # a soma do numpy é em pares
        elif isinstance(a, dict):
            _same(a, b)
        elif isinstance(a, list):
            assert len(a) == len(b), key
            for x, y in zip(a, b, strict=True):
                _same(x, y) if isinstance(x, dict) else None
                assert isinstance(x, dict) or x == y, key
        else:
            assert a == b, (key, a, b)


@pytest.mark.parametrize("rows", [5000, 3, 1])
@pytest.mark.parametrize("batch", [100_000, 777])
def test_profile_matches_the_previous_one(rows: int, batch: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Num lote só e em vários lotes (as contas juntadas lote a lote dão o mesmo)."""
    monkeypatch.setattr(table_parts, "BATCH_ROWS", batch)
    df = _varied(5000).head(rows)
    new = profiling.profile(df)
    assert new["row_count"] == rows and new["col_count"] == df.width
    for got, col in zip(new["columns"], df.columns, strict=True):
        _same(got, reference.profile_column(df[col]))


def test_histogram_counts_are_exactly_numpys() -> None:
    """As contagens das faixas, inclusive dos valores na borda, são as do ``numpy.histogram``."""
    df = _varied()
    for name in ("inteiro", "decimal", "borda", "estreita", "larga", "dinheiro"):
        values = df[name].drop_nulls().cast(pl.Float64).to_numpy()
        values = values[np.isfinite(values)]
        expected, _ = np.histogram(values, bins=profiling.HISTOGRAM_BINS)
        got = [b["count"] for b in profiling.profile_column(df[name])["histogram"]]
        assert got == expected.tolist(), name


def test_empty_table_and_no_columns() -> None:
    empty = profiling.profile(_varied().head(0))
    assert empty["row_count"] == 0 and all(
        c["ok_pct"] == 100.0 and not c["histogram"] for c in empty["columns"]
    )
    assert profiling.profile(pl.DataFrame()) == {"row_count": 0, "col_count": 0, "columns": []}


def test_from_disk_is_the_same_as_in_memory(tmp_path: Path) -> None:
    df = _varied()
    path = tmp_path / "saida.arrow"
    df.write_ipc(path, compression="zstd")
    assert profiling.profile(Parts.on_disk(path)) == profiling.profile(df)


def test_ties_in_the_top_values_are_alphabetical() -> None:
    column = profiling.profile_column(pl.Series("x", ["b", "a", "c", "a", "b", "c", "d"]))
    assert [h["label"] for h in column["histogram"]] == ["a", "b", "c", "d"]


def test_median_by_narrower_ranges_is_exact(monkeypatch: pytest.MonkeyPatch) -> None:
    """Com poucos valores guardados por vez, a mediana sai de faixas cada vez mais finas e continua exata (a do numpy),
    também com muitos repetidos no meio e com total par e ímpar."""
    monkeypatch.setattr(profiling, "MEDIAN_KEEP", 10)
    monkeypatch.setattr(table_parts, "BATCH_ROWS", 777)
    rng = np.random.default_rng(5)
    cases = {
        "normal": rng.normal(0, 1, 20_001),
        "par": rng.exponential(3, 20_000),
        "repetidos": np.concatenate([np.full(15_000, 2.5), rng.uniform(0, 5, 5_000)]),
        "inteiros": rng.integers(0, 50, 9_999).astype(float),
    }
    for name, values in cases.items():
        got = profiling.profile_column(pl.Series(name, values))["stats"]["median"]
        assert got == round(float(np.median(values)), 4), name


def test_distinct_and_top_values_across_many_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    """As contagens juntadas de tempos em tempos dão o mesmo que contar tudo de uma vez."""
    monkeypatch.setattr(table_parts, "BATCH_ROWS", 500)
    values = pl.Series("x", [f"v{(i * 7919) % 3001}" for i in range(60_000)] + [None] * 10)
    column = profiling.profile_column(values)
    assert column["unique_count"] == values.n_unique()
    expected = values.drop_nulls().value_counts().sort(["count", "x"], descending=[True, False]).head(6)
    assert [(h["label"], h["count"]) for h in column["histogram"]] == expected.rows()


def test_median_ignores_values_outside_the_earlier_ranges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Os valores do meio caem na primeira faixa fina do segundo nível: os de baixo (fora da faixa do primeiro nível)
    não podem entrar na conta."""
    monkeypatch.setattr(profiling, "MEDIAN_KEEP", 50)
    rng = np.random.default_rng(11)
    values = np.concatenate([
        rng.uniform(0, 999, 5000), 1000 + rng.uniform(0, 1e-4, 40), 1000.5 + rng.uniform(0, 0.1, 30),
        rng.uniform(1002, 4095, 5000), [0.0, 4096.0],
    ])  # fmt: skip
    assert profiling.profile_column(pl.Series("x", values))["stats"]["median"] == round(
        float(np.median(values)), 4
    )
