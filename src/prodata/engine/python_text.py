"""Texto para a caixa Python (spec 065, RF-6532 e RF-6533): ler um arquivo do jeito que vier.

Usado dentro do processo da caixa (as ajudas ``ler_texto``, ``ler_linhas`` e ``ler_bytes``) e pelo programa (o painel
Texto do arquivo). Só lê: nunca grava nem apaga.
"""

from __future__ import annotations

import codecs
from pathlib import Path

MAX_FOLDER_FILES = 5_000  # uma pasta com mais que isso é quase sempre a pasta errada
# Nomes que nunca são arquivos de dados: o sistema e o próprio Windows guardam isso nas pastas.
_SKIP = {"desktop.ini", "thumbs.db", ".ds_store"}


def decode(raw: bytes) -> tuple[str, str]:
    """Bytes → (texto, codificação). Tira o BOM; tenta UTF-8; senão Windows-1252 (quando há os bytes 0x80–0x9F, que
    o Latin-1 não usa para letras) ou Latin-1. As quebras de linha viram ``\\n``."""
    if raw.startswith(codecs.BOM_UTF8):
        text, name = raw[len(codecs.BOM_UTF8) :].decode("utf-8", errors="replace"), "UTF-8 com BOM"
    elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text, name = raw.decode("utf-16", errors="replace"), "UTF-16"
    else:
        try:
            text, name = raw.decode("utf-8"), "UTF-8"
        except UnicodeDecodeError:
            if any(0x80 <= b <= 0x9F for b in raw):
                text, name = raw.decode("cp1252", errors="replace"), "Windows-1252"
            else:
                text, name = raw.decode("latin-1"), "Latin-1"
    return text.replace("\r\n", "\n").replace("\r", "\n"), name


def read_text(path: Path) -> str:
    return decode(path.read_bytes())[0]


def read_lines(path: Path) -> list[str]:
    """As linhas, sem o fim de linha. Um arquivo que termina em quebra de linha não ganha uma linha vazia no fim."""
    text = read_text(path)
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def folder_files(folder: Path) -> list[Path]:
    """Os arquivos de uma pasta (sem subpastas), por nome; os ocultos e os do sistema ficam de fora."""
    found = sorted(
        (
            p
            for p in folder.iterdir()
            if p.is_file() and not p.name.startswith(".") and p.name.lower() not in _SKIP
        ),
        key=lambda p: p.name.lower(),
    )
    if len(found) > MAX_FOLDER_FILES:
        raise ValueError(
            f"A pasta {folder} tem {len(found)} arquivos; a caixa Python aceita até {MAX_FOLDER_FILES} de uma vez."
        )
    return found


def named(paths: list[Path]) -> dict[str, str]:
    """Nome curto → caminho. O nome é o do arquivo; dois arquivos de mesmo nome ganham ``_2``, ``_3``."""
    out: dict[str, str] = {}
    for path in paths:
        name, n = path.name, 1
        while name in out:
            n += 1
            name = f"{path.stem}_{n}{path.suffix}"
        out[name] = str(path)
    return out


def head(path: Path, max_lines: int = 2000, max_bytes: int = 4 * 2**20) -> dict[str, object]:
    """As primeiras linhas de um arquivo para o painel Texto do arquivo: o texto, a codificação e se cortou."""
    size = path.stat().st_size
    with path.open("rb") as fh:
        raw = fh.read(max_bytes)
    text, encoding = decode(raw)
    lines = text.split("\n")
    cut = size > max_bytes or len(lines) > max_lines
    if size > max_bytes and len(lines) > 1:
        lines = lines[:-1]  # a última linha lida pode ter vindo pela metade
    return {"linhas": lines[:max_lines], "codificacao": encoding, "tamanho": size, "cortado": cut}
