"""Perfil de colunas: barra de qualidade (OK/vazio/nulo), estatísticas e histogramas.

Calculado lote a lote (spec 053, RF-5316): a mesma conta para a tabela na memória (em fatias) e para a que está no
disco (``table_parts``), que nunca vem inteira para a memória. Contagens, mínimo, máximo e soma são somados; média e
desvio, juntados pela fórmula de Chan; as faixas do histograma, contadas com as bordas do numpy; a mediana exata sai de
faixas cada vez mais finas; os valores diferentes e os mais comuns, de contagens juntadas de tempos em tempos (guardam
os valores diferentes, nunca a tabela).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import polars as pl

from prodata.engine.as_text import text_series
from prodata.engine.table_parts import Counter, Parts

HISTOGRAM_BINS = 8
TOP_VALUES = 6
NUMERIC = ("Int64", "Float64")
MEDIAN_BINS = 4096  # faixas da busca da mediana
MEDIAN_KEEP = 200_000  # com até tantos valores perto do meio, eles são guardados e ordenados


def simple_type(dtype: pl.DataType) -> str:
    if dtype.is_integer():
        return "Int64"
    if dtype.is_float() or dtype.is_decimal():
        return "Float64"
    if dtype == pl.Boolean:
        return "Boolean"
    if isinstance(dtype, pl.Datetime):  # spec 040: data e hora tem calendário com hora no Filter básico
        return "Datetime"
    # Spec 062 (RF-6201): hora do dia e duração têm nome próprio; antes caíam em "Date" e a tela as tratava como data.
    if dtype == pl.Time:
        return "Time"
    if isinstance(dtype, pl.Duration):
        return "Duration"
    if dtype.is_temporal():
        return "Date"
    return "String"


def schema_of(df: pl.DataFrame) -> list[dict[str, str]]:
    return [{"name": name, "type": simple_type(dtype)} for name, dtype in df.schema.items()]


def _pct(part: int, total: int) -> float:
    return round(part / total * 100, 1) if total else 0.0


def _finite(series: pl.Series) -> np.ndarray:
    values = series.drop_nulls().cast(pl.Float64).to_numpy()
    return values[np.isfinite(values)]


@dataclass
class _Column:
    """O que se junta de cada coluna, lote a lote."""

    kind: str
    nulls: int = 0
    empties: int = 0
    padded: int = 0
    values: Counter = field(default_factory=Counter)
    # números finitos: quantos, menor, maior, soma, média e soma dos quadrados dos desvios (Chan)
    count: int = 0
    low: float = float("inf")
    high: float = float("-inf")
    total: float = 0.0
    mean: float = 0.0
    m2: float = 0.0

    def add(self, series: pl.Series) -> None:
        self.nulls += series.null_count()
        self.values.add(series if self.kind in NUMERIC else text_series(series))
        if self.kind == "String":
            text = series.drop_nulls().cast(pl.String)
            stripped = text.str.strip_chars()
            self.empties += int(stripped.eq("").sum())
            # Espaço sobrando no início ou no fim (spec 018): "SP " não casa com "SP" num Join ou filtro.
            self.padded += int(((text != stripped) & stripped.ne("")).sum())
        elif self.kind in NUMERIC:
            self._add_numbers(_finite(series))

    def _add_numbers(self, values: np.ndarray) -> None:
        n = int(values.size)
        if not n:
            return
        mean = float(values.mean())
        m2 = float(((values - mean) ** 2).sum())
        delta = mean - self.mean
        both = self.count + n
        self.mean += delta * n / both
        self.m2 += m2 + delta * delta * self.count * n / both
        self.count = both
        self.low = min(self.low, float(values.min()))
        self.high = max(self.high, float(values.max()))
        self.total += float(values.sum())


def _first_pass(parts: Parts, kinds: dict[str, str]) -> tuple[int, dict[str, _Column]]:
    columns = {name: _Column(kind) for name, kind in kinds.items()}
    rows = 0
    for batch in parts.batches():
        rows += batch.height
        for name, column in columns.items():
            column.add(batch[name])
    return rows, columns


def _bins(values: np.ndarray, low: float, high: float, bins: int) -> np.ndarray:
    """A faixa de cada valor entre ``low`` e ``high``. Sempre na ordem dos valores (quem é menor nunca cai numa faixa
    acima), mesmo com o arredondamento: é o que a busca da mediana precisa."""
    index = ((values - low) / (high - low) * bins).astype(np.int64)
    return np.clip(index, 0, bins - 1)


def _second_pass(
    parts: Parts, numbers: dict[str, _Column]
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """As contagens do histograma (com as bordas do numpy) e as faixas finas da busca da mediana."""
    edges = {n: np.linspace(c.low, c.high, HISTOGRAM_BINS + 1) for n, c in numbers.items()}
    hist = {n: np.zeros(HISTOGRAM_BINS, dtype=np.int64) for n in numbers}
    fine = {n: np.zeros(MEDIAN_BINS, dtype=np.int64) for n in numbers}
    for batch in parts.batches(list(numbers)):
        for name, column in numbers.items():
            values = _finite(batch[name])
            if not values.size:
                continue
            hist[name] += np.histogram(values, bins=edges[name])[0]
            fine[name] += np.bincount(
                _bins(values, column.low, column.high, MEDIAN_BINS), minlength=MEDIAN_BINS
            )
    return hist, fine


Level = tuple[float, float, int, int]  # faixa (de, até), a primeira e a última das faixas finas guardadas


def _inside(values: np.ndarray, levels: list[Level]) -> np.ndarray:
    for low, high, first, last in levels:
        index = _bins(values, low, high, MEDIAN_BINS)
        values = values[(index >= first) & (index <= last)]
    return values


def _median(parts: Parts, name: str, column: _Column, fine: np.ndarray) -> float:
    """A mediana exata (a do numpy: no total par, a média dos dois do meio). As faixas finas dizem onde estão os
    valores do meio; com muitos valores ali, só esse pedaço é dividido de novo, até sobrarem poucos."""
    n = column.count
    ranks = sorted({(n - 1) // 2, n // 2})
    levels: list[Level] = []
    low, high, counts, before = column.low, column.high, fine, 0
    while True:
        cumulative = np.cumsum(counts)
        first = int(np.searchsorted(cumulative, ranks[0] - before, side="right"))
        last = int(np.searchsorted(cumulative, ranks[-1] - before, side="right"))
        under = int(cumulative[first - 1]) if first else 0
        inside = int(cumulative[last]) - under
        levels.append((low, high, first, last))
        before += under
        lo = low + (high - low) * first / MEDIAN_BINS
        hi = low + (high - low) * (last + 1) / MEDIAN_BINS
        if inside <= MEDIAN_KEEP or not lo < hi:
            if inside > MEDIAN_KEEP:  # a faixa não se divide mais: os valores do meio são o mesmo número
                return lo
            picked = np.concatenate([_inside(_finite(b[name]), levels) for b in parts.batches([name])])
            ordered = np.sort(picked)
            return float(np.mean([ordered[r - before] for r in ranks]))
        counts = np.zeros(MEDIAN_BINS, dtype=np.int64)
        for batch in parts.batches([name]):
            values = _inside(_finite(batch[name]), levels)
            if values.size:
                counts += np.bincount(_bins(values, lo, hi, MEDIAN_BINS), minlength=MEDIAN_BINS)
        low, high = lo, hi


def _numeric_profile(
    parts: Parts, name: str, column: _Column, hist: np.ndarray | None, fine: np.ndarray | None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not column.count:
        return {}, []
    stats = {
        "min": round(column.low, 4),
        "max": round(column.high, 4),
        "mean": round(column.mean, 4),
        "median": round(_median(parts, name, column, fine) if fine is not None else column.low, 4),
        "std": round(float(np.sqrt(column.m2 / column.count)), 4),  # da população, como o numpy
        "sum": round(column.total, 4),
    }
    if stats["min"] == stats["max"] or hist is None:
        only = stats["min"]
        return stats, [{"label": f"{only:g}", "lo": only, "hi": only, "count": column.count, "pct": 100.0}]
    edges = np.linspace(column.low, column.high, HISTOGRAM_BINS + 1)
    peak = max(int(hist.max()), 1)
    return stats, [
        {
            # os limites vão como número: a tela formata com o separador decimal escolhido (spec 038)
            "label": f"{edges[b]:,.4g} – {edges[b + 1]:,.4g}",
            "lo": float(edges[b]),
            "hi": float(edges[b + 1]),
            "count": int(c),
            "pct": _pct(int(c), peak),
        }
        for b, c in enumerate(hist)
    ]


def _categorical_profile(counts: pl.DataFrame) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Os valores mais comuns; empates em ordem alfabética."""
    top = counts.drop_nulls("v").sort(["c", "v"], descending=[True, False]).head(TOP_VALUES).rows()
    if not top:
        return {}, []
    peak = max(int(top[0][1]), 1)
    hist = [{"label": str(v)[:40], "count": int(c), "pct": _pct(int(c), peak)} for v, c in top]
    return {"top": str(top[0][0]), "top_count": int(top[0][1])}, hist


