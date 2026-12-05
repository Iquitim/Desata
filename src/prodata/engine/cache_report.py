"""De onde vem cada resultado guardado (spec 061, RF-6121..6124): a RAM e o disco por fluxo e por caixa.

Só olha tamanhos (a conta da memória do cache e o ``stat`` dos arquivos): nenhuma tabela é lida. Laço e subfluxo
guardam com o id ``fluxo~...``; aqui eles contam no fluxo de onde vieram.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from prodata.engine.cache import ResultCache

ISOLATED = "_isolada"
SCHEDULED = "agendado"  # o cache das execuções agendadas (cli.py), outro processo: só para ver (RF-6134)


def _safe(part: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in part)


def _arrow_sizes(folder: Path) -> dict[str, int]:
    """Bytes por caixa (o nome do arquivo é ``<caixa>__<porta>.arrow``)."""
    sizes: dict[str, int] = defaultdict(int)
    for path in folder.glob("*.arrow"):
        try:
            sizes[path.stem.rsplit("__", 1)[0]] += path.stat().st_size
        except OSError:
            continue
    return sizes


def _owner(folder: str, mains: list[str]) -> str:
    """A pasta de um laço (``fluxo_fim_volta``) conta no fluxo cujo nome começa a dela; o mais longo ganha."""
    if folder in mains:
        return folder
    best = max((m for m in mains if folder.startswith(f"{m}_")), key=len, default="")
    return best or folder


def breakdown(cache: ResultCache) -> list[dict[str, Any]]:
    """Um item por fluxo, do que mais ocupa ao que menos: RAM e disco dos resultados e dos pontos de cache, e as
    caixas. A soma de ``ram`` dá ``memory_used()``; a de ``disk`` mais ``frozen_disk``, os ``.arrow`` da pasta."""
    flows: dict[str, dict[str, Any]] = {}

    def flow(wid: str) -> dict[str, Any]:
        return flows.setdefault(wid, {"workflow_id": wid, "ram": 0, "disk": 0, "frozen_ram": 0, "frozen_disk": 0,
                                      "nodes": defaultdict(lambda: {"ram": 0, "disk": 0, "frozen": False})})  # fmt: skip

    known: dict[str, str] = {}  # pasta → id do fluxo, pelos resultados na memória
    for (wid, node), size in cache.ram_by_node().items():
        main = wid.split("~", 1)[0]
        known[_safe(wid)] = main
        item = flow(main)
        item["ram"] += size
        item["nodes"][node]["ram"] += size
    for (wid, node), size in cache.frozen_ram_by_node().items():
        item = flow(wid.split("~", 1)[0])
        item["frozen_ram"] += size
        item["nodes"][f"{node}#frozen"]["ram"] += size
        item["nodes"][f"{node}#frozen"]["frozen"] = True
    root = cache.cache_dir
    folders = [p for p in root.iterdir() if p.is_dir()] if root.is_dir() else []
    mains = [p.name for p in folders if (p / "indice.json").is_file() and p.name != SCHEDULED] + list(
        set(known.values())
    )
    for folder in folders:
        if folder.name == SCHEDULED:
            item = flow(SCHEDULED)
            for sub in folder.rglob("*.arrow"):
                try:
                    item["disk"] += sub.stat().st_size
                except OSError:
                    continue
            continue
        wid = known.get(folder.name) or (ISOLATED if folder.name == ISOLATED else _owner(folder.name, mains))
        item = flow(wid)
        for node, size in _arrow_sizes(folder).items():
            item["disk"] += size
            item["nodes"][node]["disk"] += size
        for frozen_folder in [folder / "frozen"] if (folder / "frozen").is_dir() else []:
            for node, size in _arrow_sizes(frozen_folder).items():
                item["frozen_disk"] += size
                item["nodes"][f"{node}#frozen"]["disk"] += size
                item["nodes"][f"{node}#frozen"]["frozen"] = True
        # O que estiver em outras subpastas também conta, para a soma bater com o disco do painel.
        for sub in folder.rglob("*.arrow"):
            if sub.parent not in (folder, folder / "frozen"):
                try:
                    item["disk"] += sub.stat().st_size
                except OSError:
                    continue
    out = []
    for item in flows.values():
        nodes = [{"node_id": key.removesuffix("#frozen"), **value} for key, value in item["nodes"].items()]
        nodes.sort(key=lambda n: n["ram"] + n["disk"], reverse=True)
        out.append({**item, "nodes": nodes})
    out.sort(key=lambda f: f["ram"] + f["disk"] + f["frozen_ram"] + f["frozen_disk"], reverse=True)
    return [f for f in out if f["ram"] or f["disk"] or f["frozen_ram"] or f["frozen_disk"]]
