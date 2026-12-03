"""Quanto uma fonte vai ocupar na memória, antes de ler (spec 053, RF-5301).

A estimativa vem barata: os metadados do Parquet, o primeiro lote do Arrow, uma amostra dos primeiros megabytes do
CSV e do JSON Lines, as linhas de cada aba do Excel. E antes de qualquer amostra vem a estimativa **rápida** (o tamanho
do arquivo vezes o maior fator do formato): um arquivo que claramente cabe não paga nem a amostra. A meta é errar no
máximo pela metade nos dados de referência (``tests/test_estimate.py``), o bastante para decidir se pergunta.

Uma estimativa que não dá para fazer (arquivo estranho, formato sem como medir) devolve ``None``: a leitura segue como
sempre seguiu. Estimar nunca impede de ler.
"""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fastexcel
import polars as pl

from prodata.errors import MemoryAskError
from prodata.ingestion import detect
from prodata.ingestion.options import ReadOptions

log = logging.getLogger(__name__)

SAMPLE_BYTES = 4 * 2**20  # amostra do CSV e do JSON Lines: os primeiros 4 MB
EXCEL_SAMPLE_ROWS = 1000
ARROW_SAMPLE_ROWS = 10_000
# O maior "memória ÷ arquivo" que se espera de cada formato, medido nos dados de referência com folga: abaixo de
# tamanho × fator, o arquivo cabe com certeza e a amostra não é lida. Excel e Parquet são compactados.
WORST_FACTOR = {"csv": 6.0, "ndjson": 6.0, "json": 6.0, "excel": 25.0, "parquet": 20.0, "arrow": 4.0}


@dataclass(frozen=True)
class Estimate:
    """Memória que a leitura deve ocupar. ``factor``: memória ÷ tamanho do arquivo, quando veio de uma amostra."""

    bytes: int
    rows: int | None
    method: str
    factor: float | None = None
    quick: bool = False  # só o limite de cima, sem amostra (o arquivo claramente cabe)
    parts: bool = False  # a fonte lê em partes no grande volume (spec 053): o botão da pergunta ajuda

    def report(self) -> dict[str, Any]:
        """O que fica no relatório da caixa (RF-5301)."""
        return {
            "bytes": self.bytes,
            "linhas": self.rows,
            "metodo": self.method,
            "fator": round(self.factor, 2) if self.factor else None,
            "rapida": self.quick,
        }


def gb(n: int) -> str:
    """1,5 GB / 320 MB, no jeito do resto da tela."""
    if n >= 2**30:
        return f"{n / 2**30:.1f} GB".replace(".", ",")
    return f"{max(1, round(n / 2**20))} MB"


# ------------------------------------------------------------------ arquivos


def estimate_file(path: Path, options: ReadOptions, budget: int = 0) -> Estimate | None:
    """A estimativa de um arquivo com estas opções de leitura. Com ``budget``, um arquivo que claramente cabe recebe
    só a estimativa rápida (sem abrir o arquivo além do tamanho)."""
    from prodata.ingestion.readers import resolve_options

    try:
        size = path.stat().st_size
        opts = resolve_options(path, options)
        fmt = opts.format
        worst = WORST_FACTOR.get(fmt)
        if worst is None:
            return None
        if budget and size * worst < budget:
            return Estimate(int(size * worst), None, "tamanho do arquivo (cabe com folga)", quick=True)
        match fmt:
            case "parquet":
                return _parquet(path)
            case "arrow":
                return _arrow(path, size)
            case "csv" | "ndjson":
                return _text_sample(path, opts, size)
            case "json":
                return _json_sample(path, size)
            case "excel":
                return _excel(path, opts)
    except (OSError, ValueError, pl.exceptions.PolarsError, fastexcel.FastExcelError) as exc:
        log.info("Sem estimativa de memória para %s: %s", path.name, exc)
    return None


