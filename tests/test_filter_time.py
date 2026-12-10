"""Filter básico com datas, horas e durações (spec 062, RF-6231 e RF-6232), nos três caminhos: memória, grande
volume e o SQL gerado."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from prodata.nodes.filter_time import OPERATORS_BY_TYPE
from test_sql_equivalence import assert_same, run_both

NOW = datetime.now().replace(microsecond=0)
TODAY = NOW.date()
FRAME = pl.DataFrame(
    {
        "id": list(range(8)),
        "quando": [
            NOW - timedelta(hours=1),
            NOW - timedelta(hours=30),
            NOW - timedelta(days=3),
            NOW - timedelta(days=40),
            datetime.combine(TODAY, time(0, 5)),
            datetime.combine(TODAY - timedelta(days=1), time(23, 50)),
            datetime(2026, 1, 15, 22, 30),
            None,
        ],
        "dia": [TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=3), TODAY - timedelta(days=40),
                TODAY, date(2026, 1, 15), date(2026, 1, 16), None],
        "hora": [time(22, 0), time(2, 0), time(5, 59), time(6, 0), time(8, 0), time(18, 0), time(23, 59), None],
        "atraso": [timedelta(minutes=m) for m in (5, 45, 90, 91, 120, 600, 0)] + [None],
    }
)  # fmt: skip


def _ids(**config: Any) -> list[int]:
    spec = REGISTRY["prep.filter"]
    out = spec.run(NodeContext({"in": FRAME}, {}, None, None), spec.config.model_validate(config))
    return sorted(out.tables["T"]["id"].to_list())


def test_hora_entre_atravessa_a_meia_noite() -> None:
    """RF-6232: "entre 22:00 e 06:00" pega as 22:00, as 02:00 e as 05:59; as 06:00 ficam fora."""
    assert _ids(column="hora", operator="time_between", value="22:00", value2="06:00") == [0, 1, 2, 6]
    assert _ids(column="hora", operator="time_between", value="08:00", value2="18:00") == [4]
    assert _ids(column="hora", operator="between", value="06:00", value2="18:00") == [3, 4, 5]


def test_hora_do_dia_numa_data_e_hora() -> None:
    expected = sorted(
        i
        for i, q in enumerate(FRAME["quando"])
        if q is not None and (q.time() >= time(22) or q.time() < time(6))
    )
    assert _ids(column="quando", operator="time_between", value="22:00", value2="06:00") == expected


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        (">", "1:30", [3, 4, 5]),
        (">=", "90 min", [2, 3, 4, 5]),
        ("<", "1h", [0, 1, 6]),
        ("<=", "0:05", [0, 6]),
    ],
)
def test_duracao_com_o_valor_escrito_de_varios_jeitos(operator: str, value: str, expected: list[int]) -> None:
    assert _ids(column="atraso", operator=operator, value=value) == expected


def test_duracao_entre() -> None:
    assert _ids(column="atraso", operator="between", value="0:45", value2="2h") == [1, 2, 3, 4]


def _expected(keep: Any) -> list[int]:
    """O esperado calculado agora, com a mesma regra: perto da meia-noite o teste não muda de resposta."""
    return sorted(i for i, q in enumerate(FRAME["quando"]) if q is not None and keep(q))


def test_hoje_ontem_neste_mes_e_nas_ultimas() -> None:
    assert _ids(column="dia", operator="today") == [0, 4]
    assert _ids(column="dia", operator="yesterday") == [1]
    assert _ids(column="quando", operator="this_month") == _expected(
        lambda q: (q.year, q.month) == (TODAY.year, TODAY.month)
    )
    assert _ids(column="quando", operator="last_n", value="2", unit="hours") == _expected(
        lambda q: NOW - timedelta(hours=2) <= q <= NOW
    )
    assert _ids(column="quando", operator="last_n", value="2", unit="days") == _expected(
        lambda q: NOW - timedelta(days=2) <= q <= NOW
    )
    assert _ids(column="dia", operator="last_n", value="1", unit="months") == [0, 1, 2, 4]


def test_data_e_hora_entre_dias_inteiros() -> None:
    """Sem hora no valor, vale o dia inteiro: entre 15/01 e 15/01 pega as 22:30 daquele dia."""
    assert _ids(column="quando", operator="between", value="2026-01-15", value2="2026-01-15") == [6]


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({"column": "hora", "operator": "==", "value": "meio-dia"}, "não é uma hora"),
        ({"column": "atraso", "operator": ">", "value": "muito"}, "não é uma duração"),
        ({"column": "quando", "operator": "last_n", "value": "0"}, "maior que zero"),
        ({"column": "atraso", "operator": "today"}, "data ou de data e hora"),
        ({"column": "dia", "operator": "time_between", "value": "08:00", "value2": "18:00"}, "hora do dia"),
    ],
)
def test_valor_que_nao_serve_da_erro_que_diz_como_escrever(config: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _ids(**config)


def test_cada_tipo_mostra_so_as_operacoes_que_servem() -> None:
    assert "time_between" in OPERATORS_BY_TYPE["Time"] and "today" not in OPERATORS_BY_TYPE["Time"]
    assert "contains" not in OPERATORS_BY_TYPE["Duration"] and "between" in OPERATORS_BY_TYPE["Duration"]
    assert {"last_n", "today", "time_between"} <= set(OPERATORS_BY_TYPE["Datetime"])


CASES = [
    {"column": "hora", "operator": "time_between", "value": "22:00", "value2": "06:00"},
    {"column": "hora", "operator": "time_between", "value": "08:00", "value2": "18:00"},
    {"column": "hora", "operator": "==", "value": "14h30"},
    {"column": "hora", "operator": ">=", "value": "2:30 PM"},
    {"column": "quando", "operator": "time_between", "value": "22:00", "value2": "06:00"},
    {"column": "quando", "operator": "between", "value": "2026-01-15", "value2": "2026-01-15"},
    {"column": "quando", "operator": "between", "value": "2026-01-15T22:00", "value2": "2026-01-15T23:00"},
    {"column": "quando", "operator": "today"},
    {"column": "quando", "operator": "yesterday"},
    {"column": "quando", "operator": "this_month"},
    {"column": "quando", "operator": "last_n", "value": "3", "unit": "hours"},
    {"column": "quando", "operator": "last_n", "value": "4", "unit": "days"},
    {"column": "dia", "operator": "last_n", "value": "1", "unit": "months"},
    {"column": "dia", "operator": "today"},
    {"column": "atraso", "operator": ">", "value": "1:30"},
    {"column": "atraso", "operator": "between", "value": "45 min", "value2": "2h"},
    {"column": "id", "operator": "between", "value": "2", "value2": "5"},
]


@pytest.mark.parametrize("config", CASES, ids=lambda c: f"{c['column']}-{c['operator']}")
def test_sql_igual_ao_motor(config: dict[str, Any], store: DatasetStore, tmp_path: Path) -> None:
    assert_same(run_both("prep.filter", {"in": FRAME}, store, tmp_path, **config))


@pytest.mark.parametrize("config", CASES, ids=lambda c: f"{c['column']}-{c['operator']}")
def test_grande_volume_igual_a_memoria(config: dict[str, Any], store: DatasetStore, tmp_path: Path) -> None:
    spec = REGISTRY["prep.filter"]
    cfg = spec.config.model_validate(config)
    eager = spec.run(NodeContext({"in": FRAME}, {}, store, tmp_path), cfg)
    planned = spec.lazy(NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": FRAME.lazy()}), cfg)  # type: ignore[misc]
    for port in ("T", "F"):
        assert planned.tables[port].collect().equals(eager.tables[port])
