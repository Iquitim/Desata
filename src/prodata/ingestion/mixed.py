"""Colunas com valores de outro tipo depois das primeiras linhas (spec 058, RF-5801..5803).

O leitor decide os tipos pelas primeiras linhas. Uma coluna de CNPJs só com números e, mais abaixo, um CNPJ com
letras (ou um "N/A" numa coluna de valores) faria a leitura falhar ou, pior, viraria vazio em silêncio. A regra,
igual no modo memória e no grande volume: a coluna fica como texto, e a leitura diz qual e dá um exemplo.
"""

from __future__ import annotations

import re
from typing import Any

import polars as pl

INTEGER = r"^-?\d+$"  # depois de tirar os espaços das pontas
_PARSE_ERROR = re.compile(r"could not parse `(.*?)` as dtype `[^`]+` at column '([^']+)'", re.DOTALL)


def parse_error(exc: Exception) -> tuple[str, str] | None:
    """A coluna e o valor que o leitor do Polars não conseguiu converter, ou ``None`` se o erro é outro."""
    found = _PARSE_ERROR.search(str(exc))
    return (found.group(2), found.group(1)) if found else None


def retry_as_text(error: Exception, schema: dict[str, Any], mixed: dict[str, str]) -> bool:
    """Se o erro é de uma coluna com valor de outro tipo, ela passa a texto (em ``schema``) e o exemplo vai para
    ``mixed``: devolve ``True`` para a leitura tentar de novo. Senão, ``False`` (o erro sobe como está)."""
    found = parse_error(error)
    if found is None or found[0] not in schema or schema[found[0]] == pl.String:
        return False
    schema[found[0]] = pl.String
    mixed.setdefault(found[0], found[1][:60])
    return True


def note(mixed: dict[str, str]) -> str:
    """A nota da leitura: as colunas lidas como texto por isso, cada uma com um exemplo."""
    parts = ", ".join(f"{name} (ex.: {example})" for name, example in mixed.items())
    return f"Lida(s) como texto porque têm valores de outro tipo depois das primeiras linhas: {parts}."
