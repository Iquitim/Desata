"""Spec 062 T09: a caixa Data e hora no motor e no SQL (RF-6241..6250).

Os esperados são contas feitas à mão. Cada cartão também é conferido contra o SQL (o mesmo resultado) e contra a
leitura em partes (o mesmo resultado da memória).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import ValidationError

from prodata.engine import datetime_recipes
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from test_sql_equivalence import assert_same, run_both

H = 3600
CHAMADOS = pl.DataFrame(
    {
        "id": [1, 2, 3, 4, 5],
        "texto": ["06/03/2026 17:00", "09/03/2026 10:00", "31/12/2026 23:59", "xx", None],
        "abre": [
            datetime(2026, 3, 6, 17, 0),  # sexta, fim do expediente
            datetime(2026, 3, 9, 10, 0),  # segunda
            datetime(2026, 12, 31, 23, 59),  # véspera do feriado de 1º de janeiro
            datetime(2026, 1, 31, 12, 0),  # sábado
            None,
        ],
        "fecha": [
            datetime(2026, 3, 9, 9, 30),
            datetime(2026, 3, 9, 14, 30),
            datetime(2027, 1, 4, 9, 0),
            datetime(2026, 1, 30, 12, 0),  # antes da abertura
            datetime(2026, 1, 1),
        ],
        "dia": [date(2026, 3, 6), date(2026, 3, 7), date(2026, 1, 31), date(2026, 2, 28), None],
        "hora_txt": ["08:15", "", "25:00", "7h30", None],
        "entrada": [time(8, 0), time(22, 30), time(5, 59), time(12, 0), None],
        "saida": [time(17, 30), time(6, 0), time(6, 0), time(12, 0), time(1, 0)],
        "n": [1, -1, 2, 0, None],
    }
)


def _run(config: dict[str, Any], store: DatasetStore, tmp_path: Path, frame: pl.DataFrame = CHAMADOS) -> Any:
    spec = REGISTRY["prep.datetime"]
    return spec.run(NodeContext({"in": frame}, {}, store, tmp_path), spec.config.model_validate(config))


def _col(config: dict[str, Any], store: DatasetStore, tmp_path: Path, name: str) -> list[Any]:
    return _run(config, store, tmp_path).tables["out"][name].to_list()


# ------------------------------------------------------------------ converter


def test_converte_achando_o_formato_e_conta_o_que_nao_converteu(store: DatasetStore, tmp_path: Path) -> None:
    out = _run({"recipe": "convert", "column": "texto"}, store, tmp_path)
    assert out.tables["out"]["texto"].to_list()[:4] == [
        datetime(2026, 3, 6, 17, 0),
        datetime(2026, 3, 9, 10, 0),
        datetime(2026, 12, 31, 23, 59),
        None,
    ]
    info = out.extra["datetime"][0]
    assert (info["formato"], info["convertidas"], info["falhas"], info["exemplos_falha"]) == (
        "%d/%m/%Y %H:%M",
        3,
        1,
        ["xx"],
    )
    assert "1 valor(es) de [texto] não viraram data e hora" in out.extra["warnings"][0]


@pytest.mark.parametrize(
    ("values", "result", "expected"),
    [
        (["03/04/2026", "25/12/2026"], "Date", ["%d/%m/%Y"]),  # o dia 25 decide pelo brasileiro
        (["03/04/2026", "12/25/2026", "12/26/2026"], "Date", ["%m/%d/%Y"]),  # o americano converte tudo
        (["03/04/2026"], "Date", ["%d/%m/%Y"]),  # empate: o brasileiro; o americano nada acrescenta
        (["2026-03-04 08:00:00"], "Datetime", ["%Y-%m-%d %H:%M:%S"]),
        (["08:00", "8:05 PM", "11:30 AM"], "Time", ["%I:%M %p", "%H:%M"]),
        (["abc"], "Date", []),
    ],
)
def test_formatos_achados_nas_primeiras_linhas(values: list[str], result: str, expected: list[str]) -> None:
    assert datetime_recipes.detect_formats(values, result) == expected


def test_formato_escrito_e_coluna_nova(store: DatasetStore, tmp_path: Path) -> None:
    frame = pl.DataFrame({"t": ["2026|03|04", "nada"]})
    config = {
        "recipe": "convert",
        "column": "t",
        "text_format": "%Y|%m|%d",
        "result_type": "Date",
        "target": "d",
    }
    out = _run(config, store, tmp_path, frame)
    assert out.tables["out"].columns == ["t", "d"]
    assert out.tables["out"]["d"].to_list() == [date(2026, 3, 4), None]


def test_converte_duracao_e_hora(store: DatasetStore, tmp_path: Path) -> None:
    frame = pl.DataFrame({"t": ["1:30", "90 min", "2h30"], "h": ["08:00", "8:05 PM", "23:59:59"]})
    dur = _run({"recipe": "convert", "column": "t", "result_type": "Duration"}, store, tmp_path, frame)
    assert dur.tables["out"]["t"].to_list() == [timedelta(minutes=90)] * 2 + [timedelta(hours=2, minutes=30)]
    clock = _run({"recipe": "convert", "column": "h", "result_type": "Time"}, store, tmp_path, frame)
    assert clock.tables["out"]["h"].to_list()[0] == time(8, 0)


# ------------------------------------------------------------------ partes, tempo entre duas, somar


def test_separa_em_partes_com_nomes_sugeridos(store: DatasetStore, tmp_path: Path) -> None:
    parts = ["date", "time", "year", "month", "month_name", "day", "weekday", "weekday_name", "week", "quarter",
             "hour", "minute", "year_month"]  # fmt: skip
    out = _run({"recipe": "parts", "column": "abre", "parts": [{"part": p} for p in parts]}, store, tmp_path)
    row = out.tables["out"].row(2, named=True)
    assert {k: v for k, v in row.items() if k.startswith("abre_")} == {
        "abre_data": date(2026, 12, 31),
        "abre_hora": time(23, 59),
        "abre_ano": 2026,
        "abre_mes": 12,
        "abre_nome_mes": "dezembro",
        "abre_dia": 31,
        "abre_dia_semana": 4,
        "abre_nome_dia": "quinta-feira",
        "abre_semana": 53,
        "abre_trimestre": 4,
        "abre_hora_do_dia": 23,
        "abre_minuto": 59,
        "abre_ano_mes": "2026-12",
    }


def test_tempo_entre_duas_em_horas_e_negativo_contado(store: DatasetStore, tmp_path: Path) -> None:
    out = _run({"recipe": "diff", "start": "abre", "end": "fecha", "unit": "hours"}, store, tmp_path)
    assert out.tables["out"]["horas_entre"].to_list() == [64.5, 4.5, pytest.approx(81 + 1 / 60), -24.0, None]
    assert out.extra["datetime"][0]["negativas"] == 1
    assert "1 linha(s) com o fim antes do início ficaram negativas" in out.extra["warnings"][0]


def test_tempo_entre_horas_do_dia(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "diff", "start": "entrada", "end": "saida", "unit": "duration"}
    assert _col(config, store, tmp_path, "tempo_entre")[:2] == [
        timedelta(hours=9, minutes=30),
        -timedelta(hours=16, minutes=30),
    ]


def test_dias_uteis_entre_duas_datas(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "diff", "start": "dia", "end": "fecha", "business_days": True}
    # sexta→segunda: 1; sábado→segunda: 0; 31/01→30/01: -1 (só a sexta 30, contada ao contrário)
    assert _col(config, store, tmp_path, "dias_uteis_entre")[:2] == [1, 0]
    assert _col({**config, "start": "abre"}, store, tmp_path, "dias_uteis_entre")[3] == -1


def test_soma_meses_dias_uteis_e_horas(store: DatasetStore, tmp_path: Path) -> None:
    months = {"recipe": "shift", "column": "dia", "amount_column": "n", "shift_unit": "months"}
    assert _col(months, store, tmp_path, "dia_somado") == [
        date(2026, 4, 6), date(2026, 2, 7), date(2026, 3, 31), date(2026, 2, 28), None,
    ]  # fmt: skip
    useful = {**months, "shift_unit": "business_days"}
    # sexta +1 = segunda; sábado -1 = sexta; sábado 31/01 +2 = terça 03/02 (como o DIATRABALHO do Excel)
    assert _col(useful, store, tmp_path, "dia_somado")[:3] == [
        date(2026, 3, 9),
        date(2026, 3, 6),
        date(2026, 2, 3),
    ]
    clock = {"recipe": "shift", "column": "entrada", "amount": 2, "shift_unit": "hours"}
    assert _col(clock, store, tmp_path, "entrada_somado")[:2] == [
        time(10, 0),
        time(0, 30),
    ]  # passa da meia-noite


def test_dias_uteis_pulam_o_feriado(store: DatasetStore, tmp_path: Path) -> None:
    frame = pl.DataFrame({"d": [date(2026, 4, 2)]})  # quinta antes da Sexta-feira Santa (03/04)
    config = {"recipe": "shift", "column": "d", "amount": 1, "shift_unit": "business_days"}
    assert _run(config, store, tmp_path, frame).tables["out"]["d_somado"].to_list() == [date(2026, 4, 6)]


# ------------------------------------------------------------------ arredondar, juntar, faixas


@pytest.mark.parametrize(
    ("period", "mode", "expected"),
    [
        ("15min", "start", datetime(2026, 3, 9, 10, 0)),
        ("15min", "nearest", datetime(2026, 3, 9, 10, 15)),
        ("hour", "nearest", datetime(2026, 3, 9, 10, 0)),
        ("week", "start", datetime(2026, 3, 9)),
        ("month", "nearest", datetime(2026, 3, 1)),
    ],
)
def test_arredonda(period: str, mode: str, expected: datetime, store: DatasetStore, tmp_path: Path) -> None:
    frame = pl.DataFrame({"t": [datetime(2026, 3, 9, 10, 8)]})
    config = {"recipe": "round", "column": "t", "period": period, "round_mode": mode, "target": "r"}
    assert _run(config, store, tmp_path, frame).tables["out"]["r"].to_list() == [expected]


def test_arredonda_mes_para_o_mais_proximo_e_hora_do_dia(store: DatasetStore, tmp_path: Path) -> None:
    month = {"recipe": "round", "column": "abre", "period": "month", "round_mode": "nearest"}
    assert _col(month, store, tmp_path, "abre_mes")[2:4] == [datetime(2027, 1, 1), datetime(2026, 2, 1)]
    clock = {"recipe": "round", "column": "entrada", "period": "hour", "round_mode": "nearest"}
    assert _col(clock, store, tmp_path, "entrada_hora")[:3] == [time(8, 0), time(23, 0), time(6, 0)]


def test_junta_data_e_hora(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "combine", "date_column": "dia", "time_column": "hora_txt"}
    out = _run(config, store, tmp_path)
    assert out.tables["out"]["data_hora"].to_list() == [
        datetime(2026, 3, 6, 8, 15), datetime(2026, 3, 7), None, datetime(2026, 2, 28, 7, 30), None,
    ]  # fmt: skip
    assert out.extra["datetime"][0]["falhas"] == 1  # "25:00" não é hora do dia; o vazio vale 00:00
    empty = _col({**config, "empty_time": "null"}, store, tmp_path, "data_hora")
    assert empty[1] is None


def test_faixas_de_horario(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "bands", "column": "entrada"}
    assert _col(config, store, tmp_path, "entrada_faixa") == ["Manhã", "Noite", "Madrugada", "Tarde", None]


@pytest.mark.parametrize(
    ("bands", "message"),
    [
        ([{"name": "Dia", "start": "06:00"}], "começar às 00:00"),
        ([{"name": "A", "start": "00:00"}, {"name": "B", "start": "00:00"}], "não podem começar no mesmo"),
        ([{"name": "A", "start": "00:00"}, {"name": "B", "start": "25:00"}], "inválida"),
        ([{"name": "", "start": "00:00"}], "nome para cada faixa"),
    ],
)
def test_faixas_sem_buraco_nem_sobreposicao(bands: list[dict[str, str]], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        REGISTRY["prep.datetime"].config.model_validate({"recipe": "bands", "bands": bands})


# ------------------------------------------------------------------ horário comercial

WEEK_LUNCH = [
    {"day": d, "on": d < 5, "start": "08:00", "end": "18:00", "lunch_start": "12:00", "lunch_end": "13:00"}
    for d in range(7)
]


def test_tempo_util_com_almoco_feriado_e_virada_de_ano(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "business", "start": "abre", "end": "fecha", "unit": "hours", "schedule": WEEK_LUNCH}
    # sexta 17h→segunda 9h30: 1h + 1h30; segunda 10h→14h30 sem o almoço: 3h30; 31/12 23h59→04/01 9h: 1º de janeiro
    # é feriado e 02–03 são fim de semana, sobra 1h; sábado→sexta ao contrário: sexta 12h–18h menos o almoço = -5h
    assert _col(config, store, tmp_path, "tempo_util") == [2.5, 3.5, 1.0, -5.0, None]


def test_dentro_ou_fora_do_expediente(store: DatasetStore, tmp_path: Path) -> None:
    out = _run({"recipe": "business", "start": "abre", "schedule": WEEK_LUNCH}, store, tmp_path)
    assert out.tables["out"]["no_expediente"].to_list() == [True, True, False, False, None]
    assert out.extra["datetime"][0]["fora"] == 2


@pytest.mark.parametrize(
    ("day", "message"),
    [
        ({"day": 0, "start": "18:00", "end": "08:00"}, "saída precisa ser depois"),
        ({"day": 0, "lunch_start": "12:00"}, "preencha o começo e o fim do almoço"),
        ({"day": 0, "lunch_start": "07:00", "lunch_end": "08:30"}, "dentro do expediente"),
    ],
)
def test_expediente_que_nao_fecha_diz_o_que_fazer(day: dict[str, Any], message: str) -> None:
    schedule = [day, *({"day": d} for d in range(1, 7))]
    with pytest.raises(ValidationError, match=message):
        REGISTRY["prep.datetime"].config.model_validate({"recipe": "business", "schedule": schedule})


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({"recipe": "parts", "column": "dia", "parts": [{"part": "hour"}]}, "é data, sem hora"),
        ({"recipe": "diff", "start": "entrada", "end": "abre"}, "Hora só se compara com hora"),
        ({"recipe": "shift", "column": "entrada", "shift_unit": "months"}, "some segundos, minutos ou horas"),
        ({"recipe": "round", "column": "dia", "period": "hour"}, "arredonde por dia, semana ou mês"),
        (
            {"recipe": "business", "start": "abre", "end": "fecha", "unit": "days"},
            "minutos, horas ou duração",
        ),
        ({"recipe": "convert", "column": "texto", "text_format": "dd/mm"}, "sem códigos"),
        (
            {"recipe": "convert", "column": "texto", "result_type": "Duration", "text_format": "%H"},
            "não usa formato",
        ),
        ({"recipe": "bands", "column": "texto"}, "é texto"),
    ],
)
def test_configuracao_que_nao_serve_diz_o_que_fazer(
    config: dict[str, Any], message: str, store: DatasetStore, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match=message):
        _run(config, store, tmp_path)


# ------------------------------------------------------------------ SQL e grande volume

CASES: list[dict[str, Any]] = [
    {"recipe": "convert", "column": "texto"},
    {"recipe": "convert", "column": "texto", "result_type": "Date", "target": "so_dia"},
    {"recipe": "convert", "column": "hora_txt", "result_type": "Time"},
    {"recipe": "convert", "column": "hora_txt", "result_type": "Duration"},
    {"recipe": "convert", "column": "abre", "result_type": "Date"},
    {
        "recipe": "parts",
        "column": "abre",
        "parts": [{"part": p} for p in datetime_recipes.PART_SUFFIX],
    },
    {
        "recipe": "parts",
        "column": "entrada",
        "parts": [{"part": "hour"}, {"part": "minute"}, {"part": "time"}],
    },
    {"recipe": "diff", "start": "abre", "end": "fecha", "unit": "minutes"},
    {"recipe": "diff", "start": "abre", "end": "fecha", "unit": "duration"},
    {"recipe": "diff", "start": "dia", "end": "abre", "unit": "days"},
    {"recipe": "diff", "start": "entrada", "end": "saida", "unit": "hours"},
    {"recipe": "diff", "start": "dia", "end": "fecha", "business_days": True},
    {"recipe": "shift", "column": "abre", "amount": -90, "shift_unit": "minutes"},
    {"recipe": "shift", "column": "dia", "amount": 1.5, "shift_unit": "weeks"},
    {"recipe": "shift", "column": "dia", "amount": 3, "shift_unit": "hours"},
    {"recipe": "shift", "column": "dia", "amount_column": "n", "shift_unit": "months"},
    {"recipe": "shift", "column": "abre", "amount_column": "n", "shift_unit": "years"},
    {"recipe": "shift", "column": "dia", "amount_column": "n", "shift_unit": "business_days"},
    {"recipe": "shift", "column": "abre", "amount": 3, "shift_unit": "business_days"},
    {"recipe": "shift", "column": "entrada", "amount": 2, "shift_unit": "hours"},
    {"recipe": "round", "column": "abre", "period": "15min", "round_mode": "nearest"},
    {"recipe": "round", "column": "abre", "period": "hour"},
    {"recipe": "round", "column": "abre", "period": "week", "round_mode": "nearest"},
    {"recipe": "round", "column": "abre", "period": "month", "round_mode": "nearest"},
    {"recipe": "round", "column": "dia", "period": "month"},
    {"recipe": "round", "column": "entrada", "period": "30min", "round_mode": "nearest"},
    {"recipe": "combine", "date_column": "dia", "time_column": "hora_txt"},
    {"recipe": "combine", "date_column": "dia", "time_column": "hora_txt", "empty_time": "null"},
    {"recipe": "combine", "date_column": "abre", "time_column": "entrada"},
    {"recipe": "bands", "column": "entrada"},
    {
        "recipe": "bands",
        "column": "abre",
        "bands": [
            {"name": "Fora", "start": "00:00"},
            {"name": "Dentro", "start": "08:00"},
            {"name": "Fora ", "start": "18:00"},
        ],
    },
    {"recipe": "business", "start": "abre", "end": "fecha", "unit": "minutes", "schedule": WEEK_LUNCH},
    {"recipe": "business", "start": "abre", "end": "fecha", "unit": "duration"},
    {"recipe": "business", "start": "abre", "schedule": WEEK_LUNCH},
]


def _id(config: dict[str, Any]) -> str:
    return "-".join(str(v) for k, v in config.items() if k not in ("parts", "bands", "schedule"))


@pytest.mark.parametrize("config", CASES, ids=_id)
def test_sql_igual_ao_motor(config: dict[str, Any], store: DatasetStore, tmp_path: Path) -> None:
    assert_same(run_both("prep.datetime", {"in": CHAMADOS}, store, tmp_path, **config))


@pytest.mark.parametrize("config", CASES, ids=_id)
def test_grande_volume_igual_a_memoria(config: dict[str, Any], store: DatasetStore, tmp_path: Path) -> None:
    spec = REGISTRY["prep.datetime"]
    cfg = spec.config.model_validate(config)
    eager = spec.run(NodeContext({"in": CHAMADOS}, {}, store, tmp_path), cfg)
    planned = spec.lazy(NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": CHAMADOS.lazy()}), cfg)  # type: ignore[misc]
    assert planned.tables["out"].collect().equals(eager.tables["out"])


def test_sql_leva_os_feriados_como_tabela(store: DatasetStore, tmp_path: Path) -> None:
    import duckdb

    from prodata.engine.sql.fragment import SQL_REGISTRY, SqlContext
    from prodata.engine.sql.macros import install_all
    from test_sql_equivalence import _inputs

    con = duckdb.connect(":memory:")
    install_all(con)
    try:
        ctx = SqlContext(_inputs(con, {"in": CHAMADOS}), sample=lambda port: CHAMADOS)
        cfg = REGISTRY["prep.datetime"].config.model_validate(
            {"recipe": "business", "start": "abre", "end": "fecha"}
        )
        fragment = SQL_REGISTRY["prep.datetime"](ctx, cfg)["out"]
    finally:
        con.close()
    assert "AS pd_feriados(dia)" in fragment.sql and "DATE '2027-01-01'" in fragment.sql
    assert any("Feriados de BR de 2025 a 2028" in n for n in fragment.notes)


INSTANTES = pl.DataFrame(
    {
        "t": [
            datetime(2026, 3, 9, 8, 0),  # entrada: dentro
            datetime(2026, 3, 9, 12, 30),  # almoço: fora
            datetime(2026, 3, 9, 13, 0),  # volta do almoço: dentro
            datetime(2026, 3, 9, 18, 0),  # saída: fora
            datetime(2026, 4, 3, 10, 0),  # Sexta-feira Santa: fora
            datetime(2026, 3, 8, 10, 0),  # domingo: fora
        ],
        "h": ["08:00", "8:05 PM", "11:30 AM", "23:59", "7:15 am", "x"],
    }
)


def test_dentro_do_expediente_no_almoco_na_saida_e_no_feriado(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "business", "start": "t", "schedule": WEEK_LUNCH}
    out = _run(config, store, tmp_path, INSTANTES)
    assert out.tables["out"]["no_expediente"].to_list() == [True, False, True, False, False, False]
    assert_same(run_both("prep.datetime", {"in": INSTANTES}, store, tmp_path, **config))


def test_hora_com_formatos_misturados_no_motor_e_no_sql(store: DatasetStore, tmp_path: Path) -> None:
    config = {"recipe": "convert", "column": "h", "result_type": "Time"}
    out = _run(config, store, tmp_path, INSTANTES)
    assert out.tables["out"]["h"].to_list() == [
        time(8, 0),
        time(20, 5),
        time(11, 30),
        time(23, 59),
        time(7, 15),
        None,
    ]
    assert_same(run_both("prep.datetime", {"in": INSTANTES}, store, tmp_path, **config))


def test_feriados_editados_valem_no_motor_e_no_sql(store: DatasetStore, tmp_path: Path) -> None:
    """As edições de feriados da pessoa ou da equipe chegam ao motor e ao SQL (o recesso de 09/03 não é útil)."""
    from prodata.catalog.holidays import Edits, Holiday
    from prodata.domain.workflow import Workflow
    from prodata.engine.sql.fragment import SqlInput
    from prodata.engine.sql.plan import OK, Env, _translate

    edits = Edits()
    edits.include(
        Holiday(id="meu/recesso", nome="Recesso", tipo="meu", abrangencia="BR", unico=date(2026, 3, 9))
    )
    config = {"recipe": "diff", "start": "dia", "end": "fecha", "business_days": True}
    spec = REGISTRY["prep.datetime"]
    ctx = NodeContext({"in": CHAMADOS}, {}, store, tmp_path, team_holidays=edits)
    engine = spec.run(ctx, spec.config.model_validate(config)).tables["out"]
    assert engine["dias_uteis_entre"].to_list()[:2] == [1, 0]  # sexta 06/03 conta; o recesso é o dia do fim
    shifted = {"recipe": "shift", "column": "dia", "amount": 1, "shift_unit": "business_days"}
    after = spec.run(ctx, spec.config.model_validate(shifted)).tables["out"]["dia_somado"].to_list()
    assert after[0] == date(2026, 3, 10)  # sexta +1 pula o recesso de segunda
    workflow = Workflow.model_validate(
        {
            "id": "wf",
            "name": "wf",
            "nodes": [{"id": "n", "type": "prep.datetime", "config": shifted}],
            "edges": [],
        }
    )
    inputs = {"in": SqlInput("bloco", CHAMADOS.columns, {c: "Date" for c in CHAMADOS.columns})}
    env = Env(None, holiday_edits=lambda: edits)  # type: ignore[arg-type]
    state, _why, fragments = _translate(workflow, "n", env, inputs)
    assert state == OK and "DATE '2026-03-09'" in fragments["out"].sql
