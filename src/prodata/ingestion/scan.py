"""Leitura em partes para o modo grande volume (spec 053, RF-5312): o mesmo resultado de ``readers.read_table_noted``.

- Parquet, Arrow e JSON Lines: ``scan_*``, lidos só quando o plano roda.
- CSV em UTF-8: ``scan_csv``. Em outra codificação, o Polars não lê em partes: o arquivo vira um temporário em UTF-8,
  convertido em partes (o modo memória converte o arquivo inteiro na memória), e o temporário é apagado quando o plano
  termina (``Temporary.close``).
- Os zeros à esquerda (spec 049, RF-4995) seguem a mesma regra: a coluna que a amostra diz ser inteira é lida como
  texto e conferida no arquivo inteiro, numa passada em partes; com zero à esquerda ou 12 dígitos ou mais, fica
  texto (com a mesma nota); senão, vira inteiro.

O que não tem leitura em partes de verdade (Excel: a biblioteca carrega a aba inteira; JSON em lista; limite de
linhas) devolve ``None``: quem chama lê como no modo memória.
"""

from __future__ import annotations

import codecs
import os
import tempfile
from pathlib import Path
from typing import Any

import polars as pl

from prodata.errors import InvalidInputError
from prodata.ingestion import arrow_parts, csv_parts
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import IDENTIFIER_DIGITS, _csv_kwargs, resolve_options

CHUNK = 4 * 2**20
SCANNABLE = ("csv", "parquet", "arrow", "ndjson")


class Temporary:
    """Um arquivo temporário que vive até o plano terminar (vai em ``NodeContext.keep_alive``)."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def close(self) -> None:
        self.path.unlink(missing_ok=True)


def temporary(suffix: str) -> Temporary:
    """Um arquivo temporário novo, apagado quando o plano termina."""
    fd, name = tempfile.mkstemp(prefix="prodata-plano-", suffix=suffix)
    os.close(fd)
    return Temporary(Path(name))


def _to_utf8(path: Path, encoding: str) -> Temporary:
    """Converte o CSV para UTF-8 em partes, como o modo memória faz com o arquivo inteiro (``errors="replace"``)."""
    target = temporary(".csv")
    decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
    try:
        with path.open("rb") as src, target.path.open("wb") as dst:
            while chunk := src.read(CHUNK):
                dst.write(decoder.decode(chunk).encode("utf-8"))
            dst.write(decoder.decode(b"", final=True).encode("utf-8"))
    except OSError:
        target.close()
        raise
    return target


def scan_table(
    path: Path, options: ReadOptions, keep_alive: list[object]
) -> tuple[pl.LazyFrame, list[str]] | None:
    """O plano de leitura do arquivo e as notas da leitura, ou ``None`` quando o formato não lê em partes."""
    opts = resolve_options(path, options)
    if opts.format not in SCANNABLE:
        return None
    try:
        match opts.format:
            case "parquet":
                return pl.scan_parquet(path), []
            case "arrow":
                return arrow_parts.scan(path), []  # lote a lote (o scan_ipc traz as colunas inteiras)
            case "ndjson":
                return pl.scan_ndjson(path, infer_schema_length=opts.infer_schema_rows or None), []
        return _scan_csv(path, opts, keep_alive)
    except (pl.exceptions.PolarsError, OSError, ValueError) as exc:
        raise InvalidInputError(f"Falha ao ler '{path.name}' como {opts.format}: {exc}") from exc


def _scan_csv(path: Path, opts: ReadOptions, keep_alive: list[object]) -> tuple[pl.LazyFrame, list[str]]:
    if opts.decimal == "," and opts.delimiter == ",":
        raise InvalidInputError("Decimal com vírgula exige um delimitador diferente de vírgula.")
    source = path
    if opts.encoding != "utf-8":
        temporary = _to_utf8(path, opts.encoding)
        keep_alive.append(temporary)
        source = temporary.path
    kwargs = _csv_kwargs(opts)
    probe = pl.scan_csv(source, **kwargs)
    integers = [c for c, t in probe.collect_schema().items() if t.is_integer()]
    if not integers:
        return _skip_columns(csv_parts.scan(source, kwargs), opts), []
    overrides = dict.fromkeys(integers, pl.String)
    lf = csv_parts.scan(source, kwargs, schema_overrides=overrides)
    stats = _identifier_pass(source, kwargs, overrides, integers)
    protected: list[str] = []
    casts = []
    for i, name in enumerate(integers):
        filled, digits, example = stats[f"__pd{i}_n"], stats[f"__pd{i}_d"], stats[f"__pd{i}_ex"]
        if filled and digits == filled and example is not None:
            protected.append(f"{name} (ex.: {example})")
        else:
            casts.append(pl.col(name).str.strip_chars().cast(pl.Int64, strict=False))
    if casts:
        lf = lf.with_columns(casts)
    notes = []
    if protected:
        notes.append(
            f"Lida(s) como texto para manter os zeros à esquerda e os códigos longos: {', '.join(protected)}."
        )
    return _skip_columns(lf, opts), notes


def _identifier_pass(
    source: Path, kwargs: dict[str, Any], overrides: dict[str, Any], integers: list[str]
) -> dict[str, Any]:
    """A regra dos zeros à esquerda no arquivo inteiro, bloco a bloco (o motor em partes do Polars, agregando texto,
    crescia com o arquivo): as contagens somadas e o primeiro exemplo na ordem do arquivo."""
    total: dict[str, Any] = {}
    for block in csv_parts.blocks(source, kwargs, overrides, integers):
        row = block.select(_identifier_stats(integers)).row(0, named=True)
        for key, value in row.items():
            if key.endswith("_ex"):
                total.setdefault(key, None)
                if total[key] is None:
                    total[key] = value
            else:
                total[key] = total.get(key, 0) + int(value or 0)
    return total


def _identifier_stats(columns: list[str]) -> list[pl.Expr]:
    """A regra de ``readers.identifier_example`` como agregação, numa passada só para todas as colunas: quantos
    valores preenchidos, quantos só com dígitos e o primeiro com zero à esquerda ou dígitos demais."""
    exprs: list[pl.Expr] = []
    for i, name in enumerate(columns):
        text = pl.col(name).str.strip_chars()
        filled = text.is_not_null() & (text != "")
        digits = filled & text.str.contains(r"^-?\d+$")
        hit = digits & (text.str.contains(r"^\s*-?0\d") | (text.str.len_chars() >= IDENTIFIER_DIGITS))
        exprs += [
            filled.sum().alias(f"__pd{i}_n"),
            digits.sum().alias(f"__pd{i}_d"),
            text.filter(hit).first().alias(f"__pd{i}_ex"),
        ]
    return exprs


def _skip_columns(lf: pl.LazyFrame, opts: ReadOptions) -> pl.LazyFrame:
    """Descarta as primeiras colunas, como ``readers._skip_columns`` (spec 011)."""
    if not opts.skip_columns or opts.format not in ("csv", "excel"):
        return lf
    names = lf.collect_schema().names()
    if opts.skip_columns >= len(names):
        raise InvalidInputError(
            f"Pular {opts.skip_columns} coluna(s) não deixa nada: a tabela lida tem {len(names)}."
        )
    return lf.select(names[opts.skip_columns :])
