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

from prodata.engine.local_time import zoned_columns
from prodata.errors import InvalidInputError
from prodata.ingestion import arrow_parts, csv_parts, mixed, temporal
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import IDENTIFIER_DIGITS, _csv_kwargs, resolve_options

CHUNK = 4 * 2**20
SCANNABLE = ("csv", "parquet", "arrow", "ndjson", "lines", "fixed")  # linhas e largura fixa: spec 065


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
                return _zoned(pl.scan_parquet(path)), []
            case "arrow":
                return _zoned(arrow_parts.scan(path)), []  # lote a lote (o scan_ipc traz as colunas inteiras)
            case "ndjson":
                return _zoned(pl.scan_ndjson(path, infer_schema_length=opts.infer_schema_rows or None)), []
            case "lines" | "fixed":
                return _scan_text(path, opts, keep_alive), []
        return _scan_csv(path, opts, keep_alive)
    except (pl.exceptions.PolarsError, OSError, ValueError) as exc:
        raise InvalidInputError(f"Falha ao ler '{path.name}' como {opts.format}: {exc}") from exc


def _scan_text(path: Path, opts: ReadOptions, keep_alive: list[object]) -> pl.LazyFrame:
    """Uma linha por registro e largura fixa em partes (spec 065, RF-6546): o mesmo plano do modo memória."""
    from prodata.ingestion import text_modes

    source = path
    if opts.encoding not in ("utf-8", "utf-8-sig"):
        temporary = _to_utf8(path, opts.encoding)
        keep_alive.append(temporary)
        source = temporary.path
    plan = text_modes.lines_plan(str(source), opts)
    if opts.format == "fixed":
        sample = text_modes.sample_lines(path, opts, 2000)
        plan = text_modes.fixed_plan(plan, opts.fixed_cuts or text_modes.suggest_cuts(sample[:200]), sample)
    return plan


def _scan_csv(path: Path, opts: ReadOptions, keep_alive: list[object]) -> tuple[pl.LazyFrame, list[str]]:
    if opts.decimal == "," and opts.delimiter == ",":
        raise InvalidInputError("Decimal com vírgula exige um delimitador diferente de vírgula.")
    source = path
    if opts.encoding != "utf-8":
        temporary = _to_utf8(path, opts.encoding)
        keep_alive.append(temporary)
        source = temporary.path
    kwargs = _csv_kwargs(opts)
    schema = dict(pl.scan_csv(source, **kwargs).collect_schema())
    # Spec 062: a hora que o leitor deduz pela amostra ("08:05") quebrava em "14:30:15" mais abaixo; vem como texto,
    # e o ``temporal`` decide olhando o arquivo inteiro, como no modo memória.
    times: dict[str, Any] = dict.fromkeys((c for c, t in schema.items() if t == pl.Time), pl.String)
    schema.update(times)
    integers = [c for c, t in schema.items() if t.is_integer()]
    typed = [
        c for c, t in schema.items() if t != pl.String
    ]  # inteiros, decimais, datas: os que podem não caber
    if not typed:
        lf, said = _timed(csv_parts.scan(source, kwargs, schema_overrides=times), source, kwargs, schema)
        return _skip_columns(lf, opts), said
    found: dict[str, str] = {}  # coluna -> exemplo de valor de outro tipo (spec 058)
    stats = _type_pass(
        source, kwargs, {**schema, **dict.fromkeys(integers, pl.String)}, integers, typed, found
    )
    protected: list[str] = []
    casts = []
    for i, name in enumerate(integers):
        filled, digits, example = stats[f"__pd{i}_n"], stats[f"__pd{i}_d"], stats[f"__pd{i}_ex"]
        if digits != filled:  # um CNPJ com letras, um "N/A": a coluna é texto, e nada vira vazio
            found.setdefault(name, str(stats[f"__pd{i}_bad"])[:60])
        elif filled and example is not None:
            protected.append(f"{name} (ex.: {example})")
        else:
            casts.append(pl.col(name).str.strip_chars().cast(pl.Int64))
    overrides = {**times, **dict.fromkeys(integers, pl.String), **dict.fromkeys(found, pl.String)}
    lf = csv_parts.scan(source, kwargs, schema_overrides=overrides)
    if casts:
        lf = lf.with_columns(casts)
    notes = []
    if protected:
        notes.append(
            f"Lida(s) como texto para manter os zeros à esquerda e os códigos longos: {', '.join(protected)}."
        )
    if found:
        notes.append(mixed.note({c: found[c] for c in schema if c in found}))
    lf, said = _timed(lf, source, kwargs, {**schema, **overrides})
    return _skip_columns(lf, opts), notes + said


