"""Metadados de formulário anexados aos campos Pydantic (lidos por ``describe_fields``)."""

from __future__ import annotations

from typing import Any


def ui(
    *,
    widget: str | None = None,
    group: str | None = None,
    show_if: dict[str, list[Any]] | None = None,
    port: str | None = None,
    placeholder: str | None = None,
    labels: dict[str, str] | None = None,
    step: float | None = None,
    source: str | None = None,
    max_items: int | None = None,
    multirow: bool = False,
    chain: bool = False,
    options_by_type: dict[str, list[str]] | None = None,
    show_if_types: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Metadados de UI de um campo.

    - ``widget``: força o tipo de controle (``column``, ``columns``, ``expression``, ``sql``...).
    - ``group``: seção do formulário; campos sem grupo aparecem primeiro.
    - ``show_if``: ``{"campo": [valores]}``; ``$format`` refere-se ao formato do arquivo.
    - ``port``: para widgets de coluna, de qual porta de entrada vêm as opções.
    - ``labels``: rótulos legíveis para opções de ``Literal``.
    - ``source``: campo com o nome da coluna cujos valores o widget lista (``column_values``).
    - ``max_items``: quantos itens podem ser escolhidos no máximo.
    - ``multirow``: a expressão aceita ``[Row-1:coluna]``.
    - ``chain``: lista de fórmulas em que cada uma enxerga as colunas criadas pelas de cima (spec 063).
    - ``options_by_type``: opções que valem para cada tipo da coluna indicada em ``source``.
    - ``show_if_types``: ``{"campo": [tipos]}``; aparece só se as colunas escolhidas nesses campos têm esses tipos.
    """
    meta = {
        "widget": widget,
        "group": group,
        "show_if": show_if,
        "port": port,
        "placeholder": placeholder,
        "labels": labels,
        "step": step,
        "source": source,
        "multirow": multirow or None,
        "chain": chain or None,
        "options_by_type": options_by_type,
        "show_if_types": show_if_types,
        "max_items": max_items,
    }
    return {k: v for k, v in meta.items() if v is not None}
