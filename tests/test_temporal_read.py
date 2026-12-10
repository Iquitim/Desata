"""Spec 062, T02: hora, duração e data com hora na leitura (RF-6202 a RF-6204), nos dois modos."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

import polars as pl
import pytest
from openpyxl import Workbook

from prodata.engine.local_time import to_local_series
from prodata.engine.serialize import json_rows
from prodata.ingestion import temporal
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import read_table_noted
from prodata.ingestion.scan import scan_table

CSV = (
    "id;quando;quando_h;quando_pm;inicio;hora_h;atraso;tma;fuso\n"
    "1;08/12/2026 14:30;08/12/2026 14h30;08/12/2026 2:30 PM;14:30;14h30;26:30:00;00:05;2026-12-08T17:30:00Z\n"
    "2;09/12/2026 08:05;09/12/2026 08h05;09/12/2026 8:05 AM;08:05;08h05;00:45:00;00:07;2026-07-08T11:05:00-03:00\n"
)


def _csv(tmp_path: Path, text: str = CSV, name: str = "horas.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _local(text: str) -> datetime:
    """O valor esperado no horário deste computador (o teste não supõe o fuso da máquina)."""
    zoned = pl.Series([text]).str.to_datetime(time_zone="UTC")
    return to_local_series(zoned)[0]


def test_csv_le_cada_tipo_de_tempo(tmp_path: Path) -> None:
    df, notes = read_table_noted(_csv(tmp_path), ReadOptions())
    assert df.schema["quando"] == pl.Datetime("us")
    assert df.schema["quando_h"] == pl.Datetime("us")
    assert df.schema["quando_pm"] == pl.Datetime("us")
    assert df.schema["inicio"] == pl.Time
    assert df.schema["hora_h"] == pl.Time
    assert df.schema["atraso"] == pl.Duration("us")  # passa de 23:59:59
    assert df.schema["tma"] == pl.Duration("us")  # pelo nome
    assert df.schema["fuso"] == pl.Datetime("us")  # sem fuso: no horário do computador
    row = df.row(0, named=True)
    assert row["quando_h"] == row["quando_pm"] == datetime(2026, 12, 8, 14, 30)
    assert row["hora_h"] == time(14, 30)
    assert row["atraso"] == timedelta(hours=26, minutes=30)
    assert row["tma"] == timedelta(minutes=5)
    assert row["fuso"] == _local("2026-12-08T17:30:00Z")
    assert df.row(1, named=True)["fuso"] == _local("2026-07-08T14:05:00Z")
    said = " ".join(notes)
    assert "duração" in said and "atraso" in said and "horário deste computador" in said


def test_um_valor_fora_do_formato_mantem_o_texto(tmp_path: Path) -> None:
    """Nada vira vazio sem aviso: com um valor que não é duração, a coluna inteira continua texto."""
    path = _csv(tmp_path, "id;atraso\n1;26:30:00\n2;não informado\n3;01:00:00\n")
    df, notes = read_table_noted(path, ReadOptions())
    assert df.schema["atraso"] == pl.String
    assert df["atraso"].to_list() == ["26:30:00", "não informado", "01:00:00"]
    assert not any("duração" in n for n in notes)


def test_hora_comum_continua_hora(tmp_path: Path) -> None:
    df, _ = read_table_noted(_csv(tmp_path, "id;entrada\n1;08:00\n2;17:45\n"), ReadOptions())
    assert df.schema["entrada"] == pl.Time


@pytest.mark.parametrize("big", [False, True], ids=["memoria", "grande_volume"])
def test_hora_com_e_sem_segundos_na_mesma_coluna(tmp_path: Path, big: bool) -> None:
    """O leitor deduzia hora pela primeira linha ("08:05") e quebrava em "14:30:15": agora quem decide é a coluna."""
    path = _csv(tmp_path, "id;entrada\n1;08:05\n2;14:30:15\n3;\n")
    if big:
        scanned = scan_table(path, ReadOptions(), [])
        assert scanned is not None
        df = scanned[0].collect()
    else:
        df = read_table_noted(path, ReadOptions())[0]
    assert df["entrada"].to_list() == [time(8, 5), time(14, 30, 15), None]


def test_data_que_nao_existe_nao_vira_data_hora(tmp_path: Path) -> None:
    df, _ = read_table_noted(_csv(tmp_path, "id;q\n1;31/02/2026 14h30\n2;01/03/2026 08h00\n"), ReadOptions())
    assert df.schema["q"] == pl.String


@pytest.mark.parametrize(
    ("name", "expected"),
    [("duracao", True), ("Duração do atendimento", True), ("tempo_espera", True), ("TMA", True),
     ("contemporaneo", False), ("hora_entrada", False), ("slack", False)],
)  # fmt: skip
def test_nomes_de_tempo_gasto(name: str, expected: bool) -> None:
    assert temporal.is_duration_name(name) is expected


def test_grande_volume_da_o_mesmo_resultado(tmp_path: Path) -> None:
    """Spec 053: o modo grande volume e o modo memória dão a mesma tabela, com os mesmos tipos."""
    path = _csv(tmp_path)
    memory, notes = read_table_noted(path, ReadOptions())
    scanned = scan_table(path, ReadOptions(), [])
    assert scanned is not None
    lf, scan_notes = scanned
    parts = lf.collect()
    assert parts.schema == memory.schema
    assert parts.equals(memory)
    assert sorted(scan_notes) == sorted(n for n in notes if "Lida" in n or "Convertida" in n)


def test_grande_volume_confere_o_arquivo_inteiro(tmp_path: Path) -> None:
    """A amostra parece duração, mas um valor depois dela não é: os dois modos mantêm texto."""
    rows = "".join(f"{i};01:{i % 60:02d}:00\n" for i in range(1, 3000))
    path = _csv(tmp_path, f"id;atraso\n0;26:00:00\n{rows}9999;sem registro\n")
    memory, _ = read_table_noted(path, ReadOptions())
    scanned = scan_table(path, ReadOptions(), [])
    assert scanned is not None
    assert memory.schema["atraso"] == pl.String
    assert scanned[0].collect_schema()["atraso"] == pl.String


def test_excel_data_hora_e_duracao(tmp_path: Path) -> None:
    path = tmp_path / "horas.xlsx"
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["dia", "momento", "hora", "duracao"])
    for day, moment, clock, spent in [
        (datetime(2026, 12, 8), datetime(2026, 12, 8, 14, 30), time(14, 30), timedelta(hours=26)),
        (datetime(2026, 12, 9), datetime(2026, 12, 9, 8, 5), time(8, 5), timedelta(minutes=45)),
    ]:
        sheet.append([day, moment, clock, spent])
    for row in sheet.iter_rows(min_row=2):
        row[0].number_format, row[1].number_format = "dd/mm/yyyy", "dd/mm/yyyy hh:mm"
        row[2].number_format, row[3].number_format = "hh:mm", "[h]:mm:ss"
    book.save(path)
    df, notes = read_table_noted(path, ReadOptions())
    assert df.schema["dia"] == pl.Date
    assert isinstance(df.schema["momento"], pl.Datetime)
    assert df.schema["hora"] == pl.Time
    assert isinstance(df.schema["duracao"], pl.Duration)
    assert df.row(0) == (date(2026, 12, 8), datetime(2026, 12, 8, 14, 30), time(14, 30), timedelta(hours=26))
    assert any("30/12/1899" in n for n in notes)


def test_tela_mostra_coluna_com_fuso_sem_quebrar() -> None:
    """No Windows, o Python não tem a base de fusos: mostrar uma coluna em UTC quebrava a tela."""
    df = pl.DataFrame({"t": pl.Series(["2026-12-08T17:30:00Z"]).str.to_datetime(time_zone="UTC")})
    assert json_rows(df) == [{"t": _local("2026-12-08T17:30:00Z").isoformat()}]
