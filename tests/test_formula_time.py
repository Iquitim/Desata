"""Datas, horas e durações nas fórmulas (spec 062, RF-6221..6227)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.engine import formula
from prodata.engine.formula_time import typed_sql
from prodata.ingestion import DatasetStore
from test_sql_equivalence import assert_same, run_both

FRAME = pl.DataFrame(
    {
        "ts": [datetime(2026, 12, 8, 14, 30), datetime(2026, 12, 7, 8, 0), None],
        "dia": [date(2026, 12, 8), date(2026, 12, 7), date(2026, 1, 1)],
        "h": [time(23, 30), time(8, 0), None],
        "dur": [timedelta(hours=1, minutes=30), timedelta(minutes=45), None],
        "txt": ["14h30", "9h", "abc"],
        "n": [90, 30, None],
    }
)
SCHEMA = [
    {"name": "ts", "type": "Datetime"},
    {"name": "dia", "type": "Date"},
    {"name": "h", "type": "Time"},
    {"name": "dur", "type": "Duration"},
    {"name": "txt", "type": "String"},
    {"name": "n", "type": "Int64"},
]


def _value(expression: str, kind: str = "Auto") -> pl.Series:
    return formula.evaluate_columns(FRAME, [{"column": "v", "expression": expression, "type": kind}])["v"]


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        # RF-6222: o tipo se mantém; horas numa Data viram data e hora; hora com hora dá a volta no relógio
        ("DateAdd([ts], 2, 'hora')", [datetime(2026, 12, 8, 16, 30), datetime(2026, 12, 7, 10, 0), None]),
        ("DateAdd([ts], -30, 'minutos')", [datetime(2026, 12, 8, 14, 0), datetime(2026, 12, 7, 7, 30), None]),
        ("DateAdd([ts], 1.5, 'h')", [datetime(2026, 12, 8, 16, 0), datetime(2026, 12, 7, 9, 30), None]),
        ("DateAdd([dia], 1, 'dia')", [date(2026, 12, 9), date(2026, 12, 8), date(2026, 1, 2)]),
        ("DateAdd([dia], 90, 'minuto')", [datetime(2026, 12, 8, 1, 30), datetime(2026, 12, 7, 1, 30),
                                          datetime(2026, 1, 1, 1, 30)]),
        ("DateAdd([h], 1, 'hora')", [time(0, 30), time(9, 0), None]),
        ("DateAdd(DateAdd([ts], 1, 'hora'), 1, 'dia')", [datetime(2026, 12, 9, 15, 30), datetime(2026, 12, 8, 9, 0),
                                                        None]),
        # RF-6221: DateTrunc com hora e com as faixas de 15 e 30 minutos
        ("DateTrunc('15 minutos', DateAdd([ts], 17, 'minuto'))",
         [datetime(2026, 12, 8, 14, 45), datetime(2026, 12, 7, 8, 15), None]),
        ("DateTrunc('hora', [ts])", [datetime(2026, 12, 8, 14, 0), datetime(2026, 12, 7, 8, 0), None]),
        ("DateTrunc('30 minutos', DateAdd([ts], 17, 'minuto'))", [datetime(2026, 12, 8, 14, 30),
                                                                  datetime(2026, 12, 7, 8, 0), None]),
        ("DateTrunc('mês', [ts])", [datetime(2026, 12, 1), datetime(2026, 12, 1), None]),
        ("DateTrunc('mês', [dia])", [date(2026, 12, 1), date(2026, 12, 1), date(2026, 1, 1)]),
        ("Date_Diff('hora', [ts], DateAdd([ts], 5, 'hora'))", [5, 5, None]),
        ("Date_Diff('minutos', [dia], [ts])", [870, 480, None]),
        # RF-6223
        ("DateParse('08/12/2026 14:30', '%d/%m/%Y %H:%M')", [datetime(2026, 12, 8, 14, 30)] * 3),
        ("DateParse('08/12/2026', '%d/%m/%Y')", [date(2026, 12, 8)] * 3),
        # RF-6224
        ("ToTime([txt])", [time(14, 30), time(9, 0), None]),
        ("ToTime('08:05:09')", [time(8, 5, 9)] * 3),
        ("ToDuration([n], 'minutos')", [timedelta(minutes=90), timedelta(minutes=30), None]),
        ("ToDuration('26:30')", [timedelta(hours=26, minutes=30)] * 3),
        ("Second(DateAdd([ts], 7, 'segundos'))", [7, 7, None]),
        ("DateOf([ts])", [date(2026, 12, 8), date(2026, 12, 7), None]),
        ("TimeOf([ts])", [time(14, 30), time(8, 0), None]),
        ("DateTime([dia], [txt])", [datetime(2026, 12, 8, 14, 30), datetime(2026, 12, 7, 9, 0), None]),
        ("DurationBetween([dia], [ts])", [timedelta(hours=14, minutes=30), timedelta(hours=8), None]),
        ("TotalHours([dur])", [1.5, 0.75, None]),
        ("TotalMinutes([dur])", [90.0, 45.0, None]),
        ("TotalSeconds([dur])", [5400.0, 2700.0, None]),
        # RF-6226: contas entre os tipos
        ("[ts] - DateAdd([ts], -1, 'dia')", [timedelta(days=1), timedelta(days=1), None]),
        ("[ts] + [dur]", [datetime(2026, 12, 8, 16, 0), datetime(2026, 12, 7, 8, 45), None]),
        ("[dur] + [dur]", [timedelta(hours=3), timedelta(minutes=90), None]),
        ("[dur] * 1.5", [timedelta(minutes=135), timedelta(minutes=67, seconds=30), None]),
        ("[ts] = [dia]", [True, True, None]),
        ("[ts] > [dia]", [False, False, None]),
        ("IIF([ts] <= [dia], 'sim', 'não')", ["sim", "sim", "não"]),
        ("[ts] = '2026-12-08'", [True, False, None]),
    ],
)  # fmt: skip
def test_conta_de_tempo_da_o_esperado(expression: str, expected: list[Any]) -> None:
    assert _value(expression).to_list() == expected


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("Datetime", [datetime(2026, 12, 8, 16, 30), datetime(2026, 12, 7, 10, 0), None]),
        ("Time", [time(16, 30), time(10, 0), None]),
        ("Duration", [timedelta(seconds=90), timedelta(seconds=30), None]),
    ],
)
def test_tipo_do_resultado_com_os_tipos_de_tempo(kind: str, expected: list[Any]) -> None:
    """RF-6225: Data e hora, Hora e Duração no Tipo do resultado; o "Automático" não perde a hora."""
    expression = "[n]" if kind == "Duration" else "DateAdd([ts], 2, 'hora')"
    assert _value(expression, kind).to_list() == expected
    assert _value("DateAdd([ts], 2, 'hora')").dtype == pl.Datetime("us")


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("DateAdd([ts], 1, 'década')", 'Unidade "década" desconhecida. Use: segundo, minuto, hora, dia'),
        ("Date_Diff('quinzena', [dia], [ts])", 'Unidade "quinzena" desconhecida'),
        ("DateTrunc('2 horas', [ts])", "no DateTrunc, também '15 minutos' e '30 minutos'"),
    ],
)
def test_unidade_desconhecida_e_erro_em_portugues_ja_na_validacao(expression: str, message: str) -> None:
    result = formula.validate(expression, SCHEMA)
    assert not result["valid"] and message in result["error"]


def test_faixa_de_minutos_so_no_date_trunc() -> None:
    assert not formula.validate("DateAdd([ts], 1, '15 minutos')", SCHEMA)["valid"]
    assert formula.validate("DateTrunc('15 minutos', [ts])", SCHEMA)["valid"]


def test_texto_que_parece_funcao_nao_e_trocado() -> None:
    describe = {'"ts"': "TIMESTAMP", '"dia"': "DATE"}.get
    sql = typed_sql("ax_dateadd(\"ts\", 1, 'hora') = 'ax_dateadd(x) = 1'", describe)
    assert sql.endswith("'ax_dateadd(x) = 1'") and sql.startswith("ax_dateadd_ts(")


def test_comparacao_pelo_dia_dentro_do_if() -> None:
    describe = {'"ts"': "TIMESTAMP", '"dia"': "DATE"}.get
    sql = typed_sql('CASE WHEN "ts" = "dia" THEN 1 ELSE 0 END', describe)
    assert sql == 'CASE WHEN CAST("ts" AS DATE) = "dia" THEN 1 ELSE 0 END'


def test_hora_com_hora_compara_pela_hora() -> None:
    """Só data e hora contra data muda; duas datas e horas seguem comparadas por inteiro."""
    describe = {'"ts"': "TIMESTAMP", '"outra"': "TIMESTAMP"}.get
    assert typed_sql('"ts" < "outra"', describe) == '"ts" < "outra"'


# --- O SQL gerado dá o mesmo que o motor (RF-6227) -------------------------------------------------------------------

FORMULAS = [
    {"column": "mais2h", "expression": "DateAdd([ts], 2, 'hora')"},
    {"column": "dia_seg", "expression": "DateAdd([dia], 90, 'minuto')"},
    {"column": "inicio", "expression": "DateTrunc('15 minutos', [mais2h])"},
    {"column": "passou", "expression": "DurationBetween([dia], [mais2h])"},
    {"column": "horas", "expression": "TotalHours([passou]) + TotalHours([dur])"},
    {"column": "hora", "expression": "ToTime([txt])"},
    {"column": "junto", "expression": "DateTime([dia], [hora])"},
    {"column": "lido", "expression": "DateParse('08/12/2026 14:30', '%d/%m/%Y %H:%M')"},
    {"column": "duracao", "expression": "ToDuration([n], 'hora')"},
    {"column": "mesmo_dia", "expression": "IIF([ts] = [dia], 'sim', 'não')"},
    {"column": "volta", "expression": "DateAdd([h], 1, 'hora')"},
    {"column": "tipado", "expression": "[n]", "type": "Duration"},
    {"column": "ts", "target": "existing", "existing": "ts", "expression": "DateAdd([ts], 1, 'dia')"},
]


def test_sql_da_formula_com_tempo_igual_ao_motor(store: DatasetStore, tmp_path: Path) -> None:
    assert_same(run_both("prep.formula", {"in": FRAME}, store, tmp_path, formulas=FORMULAS))


@pytest.mark.parametrize(
    "expression",
    [
        "[ts] = [dia]",
        "[ts] >= '2026-12-08'",
        "Hour([ts]) >= 9 AND TotalMinutes([dur]) > 60",
        "[h] < ToTime('12:00')",
    ],
)
def test_sql_do_filtro_com_tempo_igual_ao_motor(expression: str, store: DatasetStore, tmp_path: Path) -> None:
    assert_same(
        run_both("prep.filter", {"in": FRAME}, store, tmp_path, mode="expression", expression=expression)
    )


def test_sql_da_multirow_com_tempo_igual_ao_motor(store: DatasetStore, tmp_path: Path) -> None:
    table = pl.DataFrame(
        {
            "quando": [
                datetime(2026, 12, 8, 8, 0),
                datetime(2026, 12, 8, 9, 30),
                datetime(2026, 12, 8, 13, 15),
            ],
            "ordem": [1, 2, 3],
        }
    )
    config = {
        "column": "desde_anterior",
        "order_by": [{"column": "ordem"}],
        "expression": "DurationBetween([Row-1:quando], [quando])",
    }
    assert_same(run_both("prep.multirow", {"in": table}, store, tmp_path, **config))