def _parquet(path: Path) -> Estimate:
    import pyarrow.parquet as pq

    meta = pq.ParquetFile(path).metadata
    total = sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups))
    return Estimate(int(total), int(meta.num_rows), "metadados do Parquet")


def _arrow(path: Path, size: int) -> Estimate:
    """As primeiras linhas lidas de verdade (descompactadas, se o arquivo usa zstd ou lz4) vezes as linhas do arquivo,
    que o índice do Arrow dá sem ler. Medido pelo Polars, a mesma régua do tamanho dos resultados (spec 051)."""
    try:
        lazy = pl.scan_ipc(path)
        rows = int(lazy.select(pl.len()).collect().item())
    except (
        pl.exceptions.PolarsError
    ):  # Arrow em fluxo (stream): sem índice dos lotes, vale o tamanho do arquivo
        return Estimate(size, None, "tamanho do arquivo", 1.0)
    sample = lazy.head(ARROW_SAMPLE_ROWS).collect()
    per_row = sample.estimated_size() / max(1, sample.height)
    return Estimate(int(per_row * rows), rows, f"amostra de {sample.height:,} linhas".replace(",", "."))


def _text_sample(path: Path, opts: ReadOptions, size: int) -> Estimate:
    """CSV e JSON Lines: lê as linhas dos primeiros megabytes e mede quanto elas ocupam na memória."""
    from prodata.ingestion.readers import read_table

    raw = detect.read_sample(path, SAMPLE_BYTES)
    if len(raw) < size:
        raw = raw[: raw.rfind(b"\n") + 1]  # só linhas inteiras
    lines = raw.count(b"\n") + (0 if raw.endswith(b"\n") else 1)
    header = 1 if opts.format == "csv" and opts.has_header else 0
    rows = max(1, lines - header - (opts.skip_rows if opts.format == "csv" else 0))
    # Lê a amostra de um temporário com os mesmos bytes: o leitor de CSV do Polars carrega o arquivo inteiro na
    # memória mesmo com limite de linhas (medido: +640 MB para um CSV de 600 MB).
    handle, name = tempfile.mkstemp(prefix="prodata-amostra-", suffix=path.suffix)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(raw)
        df = read_table(Path(name), opts, n_rows=rows)
    finally:
        Path(name).unlink(missing_ok=True)
    if not raw or not df.height:
        return Estimate(0, 0, "amostra do início do arquivo")
    factor = df.estimated_size() / len(raw)
    whole = len(raw) >= size
    return Estimate(
        int(size * factor) if not whole else int(df.estimated_size()),
        df.height if whole else int(df.height * size / len(raw)),
        "o arquivo inteiro" if whole else f"amostra de {df.height:,} linhas".replace(",", "."),
        factor,
    )


def _json_sample(path: Path, size: int) -> Estimate:
    """JSON (uma lista de registros): os primeiros megabytes, cortados no fim de um registro e com a lista fechada.
    O texto repete as chaves em cada registro, então a memória costuma ser bem menor que o arquivo."""
    import io

    raw = detect.read_sample(path, SAMPLE_BYTES)
    whole = len(raw) >= size
    if not whole:
        cut = raw.rfind(b"},")
        if cut <= 0 or not raw.lstrip().startswith(b"["):
            return Estimate(size, None, "tamanho do arquivo", 1.0)
        raw = raw[: cut + 1] + b"]"
    try:
        df = pl.read_json(io.BytesIO(raw))
    except pl.exceptions.PolarsError:
        return Estimate(size, None, "tamanho do arquivo", 1.0)
    factor = df.estimated_size() / max(1, len(raw))
    if whole:
        return Estimate(int(df.estimated_size()), df.height, "o arquivo inteiro", factor)
    rows = int(df.height * size / len(raw))
    return Estimate(int(size * factor), rows, f"amostra de {df.height:,} registros".replace(",", "."), factor)


