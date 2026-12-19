"""Captura da spec 075 (a janela de atualização do programa), para o guia.

``atualizar``: a versão nova e o que mudou. O GitHub é simulado na página (nada sai para a rede), com a 1.0.2 vista por
quem está na 1.0.1. Na marca sem atualização, não há o que capturar.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Shot = Callable[..., None]
NOTAS = """**Atualizar pelo próprio programa, marcar fontes com o mouse e o modelo guardado logo na abertura.**

### Atualizar pelo próprio programa
- Botão **Buscar atualização** no alto da tela.
- O que mudou aparece em cartões, como estes.
- O arquivo é conferido antes de instalar.

### Escolher a fonte
- As caixinhas marcam com o mouse.
- Arrastar soma às que já estavam marcadas.

### Modelos de previsão
- O modelo guardado é usado logo na abertura.
"""


def part_075b(pg: Any, shot: Shot) -> None:
    button = pg.locator("#topActions .top-update")
    if pg.evaluate("() => document.documentElement.dataset.marcaAtualiza") != "sim":
        return
    info = {"instalada": "1.0.1", "nova": "1.0.2", "tipo": "instalado", "tamanho": 376_000_000, "pode_instalar": True,
            "pagina": "https://github.com/", "versoes": [{"versao": "1.0.2", "data": "2026-12-19T12:00:00Z", "notas": NOTAS, "pagina": "https://github.com/"}],
            "download": {"etapa": "parado", "recebido": 0, "total": 0, "versao": None, "erro": ""}}  # fmt: skip
    pg.route("**/api/atualizacao/**", lambda route: route.fulfill(json=info))
    button.click()
    dialog = pg.locator("dialog[open].up-dialog")
    dialog.locator(".up-head.new").wait_for(timeout=10000)
    pg.wait_for_timeout(400)
    shot(dialog, "atualizar")
    pg.keyboard.press("Escape")
    pg.unroute("**/api/atualizacao/**")
