"""Spec 062, T05 e T06: formatos de hora e duração (RF-6212) e a gravação (RF-6213) no Excel e no CSV."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from openpyxl import load_workbook

from prodata.domain.display_formats import DisplayFormat
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from prodata.nodes.atomic import write_table_atomic
from prodata.nodes.excel_output import excel_formats, write_excel_book
from prodata.nodes.excel_template import write_template

TABLE = pl.DataFrame(
    {
        "dia": [date(2026, 12, 8), None],
        "quando": [datetime(2026, 12, 8, 14, 30), datetime(2026, 12, 9, 8, 5)],
        "com_seg": [datetime(2026, 12, 8, 14, 30, 15), None],
        "entrada": [time(14, 30), time(8, 0)],
        "atraso": [timedelta(hours=26, minutes=30), timedelta(minutes=-15)],
    }
)


def _cells(path: Path, sheet: str | None = None, first: int = 2) -> dict[str, tuple[Any, str]]:
    ws = load_workbook(path)[sheet] if sheet else load_workbook(path).active
    assert ws is not None
    heads = [c.value for c in ws[1]] if first == 2 else list(TABLE.columns)
    return {
        str(h): (ws.cell(first, i + 1).value, ws.cell(first, i + 1).number_format)
        for i, h in enumerate(heads)
    }


def _check_excel(cells: dict[str, tuple[Any, str]]) -> None:
    """Tipos nativos do Excel com formato brasileiro: a duração é fração do dia, e somar funciona."""
    assert cells["dia"] == (datetime(2026, 12, 8), "dd/mm/yyyy")
    assert cells["quando"] == (datetime(2026, 12, 8, 14, 30), "dd/mm/yyyy hh:mm")
    assert cells["com_seg"] == (datetime(2026, 12, 8, 14, 30, 15), "dd/mm/yyyy hh:mm:ss")
    # gravadas como fração do dia; o openpyxl lê de volta pelo formato, como o Excel mostra
    assert cells["entrada"] == (time(14, 30), "hh:mm")
    assert cells["atraso"] == (timedelta(hours=26, minutes=30), "[h]:mm:ss")


def test_excel_novo_recebe_tipos_nativos_com_formato_brasileiro(tmp_path: Path) -> None:
    write_excel_book([("Dados", TABLE)], tmp_path / "a.xlsx", add=False)
    _check_excel(_cells(tmp_path / "a.xlsx", "Dados"))


def test_excel_com_planilha_adicionada_faz_o_mesmo(tmp_path: Path) -> None:
    path = tmp_path / "a.xlsx"
    write_excel_book([("Primeira", pl.DataFrame({"x": [1]}))], path, add=False)
    write_excel_book([("Tempo", TABLE)], path, add=True)
    _check_excel(_cells(path, "Tempo"))


def test_excel_com_modelo_faz_o_mesmo(tmp_path: Path) -> None:
    template = tmp_path / "modelo.xlsx"
    write_excel_book([("Dados", pl.DataFrame({"x": [None]}))], template, add=False)
    write_template(
        TABLE, template, tmp_path / "saida.xlsx", sheet="Dados", cell="A1", header=True, clear=True
    )
    _check_excel(_cells(tmp_path / "saida.xlsx", "Dados"))


@pytest.mark.parametrize(
    ("column", "spec", "code"),
    [
        ("entrada", {"kind": "time", "clock": "ampm"}, "h:mm AM/PM"),
        ("entrada", {"kind": "time", "clock": "hms"}, "hh:mm:ss"),
        ("atraso", {"kind": "duration", "shape": "minutes"}, '[m]" min"'),
        ("atraso", {"kind": "duration", "shape": "hours"}, "[h]:mm"),
        ("quando", {"kind": "date", "pattern": "dm_h"}, 'dd/mm hh"h"'),
        ("quando", {"kind": "date", "pattern": "relative"}, "dd/mm/yyyy hh:mm"),
        ("quando", {"kind": "date", "pattern": "dmy"}, "dd/mm/yyyy"),
    ],
)
def test_formato_escolhido_vence_o_padrao(column: str, spec: dict[str, str], code: str) -> None:
    assert excel_formats(TABLE, {column: DisplayFormat.model_validate(spec)})[column] == code


def test_formato_guarda_so_o_que_vale_para_o_tipo() -> None:
    assert DisplayFormat(kind="time", clock="ampm").compact() == {"kind": "time", "clock": "ampm"}
    assert DisplayFormat(kind="duration", shape="words").compact() == {"kind": "duration", "shape": "words"}


def test_csv_grava_duracao_em_texto_e_data_no_estilo(tmp_path: Path) -> None:
    write_table_atomic(TABLE, tmp_path / "iso.csv", "csv")
    write_table_atomic(TABLE, tmp_path / "br.csv", "csv", datetime_style="br")
    iso = (tmp_path / "iso.csv").read_text(encoding="utf-8").splitlines()
    br = (tmp_path / "br.csv").read_text(encoding="utf-8").splitlines()
    assert iso[1] == "2026-12-08;2026-12-08T14:30:00.000000;2026-12-08T14:30:15.000000;14:30:00;26:30:00"
    assert br[1] == "08/12/2026;08/12/2026 14:30:00;08/12/2026 14:30:15;14:30:00;26:30:00"
    assert br[2] == ";09/12/2026 08:05:00;;08:00:00;-0:15:00"


@pytest.mark.parametrize("style", ["iso", "br"])
def test_csv_em_partes_grava_o_mesmo_arquivo(store: DatasetStore, tmp_path: Path, style: str) -> None:
    spec = REGISTRY["io.output_data"]
    cfg = spec.config.model_validate({"filename": "saida", "format": "csv", "datetime_style": style})
    eager_dir, lazy_dir = tmp_path / "memoria", tmp_path / "partes"
    eager_dir.mkdir()
    lazy_dir.mkdir()
    eager = spec.run(NodeContext({"in": TABLE}, {}, store, eager_dir), cfg)
    planned = spec.lazy(NodeContext({}, {}, store, lazy_dir, lazy_inputs={"in": TABLE.lazy()}), cfg)  # type: ignore[misc]
    written = eager.extra["exported_file"]
    assert planned.extra["exported_file"] == written
    assert (lazy_dir / written).read_bytes() == (eager_dir / written).read_bytes()


# --- Os formatos na tela (col_format.js, no Node) --------------------------------------------------------------------

MODULE = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js" / "col_format.js"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node não instalado")
def test_formatos_de_hora_duracao_e_data_e_hora_na_tela(tmp_path: Path) -> None:
    calls: list[list[Any]] = [
        [{"kind": "time", "clock": "hm"}, "14:30:15"],
        [{"kind": "time", "clock": "hms"}, "14:30:15"],
        [{"kind": "time", "clock": "ampm"}, "14:30:00"],
        [{"kind": "time", "clock": "ampm"}, "00:05:00"],
        [{"kind": "time", "clock": "ampm"}, "12:00:00"],
        [{"kind": "duration", "shape": "clock"}, 4500],
        [{"kind": "duration", "shape": "minutes"}, 4500],
        [{"kind": "duration", "shape": "hours"}, 4500],
        [{"kind": "duration", "shape": "words"}, 93600],
        [{"kind": "duration", "shape": "clock"}, "abc"],
        [{"kind": "date", "pattern": "dmy_hm"}, "2026-12-08T14:30:15"],
        [{"kind": "date", "pattern": "dm_h"}, "2026-12-08T14:30:15"],
        [{"kind": "date", "pattern": "wd_dm_hm"}, "2026-12-08T14:30:15"],
        [{"kind": "date", "pattern": "relative"}, "2026-12-08T11:30:00"],
        [{"kind": "date", "pattern": "relative"}, "2026-12-11T14:30:00"],
        [{"kind": "date", "pattern": "relative"}, "2026-12-08T14:29:50"],
    ]
    script = tmp_path / "rodar.mjs"
    script.write_text(
        f"import {{ formatValue, kindsFor }} from {json.dumps(MODULE.as_uri())};\n"
        f"const calls = {json.dumps(calls)};\n"
        "const now = new Date(2026, 11, 8, 14, 30, 0);\n"
        "console.log(JSON.stringify({ out: calls.map(([s, v]) => formatValue(s, v, { now })),\n"
        "  kinds: ['Time', 'Duration', 'Datetime'].map(kindsFor) }));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    result = json.loads(run.stdout)
    texts = [r["text"] for r in result["out"]]
    assert texts == [
        "14:30", "14:30:15", "2:30 PM", "12:05 AM", "12:00 PM",
        "1:15:00", "75 min", "1,25 h", "1 dia 2 h",
        "abc",
        "08/12/2026 14:30", "08/12 14h", "ter 08/12 14:30",
        "há 3 horas", "em 3 dias", "agora",
    ]  # fmt: skip
    assert result["out"][9]["bad"] == "não é uma duração"
    assert result["out"][13]["title"] == "08/12/2026 11:30"
    assert result["kinds"] == [["time"], ["duration"], ["date"]]
