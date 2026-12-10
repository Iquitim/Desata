"""Importar este pacote registra todas as ferramentas em ``REGISTRY``."""

from prodata.nodes import (  # noqa: F401  (registro por efeito de import)
    bi,
    bi_sql,
    control,
    datetime_sql,
    datetime_tool,
    flow,
    fuzzy,
    io,
    io_sql,
    join_multi,
    loop,
    ml,
    prep,
    prep_multirow,
    prep_multirow_sql,
    prep_sql,
    public_data,
    python_box,
    quality,
    quality_sql,
    reshape,
    sources,
    temporal,
    textual,
    transform,
    window,
)

# As versões em partes (spec 053) vêm por último: completam ferramentas já registradas, sem mudar a ordem do catálogo.
import prodata.nodes.lazy_rows  # isort: skip
import prodata.nodes.lazy_tables  # isort: skip
import prodata.nodes.lazy_io  # noqa: F401  # isort: skip
from prodata.nodes.base import (
    CATEGORIES,
    REGISTRY,
    NodeContext,
    NodeOutput,
    Port,
    ToolSpec,
    catalog,
    formats_for,
)


def _after(moved: str, anchor: str) -> None:
    """Põe uma ferramenta logo depois de outra no catálogo (a ordem da paleta é a do registro)."""
    items = [(k, v) for k, v in REGISTRY.items() if k != moved]
    at = next(i for i, (k, _) in enumerate(items) if k == anchor) + 1
    items.insert(at, (moved, REGISTRY[moved]))
    REGISTRY.clear()
    REGISTRY.update(items)


_after("transform.join_multi", "transform.join")  # spec 060: o Multiple Join ao lado do Join
_after("prep.multirow", "prep.formula")  # spec 063: a Multi-Row num módulo próprio, no mesmo lugar
_after("prep.datetime", "prep.multirow")  # spec 062: a caixa Data e hora perto das fórmulas

__all__ = [
    "CATEGORIES",
    "REGISTRY",
    "NodeContext",
    "NodeOutput",
    "Port",
    "ToolSpec",
    "catalog",
    "formats_for",
]
