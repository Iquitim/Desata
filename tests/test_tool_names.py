"""Todo nome de caixa escrito no código existe (o Corrigir da limpeza e a busca de ferramentas apontavam para nomes
que não existem, e a tela não fazia nada, sem aviso)."""

from __future__ import annotations

import re
from pathlib import Path

from prodata.nodes import REGISTRY

ROOT = Path(__file__).resolve().parents[1]
PLACES = ["src/prodata", "scripts", "docs/guia/imagens"]


def unknown_tool_names() -> dict[str, list[str]]:
    categories = sorted({t.split(".")[0] for t in REGISTRY})
    names = "|".join(categories)
    pattern = re.compile(r"""['"`]((?:""" + names + r""")\.[a-z0-9_]+)['"`]""")
    found: dict[str, list[str]] = {}
    for place in PLACES:
        for path in (ROOT / place).rglob("*"):
            if path.suffix not in {".py", ".js", ".json", ".html"} or "__pycache__" in path.parts:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                for match in pattern.finditer(line):
                    if match.group(1) not in REGISTRY:
                        found.setdefault(match.group(1), []).append(f"{path.relative_to(ROOT)}:{number}")
    return found


def test_every_tool_name_in_the_code_exists() -> None:
    assert unknown_tool_names() == {}