def _excel(path: Path, opts: ReadOptions) -> Estimate:
    from prodata.ingestion.readers import _load_sheet

    sheets = [*opts.sheets] or [opts.sheet]
    total_rows = 0
    total_bytes = 0.0
    for name in sheets:
        one = opts.model_copy(update={"sheet": name, "sheets": []})
        sheet = _load_sheet(path, one, EXCEL_SAMPLE_ROWS)
        sample = sheet.to_polars()
        height = int(sheet.total_height)
        total_rows += height
        total_bytes += sample.estimated_size() / max(1, sample.height) * height
    label = "linhas da aba" if len(sheets) == 1 else f"linhas das {len(sheets)} abas"
    return Estimate(int(total_bytes), total_rows, f"{label} × amostra de {EXCEL_SAMPLE_ROWS} linhas")


def estimate_files(files: Iterable[Path], options: ReadOptions, budget: int = 0) -> Estimate | None:
    """Pasta de arquivos: a soma. O 1º arquivo dá o fator; os outros entram pelo tamanho (Parquet pelos metadados)."""
    paths = list(files)
    if not paths:
        return None
    sizes = [p.stat().st_size for p in paths]
    worst = max(WORST_FACTOR.values())
    if budget and sum(sizes) * worst < budget:
        return Estimate(int(sum(sizes) * worst), None, "tamanho dos arquivos (cabe com folga)", quick=True)
    first = estimate_file(paths[0], options)
    if first is None:
        return None
    if first.method == "metadados do Parquet":
        parts = [first] + [_parquet(p) for p in paths[1:]]
        return Estimate(sum(e.bytes for e in parts), sum(e.rows or 0 for e in parts), "metadados dos Parquet")
    factor = first.bytes / max(1, sizes[0])
    rows = int((first.rows or 0) * sum(sizes) / max(1, sizes[0])) if first.rows is not None else None
    return Estimate(
        int(sum(sizes) * factor), rows, f"{len(paths)} arquivos × fator do 1º ({first.method})", factor
    )


# ------------------------------------------------------------------ banco


def estimate_rows(rows: int | None, sample: pl.DataFrame, method: str) -> Estimate | None:
    """Banco (RF-5301): a contagem de linhas vezes a largura de uma amostra."""
    if rows is None:
        return None
    per_row = sample.estimated_size() / sample.height if sample.height else 0
    return Estimate(int(per_row * rows), rows, method)


# ------------------------------------------------------------------ a pergunta (RF-5302, RF-5304)

TITLE = "Esta leitura pode não caber na memória"
GENERAL_HINT = "Use um limite de linhas na fonte ou filtre na origem (na consulta, ou um arquivo menor)"
# O grande volume lê em partes (spec 053): só quando a fonte lê assim e o fluxo ainda não está nele.
LARGE_HINT = ", use o modo grande volume (em Execução do fluxo…)"


def memory_question(
    estimate: Estimate,
    budget: int,
    memory: int,
    *,
    message: str | None = None,
    title: str = TITLE,
    tip: str = "",
    large: bool = False,
) -> MemoryAskError:
    """A caixa para antes de ler e a tela pergunta Parar ou Continuar assim mesmo (spec 049, RF-4957; spec 053,
    RF-5302). Sem ninguém olhando (agendada, linha de comando), a mesma mensagem é o erro da caixa (RF-5303)."""
    text = message or (
        f"Esta leitura deve ocupar cerca de {gb(estimate.bytes)} ({estimate.method}), mais do que cabe agora na "
        f"memória para os resultados ({gb(budget)}, de {gb(memory)} do computador). Acima disso o computador passa a "
        f"usar o disco como memória e tudo fica muito lento. {GENERAL_HINT}{LARGE_HINT if large else ''}, ou escolha "
        "Continuar assim mesmo."
    )
    return MemoryAskError(
        text, estimate.bytes, memory, budget=budget, method=estimate.method, title=title, tip=tip, large=large
    )
