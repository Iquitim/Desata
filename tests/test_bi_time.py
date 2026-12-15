"""Hora e duração nos gráficos e no dashboard (spec 062, RF-6214).

O eixo de data e hora se agrupa por hora, hora do dia, dia, semana ou mês, com o rótulo em português e a ordem do
tempo; a duração (e a hora do dia, na média) entra em segundos e a tela formata. O HTML exportado calcula igual:
``web/js/dash_compute.js`` roda no Node e é comparado com o motor.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from prodata.dashboard.filters import _condition, column_type, filter_options, json_values
from prodata.domain.dashboard import DashFilter
from prodata.engine.sql.fragment import SqlContext, SqlInput
from prodata.nodes.bi import ChartConfig, KpiConfig, chart, kpi_card
from prodata.nodes.bi_sql import chart_sql

JS = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js"
NODE = shutil.which("node")

FRAME = pl.DataFrame(
    {
        "abre": [
            dt.datetime(2026, 3, 4, 8, 5),
            dt.datetime(2026, 3, 4, 8, 40, 30),
            dt.datetime(2026, 3, 5, 14, 0),
            dt.datetime(2027, 1, 2, 9, 0),
            None,
        ],
        "dia": [dt.date(2026, 3, 4), dt.date(2026, 3, 4), dt.date(2026, 3, 5), dt.date(2027, 1, 2), None],
        "dur": [
            dt.timedelta(minutes=30),
            dt.timedelta(hours=1),
            dt.timedelta(hours=26, minutes=30),
            dt.timedelta(minutes=-15),
            None,
        ],
        "hora": [dt.time(8, 5), dt.time(9, 0), dt.time(14, 30, 15), dt.time(8, 59), None],
        "fila": ["A", "B", "A", "B", "A"],
    }
)


class _Ctx:
    def __init__(self, df: pl.DataFrame) -> None:
        self.df = df

    def input(self, port: str = "in") -> pl.DataFrame:
        return self.df


def _widget(df: pl.DataFrame = FRAME, **cfg: Any) -> dict[str, Any]:
    return dict(chart(_Ctx(df), ChartConfig(**cfg)).extra["bi_widget"])  # type: ignore[arg-type]


def _pairs(w: dict[str, Any]) -> list[tuple[str, float]]:
    return [(s["label"], s["value"]) for s in w["series"]]


# ------------------------------------------------------------------ motor


def test_data_e_hora_sem_agrupar_mostra_o_valor_em_portugues() -> None:
    w = _widget(x_column="abre", agg="count", sort="label")
    labels = [label for label, _ in _pairs(w)]
    # nada de "2026-03-04 08:05:00.000000"; os segundos só onde existem; na ordem do tempo
    assert labels == [
        "04/03/2026 08:05",
        "04/03/2026 08:40:30",
        "05/03/2026 14:00",
        "02/01/2027 09:00",
        "(vazio)",
    ]
    assert "x_period" not in w


def test_agrupar_por_hora_soma_a_duracao_em_segundos() -> None:
    w = _widget(x_column="abre", x_period="hour", y_column="dur", agg="sum", chart_type="line")
    assert _pairs(w) == [
        ("04/03/2026 08h", 5400.0),  # 30 min + 1 h
        ("05/03/2026 14h", 95400.0),  # 26:30:00
        ("02/01/2027 09h", -900.0),
        ("(vazio)", 0.0),
    ]
    assert w["value_kind"] == "duration" and w["x_period"] == "hour"


def test_hora_do_dia_junta_os_dias() -> None:
    w = _widget(x_column="abre", x_period="hour_of_day", agg="count", sort="label")
    assert _pairs(w) == [("08h", 2.0), ("09h", 1.0), ("14h", 1.0), ("(vazio)", 1.0)]


def test_mes_e_semana_ordenam_pelo_tempo_e_nao_pelo_texto() -> None:
    month = _widget(x_column="abre", x_period="month", y_column="dur", agg="mean", sort="label")
    # "jan/2027" viria antes de "mar/2026" em ordem de texto
    assert _pairs(month) == [("mar/2026", 33600.0), ("jan/2027", -900.0), ("(vazio)", 0.0)]
    week = _widget(x_column="abre", x_period="week", agg="count", chart_type="line")
    # 02/01/2027 é sábado: a semana começa na segunda, 28/12/2026; o ano no rótulo separa anos diferentes
    assert _pairs(week) == [("sem. 02/03/26", 3.0), ("sem. 28/12/26", 1.0), ("(vazio)", 1.0)]


def test_data_sem_hora_agrupa_por_dia_semana_e_mes() -> None:
    assert _pairs(_widget(x_column="dia", x_period="month", agg="count", sort="label")) == [
        ("mar/2026", 3.0),
        ("jan/2027", 1.0),
        ("(vazio)", 1.0),
    ]
    # sem agrupar, a data fica como sempre foi (os formatos de coluna cuidam do rótulo)
    assert dict(_pairs(_widget(x_column="dia", agg="count")))["2026-03-04"] == 2.0


def test_hora_no_eixo_e_hora_media_no_valor() -> None:
    by_hour = _widget(x_column="hora", x_period="hour", y_column="dur", agg="max", sort="label")
    assert _pairs(by_hour) == [("08h", 1800.0), ("09h", 3600.0), ("14h", 95400.0), ("(vazio)", 0.0)]
    mean = _widget(x_column="fila", y_column="hora", agg="mean", sort="label")
    # A: 08:05 e 14:30:15 → 11:17:37,5; B: 09:00 e 08:59 → 08:59:30
    assert _pairs(mean) == [("A", 40657.5), ("B", 32370.0)]
    assert mean["value_kind"] == "time"


def test_duracao_no_eixo_vira_texto_de_duracao() -> None:
    labels = {label for label, _ in _pairs(_widget(x_column="dur", agg="count"))}
    assert labels == {"0:30:00", "1:00:00", "26:30:00", "-0:15:00", "(vazio)"}


def test_serie_de_hora_e_dica_de_duracao() -> None:
    w = _widget(x_column="fila", series_column="hora", agg="count", chart_type="stacked")
    assert set(w["series_names"]) == {"08:05", "09:00", "14:30:15", "08:59", "(vazio)"}
    tip = _widget(x_column="fila", agg="count", tip_columns=["dur"], sort="label")
    assert tip["series"][0]["tip"] == {"dur": 97200.0}  # A: 30 min + 26:30:00, em segundos


@pytest.mark.parametrize(
    ("cfg", "message"),
    [
        ({"x_column": "hora", "x_period": "day", "agg": "count"}, "só tem a hora"),
        ({"x_column": "dia", "x_period": "hour", "agg": "count"}, "só tem a data"),
        ({"x_column": "dur", "x_period": "month", "agg": "count"}, "é uma duração"),
        ({"x_column": "fila", "y_column": "hora", "agg": "sum"}, "Somar a hora do dia"),
    ],
)
def test_combinacoes_sem_sentido_explicam(cfg: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _widget(**cfg)


def test_periodo_esquecido_numa_coluna_de_texto_nao_atrapalha() -> None:
    assert _pairs(_widget(x_column="fila", x_period="month", agg="count", sort="label")) == [
        ("A", 3.0),
        ("B", 2.0),
    ]


def test_kpi_soma_a_duracao_e_tira_a_media_da_hora() -> None:
    w = kpi_card(_Ctx(FRAME), KpiConfig(column="dur", metric="sum")).extra["bi_widget"]  # type: ignore[arg-type]
    assert w["value"] == 99900.0 and w["value_kind"] == "duration"
    h = kpi_card(_Ctx(FRAME), KpiConfig(column="hora", metric="min")).extra["bi_widget"]  # type: ignore[arg-type]
    assert h["value"] == 8 * 3600 + 5 * 60 and h["value_kind"] == "time"
    n = kpi_card(_Ctx(FRAME), KpiConfig(column="dur", metric="count")).extra["bi_widget"]  # type: ignore[arg-type]
    assert "value_kind" not in n


# ------------------------------------------------------------------ SQL do visual


def _sql(**cfg: Any) -> str:
    kinds = {"abre": "Datetime", "dia": "Date", "dur": "Duration", "hora": "Time", "fila": "String"}
    ctx = SqlContext(inputs={"in": SqlInput(block="dados", columns=list(kinds), kinds=kinds)})
    return str(chart_sql(ctx, ChartConfig(**cfg))["out"].visual_sql)


@pytest.mark.parametrize(
    ("cfg", "expected"),
    [
        ({"x_column": "abre", "x_period": "hour", "y_column": "dur", "agg": "sum", "sort": "label"},
         [(dt.datetime(2026, 3, 4, 8), 5400.0), (dt.datetime(2026, 3, 5, 14), 95400.0),
          (dt.datetime(2027, 1, 2, 9), -900.0), (None, None)]),
        ({"x_column": "abre", "x_period": "hour_of_day", "agg": "count", "sort": "label"},
         [(8, 2), (9, 1), (14, 1), (None, 1)]),
        ({"x_column": "fila", "y_column": "hora", "agg": "mean", "sort": "label"},
         [("A", 40657.5), ("B", 32370.0)]),
    ],
)  # fmt: skip
def test_sql_do_visual_agrupa_igual_e_roda(cfg: dict[str, Any], expected: list[tuple[Any, Any]]) -> None:
    sql = _sql(**cfg)
    con = duckdb.connect()
    con.register("dados", FRAME.to_arrow())
    rows = con.execute(sql.replace('"dados"', "dados")).fetchall()
    assert rows == expected, sql


def test_sql_sem_periodo_fica_como_antes() -> None:
    sql = _sql(x_column="fila", agg="count")
    assert sql.startswith("SELECT fila, count(*) AS valor\n") and sql.endswith(
        "GROUP BY fila\nORDER BY valor DESC, fila"
    )


# ------------------------------------------------------------------ filtros e HTML exportado


def test_duracao_entra_no_html_e_na_lista_de_filtros() -> None:
    assert json_values(FRAME["dur"]) == [1800.0, 3600.0, 95400.0, -900.0, None]
    assert [column_type(FRAME.schema[c]) for c in FRAME.columns] == [
        "datetime",
        "date",
        "duration",
        "time",
        "string",
    ]
    options = {o["column"]: o for o in filter_options([FRAME])}
    # na ordem do tempo, com o texto do gráfico (antes, a duração derrubava a lista de filtros)
    assert options["dur"]["values"] == ["-0:15:00", "0:30:00", "1:00:00", "26:30:00", "(vazio)"]
    assert options["hora"]["values"] == ["08:05", "08:59", "09:00", "14:30:15", "(vazio)"]


def test_o_eixo_e_a_serie_de_tempo_avisam_a_tela() -> None:
    """Spec 072 (RF-7205): a tela mostra o eixo e a série de tempo no modelo de Exibir › Datas; o rótulo não muda."""
    by_day = _widget(x_column="abre", x_period="day", agg="count", series_column="hora", chart_type="stacked")
    assert by_day["x_time"] == "datetime" and by_day["series_time"] == "time"
    assert by_day["series"][0]["label"] == "04/03/2026"
    assert _widget(x_column="dia", agg="count")["x_time"] == "date"
    assert _widget(x_column="hora", agg="count")["x_time"] == "time"
    plain = _widget(x_column="fila", agg="count", series_column="dur", chart_type="stacked")
    assert "x_time" not in plain and "series_time" not in plain  # texto e duração ficam como estão
    options = {o["column"]: o for o in filter_options([FRAME])}
    assert options["hora"]["time"] is True and options["fila"]["time"] is False


def test_clicar_na_barra_de_hora_filtra_pelo_mesmo_texto() -> None:
    f = DashFilter(id="f1", column="hora", kind="list", selected=["08:05", "14:30:15"])
    assert FRAME.filter(_condition(FRAME, f))["fila"].to_list() == ["A", "A"]
    d = DashFilter(id="f2", column="abre", kind="list", selected=["04/03/2026 08:40:30"])
    assert FRAME.filter(_condition(FRAME, d))["fila"].to_list() == ["B"]


# ------------------------------------------------------------------ espelho em JavaScript


def _js(tmp_path: Path, jobs: list[dict[str, Any]]) -> list[Any]:
    table = {
        "columns": {c: json_values(FRAME[c]) for c in FRAME.columns},
        "types": {c: column_type(FRAME.schema[c]) for c in FRAME.columns},
        "height": FRAME.height,
    }
    script = tmp_path / "rodar.mjs"
    script.write_text(
        f"import {{ computeWidget }} from {json.dumps((JS / 'dash_compute.js').as_uri())};\n"
        f"const table = {json.dumps(table)};\nconst jobs = {json.dumps(jobs)};\n"
        "console.log(JSON.stringify(jobs.map(([tool, cfg]) => { try { return computeWidget(tool, cfg, table); }"
        " catch (e) { return { error: e.message }; } })));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return list(json.loads(out.stdout))


MIRROR = [
    {"x_column": "abre", "agg": "count", "sort": "label"},
    {"x_column": "abre", "x_period": "hour", "y_column": "dur", "agg": "sum", "chart_type": "line"},
    {"x_column": "abre", "x_period": "hour_of_day", "agg": "count", "sort": "label"},
    # linha: 8h, 9h, 14h na ordem das horas (em texto, "14" viria antes de "8")
    {"x_column": "abre", "x_period": "hour_of_day", "agg": "count", "chart_type": "line"},
    {"x_column": "abre", "x_period": "day", "y_column": "hora", "agg": "mean"},
    {"x_column": "abre", "x_period": "week", "agg": "count", "chart_type": "line"},
    {"x_column": "abre", "x_period": "month", "y_column": "dur", "agg": "mean", "sort": "label"},
    {"x_column": "dia", "x_period": "month", "agg": "count", "sort": "label"},
    {"x_column": "hora", "x_period": "hour", "y_column": "dur", "agg": "max", "sort": "label"},
    {"x_column": "hora", "agg": "count", "chart_type": "line"},
    {"x_column": "dur", "agg": "count"},
    {"x_column": "fila", "series_column": "hora", "agg": "count", "chart_type": "stacked"},
    {"x_column": "fila", "agg": "count", "tip_columns": ["dur"], "sort": "label"},
    {"x_column": "fila", "y_column": "hora", "agg": "mean", "sort": "label"},
]


@pytest.mark.skipif(NODE is None, reason="Node não instalado")
def test_html_exportado_calcula_igual_ao_motor(tmp_path: Path) -> None:
    jobs = [["bi.chart", ChartConfig(**cfg).model_dump(mode="json")] for cfg in MIRROR]
    kpis = [{"column": "dur", "metric": "sum"}, {"column": "hora", "metric": "mean"}]
    # o período do indicador: o mesmo texto do motor, que a tela mostra no modelo de Exibir › Datas (spec 072)
    kpis += [
        {"metric": "count", "date_column": "dia", "period": period, "compare": "previous", "sparkline": True}
        for period in ("day", "week")
    ]
    jobs += [["bi.kpi_card", KpiConfig(**cfg).model_dump(mode="json")] for cfg in kpis]
    got = _js(tmp_path, jobs)
    keys = ("series", "series_names", "value_kind", "x_period", "point_count", "x_time", "series_time")
    for cfg, js in zip(MIRROR, got, strict=False):
        engine = _widget(**cfg)
        assert {k: engine.get(k) for k in keys} == {k: js.get(k) for k in keys}, cfg
    for cfg, js in zip(kpis, got[len(MIRROR) :], strict=True):
        engine = kpi_card(_Ctx(FRAME), KpiConfig(**cfg)).extra["bi_widget"]  # type: ignore[arg-type]
        assert (engine["value"], engine.get("value_kind")) == (js["value"], js.get("value_kind")), cfg
        for key in ("period_label", "trend"):
            assert engine.get(key) == js.get(key), (cfg, key)
        assert (engine.get("compare") or {}).get("label") == (js.get("compare") or {}).get("label"), cfg


@pytest.mark.skipif(NODE is None, reason="Node não instalado")
def test_html_exportado_explica_as_mesmas_combinacoes(tmp_path: Path) -> None:
    bad = [
        {"x_column": "hora", "x_period": "day", "agg": "count"},
        {"x_column": "fila", "y_column": "hora", "agg": "sum"},
    ]
    got = _js(tmp_path, [["bi.chart", ChartConfig(**cfg).model_dump(mode="json")] for cfg in bad])
    for cfg, js in zip(bad, got, strict=True):
        with pytest.raises(ValueError) as caught:
            _widget(**cfg)
        assert js == {"error": str(caught.value)}
