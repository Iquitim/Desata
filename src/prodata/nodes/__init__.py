"""Importar este pacote registra todas as ferramentas em ``REGISTRY``."""

from prodata.nodes import (  # noqa: F401  (registro por efeito de import)
    bi,
    control,
    flow,
    fuzzy,
    io,
    io_sql,
    loop,
    ml,
    prep,
    prep_sql,
    public_data,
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
