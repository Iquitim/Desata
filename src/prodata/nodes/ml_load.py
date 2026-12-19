"""Carga das bibliotecas de ML, uma vez só e por um caminho só (spec 075, RF-7511).

O scikit-learn leva de 1 a 4 segundos para carregar e os módulos dele se importam em círculo. O programa o carrega em
segundo plano ao abrir; se o fluxo executa nesse meio-tempo, outra linha de execução pega a biblioteca pela metade e a
leitura de um modelo bom falha com ``KeyError: 'sklearn.ensemble'``. Quem usa ML passa por ``ready()`` antes: o primeiro
carrega, os outros esperam.
"""

from __future__ import annotations

import threading
from importlib import import_module

MODULES = (
    "joblib",
    "sklearn.ensemble",
    "sklearn.linear_model",
    "sklearn.metrics",
    "sklearn.model_selection",
)
_lock = threading.RLock()
_loaded = False


def ready() -> None:
    """Volta com tudo carregado. Se a carga falhar, o erro sobe e a próxima chamada tenta de novo."""
    global _loaded
    if _loaded:
        return
    with _lock:
        if not _loaded:
            for module in MODULES:
                import_module(module)
            _loaded = True
