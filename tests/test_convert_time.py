"""Spec 062, T03: converter para data e hora, hora e duração (RF-6205) e o aviso da hora descartada (RF-6206)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

import polars as pl
import pytest

from prodata.engine.convert import convert
from prodata.ingestion import DatasetStore
from prodata.nodes.prep import SelectField, apply_select, apply_select_lazy
from test_sql_equivalence import assert_same, run_both


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1:30", timedelta(hours=1, minutes=30)),
        ("1:30:15", timedelta(hours=1, minutes=30, seconds=15)),
        ("26:30:00", timedelta(hours=26, minutes=30)),
        ("-0:15", timedelta(minutes=-15)),
        ("2h30", timedelta(hours=2, minutes=30)),
        ("90 min", timedelta(minutes=90)),
        ("1,5 h", timedelta(hours=1, minutes=30)),
        ("45 s", timedelta(seconds=45)),
    ],
)
def test_texto_vira_duracao(text: str, expected: timedelta) -> None:
    result = convert(pl.Series([text]), pl.Duration)
    assert result.failed == 0
    assert result.series[0] == expected


@pytest.mark.parametrize(
    ("unit", "expected"), [("seconds", timedelta(seconds=90)), ("minutes", timedelta(minutes=90)),
                           ("hours", timedelta(hours=90)), ("days", timedelta(days=90))]
)  # fmt: skip
def test_numero_vira_duracao_na_unidade_escolhida(unit: str, expected: timedelta) -> None:
    assert convert(pl.Series([90]), pl.Duration, duration_unit=unit).series[0] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("14:30", time(14, 30)),
        ("14h30", time(14, 30)),
        ("2:30 PM", time(14, 30)),
        ("08:05:10", time(8, 5, 10)),
    ],
)
def test_texto_vira_hora(text: str, expected: time) -> None:
    assert convert(pl.Series([text]), pl.Time).series[0] == expected


def test_hora_que_nao_existe_e_contada_como_falha() -> None:
    result = convert(pl.Series(["25:10", "10:00"]), pl.Time)
    assert result.failed == 1 and result.examples == ["25:10"]
    assert result.series.to_list() == [None, time(10, 0)]


@pytest.mark.parametrize(
    "text",
    ["08/12/2026 14:30", "08/12/2026 14:30:00", "2026-12-08 14:30:00", "2026-12-08T14:30:00", "08/12/2026 14h30",
     "08/12/2026 2:30 PM"],
)  # fmt: skip
def test_texto_vira_data_e_hora(text: str) -> None:
    result = convert(pl.Series([text]), pl.Datetime)
    assert result.failed == 0
    assert result.series[0] == datetime(2026, 12, 8, 14, 30)


def test_data_sozinha_vira_data_e_hora_a_meia_noite() -> None:
    assert convert(pl.Series(["08/12/2026"]), pl.Datetime).series[0] == datetime(2026, 12, 8)


def test_fracao_do_dia_do_excel_vira_hora() -> None:
    assert convert(pl.Series([0.5, 0.75]), pl.Time).series.to_list() == [time(12, 0), time(18, 0)]


def test_hora_e_duracao_convertem_entre_si() -> None:
    assert convert(pl.Series([time(1, 30)]), pl.Duration).series[0] == timedelta(hours=1, minutes=30)
    assert convert(pl.Series([timedelta(hours=9)]), pl.Time).series[0] == time(9, 0)
    assert convert(pl.Series([datetime(2026, 12, 8, 14, 30)]), pl.Time).series[0] == time(14, 30)


def test_data_e_hora_para_data_avisa_a_hora_descartada() -> None:
    frame = pl.DataFrame(
        {"q": [datetime(2026, 12, 8, 14, 30), datetime(2026, 12, 9), datetime(2026, 12, 9, 0, 1)]}
    )
    out, warnings = apply_select(frame, [SelectField(name="q", cast="Date")], [])
    assert out["q"].to_list() == [date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 9)]
    assert warnings == ["[q] → Data: a hora foi descartada em 2 linha(s) que tinham hora diferente de 00:00."]
    lazy, lazy_warnings = apply_select_lazy(frame.lazy(), [SelectField(name="q", cast="Date")], [])
    assert lazy.collect().equals(out) and lazy_warnings == warnings


def test_select_em_partes_converte_igual() -> None:
    """Spec 053: o grande volume converte e avisa igual ao modo memória."""
    frame = pl.DataFrame({"t": ["26:30:00", "nada", "0:45"], "n": [90, 30, None]})
    fields = [
        SelectField(name="t", cast="Duration"),
        SelectField(name="n", cast="Duration", duration_unit="minutes"),
    ]
    out, warnings = apply_select(frame, fields, [])
    lazy, lazy_warnings = apply_select_lazy(frame.lazy(), fields, [])
    assert lazy.collect().equals(out)
    assert lazy_warnings == warnings
    assert out["n"].to_list() == [timedelta(minutes=90), timedelta(minutes=30), None]
    assert any("'nada'" in w and "Duração" in w for w in warnings)


# --- O Select no SQL dá o mesmo que o motor (spec 062, RF-6205) ----------------------------------------------------

TEXTS = pl.DataFrame(
    {
        "duracao": ["26:30:00", "1:30", "2h30", "90 min", "1,5 h", "45 s", "-0:15", "abc", "", None],
        "hora": ["14:30", "08:05:09", "14h30", "9h", "2:30 PM", "12:00 AM", "25:00", "0:30 AM", "", None],
        "momento": [
            "08/12/2026 14:30",
            "2026-12-08 14:30:15",
            "08/12/2026 14h30",
            "8/12/2026 9:05",
            "08/12/2026",
            "2026-12-08",
            "31/02/2026 10:00",
            "abc",
            "",
            None,
        ],
    }
)
NUMBERS = pl.DataFrame(
    {
        "n": [0.0, 1.5, 90.0, -2.0, 0.75, 46000.5, None, 3.25, 0.999, 12.0],
        "i": [0, 1, 90, -2, 3, 46000, None, 7, 1440, 12],
    }
)
TYPED = pl.DataFrame(
    {
        "dia": [date(2026, 12, 8), None],
        "momento": [datetime(2026, 12, 8, 14, 30, 15), None],
        "hora": [time(14, 30), None],
        "duracao": [timedelta(hours=26, minutes=30), timedelta(minutes=-15)],
        "curta": [timedelta(hours=2, seconds=5), None],
    }
)


@pytest.mark.parametrize(
    ("column", "cast"),
    [("duracao", "Duration"), ("hora", "Time"), ("momento", "Datetime"), ("hora", "Duration")],
)
def test_sql_do_texto_igual_ao_motor(column: str, cast: str, store: DatasetStore, tmp_path: Path) -> None:
    assert_same(
        run_both("prep.select", {"in": TEXTS}, store, tmp_path, fields=[{"name": column, "cast": cast}])
    )


@pytest.mark.parametrize("unit", ["seconds", "minutes", "hours", "days"])
@pytest.mark.parametrize("column", ["n", "i"])
def test_sql_do_numero_para_duracao_igual_ao_motor(
    column: str, unit: str, store: DatasetStore, tmp_path: Path
) -> None:
    fields = [{"name": column, "cast": "Duration", "duration_unit": unit}]
    assert_same(run_both("prep.select", {"in": NUMBERS}, store, tmp_path, fields=fields))


@pytest.mark.parametrize("cast", ["Time", "Datetime"])
def test_sql_do_numero_para_hora_e_data_hora_igual_ao_motor(
    cast: str, store: DatasetStore, tmp_path: Path
) -> None:
    assert_same(
        run_both("prep.select", {"in": NUMBERS}, store, tmp_path, fields=[{"name": "n", "cast": cast}])
    )


@pytest.mark.parametrize(
    ("column", "cast"),
    [
        ("dia", "Datetime"),
        ("momento", "Time"),
        ("momento", "Date"),
        ("curta", "Time"),
        ("duracao", "Time"),
        ("hora", "Duration"),
        ("duracao", "String"),
        ("hora", "String"),
        ("momento", "String"),
    ],
)
def test_sql_entre_tipos_de_tempo_igual_ao_motor(
    column: str, cast: str, store: DatasetStore, tmp_path: Path
) -> None:
    assert_same(
        run_both("prep.select", {"in": TYPED}, store, tmp_path, fields=[{"name": column, "cast": cast}])
    )
