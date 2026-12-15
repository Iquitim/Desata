"""Spec 069: a DateTime com várias operações em ordem e a conta com duração (RF-6902..6914).

Os esperados são contas feitas à mão. As filas são comparadas com caixas empilhadas, com o SQL e com o grande volume.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.domain.workflow import Workflow
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from test_datetime_tool import CASES, CHAMADOS
from test_sql_equivalence import assert_same, run_both

H, M = timedelta(hours=1), timedelta(minutes=1)
TEMPOS = pl.DataFrame(
    {
        "dur": [90 * M, 20 * M, 30 * H, None],
        "pausa": [20 * M, 45 * M, 1 * H, 5 * M],
        "dh": [datetime(2026, 3, 6, 23, 30), datetime(2026, 1, 1), None, datetime(2026, 12, 31, 12)],
        "dia": [date(2026, 3, 6), date(2026, 1, 1), None, date(2026, 12, 31)],
        "hora": [time(23, 30), time(0, 10), None, time(12, 0)],
        "n": [2, -1, 3, 1],
        "txt": ["06/03/2026 17:00", "09/03/2026 10:00", "xx", None],
    }
)


def _run(steps: Any, store: DatasetStore, tmp_path: Path, frame: pl.DataFrame = TEMPOS) -> Any:
    spec = REGISTRY["prep.datetime"]
    config = {"steps": steps} if isinstance(steps, list) else steps
    return spec.run(NodeContext({"in": frame}, {}, store, tmp_path), spec.config.model_validate(config))


def _shift(column: str, **rest: Any) -> dict[str, Any]:
    return {"recipe": "shift", "column": column, "target": "r", **rest}


# ------------------------------------------------------------------ conta com duração

SHIFTS: list[tuple[dict[str, Any], list[Any]]] = [
    # duração ± número
    (_shift("dur", amount=45, shift_unit="minutes"), [135 * M, 65 * M, 30 * H + 45 * M, None]),
    (
        _shift("dur", amount=1, shift_unit="hours", direction="subtract"),
        [30 * M, -40 * M, 29 * H, None],
    ),
    (_shift("dur", amount=1, shift_unit="days"), [25.5 * H, 24 * H + 20 * M, 54 * H, None]),
    (_shift("dur", amount_column="n", shift_unit="hours"), [3.5 * H, -40 * M, 33 * H, None]),
    # duração ± duração
    (_shift("dur", amount_column="pausa"), [110 * M, 65 * M, 31 * H, None]),
    (_shift("dur", amount_column="pausa", direction="subtract"), [70 * M, -25 * M, 29 * H, None]),
    (_shift("dur", amount_text="1:30:00", shift_unit="duration"), [3 * H, 110 * M, 31.5 * H, None]),
    # data, data e hora e hora ± duração
    (
        _shift("dh", amount_column="pausa"),
        [datetime(2026, 3, 6, 23, 50), datetime(2026, 1, 1, 0, 45), None, datetime(2026, 12, 31, 12, 5)],
    ),
    (
        _shift("dh", amount_text="90 min", shift_unit="duration", direction="subtract"),
        [datetime(2026, 3, 6, 22), datetime(2025, 12, 31, 22, 30), None, datetime(2026, 12, 31, 10, 30)],
    ),
    (
        _shift("dia", amount_column="pausa"),
        [datetime(2026, 3, 6, 0, 20), datetime(2026, 1, 1, 0, 45), None, datetime(2026, 12, 31, 0, 5)],
    ),
    (_shift("hora", amount_column="pausa"), [time(23, 50), time(0, 55), None, time(12, 5)]),
    (
        _shift("hora", amount_text="2h30", shift_unit="duration", direction="subtract"),
        [time(21, 0), time(21, 40), None, time(9, 30)],
    ),
    # a coluna de hora lida como duração
    (
        _shift("dia", amount_column="hora"),
        [datetime(2026, 3, 6, 23, 30), datetime(2026, 1, 1, 0, 10), None, datetime(2026, 12, 31, 12)],
    ),
    # tirar com as unidades de antes
    (
        _shift("dia", amount=1, shift_unit="months", direction="subtract"),
        [date(2026, 2, 6), date(2025, 12, 1), None, date(2026, 11, 30)],
    ),
    (
        _shift("dia", amount=1, shift_unit="business_days", direction="subtract"),
        [date(2026, 3, 5), date(2025, 12, 31), None, date(2026, 12, 30)],
    ),
    (
        _shift("dia", amount_column="n", shift_unit="days", direction="subtract"),
        [date(2026, 3, 4), date(2026, 1, 2), None, date(2026, 12, 30)],
    ),
]
IDS = [" ".join(str(v) for v in c.values()) for c, _ in SHIFTS]


@pytest.mark.parametrize(("step", "expected"), SHIFTS, ids=IDS)
def test_soma_e_tira_com_duracao(
    step: dict[str, Any], expected: list[Any], store: DatasetStore, tmp_path: Path
) -> None:
    assert _run([step], store, tmp_path).tables["out"]["r"].to_list() == expected
    assert_same(run_both("prep.datetime", {"in": TEMPOS}, store, tmp_path, steps=[step]))


def test_o_nome_sugerido_diz_se_somou_ou_tirou(store: DatasetStore, tmp_path: Path) -> None:
    steps = [
        {"recipe": "shift", "column": "dur", "shift_unit": "hours", "direction": d}
        for d in ("add", "subtract")
    ]
    assert _run(steps, store, tmp_path).tables["out"].columns[-2:] == ["dur_somado", "dur_subtraido"]


@pytest.mark.parametrize(
    ("step", "message"),
    [
        (_shift("dur", shift_unit="months"), "não têm um tamanho fixo"),
        (_shift("dur", shift_unit="business_days"), "não têm um tamanho fixo"),
        (_shift("dh", shift_unit="duration", amount_text="abc"), "'abc' não é uma duração"),
        (_shift("dh", shift_unit="duration", amount_text=""), "não é uma duração"),
        (_shift("dh", shift_unit="duration", amount_column="n"), r"\[n\] é número: escolha a unidade"),
        (_shift("dh", amount_column="txt"), "precisa ser número ou duração"),
        (_shift("txt"), "é texto"),
    ],
)
def test_conta_que_nao_da_diz_o_que_fazer(
    step: dict[str, Any], message: str, store: DatasetStore, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match=message):
        _run([step], store, tmp_path)


# ------------------------------------------------------------------ várias operações

FILA: list[dict[str, Any]] = [
    {"recipe": "convert", "column": "texto"},
    {"recipe": "shift", "column": "texto", "amount": 2, "shift_unit": "hours", "target": "prazo"},
    {"recipe": "diff", "start": "abre", "end": "prazo", "unit": "duration", "target": "folga"},
    {
        "recipe": "shift",
        "column": "folga",
        "amount_text": "0:30",
        "shift_unit": "duration",
        "target": "folga",
    },
    {"recipe": "parts", "column": "prazo", "parts": [{"part": "month"}, {"part": "hour", "name": "h"}]},
    {"recipe": "diff", "start": "prazo", "end": "fecha", "business_days": True},
    {
        "recipe": "shift",
        "column": "prazo",
        "amount_column": "h",
        "shift_unit": "business_days",
        "target": "fim",
    },
    {"recipe": "business", "start": "prazo", "end": "fecha", "unit": "minutes"},
]


def test_a_fila_da_o_mesmo_que_caixas_empilhadas(store: DatasetStore, tmp_path: Path) -> None:
    stacked = CHAMADOS
    for step in FILA:
        stacked = _run(step, store, tmp_path, stacked).tables["out"]
    out = _run(FILA, store, tmp_path, CHAMADOS).tables["out"]
    assert out.equals(stacked)
    assert out["prazo"].to_list()[:2] == [datetime(2026, 3, 6, 19, 0), datetime(2026, 3, 9, 12, 0)]
    assert out["folga"].to_list()[0] == timedelta(hours=2, minutes=30)  # 2 h depois da abertura, mais 30 min


def test_a_fila_no_sql_e_no_grande_volume(store: DatasetStore, tmp_path: Path) -> None:
    assert_same(run_both("prep.datetime", {"in": CHAMADOS}, store, tmp_path, steps=FILA))
    spec = REGISTRY["prep.datetime"]
    cfg = spec.config.model_validate({"steps": FILA})
    planned = spec.lazy(NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": CHAMADOS.lazy()}), cfg)  # type: ignore[misc]
    assert planned.tables["out"].collect().equals(_run(FILA, store, tmp_path, CHAMADOS).tables["out"])


@pytest.mark.parametrize(
    "step", CASES, ids=lambda c: "-".join(str(v) for v in c.values() if isinstance(v, str))
)
def test_cada_cartao_tambem_como_segunda_operacao(
    step: dict[str, Any], store: DatasetStore, tmp_path: Path
) -> None:
    """A segunda operação lê a consulta da primeira, não um bloco: os tipos e a amostra precisam chegar certos."""
    first = {"recipe": "shift", "column": "fecha", "amount": 0, "shift_unit": "hours", "target": "copia"}
    assert_same(run_both("prep.datetime", {"in": CHAMADOS}, store, tmp_path, steps=[first, step]))


def test_avisos_e_contagens_dizem_a_operacao(store: DatasetStore, tmp_path: Path) -> None:
    steps = [FILA[0], {"recipe": "diff", "start": "abre", "end": "fecha"}]
    extra = _run(steps, store, tmp_path, CHAMADOS).extra
    assert [(i["operacao"], i["receita"]) for i in extra["datetime"]] == [(1, "convert"), (2, "diff")]
    assert (extra["datetime"][0]["falhas"], extra["datetime"][1]["negativas"]) == (1, 1)
    assert extra["warnings"][0].startswith("Operação 1: 1 valor(es) de [texto]")
    assert extra["warnings"][1].startswith("Operação 2: 1 linha(s) com o fim antes")
    alone = _run(FILA[:1], store, tmp_path, CHAMADOS).extra["warnings"][0]
    assert alone.startswith("1 valor(es)")  # uma operação só: sem número


def test_o_erro_diz_a_operacao_e_como_resolver(store: DatasetStore, tmp_path: Path) -> None:
    use = {"recipe": "parts", "column": "prazo", "parts": [{"part": "year"}]}
    make = {"recipe": "shift", "column": "abre", "target": "prazo"}
    with pytest.raises(ValueError, match=r"Operação 1: \[prazo\] só existe a partir da operação 2"):
        _run([use, make], store, tmp_path, CHAMADOS)
    with pytest.raises(ValueError, match=r"Operação 2: Coluna \[nada\] não existe"):
        _run([make, {**use, "column": "nada"}], store, tmp_path, CHAMADOS)
    with pytest.raises(ValueError, match="Adicione ao menos uma operação"):
        _run([], store, tmp_path, CHAMADOS)


# ------------------------------------------------------------------ fluxo da 1.0.0


def test_fluxo_da_100_abre_como_uma_operacao(store: DatasetStore, tmp_path: Path) -> None:
    old = {"recipe": "shift", "column": "dia", "amount": -3, "shift_unit": "days", "place": "SP"}
    raw = {
        "id": "wf",
        "name": "wf",
        "nodes": [{"id": "n", "type": "prep.datetime", "config": old}],
        "edges": [],
    }
    config = Workflow.model_validate(raw).nodes[0].config
    assert config == {"steps": [old]}
    before = _run(old, store, tmp_path).tables["out"]
    assert before.equals(_run(config, store, tmp_path).tables["out"])
    assert before["dia_somado"].to_list()[0] == date(2026, 3, 3)


def test_uma_operacao_le_o_bloco_direto(store: DatasetStore, tmp_path: Path) -> None:
    """RF-6906: com uma operação, o código continua o de antes, sem subconsulta."""
    from prodata.engine.sql.fragment import SQL_REGISTRY, SqlContext, SqlInput

    ctx = SqlContext({"in": SqlInput("vendas", ["d"], {"d": "Date"})})
    config = REGISTRY["prep.datetime"].config
    one = config.model_validate({"recipe": "shift", "column": "d"})
    assert SQL_REGISTRY["prep.datetime"](ctx, one)["out"].sql.endswith("\nFROM vendas AS src")
    ctx = SqlContext({"in": SqlInput("vendas", ["d"], {"d": "Date"})})
    two = config.model_validate(
        {"steps": [one.steps[0], {"recipe": "parts", "column": "d_somado", "parts": [{"part": "year"}]}]}
    )
    sql = SQL_REGISTRY["prep.datetime"](ctx, two)["out"].sql
    assert sql.count("FROM vendas AS src") == 1 and "FROM (\nSELECT" in sql


def test_a_segunda_operacao_ve_a_amostra_ja_transformada(store: DatasetStore, tmp_path: Path) -> None:
    """Os feriados do SQL vêm dos anos da amostra: a coluna criada na operação 1 (dez anos à frente) precisa estar lá."""
    steps = [
        {"recipe": "shift", "column": "dia", "amount": 12, "shift_unit": "years", "target": "longe"},
        {"recipe": "diff", "start": "dia", "end": "longe", "business_days": True},
    ]
    assert_same(run_both("prep.datetime", {"in": CHAMADOS}, store, tmp_path, steps=steps))
