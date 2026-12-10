"""Leitores por formato. ``read_table`` é usado tanto pelo nó Input Data quanto pelo preview."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import fastexcel
import polars as pl

from prodata.engine.local_time import local_frame
from prodata.engine.profiling import schema_of
from prodata.engine.serialize import json_rows
from prodata.errors import InvalidInputError
from prodata.ingestion import detect, mixed, temporal
from prodata.ingestion.options import TEXT_FORMATS, ReadOptions
from prodata.ingestion.sheets import sheet_names

PREVIEW_BYTES = 8 * 1024 * 1024
# Acima disso, contar linhas de um CSV não-UTF-8 exigiria reencodar o arquivo inteiro.
COUNT_REENCODE_MAX_BYTES = 50 * 1024 * 1024


def resolve_options(path: Path, options: ReadOptions) -> ReadOptions:
    """Substitui todos os valores ``auto`` pelo que foi detectado no arquivo."""
    fmt = detect.detect_format(path) if options.format == "auto" else options.format
    resolved = options.model_copy(update={"format": fmt})
    if fmt in TEXT_FORMATS and options.encoding == "auto":
        return resolved.model_copy(update={"encoding": detect.detect_encoding(detect.read_sample(path))})
    if fmt != "csv":
        return resolved

    sample = detect.read_sample(path)
    encoding = detect.detect_encoding(sample) if options.encoding == "auto" else options.encoding
    text = sample.decode(encoding, errors="replace")
    # Título e linhas puladas não entram na detecção de delimitador e decimal.
    if options.skip_rows:
        text = "\n".join(text.splitlines()[options.skip_rows :])
    delimiter = detect.sniff_delimiter(text) if options.delimiter == "auto" else options.delimiter
    decimal = detect.sniff_decimal(text, delimiter) if options.decimal == "auto" else options.decimal
    return resolved.model_copy(update={"encoding": encoding, "delimiter": delimiter, "decimal": decimal})


def read_table(path: Path, options: ReadOptions, n_rows: int | None = None) -> pl.DataFrame:
    return read_table_noted(path, options, n_rows)[0]


def read_table_noted(
    path: Path, options: ReadOptions, n_rows: int | None = None
) -> tuple[pl.DataFrame, list[str]]:
    """Como ``read_table``, e as notas da leitura para a caixa mostrar (colunas protegidas como texto)."""
    opts = resolve_options(path, options)
    notes: list[str] = []
    if opts.format == "excel":
        _check_sheets(path, opts)  # aba que sumiu do arquivo: dita pelo nome (spec 056, RF-5641)
    try:
        if opts.format == "csv":
            df = _read_csv(path, opts, n_rows, notes)
        elif opts.format == "excel" and opts.sheets:
            return _read_stacked(path, opts, n_rows, notes), notes
        elif opts.format == "excel":
            df = _read_excel(path, opts, n_rows, notes)
        elif opts.format in TEXT_FORMATS:
            df = read_text_mode(path, opts, n_rows)  # textos fora do comum (spec 065)
        else:
            df = _READERS[opts.format](path, opts, n_rows)
            # Parquet, Arrow e JSON trazem o tipo certo; só o fuso vai para o do computador
            df = local_frame(df)
    except (pl.exceptions.PolarsError, fastexcel.FastExcelError, OSError, ValueError) as exc:
        raise InvalidInputError(f"Falha ao ler '{path.name}' como {opts.format}: {exc}") from exc
    return _skip_columns(df, opts), notes


def read_text_mode(path: Path, opts: ReadOptions, n_rows: int | None = None) -> pl.DataFrame:
    """Linhas, largura fixa, blocos, XML e texto bruto (spec 065, RF-6535, RF-6541..6545)."""
    from prodata.ingestion import text_modes, xml_read

    match opts.format:
        case "xml":
            return xml_read.read_xml(path, opts.xml_element, n_rows)
        case "raw":
            return text_modes.read_raw(path, opts)
        case "blocks":
            return text_modes.read_blocks(text_modes.read_text(path, opts), opts, n_rows)
    plan = text_modes.lines_plan(text_modes.source_of(path, opts), opts)
    if opts.format == "fixed":
        cuts = opts.fixed_cuts or text_modes.suggest_cuts(text_modes.sample_lines(path, opts))
        plan = text_modes.fixed_plan(plan, cuts, text_modes.sample_lines(path, opts, 2000))
    return (plan.head(n_rows) if n_rows is not None else plan).collect()


def _timed(df: pl.DataFrame, notes: list[str] | None, excel: bool = False) -> pl.DataFrame:
    """Hora, duração e data com hora (spec 062): a coluna inteira decide, e a nota diz o que mudou."""
    refined, _, said = temporal.refine(df, excel)
    if notes is not None:
        notes.extend(n for n in said if n not in notes)  # abas empilhadas repetiriam a mesma nota
    return refined


def _skip_columns(df: pl.DataFrame, opts: ReadOptions) -> pl.DataFrame:
    """Descarta as primeiras colunas da tabela lida (spec 011)."""
    if not opts.skip_columns or opts.format not in ("csv", "excel"):
        return df
    if opts.skip_columns >= df.width:
        raise InvalidInputError(
            f"Pular {opts.skip_columns} coluna(s) não deixa nada: a tabela lida tem {df.width}."
        )
    return df.select(df.columns[opts.skip_columns :])


def inspect_file(path: Path, options: ReadOptions, rows: int = 50) -> dict[str, Any]:
    opts = resolve_options(path, options)
    df = read_table(path, opts, n_rows=rows)
    return {
        "name": path.name,
        "options": opts.model_dump(),
        "sheets": excel_sheets(path) if opts.format == "excel" else [],
        "columns": schema_of(df),
        "rows": json_rows(df.head(rows)),
        "row_count": count_rows(path, opts),
        "header_guess": _header_guess(path, opts),  # título acima da tabela (spec 057)
        **_text_help(path, opts),
    }


def _text_help(path: Path, opts: ReadOptions) -> dict[str, Any]:
    """Para texto: o modo sugerido, as primeiras linhas e os cortes (régua); para XML, a árvore (spec 065)."""
    from prodata.ingestion import text_modes, xml_read

    if opts.format == "xml":
        return {"xml_tree": xml_read.tree(path)}
    if opts.format in ("csv", "lines", "fixed", "blocks", "raw"):
        return {"text": text_modes.suggestion(path, opts)}
    return {}


def _header_guess(path: Path, opts: ReadOptions) -> dict[str, Any] | None:
    from prodata.ingestion.header_guess import guess_header

    guess = guess_header(path, opts)
    return guess.model_dump() if guess else None


def excel_sheets(path: Path) -> list[str]:
    return sheet_names(path)


def _check_sheets(path: Path, opts: ReadOptions) -> None:
    wanted = [*opts.sheets] or ([opts.sheet] if opts.sheet else [])
    if not wanted:
        return
    try:
        existing = sheet_names(path)
    except (fastexcel.FastExcelError, OSError) as exc:
        raise InvalidInputError(f"Falha ao ler '{path.name}' como excel: {exc}") from exc
    missing = [s for s in wanted if s not in existing]
    if missing:
        what = f"A aba {missing[0]}" if len(missing) == 1 else f"As abas {', '.join(missing)}"
        verb = "não existe" if len(missing) == 1 else "não existem"
        raise InvalidInputError(f"{what} {verb} mais em {path.name}. Abas do arquivo: {', '.join(existing)}.")


def _read_stacked(path: Path, opts: ReadOptions, n_rows: int | None, notes: list[str]) -> pl.DataFrame:
    """Abas empilhadas (spec 056, RF-5631..5634): cada aba com as mesmas opções, juntas pelo nome das colunas."""
    column = opts.sheet_column.strip() or "aba"
    frames: list[tuple[str, pl.DataFrame]] = []
    for name in opts.sheets:
        one = opts.model_copy(update={"sheet": name, "sheets": []})
        frames.append((name, _skip_columns(_read_excel(path, one, n_rows, notes), one)))
    all_cols = list(dict.fromkeys(c for _, df in frames for c in df.columns))
    if column in all_cols:
        raise InvalidInputError(
            f"A planilha já tem uma coluna chamada {column!r}: escolha outro nome para a coluna com o nome da aba."
        )
    missing = [f"{name} não tem {', '.join(c for c in all_cols if c not in df.columns)}"
               for name, df in frames if any(c not in df.columns for c in all_cols)]  # fmt: skip
    mixed = []
    for col in all_cols:
        types = {
            name: df.schema[col] for name, df in frames if col in df.columns and df.schema[col] != pl.Null
        }
        if len(set(types.values())) > 1:
            mixed.append(col)
    if mixed:  # tipos diferentes na mesma coluna: o tipo comum, como no Union (inteiro e decimal → decimal; com texto → texto)
        notes.append(
            f"Coluna(s) com tipos diferentes entre as abas, juntadas no tipo que comporta os dois: {', '.join(mixed)}."
        )
    if missing:
        notes.append(f"Colunas que faltam em algumas abas ficam vazias nelas: {'; '.join(missing)}.")
    stacked = pl.concat(
        [df.select(pl.lit(name, pl.String).alias(column), pl.all()) for name, df in frames],
        how="diagonal_relaxed",
    )
    return stacked.head(n_rows) if n_rows is not None else stacked


def count_rows(path: Path, opts: ReadOptions) -> int | None:
    """Conta linhas sem materializar a tabela inteira, quando o formato permite."""
    try:
        match opts.format:
            case "parquet":
                return int(pl.scan_parquet(path).select(pl.len()).collect().item())
            case "arrow":
                return int(pl.scan_ipc(path).select(pl.len()).collect().item())
            case "excel" if opts.sheets:
                return sum(
                    int(_load_sheet(path, opts.model_copy(update={"sheet": s}), None).total_height)
                    for s in opts.sheets
                )
            case "excel":
                return int(_load_sheet(path, opts, None).total_height)
            case "csv" if opts.encoding in ("utf-8", "utf-8-sig"):
                return int(pl.scan_csv(path, **_csv_kwargs(opts)).select(pl.len()).collect().item())
            case "csv" if path.stat().st_size <= COUNT_REENCODE_MAX_BYTES:
                return _read_csv(path, opts, None).height
            case "lines" | "fixed" if opts.encoding in ("utf-8", "utf-8-sig"):
                from prodata.ingestion import text_modes

                return int(text_modes.lines_plan(str(path), opts).select(pl.len()).collect().item())
            case "raw":
                return 1
            case _:
                return None
    except pl.exceptions.PolarsError, fastexcel.FastExcelError, OSError:
        return None


def _csv_kwargs(opts: ReadOptions) -> dict[str, Any]:
    return {
        "separator": opts.delimiter,
        "has_header": opts.has_header,
        "skip_rows": opts.skip_rows,
        "null_values": opts.null_tokens() or None,
        "infer_schema_length": opts.infer_schema_rows or None,
        "try_parse_dates": opts.parse_dates,
        "decimal_comma": opts.decimal == ",",
        "truncate_ragged_lines": True,
    }


# Identificador: só dígitos, com zero à esquerda ou com 12 dígitos ou mais (CNPJ, CEP, código do IBGE, matrícula).
IDENTIFIER_DIGITS = 12
_LEADING_ZERO = r"^\s*-?0\d"


def identifier_example(text: pl.Series) -> str | None:
    """Um valor que mostra por que a coluna é identificador (zero à esquerda ou dígitos demais), ou None."""
    filled = text.str.strip_chars().drop_nulls()
    filled = filled.filter(filled != "")
    if filled.is_empty() or not filled.str.contains(r"^-?\d+$").all():
        return None
    hit = filled.filter(filled.str.contains(_LEADING_ZERO) | (filled.str.len_chars() >= IDENTIFIER_DIGITS))
    return str(hit[0]) if hit.len() else None


def _read_csv(
    path: Path, opts: ReadOptions, n_rows: int | None, notes: list[str] | None = None
) -> pl.DataFrame:
    """Lê o CSV preservando os zeros à esquerda (spec 049, RF-4995).

    O leitor decide os tipos pelas primeiras linhas e transformaria "0012" em 12. Toda coluna que a amostra diz ser
    inteira é lida como texto e conferida **no arquivo inteiro**: com um valor de zero à esquerda ou com 12 dígitos
    ou mais, fica texto (e a nota diz qual); com algum valor que não é número inteiro (um CNPJ com letras), fica
    texto também (spec 058); senão, vira inteiro como sempre foi. Os tipos vêm só da amostra (``scan_csv``): o
    ``read_csv`` com ``n_rows`` analisava o resto do arquivo e quebrava num valor de depois. Um decimal ou uma data
    com valor de outro tipo depois da amostra vira texto e a leitura tenta de novo (spec 058, RF-5803).
    """
    if opts.decimal == "," and opts.delimiter == ",":
        raise InvalidInputError("Decimal com vírgula exige um delimitador diferente de vírgula.")
    kwargs = _csv_kwargs(opts)
    if opts.encoding == "utf-8":
        source: Path | bytes = path
    else:
        # Polars lê apenas UTF-8: decodifica e reencoda em memória.
        raw = detect.read_sample(path, PREVIEW_BYTES) if n_rows is not None else path.read_bytes()
        if n_rows is not None and len(raw) == PREVIEW_BYTES:
            raw = raw[: raw.rfind(b"\n") + 1]
        source = raw.decode(opts.encoding, errors="replace").encode("utf-8")

    def read(**extra: Any) -> pl.DataFrame:
        data = io.BytesIO(source) if isinstance(source, bytes) else source
        return pl.read_csv(data, **kwargs, **extra)

    schema = dict(
        pl.scan_csv(io.BytesIO(source) if isinstance(source, bytes) else source, **kwargs).collect_schema()
    )
    integers = [c for c, t in schema.items() if t.is_integer()]
    # Spec 062: hora deduzida pela amostra vem como texto; o ``temporal`` decide com todos os valores.
    overrides = {c: pl.String for c, t in schema.items() if t.is_integer() or t == pl.Time}
    found: dict[str, str] = {}  # coluna -> exemplo de valor de outro tipo
    for _ in range(len(schema) + 1):
        try:
            df = read(n_rows=n_rows, schema_overrides={**overrides, **{c: pl.String for c in found}})
            break
        except pl.exceptions.ComputeError as exc:
            if not mixed.retry_as_text(exc, schema, found):
                raise
    protected: list[str] = []
    casts = []
    for name in integers:
        text = df[name].str.strip_chars()
        other = text.filter(text.is_not_null() & (text != "") & ~text.str.contains(mixed.INTEGER))
        if other.len():  # um CNPJ com letras, um "N/A": a coluna é texto, e nada vira vazio
            found.setdefault(name, str(other[0])[:60])
        elif (example := identifier_example(df[name])) is not None:
            protected.append(f"{name} (ex.: {example})")
        else:
            casts.append(text.cast(pl.Int64))
    if casts:
        df = df.with_columns(casts)
    if notes is not None:
        if protected:
            notes.append(
                f"Lida(s) como texto para manter os zeros à esquerda e os códigos longos: {', '.join(protected)}."
            )
        if found:
            notes.append(mixed.note({c: found[c] for c in schema if c in found}))
    return _timed(df, notes)


EXCEL_TYPE_ROWS = 1000  # as linhas que o fastexcel olha, por padrão, para decidir o tipo de cada coluna


def _load_sheet(
    path: Path, opts: ReadOptions, n_rows: int | None, type_rows: int | None = EXCEL_TYPE_ROWS
) -> fastexcel.ExcelSheet:
    """``type_rows``: quantas linhas decidem o tipo de cada coluna (``None``: a planilha inteira)."""
    reader = fastexcel.read_excel(path)
    sheet: int | str = opts.sheet or 0
    if opts.has_header:
        return reader.load_sheet(
            sheet, header_row=opts.skip_rows, n_rows=n_rows, schema_sample_rows=type_rows
        )
    return reader.load_sheet(
        sheet, header_row=None, skip_rows=opts.skip_rows or None, n_rows=n_rows, schema_sample_rows=type_rows
    )


def _read_excel(
    path: Path, opts: ReadOptions, n_rows: int | None, notes: list[str] | None = None
) -> pl.DataFrame:
    """O tipo de cada coluna vem da planilha inteira (spec 058, RF-5804): pelas primeiras 1.000 linhas, uma coluna
    de números com um texto mais abaixo (um CNPJ com letras) virava número, e o texto, vazio, sem aviso. Agora fica
    texto, com os números como foram digitados, e a nota diz qual coluna e dá um exemplo."""
    df = _timed(_load_sheet(path, opts, n_rows, type_rows=None).to_polars(), notes, excel=True)
    if notes is None or df.height <= EXCEL_TYPE_ROWS:
        return df
    texts = [c for c, t in df.schema.items() if t == pl.String]
    if not texts:
        return df
    first = _load_sheet(path, opts, EXCEL_TYPE_ROWS).to_polars()
    found: dict[str, str] = {}
    for name in texts:
        if name in first.columns and first.schema[name] not in (pl.String, pl.Null):
            later = df[name].slice(EXCEL_TYPE_ROWS).drop_nulls()
            other = later.filter(~later.str.contains(r"^\s*-?[\d.,]+\s*$"))
            found[name] = str(other[0] if other.len() else later[0] if later.len() else "")[:60]
    if found:
        notes.append(mixed.note(found))
    return df


def _read_parquet(path: Path, opts: ReadOptions, n_rows: int | None) -> pl.DataFrame:
    return pl.read_parquet(path, n_rows=n_rows)


def _read_arrow(path: Path, opts: ReadOptions, n_rows: int | None) -> pl.DataFrame:
    return pl.read_ipc(path, n_rows=n_rows)


def _read_json(path: Path, opts: ReadOptions, n_rows: int | None) -> pl.DataFrame:
    df = pl.read_json(path, infer_schema_length=opts.infer_schema_rows or None)
    return df.head(n_rows) if n_rows is not None else df


def _read_ndjson(path: Path, opts: ReadOptions, n_rows: int | None) -> pl.DataFrame:
    return pl.read_ndjson(path, n_rows=n_rows, infer_schema_length=opts.infer_schema_rows or None)


_READERS: dict[str, Callable[[Path, ReadOptions, int | None], pl.DataFrame]] = {
    "csv": _read_csv,
    "excel": _read_excel,
    "parquet": _read_parquet,
    "arrow": _read_arrow,
    "json": _read_json,
    "ndjson": _read_ndjson,
}
