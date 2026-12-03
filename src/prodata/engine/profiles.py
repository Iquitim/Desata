"""Perfis de execução (spec 054, RF-5431): Equilibrado, Alta performance e Baixo consumo.

O perfil decide quantas caixas rodam ao mesmo tempo, quanto da RAM vai para os resultados antes de irem para o disco,
se as caixas grandes usam o DuckDB (``duck.wanted``) e, no Baixo consumo, quando o modo Automático passa para o
grande volume.
"""

from __future__ import annotations

import os
from typing import Any

PROFILES = ("balanced", "high", "low")
NAMES = {"balanced": "Equilibrado", "high": "Alta performance", "low": "Baixo consumo"}
MEMORY_SHARE = {"balanced": 1 / 4, "high": 1 / 2, "low": 1 / 8}  # da RAM, para os resultados
LOW_LARGE_BYTES = 100 * 2**20  # Baixo consumo: no Automático, grande volume quando uma fonte passa disso


def cores() -> int:
    return os.cpu_count() or 2


def max_parallel(profile: str) -> int:
    if profile == "low":
        return 1
    if profile == "high":
        return max(1, cores() - 1)
    return max(2, min(4, cores() // 2))


def results_memory(profile: str, ram: int) -> int:
    return int(ram * MEMORY_SHARE.get(profile, MEMORY_SHARE["balanced"]))


def effect(profile: str, ram: int) -> dict[str, Any]:
    """O efeito neste computador, para a tela."""
    return {
        "perfil": profile,
        "nome": NAMES[profile],
        "ao_mesmo_tempo": max_parallel(profile),
        "memoria_resultados": results_memory(profile, ram),
        "duckdb": profile == "high",
        "grande_volume_acima": LOW_LARGE_BYTES if profile == "low" else None,
    }
