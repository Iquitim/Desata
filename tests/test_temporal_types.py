"""Spec 062, T01: hora e duração têm tipo próprio (RF-6201), sem quebrar o que já existia."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

import polars as pl
import pytest

from prodata.domain.schemas import ColumnSpec
from prodata.engine.profiling import schema_of, simple_type
from prodata.engine.schema_drift import diff
from prodata.nodes import REGISTRY, NodeContext

FRAME = pl.DataFrame(
    {
        "dia": [date(2026, 12, 8), date(2026, 12, 9)],
        "momento": [datetime(2026, 12, 8, 14, 30), datetime(2026, 12, 9, 8, 5)],
        "hora": [time(14, 30), time(8, 5)],
        "duracao": [timedelta(hours=10), timedelta(hours=1, minutes=15)],
    }
)


def test_cada_tipo_de_tempo_tem_nome_proprio() -> None:
    assert [c["type"] for c in schema_of(FRAME)] == ["Date", "Datetime", "Time", "Duration"]
    assert simple_type(pl.Duration("ms")) == "Duration"
    assert simple_type(pl.Datetime("ms", "UTC")) == "Datetime"


def test_esquema_lembrado_na_098_nao_acusa_mudanca() -> None:
    """Até a 0.9.8 a hora e a duração eram lembradas como "Date": abrir o fluxo não pode avisar mudança falsa."""
    old = [ColumnSpec(name="hora", type="Date"), ColumnSpec(name="duracao", type="Date")]
    new = [ColumnSpec(name="hora", type="Time"), ColumnSpec(name="duracao", type="Duration")]
    assert diff(old, new).empty


def test_mudanca_de_verdade_continua_acusada() -> None:
    old = [ColumnSpec(name="hora", type="Time"), ColumnSpec(name="valor", type="Date")]
    new = [ColumnSpec(name="hora", type="String"), ColumnSpec(name="valor", type="Int64")]
    changed = {r.name: (r.old, r.new) for r in diff(old, new).retyped}
    assert changed == {"hora": ("Time", "String"), "valor": ("Date", "Int64")}


def _summarize(column: str, agg: str) -> Any:
    spec = REGISTRY["transform.summarize"]
    cfg = spec.config.model_validate({"aggregations": [{"column": column, "agg": agg, "alias": "r"}]})
    out = spec.run(NodeContext({"in": FRAME}, {}, None, None), cfg)  # type: ignore[arg-type]
    return out.tables["out"]["r"][0]


def test_summarize_soma_e_media_de_duracao() -> None:
    assert _summarize("duracao", "sum") == timedelta(hours=11, minutes=15)
    assert _summarize("duracao", "mean") == timedelta(hours=5, minutes=37, seconds=30)


def test_summarize_hora_media_e_minima() -> None:
    assert _summarize("hora", "min") == time(8, 5)
    assert _summarize("hora", "mean") == time(11, 17, 30)


@pytest.mark.parametrize(("column", "agg", "name"), [("hora", "sum", "hora"), ("duracao", "std", "duração")])
def test_summarize_recusa_o_que_nao_faz_sentido_com_nome_em_portugues(
    column: str, agg: str, name: str
) -> None:
    with pytest.raises(ValueError, match=f"que é de {name}"):
        _summarize(column, agg)
