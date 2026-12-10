"""Arquivos de texto fora do comum no Input Data (spec 065, RF-6535, RF-6541..6544, RF-6546).

- **Uma linha por registro:** a coluna ``linha`` (e ``numero``, opcional), com as linhas puladas, em branco e de
  comentário fora. Ponto de partida para Regex, Text To Columns ou a caixa Python.
- **Largura fixa:** cada faixa de posições vira uma coluna, com nome e tipo. Os cortes são sugeridos pelas colunas de
  espaço que se repetem em todas as linhas, ou vêm do leiaute colado ("nome, início, tamanho").
- **Blocos de linhas:** registros de várias linhas, com ``chave: valor`` ou ``chave = valor``.
- **Texto bruto:** uma linha só, com o nome do arquivo e o conteúdo inteiro (para a caixa Python).

Linhas e largura fixa são planos do Polars (``scan_lines``): o mesmo código lê na memória e em partes no modo grande
volume. Em outra codificação que não UTF-8, quem chama passa o texto já decodificado (memória) ou um temporário em
UTF-8 (grande volume).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

import polars as pl

from prodata.engine import convert
from prodata.errors import InvalidInputError
from prodata.ingestion import detect
from prodata.ingestion.options import FixedCut, ReadOptions

TextMode = Literal["csv", "lines", "fixed", "blocks", "xml"]
SAMPLE_LINES = 200
KEY_VALUE = re.compile(r"^\s*([^:=\s][^:=]{0,79}?)\s*([:=])\s?(.*)$")
NUMBER = re.compile(r"^-?(?:R\$\s*)?[\d.,]*\d$")
DATE = re.compile(r"^\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}$")
COMMA_SEP = re.compile(r"(?<!\d),|,(?!\d)")
LAYOUT_SPLIT = re.compile(r"\s*[,;\t]\s*|\s{2,}")


# ---------------------------------------------------------------------- texto e codificação


def encoding_of(path: Path, opts: ReadOptions) -> str:
    return detect.detect_encoding(detect.read_sample(path)) if opts.encoding == "auto" else opts.encoding


def read_text(path: Path, opts: ReadOptions) -> str:
    """O arquivo inteiro como texto, na codificação escolhida ou detectada, sem BOM e com ``\\n``."""
    raw = path.read_bytes()
    text = raw.decode(encoding_of(path, opts), errors="replace").removeprefix("﻿")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sample_lines(path: Path, opts: ReadOptions, count: int = SAMPLE_LINES) -> list[str]:
    sample = detect.read_sample(path)
    enc = detect.detect_encoding(sample) if opts.encoding == "auto" else opts.encoding
    text = sample.decode(enc, errors="replace").removeprefix("﻿").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if len(sample) >= detect.SAMPLE_BYTES and len(lines) > 1:
        lines = lines[:-1]  # a última pode ter vindo pela metade
    return lines[:count]


# ---------------------------------------------------------------------- linhas


def lines_plan(source: str | Path | bytes, opts: ReadOptions) -> pl.LazyFrame:
    """O plano de ``linha`` (e ``numero``): pula as primeiras, as em branco e as de comentário."""
    lf = pl.scan_lines(source, name="linha", row_index_name="numero", row_index_offset=1)
    lf = lf.with_columns(pl.col("linha").str.strip_prefix("﻿"), pl.col("numero").cast(pl.Int64))
    if opts.skip_rows:
        lf = lf.filter(pl.col("numero") > opts.skip_rows)
    if opts.lines_blank:
        lf = lf.filter(pl.col("linha").str.strip_chars() != "")
    if opts.lines_ignore:
        lf = lf.filter(~pl.col("linha").str.strip_chars_start().str.starts_with(opts.lines_ignore))
    return lf.select(["numero", "linha"] if opts.lines_number else ["linha"])


def source_of(path: Path, opts: ReadOptions) -> str | bytes:
    """O que o ``scan_lines`` lê na memória: o caminho em UTF-8, ou o texto já decodificado."""
    enc = encoding_of(path, opts)
    return str(path) if enc in ("utf-8", "utf-8-sig") else read_text(path, opts).encode("utf-8")


# ---------------------------------------------------------------------- largura fixa


def fixed_plan(lines: pl.LazyFrame, cuts: list[FixedCut], sample: list[str]) -> pl.LazyFrame:
    """Cada corte vira uma coluna. O formato dos números (brasileiro ou de fora) vem da amostra (spec 048)."""
    if not cuts:
        raise InvalidInputError("Largura fixa sem colunas: marque os cortes na régua ou cole o leiaute.")
    names = [c.nome for c in cuts]
    if len(set(names)) != len(names):
        raise InvalidInputError(
            "Duas colunas com o mesmo nome na largura fixa: dê um nome diferente a cada uma."
        )
    exprs: list[pl.Expr] = [pl.col("numero")] if "numero" in lines.collect_schema().names() else []
    for cut in cuts:
        text = pl.col("linha").str.slice(cut.inicio - 1, cut.tamanho).str.strip_chars()
        text = pl.when(text == "").then(None).otherwise(text)
        if cut.tipo == "numero":
            values = [line[cut.inicio - 1 : cut.inicio - 1 + cut.tamanho].strip() for line in sample]
            fmt = convert.number_format_of(pl.Series([v for v in values if v], dtype=pl.String))
            exprs.append(convert.parse_number_expr(text, fmt).alias(cut.nome))
        elif cut.tipo == "data":
            exprs.append(convert.parse_date_expr(text).alias(cut.nome))
        else:
            exprs.append(text.alias(cut.nome))
    return lines.select(exprs)


def suggest_cuts(lines: list[str]) -> list[FixedCut]:
    """Os cortes pelas colunas de espaço comuns a todas as linhas não vazias (RF-6543)."""
    rows = [line.rstrip() for line in lines if line.strip()]
    if not rows:
        return []
    width = max(len(r) for r in rows)
    blank = [all(p >= len(r) or r[p] == " " for r in rows) for p in range(width)]
    starts = [0] + [p for p in range(1, width) if blank[p - 1] and not blank[p]]
    starts = [s for s in starts if not blank[s]]
    cuts: list[FixedCut] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else width
        values = [r[start:end].strip() for r in rows if r[start:end].strip()]
        cuts.append(
            FixedCut(nome=f"coluna_{i + 1}", inicio=start + 1, tamanho=end - start, tipo=_type_of(values))
        )
    return cuts


def _type_of(values: list[str]) -> Literal["texto", "numero", "data"]:
    if values and all(DATE.match(v) for v in values):
        return "data"
    if values and all(NUMBER.match(v) for v in values):
        return "numero"
    return "texto"


def parse_layout(text: str) -> list[FixedCut]:
    """O leiaute colado da documentação: uma coluna por linha, "nome, início, tamanho". O início pode contar de 0 ou
    de 1 (decidido pelo leiaute: um início 0 diz que conta de 0)."""
    found: list[tuple[str, int, int]] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        parts = [p for p in LAYOUT_SPLIT.split(raw.strip()) if p]
        if len(parts) < 3 or not parts[-2].isdigit() or not parts[-1].isdigit():
            if number == 1 and not any(p.isdigit() for p in parts):
                continue  # o cabeçalho da tabela do leiaute
            raise InvalidInputError(
                f'Linha {number} do leiaute: use "nome, início, tamanho" (ex.: "cpf, 1, 11").'
            )
        found.append((" ".join(parts[:-2]), int(parts[-2]), int(parts[-1])))
    if not found:
        raise InvalidInputError('Cole o leiaute com uma coluna por linha: "nome, início, tamanho".')
    shift = 1 if any(start == 0 for _, start, _ in found) else 0
    cuts = [FixedCut(nome=name[:120] or f"coluna_{i}", inicio=start + shift, tamanho=size) for i, (name, start, size) in
            enumerate(found, start=1)]  # fmt: skip
    if any(size < 1 for _, _, size in found):
        raise InvalidInputError("O leiaute tem uma coluna de tamanho 0.")
    return cuts


# ---------------------------------------------------------------------- blocos e texto bruto


def read_blocks(text: str, opts: ReadOptions, n_rows: int | None = None) -> pl.DataFrame:
    """Um registro por bloco (RF-6544). Chave repetida no mesmo bloco vira ``chave_2``, ``chave_3``…"""
    records: list[dict[str, str]] = []
    current: list[str] = []
    starts = opts.block_start

    def close() -> None:
        if any(line.strip() for line in current):
            records.append(_block_record(current, opts.block_key))
        current.clear()

    for line in text.split("\n"):
        if n_rows is not None and len(records) >= n_rows:
            break
        if opts.block_split == "blank" and not line.strip():
            close()
            continue
        if opts.block_split == "starts" and starts and line.lstrip().startswith(starts) and current:
            close()
        current.append(line)
    if n_rows is None or len(records) < n_rows:
        close()
    if not records:
        return pl.DataFrame({"texto": pl.Series([], dtype=pl.String)})
    columns = list(dict.fromkeys(k for r in records for k in r))
    return pl.DataFrame(
        {c: [r.get(c) for r in records] for c in columns}, schema=dict.fromkeys(columns, pl.String)
    )


def _block_record(lines: list[str], key_sep: str) -> dict[str, str]:
    record: dict[str, str] = {}
    loose: list[str] = []
    for line in lines:
        match = KEY_VALUE.match(line)
        if not match or (key_sep != "auto" and match.group(2) != key_sep):
            if line.strip():
                loose.append(line.strip())
            continue
        key, value = match.group(1).strip(), match.group(3).strip()
        name, n = key, 2
        while name in record:
            name, n = f"{key}_{n}", n + 1
        record[name] = value
    if loose:
        record["outras_linhas"] = "\n".join(loose)
    return record


def read_raw(path: Path, opts: ReadOptions) -> pl.DataFrame:
    """Texto bruto (RF-6535): uma linha, o nome do arquivo e o conteúdo inteiro."""
    return pl.DataFrame({"arquivo": [path.name], "conteudo": [read_text(path, opts)]})


# ---------------------------------------------------------------------- sugestão do modo (RF-6541)


def suggest_mode(lines: list[str]) -> TextMode:
    rows = [line for line in lines if line.strip()]
    if not rows:
        return "lines"
    if rows[0].lstrip().startswith("<"):
        return "xml"
    if _delimited(rows):
        return "csv"
    if _blocky(lines, rows):
        return "blocks"
    if len(rows) >= 3 and len(suggest_cuts(rows)) >= 2:
        return "fixed"
    return "lines"


def _delimited(rows: list[str]) -> bool:
    head = rows[:50]
    for sep in (";", "\t", "|", ","):
        # a vírgula entre dígitos é decimal ("1.234,56"), não separador
        counts = [len(COMMA_SEP.findall(r)) if sep == "," else r.count(sep) for r in head]
        top = max(set(counts), key=counts.count)
        if top > 0 and counts.count(top) >= 0.9 * len(head):
            return True
    return False


def _blocky(lines: list[str], rows: list[str]) -> bool:
    blanks = sum(1 for line in lines if not line.strip())
    pairs = sum(1 for r in rows if KEY_VALUE.match(r))
    return blanks >= 1 and pairs >= 0.6 * len(rows) and len(rows) >= 2


def suggestion(path: Path, opts: ReadOptions) -> dict[str, Any]:
    """O que o Como ler mostra para um texto: o modo sugerido, as primeiras linhas (a régua) e os cortes."""
    lines = sample_lines(path, opts)
    mode = suggest_mode(lines)
    return {
        "modo": mode,
        "linhas": lines[:SAMPLE_LINES],
        "cortes": [c.model_dump() for c in suggest_cuts(lines)] if mode in ("fixed", "lines") else [],
    }
