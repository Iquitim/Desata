"""A tela mostra data e hora, hora e duração no jeito brasileiro (spec 062, RF-6211): web/js/time_format.js no Node.

A duração da tela precisa ser o mesmo texto que o Select e o CSV gravam (``convert.duration_text_expr``).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.engine.convert import duration_text_expr

MODULE = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web" / "js" / "time_format.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node não instalado")


def _run(tmp_path: Path, calls: list[tuple[str, list[Any]]]) -> list[Any]:
    script = tmp_path / "rodar.mjs"
    script.write_text(
        f"import * as t from {json.dumps(MODULE.as_uri())};\n"
        f"const calls = {json.dumps(calls)};\n"
        "console.log(JSON.stringify(calls.map(([name, args]) => t[name](...args))));\n",
        encoding="utf-8",
    )
    assert NODE is not None
    out = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    return list(json.loads(out.stdout))


def test_data_e_hora_hora_e_duracao_sem_formato(tmp_path: Path) -> None:
    calls: list[tuple[str, list[Any]]] = [
        ("temporalText", ["Datetime", "2026-12-08T14:30:15", {}]),
        ("temporalText", ["Datetime", "2026-12-08T14:30:15", {"seconds": True}]),
        ("temporalText", ["Datetime", "2026-12-08 09:05:00.000001", {}]),
        ("temporalText", ["Time", "14:30:00", {}]),
        ("temporalText", ["Time", "08:05:09", {"seconds": True}]),
        ("temporalText", ["Duration", 95400, {}]),
        ("temporalText", ["Duration", -900, {}]),
        ("temporalText", ["Duration", 4500.7, {}]),
        ("temporalText", ["Date", "2026-12-08", {}]),  # spec 072: a data sozinha também
        ("temporalText", ["Datetime", "não é data", {}]),
        ("durationWords", [95400]),
        ("durationWords", [5400]),
        ("durationWords", [86400]),
        ("durationWords", [0]),
        ("hasSeconds", ["Datetime", ["2026-12-08T14:30:00", None, "2026-12-08T14:31:00"]]),
        ("hasSeconds", ["Datetime", ["2026-12-08T14:30:00", "2026-12-08T14:31:07"]]),
        ("hasSeconds", ["Time", ["14:30:00", "08:00:00.250000"]]),
        ("hasSeconds", ["Duration", [5]]),
    ]
    assert _run(tmp_path, calls) == [
        "08/12/2026 14:30",
        "08/12/2026 14:30:15",
        "08/12/2026 09:05",
        "14:30",
        "08:05:09",
        "26:30:00",
        "-0:15:00",
        "1:15:00",
        "08/12/2026",
        None,
        "1 dia, 2 h 30 min",
        "1 h 30 min",
        "1 dia",
        "0 s",
        False,
        True,
        True,
        False,
    ]


@pytest.mark.parametrize("seconds", [0, 59, 3600, 95400, -900, 360000, 4500.7, -4500.7])
def test_duracao_da_tela_e_a_mesma_do_motor(tmp_path: Path, seconds: float) -> None:
    engine = pl.DataFrame({"d": [seconds]}).select(
        duration_text_expr(pl.duration(microseconds=pl.col("d") * 1_000_000))
    )
    assert _run(tmp_path, [("durationText", [seconds])]) == [engine.item()]
