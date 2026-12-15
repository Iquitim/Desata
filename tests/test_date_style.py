"""Spec 072: as datas no modelo escolhido em Exibir › Datas, Brasil ou Estados Unidos. A tela (date_style.js e
time_format.js no Node), os textos do servidor pelo cabeçalho e a regra de que nenhuma tela formata data por conta."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prodata import date_style
from prodata.scheduling.model import when_text

JS = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node não instalado")


def _node(tmp_path: Path, style: str, calls: list[tuple[str, str, list[Any]]]) -> list[Any]:
    script = tmp_path / "rodar.mjs"
    script.write_text(
        f"import * as d from {json.dumps((JS / 'date_style.js').as_uri())};\n"
        f"import * as t from {json.dumps((JS / 'time_format.js').as_uri())};\n"
        f"import * as h from {json.dumps((JS / 'date_hints.js').as_uri())};\n"
        f"import * as c from {json.dumps((JS / 'col_format.js').as_uri())};\n"
        f"d.setDateStyle({json.dumps(style)}, false);\n"
        f"const calls = {json.dumps(calls)};\n"
        "const mods = { d, t, h, c };\n"
        "console.log(JSON.stringify(calls.map(([m, name, args]) => mods[m][name](...args))));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return list(json.loads(out.stdout))


CALLS: list[tuple[str, str, list[Any]]] = [
    ("t", "temporalText", ["Date", "2026-12-31", {}]),
    ("t", "temporalText", ["Datetime", "2026-12-31T14:30:15", {}]),
    ("t", "temporalText", ["Datetime", "2026-12-31T14:30:15", {"seconds": True}]),
    ("t", "temporalText", ["Time", "14:30:15", {"seconds": True}]),
    ("t", "temporalText", ["Time", "00:05:00", {}]),
    ("t", "temporalText", ["Time", "12:00:00", {}]),
    ("t", "temporalText", ["Duration", 95400, {}]),
    ("d", "whenStamp", ["2026-12-31T09:07:00"]),
    ("d", "whenDay", ["2026-12-31"]),
    ("d", "whenDay", ["2026-12-31", {"year": False}]),
    ("d", "whenClock", ["2026-12-31T21:07:00"]),
    ("d", "whenLong", ["2026-12-31T21:07:00"]),
    ("d", "monthYear", [2026, 12]),
    ("d", "isoDay", ["não é data"]),
    # RF-7206: o texto por extenso ao lado do calendário
    ("h", "sayDate", [{"y": 2026, "m": 12, "d": 31, "time": [14, 30, 0]}]),
    ("h", "sayDate", [{"y": 2026, "m": 12, "d": 31, "time": [9, 5, 7]}]),
    # o feriado fixo digitado no modelo
    ("d", "dayMonthHint", []),
    ("d", "readDayMonth", ["9/7"]),
    ("d", "readDayMonth", ["07-09"]),
    ("d", "readDayMonth", ["julho"]),
    # RF-7205: os rótulos de tempo dos painéis, como o motor monta
    ("d", "timeLabel", ["2026-12-31"]),
    ("d", "timeLabel", ["31/12/2026 14:30"]),
    ("d", "timeLabel", ["31/12/2026 08h"]),
    ("d", "timeLabel", ["sem. 28/12/26"]),
    ("d", "timeLabel", ["sem. 28/12"]),
    ("d", "timeLabel", ["08h"]),
    ("d", "timeLabel", ["14:30:15", {"time": True}]),
    ("d", "timeLabel", ["14:30:15"]),
    ("d", "timeLabel", ["dez/2026"]),
    # o cartão do gráfico troca só o texto mostrado do eixo e da série de tempo
    (
        "c",
        "autoLabels",
        [
            {
                "x_time": "datetime",
                "series_time": "time",
                "series": [{"label": "31/12/2026 08h"}, {"label": "(vazio)"}],
                "series_names": ["14:30"],
            },
            {},
        ],
    ),
    ("c", "autoLabels", [{"series": [{"label": "31/12/2026"}], "series_names": ["14:30"]}, {}]),
]


@needs_node
def test_brasil(tmp_path: Path) -> None:
    assert _node(tmp_path, "br", CALLS) == [
        "31/12/2026",
        "31/12/2026 14:30",
        "31/12/2026 14:30:15",
        "14:30:15",
        "00:05",
        "12:00",
        "26:30:00",  # a duração é igual nos dois
        "31/12/2026 09:07",
        "31/12/2026",
        "31/12",
        "21:07",
        "31 de dezembro de 2026, 21:07",
        "dez/2026",
        None,
        "31 de dezembro de 2026, às 14:30",
        "31 de dezembro de 2026, às 09:05:07",
        "DD/MM",
        "07-09",
        "09-07",
        None,
        "31/12/2026",
        "31/12/2026 14:30",
        "31/12/2026 08h",
        "sem. 28/12/26",
        "sem. 28/12",
        "08h",
        "14:30:15",
        "14:30:15",
        "dez/2026",
        {},
        {},
    ]


@needs_node
def test_estados_unidos(tmp_path: Path) -> None:
    assert _node(tmp_path, "us", CALLS) == [
        "12/31/2026",
        "12/31/2026 2:30 PM",
        "12/31/2026 2:30:15 PM",
        "2:30:15 PM",
        "12:05 AM",
        "12:00 PM",
        "26:30:00",
        "12/31/2026 9:07 AM",
        "12/31/2026",
        "12/31",
        "9:07 PM",
        "31 de dezembro de 2026, 9:07 PM",
        "dez/2026",
        None,
        "31 de dezembro de 2026, às 2:30 PM",
        "31 de dezembro de 2026, às 9:05:07 AM",
        "MM/DD",
        "09-07",
        "07-09",
        None,
        "12/31/2026",
        "12/31/2026 2:30 PM",
        "12/31/2026 8 AM",
        "sem. 12/28/26",
        "sem. 12/28",
        "8 AM",
        "2:30:15 PM",
        "14:30:15",  # sem ``time`` (uma duração, por exemplo), fica como está
        "dez/2026",
        {"31/12/2026 08h": "12/31/2026 8 AM", "14:30": "2:30 PM"},
        {},  # sem o aviso de tempo, o texto fica como está
    ]


@needs_node
def test_iso(tmp_path: Path) -> None:
    """RF-7208: ano-mês-dia e 24 horas."""
    assert _node(tmp_path, "iso", CALLS) == [
        "2026-12-31",
        "2026-12-31 14:30",
        "2026-12-31 14:30:15",
        "14:30:15",
        "00:05",
        "12:00",
        "26:30:00",
        "2026-12-31 09:07",
        "2026-12-31",
        "12-31",
        "21:07",
        "31 de dezembro de 2026, 21:07",
        "dez/2026",
        None,
        "31 de dezembro de 2026, às 14:30",
        "31 de dezembro de 2026, às 09:05:07",
        "MM-DD",
        "09-07",
        "07-09",
        None,
        "2026-12-31",
        "2026-12-31 14:30",
        "2026-12-31 08h",
        "sem. 2026-12-28",
        "sem. 12-28",
        "08h",
        "14:30:15",
        "14:30:15",
        "dez/2026",
        {"31/12/2026 08h": "2026-12-31 08h"},
        {},
    ]


@needs_node
def test_escolha_invalida_vira_brasil(tmp_path: Path) -> None:
    assert _node(tmp_path, "xx", [("d", "getDateStyle", [])]) == ["br"]


# ------------------------------------------------------------------ servidor (RF-7204)


def test_textos_do_servidor() -> None:
    now = datetime(2026, 12, 14, 9, 0)
    later = datetime(2026, 12, 28, 19, 0)
    token = date_style.STYLE.set("us")
    try:
        assert when_text(later, now) == "12/28, 7:00 PM"
        assert when_text(datetime(2026, 12, 14, 18, 0), now) == "hoje, 6:00 PM"
        assert date_style.day(date(2027, 7, 9)) == "07/09/2027"
    finally:
        date_style.STYLE.reset(token)
    token = date_style.STYLE.set("iso")
    try:
        assert when_text(later, now) == "12-28, 19:00"
        assert date_style.day(date(2027, 7, 9)) == "2027-07-09"
    finally:
        date_style.STYLE.reset(token)
    assert when_text(later, now) == "28/12, 19:00"
    assert date_style.day(date(2027, 7, 9), year=False) == "09/07"


def test_modelo_desconhecido_vira_brasil() -> None:
    for raw, expected in (
        ("us", "us"),
        ("iso", "iso"),
        ("lixo", "br"),
        (None, "br"),
        ("US", "br"),
        ("ISO", "br"),
    ):
        token = date_style.STYLE.set("br")
        try:
            date_style.use(raw)
            assert date_style.STYLE.get() == expected, raw
        finally:
            date_style.STYLE.reset(token)


def test_cabecalho_do_pedido(client: TestClient) -> None:
    def rule(headers: dict[str, str]) -> str:
        data = client.get(
            "/api/catalogo/feriados/editar", params={"local": "SP", "ano": 2027}, headers=headers
        ).json()
        return str(next(r for r in data["linhas"] if r["id"] == "SP/revolucao-constitucionalista")["regra"])

    assert rule({}) == "todo ano em 09/07 (desde 1997)"
    assert rule({"X-Prodata-Datas": "us"}) == "todo ano em 07/09 (desde 1997)"
    assert rule({"X-Prodata-Datas": "br"}) == "todo ano em 09/07 (desde 1997)"
    assert rule({"X-Prodata-Datas": "iso"}) == "todo ano em 07-09 (desde 1997)"
    assert rule({"X-Prodata-Datas": "lixo"}) == "todo ano em 09/07 (desde 1997)"


# ------------------------------------------------------------------ um só lugar (RF-7203)

FORBIDDEN = re.compile(
    r"toLocaleDateString|toLocaleTimeString|DateTimeFormat|dateStyle|timeStyle"
    r"|new Date\([^)]*\)\.toLocaleString|\.split\('-'\)\.reverse\(\)\.join\('/'\)"
)


def test_nenhuma_tela_formata_data_por_conta() -> None:
    found = [
        f"{path.name}:{n}: {line.strip()[:100]}"
        for path in sorted(JS.glob("*.js"))
        if path.name != "date_style.js"
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if FORBIDDEN.search(line)
    ]
    assert found == [], "Formate datas com o date_style.js (spec 072):\n" + "\n".join(found)


def test_o_html_exportado_leva_o_modulo() -> None:
    from prodata.dashboard.viewer import MODULES

    assert MODULES.index("date_style.js") < MODULES.index("dom.js") < MODULES.index("time_format.js")


def test_a_escolha_vai_ao_servidor_e_ao_html_exportado() -> None:
    """RF-7204 e RF-7205: o cabeçalho em cada pedido; o HTML exportado leva e usa a escolha de quem exportou."""
    assert "{ 'X-Prodata-Datas': getDateStyle() }" in (JS / "api.js").read_text(encoding="utf-8")
    assert "date_style: getDateStyle()," in (JS / "dash_html.js").read_text(encoding="utf-8")
    assert "setDateStyle(data.date_style, false);" in (JS / "dash_viewer.js").read_text(encoding="utf-8")
    assert "date: (iso) => whenStamp(iso)," in (JS / "dom.js").read_text(encoding="utf-8")
