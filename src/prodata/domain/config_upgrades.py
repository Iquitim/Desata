"""Configurações de caixas gravadas num formato antigo, lidas no formato de hoje.

Só transforma dicionários: o domínio não conhece as ferramentas. Vale ao abrir o fluxo (``Node``) e ao validar a
configuração da caixa, para a tela e o motor verem sempre o mesmo formato.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

# Spec 063, RF-6315: a Multi-Row de uma fórmula só (até a 0.9.8) guardava a fórmula solta na caixa.
MULTIROW_ITEM_KEYS = (
    "recipe",
    "base",
    "distance",
    "window",
    "target",
    "column",
    "existing",
    "type",
    "expression",
)


def multirow_formulas(config: dict[str, Any]) -> dict[str, Any]:
    """``{recipe, column, expression…, order_by}`` → ``{formulas: [{recipe, column, expression…}], order_by}``."""
    if "formulas" in config or not any(k in config for k in MULTIROW_ITEM_KEYS):
        return config
    item = {k: config[k] for k in MULTIROW_ITEM_KEYS if k in config}
    rest = {k: v for k, v in config.items() if k not in MULTIROW_ITEM_KEYS}
    return {**rest, "formulas": [item]}


UPGRADES: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {"prep.multirow": multirow_formulas}


def upgrade_config(node_type: str, config: dict[str, Any]) -> dict[str, Any]:
    upgrade = UPGRADES.get(node_type)
    return upgrade(config) if upgrade else config