SAMPLE_ROWS = 1000  # as linhas que dizem quais colunas de texto podem ser de tempo


def _timed(
    lf: pl.LazyFrame, source: Path, kwargs: dict[str, Any], block_schema: dict[str, Any]
) -> tuple[pl.LazyFrame, list[str]]:
    """Hora, duração e data com hora (spec 062), com a mesma regra do modo memória (``temporal.refine``): uma coluna
    de texto só muda de tipo quando todos os valores servem, contados no arquivo inteiro numa passada em partes, só
    com as colunas candidatas (as que servem nas primeiras linhas)."""
    schema = dict(lf.collect_schema())
    texts: dict[str, Any] = {
        c: t for c, t in schema.items() if t == pl.String and block_schema.get(c) == pl.String
    }
    counts: dict[str, Any] = {}
    if texts:
        sample = lf.select(list(texts)).head(SAMPLE_ROWS).collect()
        guess = temporal.decide(texts, sample.select(temporal.stats(texts)).row(0, named=True))
        candidates = {c: pl.String for c in texts if c in guess}
        if candidates:
            exprs = temporal.stats(candidates)
            for block in csv_parts._blocks(source, kwargs, block_schema, list(candidates)):
                temporal.merge(counts, block.select(exprs).row(0, named=True))
            texts = candidates
        else:
            texts = {}
    others = {c: t for c, t in schema.items() if c not in texts and t != pl.String}
    decisions = {**temporal.decide(others, {}), **temporal.decide(texts, counts)}
    return temporal.apply(lf, schema, decisions), temporal.notes(decisions)


def _type_pass(
    source: Path,
    kwargs: dict[str, Any],
    schema: dict[str, Any],
    integers: list[str],
    typed: list[str],
    found: dict[str, str],
) -> dict[str, Any]:
    """Uma passada pelo arquivo, bloco a bloco (o motor em partes do Polars, agregando texto, crescia com o arquivo),
    só com as colunas que têm tipo: a regra dos zeros à esquerda nos inteiros (lidos como texto), com as contagens
    somadas e o primeiro exemplo na ordem do arquivo; e o decimal ou a data com valor de outro tipo, que passa a texto
    com o exemplo em ``found``, como no modo memória (spec 058, RF-5803)."""
    total: dict[str, Any] = {}
    for block in csv_parts._blocks(source, kwargs, schema, typed, found):
        row = block.select(_identifier_stats(integers)).row(0, named=True) if integers else {}
        for key, value in row.items():
            if key.endswith(("_ex", "_bad")):
                total.setdefault(key, None)
                if total[key] is None:
                    total[key] = value
            else:
                total[key] = total.get(key, 0) + int(value or 0)
    return total


def _identifier_stats(columns: list[str]) -> list[pl.Expr]:
    """A regra de ``readers.identifier_example`` como agregação, numa passada só para todas as colunas: quantos
    valores preenchidos, quantos só com dígitos, o primeiro com zero à esquerda ou dígitos demais e o primeiro que
    não é número inteiro."""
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
            text.filter(filled & ~digits).first().alias(f"__pd{i}_bad"),  # não é inteiro (spec 058)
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


def _zoned(lf: pl.LazyFrame) -> pl.LazyFrame:
    """Parquet, Arrow e JSON Lines trazem o tipo certo: só a coluna com fuso vai para o horário do computador."""
    schema = dict(lf.collect_schema())
    return temporal.apply(lf, schema, {c: temporal.ZONED for c in zoned_columns(schema)})
