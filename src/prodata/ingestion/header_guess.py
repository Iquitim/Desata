"""Percepção do título acima da tabela (spec 057, RF-5732..5734): sugere **Pular linhas iniciais**, nunca muda sozinha.

Planilhas costumam ter um título ("Lista de jogos PC") ou uma observação nas primeiras linhas, e a tabela de verdade
começa abaixo. Lidas como estão, as colunas viram ``__UNNAMED__1``… e o cabeçalho vira a primeira linha de dados.

Regra (escrita para a tela poder explicar): numa tabela com 4 colunas ou mais, a linha ``k`` é o cabeçalho quando
preenche pelo menos 60% das colunas, quase só com texto (não números), e todas as linhas antes dela têm no máximo 2
células preenchidas. Só olha as 10 primeiras linhas.
"""

from __future__ import annotations

import math
from pathlib import Path

import fastexcel
import polars as pl
from pydantic import BaseModel

from prodata.ingestion.options import ReadOptions

MAX_LOOK = 10
MIN_COLUMNS = 4
HEADER_SHARE = 0.6
TEXT_SHARE = 0.7
TITLE_MAX_CELLS = 2


class HeaderGuess(BaseModel):
    skip_rows: int  # quantas linhas pular (o cabeçalho fica na linha skip_rows + 1)
    title: str  # o texto da primeira linha pulada, para a faixa citar


def _filled(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(str(value).strip())


def _is_text(value: object) -> bool:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return False
    text = str(value).strip().replace(",", ".")
    try:
        float(text)
    except ValueError:
        return True
    return False


def _raw_rows(path: Path, opts: ReadOptions) -> list[list[object]]:
    """As primeiras linhas como estão, sem cabeçalho e sem pular nada."""
    if opts.format == "excel":
        reader = fastexcel.read_excel(path)
        sheet = reader.load_sheet(opts.sheet or 0, header_row=None, n_rows=MAX_LOOK + 5)
        df = sheet.to_polars()
    else:
        from prodata.ingestion.readers import _read_csv

        df = _read_csv(path, opts.model_copy(update={"has_header": False, "skip_rows": 0}), MAX_LOOK + 5)
    return [list(row) for row in df.rows()]


def guess_header(path: Path, opts: ReadOptions) -> HeaderGuess | None:
    """A sugestão para esta fonte (e aba), ou None quando a tabela já começa na primeira linha."""
    from prodata.ingestion.readers import resolve_options

    try:
        opts = resolve_options(
            path, opts
        )  # "automático" vira o formato, a codificação e o separador de verdade
    except OSError, ValueError:
        return None
    if opts.format not in ("csv", "excel") or not opts.has_header:
        return None
    try:
        rows = _raw_rows(path, opts)
    except pl.exceptions.PolarsError, fastexcel.FastExcelError, OSError, ValueError:
        return None
    if not rows:
        return None
    width = max(sum(_filled(v) for v in row) for row in rows)
    if width < MIN_COLUMNS:
        return None
    for k, row in enumerate(rows[:MAX_LOOK]):
        cells = [v for v in row if _filled(v)]
        if len(cells) <= TITLE_MAX_CELLS:
            continue  # título ou observação: pode estar antes do cabeçalho
        header = len(cells) >= HEADER_SHARE * width and sum(_is_text(v) for v in cells) >= TEXT_SHARE * len(
            cells
        )
        if not header or k == 0 or k == opts.skip_rows:
            return None
        title = next((str(v).strip() for r in rows[:k] for v in r if _filled(v)), "")
        return HeaderGuess(skip_rows=k, title=title[:80])
    return None
