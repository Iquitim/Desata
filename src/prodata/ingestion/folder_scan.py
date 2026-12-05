"""O que tem numa pasta (spec 060, RF-6011..6014): os arquivos compatíveis por tipo e por nome parecido.

Só lista nomes, tamanhos e datas: nada é aberto, copiado ou alterado (constituição IV). Serve para a pessoa escolher o
padrão com um clique em vez de adivinhá-lo.
"""

from __future__ import annotations

import fnmatch
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from prodata.errors import InvalidInputError, NotFoundError
from prodata.ingestion.detect import EXTENSIONS

MAX_ITEMS = 2000  # itens lidos da pasta (arquivos e subpastas); acima disso, a leitura para e avisa
MAX_OTHERS = 50
GROUP_SAMPLE = 4

FORMAT_LABELS = {
    "csv": "CSV e texto",
    "excel": "Excel",
    "parquet": "Parquet",
    "json": "JSON",
    "ndjson": "JSON em linhas",
    "arrow": "Arrow",
}
# O fim do nome que muda de um arquivo para o outro: números, datas e meses depois do último separador.
_TAIL = re.compile(r"[\d]+$")
_SEPARATORS = "_- ."


def _root(path: str) -> Path:
    raw = path.strip()
    if not raw:
        raise InvalidInputError("Escolha a pasta.")
    folder = Path(raw)
    if not folder.is_absolute():
        raise InvalidInputError("A pasta precisa ser um caminho completo, como D:\\Fechamento\\2026-10.")
    if not folder.is_dir():
        raise NotFoundError(f"A pasta não existe: {folder}. Ela foi movida ou renomeada?")
    return folder


def name_prefix(stem: str) -> str:
    """O começo comum provável de uma família de arquivos: até o último separador (``vendas_2026_01`` →
    ``vendas_2026_``); sem separador, sem os números do fim (``vendas01`` → ``vendas``)."""
    cut = max(stem.rfind(s) for s in _SEPARATORS)
    if cut >= 0:
        return stem[: cut + 1]
    return _TAIL.sub("", stem)


def _groups(names: list[str], suffix: str) -> list[dict[str, Any]]:
    """Famílias de 2+ arquivos do mesmo tipo com o mesmo começo. A família mais longa que dá o mesmo conjunto vence:
    ``vendas_2026_*`` e ``vendas_*`` com os mesmos arquivos viram só ``vendas_2026_*``."""
    by_prefix: dict[str, list[str]] = defaultdict(list)
    for name in names:
        stem = name[: -len(suffix)] if suffix and name.lower().endswith(suffix) else name
        prefix = name_prefix(stem)
        # cada nível do começo (vendas_2026_ → vendas_) também é uma família possível
        while prefix:
            by_prefix[prefix.lower()].append(name)
            shorter = name_prefix(prefix.rstrip(_SEPARATORS))
            if shorter == prefix or not shorter:
                break
            prefix = shorter
    seen: dict[frozenset[str], str] = {}
    for prefix in sorted(by_prefix, key=len, reverse=True):
        members = frozenset(by_prefix[prefix])
        if len(members) >= 2 and members not in seen:
            seen[members] = prefix
    out = []
    for members, prefix in seen.items():
        ordered = sorted(members, key=str.lower)
        original = ordered[0][: len(prefix)]  # o começo como está escrito no primeiro nome
        out.append(
            {"pattern": f"{original}*{suffix}", "count": len(ordered), "sample": ordered[:GROUP_SAMPLE]}
        )
    return sorted(out, key=lambda g: (-g["count"], g["pattern"].lower()))


def scan_folder(path: str, pattern: str = "") -> dict[str, Any]:
    """Arquivos compatíveis por tipo e família de nomes, os que não entram (com o motivo) e as subpastas."""
    folder = _root(path)
    compatible: list[os.DirEntry[str]] = []
    others: list[dict[str, str]] = []
    others_total = 0
    subfolders = 0
    truncated = False
    with os.scandir(folder) as entries:
        for count, entry in enumerate(entries):
            if count >= MAX_ITEMS:
                truncated = True
                break
            try:
                if entry.is_dir():
                    subfolders += 1
                    continue
                if not entry.is_file():
                    continue
            except OSError:
                continue
            suffix = Path(entry.name).suffix.lower()
            reason = ""
            if entry.name.startswith("~$"):
                reason = "arquivo temporário do Excel aberto"
            elif suffix not in EXTENSIONS:
                reason = f"tipo que o programa não lê ({suffix or 'sem extensão'})"
            if reason:
                others_total += 1
                if len(others) < MAX_OTHERS:
                    others.append({"name": entry.name, "reason": reason})
                continue
            compatible.append(entry)

    by_suffix: dict[str, list[str]] = defaultdict(list)
    for entry in compatible:
        by_suffix[Path(entry.name).suffix.lower()].append(entry.name)
    counts = Counter({s: len(n) for s, n in by_suffix.items()})
    types = [
        {
            "format": EXTENSIONS[s],
            "label": FORMAT_LABELS.get(EXTENSIONS[s], EXTENSIONS[s]),
            "extension": s,
            "count": n,
            "pattern": f"*{s}",
        }
        for s, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    groups = [g for s in by_suffix for g in _groups(by_suffix[s], s)]
    # uma família com todos os arquivos do tipo é o próprio tipo: não repete
    groups = [g for g in groups if g["count"] < counts[Path(g["pattern"]).suffix.lower()]]
    groups.sort(key=lambda g: (-g["count"], g["pattern"].lower()))
    wanted = pattern.strip().lower()
    matching = (
        sum(1 for e in compatible if fnmatch.fnmatch(e.name.lower(), wanted)) if wanted else len(compatible)
    )
    return {
        "total": len(compatible),
        "types": types,
        "groups": groups,
        "others": sorted(others, key=lambda o: o["name"].lower()),
        "others_total": others_total,
        "subfolders": subfolders,
        "truncated": truncated,
        "matching": matching,
        "suggested": types[0]["pattern"] if types else "",
        "name": folder.name,
    }
