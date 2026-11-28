"""Abas de um Excel (spec 056, RF-5601..5606): o resumo de cada aba e as abas que a pessoa escolheu usar.

O resumo (nome, linhas, colunas, vazia, oculta) fica guardado em memória pela assinatura do arquivo (tamanho e data),
para a vista Dados não reabrir cada Excel a cada listagem. As escolhas ficam num arquivo da pasta de dados deste
computador (``datasets_abas.json``), por fonte; nunca vão no arquivo do fluxo.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Any

import fastexcel
from pydantic import BaseModel

from prodata.errors import InvalidInputError

log = logging.getLogger(__name__)

# Regras do próprio Excel para o nome da aba: até 31 caracteres, sem [ ] : * ? / \.
_BAD_SHEET = re.compile(r"[\[\]:*?/\\]")
MAX_SHEET = 31
_CACHE_MAX = 64


class SheetInfo(BaseModel):
    name: str
    rows: int
    columns: int
    empty: bool
    hidden: bool


def valid_sheet(name: str) -> str:
    """Nome de aba aceito pelo Excel; recusa o resto com a regra dita em português."""
    if not name or len(name) > MAX_SHEET or _BAD_SHEET.search(name):
        raise InvalidInputError(
            f"Nome de aba inválido: {name[:40]!r}. No Excel, a aba tem até 31 caracteres, sem [ ] : * ? / \\."
        )
    return name


_cache: dict[tuple[str, int, int], list[SheetInfo]] = {}
_cache_lock = threading.Lock()


def sheet_summary(path: Path) -> list[SheetInfo]:
    """As abas na ordem do arquivo, com linhas e colunas (sem ler a tabela inteira)."""
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    reader = fastexcel.read_excel(path)
    out: list[SheetInfo] = []
    for name in reader.sheet_names:
        try:
            sheet = reader.load_sheet(name, n_rows=1)
            width = int(sheet.width)
            # Aba sem nenhuma célula: o leitor devolve largura 0 (e uma altura sem sentido).
            rows = 0 if width == 0 else int(sheet.total_height)
            hidden = str(sheet.visible) != "visible"
        except fastexcel.FastExcelError as exc:
            log.warning("Aba %r de %s ilegível: %s", name, path.name, type(exc).__name__)
            width, rows, hidden = 0, 0, False
        out.append(
            SheetInfo(name=name, rows=rows, columns=width, empty=width == 0 or rows == 0, hidden=hidden)
        )
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[key] = out
    return out


def sheet_names(path: Path) -> list[str]:
    return [s.name for s in sheet_summary(path)]


def default_choice(sheets: list[SheetInfo]) -> list[str]:
    """Sem escolha feita: as abas visíveis com dados (RF-5603); se nenhuma tiver, a primeira."""
    chosen = [s.name for s in sheets if not s.empty and not s.hidden]
    return chosen or [s.name for s in sheets[:1]]


class SheetChoices:
    """``{fonte: {"chosen": [abas], "decided": bool}}`` num arquivo da pasta de dados (gravação atômica)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Escolhas de abas ilegíveis, recomeçando: %s", type(exc).__name__)
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, dataset: str) -> tuple[list[str] | None, bool]:
        """(abas escolhidas ou None se nunca escolheu, se a pessoa já decidiu)."""
        entry = self._load().get(dataset)
        if not isinstance(entry, dict):
            return None, False
        chosen = [str(s) for s in entry.get("chosen", []) if isinstance(s, str)]
        return chosen, bool(entry.get("decided"))

    def set(self, dataset: str, chosen: list[str]) -> None:
        names = [valid_sheet(s) for s in dict.fromkeys(chosen)]
        if not names:
            raise InvalidInputError("Escolha ao menos uma aba.")
        with self._lock:
            data = self._load()
            data[dataset] = {"chosen": names, "decided": True}
            self._save(data)

    def forget(self, dataset: str) -> None:
        with self._lock:
            data = self._load()
            if data.pop(dataset, None) is not None:
                self._save(data)
