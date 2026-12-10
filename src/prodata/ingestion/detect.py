"""Heurísticas de detecção de formato, encoding, delimitador e separador decimal."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

SAMPLE_BYTES = 64 * 1024

EXTENSIONS: dict[str, str] = {
    ".csv": "csv",
    ".txt": "csv",
    ".tsv": "csv",
    ".tab": "csv",
    ".xlsx": "excel",
    ".xlsm": "excel",
    ".xls": "excel",
    ".xlsb": "excel",
    ".parquet": "parquet",
    ".pq": "parquet",
    ".json": "json",
    ".ndjson": "ndjson",
    ".jsonl": "ndjson",
    ".arrow": "arrow",
    ".feather": "arrow",
    ".ipc": "arrow",
    # Texto fora do comum (spec 065, RF-6541): o modo vem do conteúdo; o XML tem leitor próprio.
    ".log": "lines",
    ".dat": "lines",
    ".prn": "lines",
    ".xml": "xml",
}
GUESS_TEXT = (".log", ".dat", ".prn")  # e qualquer extensão desconhecida que seja texto

_DELIMITERS = [",", ";", "\t", "|"]
_COMMA_DECIMAL = re.compile(r"(?:^|[;\t|])\s*-?\d{1,3}(?:\.\d{3})*,\d+\s*(?=$|[;\t|])", re.MULTILINE)
_DOT_DECIMAL = re.compile(r"(?:^|[;\t|])\s*-?\d+\.\d+\s*(?=$|[;\t|])", re.MULTILINE)


def read_sample(path: Path, size: int = SAMPLE_BYTES) -> bytes:
    with path.open("rb") as fh:
        return fh.read(size)


def is_text(path: Path) -> bool:
    """Um arquivo de extensão desconhecida conta como texto quando o começo decodifica e não tem byte nulo."""
    try:
        sample = read_sample(path)
    except OSError:
        return False
    if b"\x00" in sample:
        return False
    trimmed = sample[:-4] if len(sample) >= SAMPLE_BYTES else sample
    try:
        trimmed.decode("utf-8")
    except UnicodeDecodeError:
        return not any(0 < b < 9 or (13 < b < 32 and b != 27) for b in trimmed[:4096])
    return True


PROGRAMS = frozenset(
    [
        ".exe",
        ".dll",
        ".com",
        ".scr",
        ".msi",
        ".bat",
        ".cmd",
        ".ps1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".hta",
        ".lnk",
        ".reg",
        ".sys",
        ".cpl",
        ".jar",
    ]
)


def accepted(path: Path) -> bool:
    """Extensão conhecida, ou texto (RF-6541). Extensão de programa nunca, mesmo que o conteúdo seja texto."""
    suffix = path.suffix.lower()
    return suffix in EXTENSIONS or (suffix not in PROGRAMS and is_text(path))


def detect_format(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in GUESS_TEXT or suffix not in EXTENSIONS:
        from prodata.ingestion import text_modes
        from prodata.ingestion.options import ReadOptions

        return text_modes.suggest_mode(text_modes.sample_lines(path, ReadOptions()))
    fmt = EXTENSIONS[suffix]
    if fmt == "json":
        return "ndjson" if _looks_like_ndjson(read_sample(path)) else "json"
    return fmt


def _looks_like_ndjson(sample: bytes) -> bool:
    lines = [ln for ln in sample.decode("utf-8", errors="ignore").splitlines() if ln.strip()]
    if len(lines) < 2 or not lines[0].lstrip().startswith("{"):
        return False
    try:
        json.loads(lines[0])
    except json.JSONDecodeError:
        return False
    return True


def detect_encoding(sample: bytes) -> str:
    if sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    # Ignora um possível caractere multibyte cortado no fim da amostra.
    trimmed = sample[:-4] if len(sample) >= SAMPLE_BYTES else sample
    try:
        trimmed.decode("utf-8")
    except UnicodeDecodeError:
        return "cp1252"
    return "utf-8"


def sniff_delimiter(text: str) -> str:
    head = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(head, delimiters="".join(_DELIMITERS)).delimiter
    except csv.Error:
        first = head.splitlines()[0] if head else ""
        return max(_DELIMITERS, key=first.count) if first else ","


def sniff_decimal(text: str, delimiter: str) -> str:
    """Retorna ',' quando os números do arquivo usam vírgula decimal (padrão brasileiro)."""
    if delimiter == ",":
        return "."
    normalized = text.replace(delimiter, ";") if delimiter != ";" else text
    comma = len(_COMMA_DECIMAL.findall(normalized))
    dot = len(_DOT_DECIMAL.findall(normalized))
    return "," if comma > dot else "."
