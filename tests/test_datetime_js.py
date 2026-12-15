"""Spec 069 no Node: as contas da tela da DateTime (``datetime_columns.js``), conferidas com o motor, a leitura do formato
antigo e a posição dos painéis (``popover.js``)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.domain.config_upgrades import datetime_steps
from prodata.engine import datetime_recipes
from prodata.nodes import REGISTRY
from test_datetime_steps import FILA, SHIFTS, TEMPOS
from test_datetime_tool import CASES, CHAMADOS
from test_formula_chain_js import _call, pytestmark  # noqa: F401  (pula sem Node)

CONFIG = REGISTRY["prep.datetime"].config
NAMES = {"Int": "Int64", "Float": "Float64"}


def _columns(schema: pl.Schema) -> list[dict[str, str]]:
    kinds = {c: datetime_recipes.family(t) for c, t in schema.items()}
    return [{"name": c, "type": NAMES.get(k, k)} for c, k in kinds.items()]


def _engine(frame: pl.DataFrame, steps: list[dict[str, Any]]) -> list[dict[str, str]]:
    cfg = CONFIG.model_validate({"steps": steps})
    chain = datetime_recipes.apply_many(frame.lazy(), cfg.steps, lambda _place: lambda _a, _b: [])
    return _columns(chain.frame.collect_schema())


def test_as_colunas_previstas_sao_as_do_motor(tmp_path: Path) -> None:
    queues = [(CHAMADOS, [c]) for c in CASES] + [(TEMPOS, [c]) for c, _ in SHIFTS]
    queues += [(CHAMADOS, FILA[:n]) for n in range(2, len(FILA) + 1)]
    jobs = []
    for frame, steps in queues:
        full = [s.model_dump(mode="json") for s in CONFIG.model_validate({"steps": steps}).steps]
        jobs.append(("columnsAfter", [full, _columns(frame.schema)]))
    for (frame, steps), got in zip(queues, _call(tmp_path, jobs, "datetime_columns.js"), strict=True):
        assert [{k: c[k] for k in ("name", "type")} for c in got] == _engine(frame, steps), steps


def test_cada_operacao_ve_as_de_cima_com_a_origem(tmp_path: Path) -> None:
    base = [{"name": "texto", "type": "String"}]
    steps = [
        {"recipe": "convert", "column": "texto", "result_type": "Date"},
        {"recipe": "shift", "column": "texto", "shift_unit": "hours", "target": "prazo"},
        {"recipe": "parts", "column": "prazo", "parts": [{"part": "hour"}]},
        {"recipe": "diff", "start": "texto", "end": "prazo"},
    ]
    one, two, users, kept, renamed = _call(
        tmp_path,
        [
            ("columnsAfter", [steps, base, 1]),
            ("columnsAfter", [steps, base, 2]),
            ("stepUsers", [steps, 1, base]),
            ("stepUsers", [steps, 0, base]),  # a conversão troca a própria coluna: sem ela, a coluna continua
            ("renameSteps", [steps, 1, "prazo", "limite"]),
        ],
        "datetime_columns.js",
    )
    assert one == [{"name": "texto", "type": "Date"}]
    assert two[1] == {"name": "prazo", "type": "Datetime", "origin": "operação 2"}
    assert (users, kept) == ([3, 4], [])
    assert renamed["count"] == 2
    assert (renamed["items"][2]["column"], renamed["items"][3]["end"]) == ("limite", "limite")


OLD: list[dict[str, Any]] = [
    {"recipe": "shift", "column": "dia", "amount": 3, "target": "d"},
    {"recipe": "bands", "column": "h", "bands": [{"name": "Dia", "start": "00:00"}], "isolate": True},
    {"steps": [{"recipe": "parts"}]},
    {},
]


def test_o_formato_antigo_e_lido_igual_na_tela_e_no_motor(tmp_path: Path) -> None:
    jobs: list[tuple[str, list[Any]]] = [("datetimeSteps", [c]) for c in OLD]
    defaults = json.loads(json.dumps(CONFIG().model_dump(mode="json")))
    jobs.append(("upgradeConfig", ["prep.datetime", OLD[0], defaults]))
    *same, filled = _call(tmp_path, jobs, "config_upgrades.js")
    assert same == [datetime_steps(c) for c in OLD]
    assert filled["steps"][0] == {**defaults["steps"][0], **OLD[0]}


@pytest.mark.parametrize(
    ("anchor", "height", "view", "top"),
    [
        ((100, 124), 394, 900, 128),  # cabe embaixo
        ((500, 524), 394, 900, 102),  # só cabe em cima
        ((300, 324), 394, 620, 218),  # não cabe em nenhum lado: encosta na borda de baixo
        ((300, 324), 900, 620, 8),  # maior que a tela: do topo, rolando por dentro
    ],
)
def test_o_painel_fica_sempre_dentro_da_tela(
    anchor: tuple[int, int], height: int, view: int, top: int, tmp_path: Path
) -> None:
    rect = {"left": 1200, "top": anchor[0], "bottom": anchor[1]}
    args = [rect, {"width": 300, "height": height}, {"width": 1280, "height": view}]
    [spot] = _call(tmp_path, [("popoverSpot", args)], "popover.js")
    assert spot["top"] == top and spot["left"] == 1280 - 300 - 8
    assert spot["top"] + min(height, spot["maxHeight"]) <= view - 8