def profile(source: pl.DataFrame | Parts) -> dict[str, Any]:
    """O perfil da tabela (na memória, ou partes que leem do disco lote a lote)."""
    parts = source if isinstance(source, Parts) else Parts.of(source)
    kinds = {name: simple_type(dtype) for name, dtype in parts.schema.items()}
    rows, columns = _first_pass(parts, kinds)
    oks = {n: max(0, rows - c.nulls - c.empties) for n, c in columns.items()}
    numbers = {
        n: c for n, c in columns.items() if c.kind in NUMERIC and oks[n] and c.count and c.low < c.high
    }
    hist, fine = _second_pass(parts, numbers) if numbers else ({}, {})
    out = []
    for name, column in columns.items():
        ok = oks[name]
        counts = column.values.result()
        stats: dict[str, Any] = {}
        histogram: list[dict[str, Any]] = []
        if ok:
            if column.kind in NUMERIC:
                stats, histogram = _numeric_profile(parts, name, column, hist.get(name), fine.get(name))
            else:
                stats, histogram = _categorical_profile(counts)
        out.append(
            {
                "name": name,
                "type": column.kind,
                "raw_type": str(parts.schema[name]),
                "total": rows,
                "ok_count": ok,
                "null_count": column.nulls,
                "empty_count": column.empties,
                "padded_count": column.padded,
                "ok_pct": _pct(ok, rows) if rows else 100.0,
                "null_pct": _pct(column.nulls, rows),
                "empty_pct": _pct(column.empties, rows),
                "unique_count": counts.height,
                "stats": stats,
                "histogram": histogram,
            }
        )
    return {"row_count": rows, "col_count": len(columns), "columns": out}


def profile_column(series: pl.Series) -> dict[str, Any]:
    column: dict[str, Any] = profile(series.to_frame())["columns"][0]
    return column
