"""Conferências da tela da spec 075 (marcar fontes com o mouse e a atualização do programa).

    uv run --with playwright python scripts/conferir_tela_075.py               # todas
    uv run --with playwright python scripts/conferir_tela_075.py marcar        # só uma

marcar: em Escolher a fonte, as caixinhas marcam e mostram o estado certo, arrastar soma sem mudar a altura da lista e
soltar fora não deixa o arrasto preso; atualizar: o botão só existe na marca com repositório, a janela mostra as
mudanças em cartões, baixa, oferece instalar e explica os erros (o GitHub é simulado na página: nada sai para a rede);
manual: a seção Atualizar o programa só aparece na marca com repositório.
Rode nas duas marcas (``PRODATA_MARCA``).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import conferir_tela as base
import conferir_tela_060 as fontes
from playwright.sync_api import Page, Route

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")
DIALOG = "dialog[open].up-dialog"
NOTAS = """## Programa 1.0.3

**Marcar fontes com o mouse e a atualização pelo próprio programa.**

### Consultas de banco
- **Limites** por conexão, com `tempo` e linhas.
- Veja a [página](https://github.com/) do projeto.

### Guia
Os prints foram refeitos. <img src=x onerror="window.__invadiu=1">

### Arquivos
- `Programa-1.0.3-setup.exe`
"""


def _shot(pg: Page, name: str, selector: str) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-075-{BRAND}-{name}-{theme}.png"
        pg.locator(selector).first.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def marcar(pg: Page) -> None:
    """RF-7501 a RF-7505, com o mouse de verdade."""
    fontes._fontes(pg)
    base.new_flow(pg)
    node = pg.evaluate("() => window.__A.addNode('io.input_data', 80, 120, {}).id")
    dialog = fontes._open_picker(pg, node)
    names = ["mf_clientes.csv", "mf_metas.csv", "mf_vendas.csv"]
    box = lambda n: dialog.locator(f'.sp-item[data-value="{n}"] .sp-check')  # noqa: E731
    marked = lambda: pg.evaluate(  # noqa: E731
        "() => [...document.querySelectorAll('dialog[open] .sp-item')].filter(e => e.classList.contains('marked')).map(e => e.dataset.value).sort()"
    )
    height = lambda: dialog.locator(".sp-list").bounding_box()["height"]  # type: ignore[index]  # noqa: E731
    before = height()
    check("a caixinha aparece sem passar o mouse", box(names[0]).evaluate("e => getComputedStyle(e).opacity") == "1")  # fmt: skip
    for n in names:
        b = box(n).bounding_box()
        assert b
        pg.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    check("clicar nas caixinhas marca as três", marked() == names, marked())
    check("e as três aparecem marcadas", all(box(n).is_checked() for n in names))
    check("marcar não muda a altura da lista", height() == before, (before, height()))
    _shot(pg, "marcar", "dialog[open]")
    for n in names[1:]:
        box(n).click()
    check("clicar de novo desmarca, e a caixinha fica vazia", marked() == names[:1] and not box(names[1]).is_checked(), marked())  # fmt: skip

    row = lambda n: dialog.locator(f'.sp-item[data-value="{n}"]').bounding_box()  # noqa: E731
    order = sorted(names, key=lambda n: row(n)["y"])  # type: ignore[index]
    box(names[0]).click()  # nada marcado
    box(order[0]).click()
    a, z = row(order[1]), row(order[2])
    assert a and z
    pg.mouse.move(a["x"] + 200, a["y"] + 4)
    pg.mouse.down()
    pg.mouse.move(z["x"] + 260, z["y"] + z["height"] / 2, steps=12)
    check("arrastar soma às marcadas", marked() == names, marked())
    check("arrastar não seleciona texto", pg.evaluate("() => String(getSelection())") == "")
    check("nem muda a altura da lista", height() == before, (before, height()))
    pg.mouse.move(a["x"] + 260, a["y"] + a["height"] / 2, steps=8)
    check("encolher o retângulo tira só o do arrasto", marked() == sorted(order[:2]), marked())
    pg.mouse.up()
    pg.mouse.move(z["x"] + 260, z["y"] + z["height"] / 2, steps=5)
    check("soltar termina o arrasto", marked() == sorted(order[:2]) and dialog.locator(".lasso").count() == 0, marked())  # fmt: skip
    pg.evaluate(
        """() => { const l = document.querySelector('dialog[open] .sp-list'); const r = l.getBoundingClientRect();
        const ev = (t, x, y, buttons) => l.dispatchEvent(new PointerEvent(t, { bubbles: true, pointerId: 7, button: 0, buttons, clientX: r.left + x, clientY: r.top + y }));
        ev('pointerdown', 60, 10, 1); ev('pointermove', 200, 200, 0); }"""
    )
    check("soltar fora da janela não deixa o arrasto preso", marked() == sorted(order[:2]) and dialog.locator(".lasso").count() == 0, marked())  # fmt: skip
    dialog.get_by_role("button", name="Lista ou ícones").click()
    pg.wait_for_timeout(300)
    box(order[2]).click()
    check("nos ícones, a caixinha também marca", marked() == names and box(order[2]).is_checked(), marked())
    _shot(pg, "marcar-icones", "dialog[open]")


def _info(**extra: Any) -> dict[str, Any]:
    versions = [
        {"versao": v, "data": "2027-01-10T12:00:00Z", "notas": NOTAS.replace("1.0.3", v), "pagina": "https://github.com/"}
        for v in ("1.0.3", "1.0.2")
    ]  # fmt: skip
    return {"instalada": "1.0.1", "nova": "1.0.3", "tipo": "instalado", "tamanho": 375861910, "pode_instalar": True,
            "pagina": "https://github.com/", "versoes": versions, "download": {"etapa": "parado", "recebido": 0, "total": 0, "versao": None, "erro": ""}, **extra}  # fmt: skip


def atualizar(pg: Page) -> None:
    """RF-7521 a RF-7527 e RF-7529."""
    state: dict[str, Any] = {"info": _info(), "calls": [], "step": 0, "end": "pronto"}

    def github(route: Route) -> None:
        method, name = route.request.method, route.request.url.rsplit("/", 1)[-1]
        state["calls"].append((method, name, route.request.post_data))
        if name == "buscar":
            if state["info"] is None:
                route.fulfill(status=400, json={"detail": "Não foi possível conectar com o GitHub. Confira a internet."})  # fmt: skip
            else:
                route.fulfill(json=state["info"])
        elif name == "download":
            state["step"] += 1
            stage = "baixando" if state["step"] < 5 else state["end"]
            route.fulfill(json={"etapa": stage, "recebido": 90_000_000 * min(state["step"], 4), "total": 375861910, "versao": "1.0.3", "erro": "O arquivo baixado não confere com o publicado." if stage == "erro" else ""})  # fmt: skip
        else:
            route.fulfill(json={"ok": True})

    pg.route("**/api/atualizacao/**", github)
    button = pg.locator("#topActions .top-update")
    if pg.evaluate("() => document.documentElement.dataset.marcaAtualiza") != "sim":
        check("marca sem repositório: sem botão", button.count() == 0)
        pg.get_by_role("button", name="Arquivo").first.click()
        check("sem item no menu Arquivo", "atualização" not in pg.locator(".menu").first.inner_text().lower())
        pg.keyboard.press("Escape")
        codes = pg.evaluate("() => fetch('/api/marca').then((r) => r.json()).then((m) => m.atualiza)")
        check("o servidor não declara atualização", codes == "", codes)
        return
    check("o botão está no topo", button.is_visible())
    check("sem clicar, nada é consultado", not state["calls"], state["calls"])
    button.click()
    dialog = pg.locator(DIALOG)
    dialog.locator(".up-head.new").wait_for(timeout=5000)
    text = dialog.inner_text()
    check("de uma versão para a outra", "1.0.1" in text and "1.0.3" in text)
    check("as mudanças das duas versões que faltam", dialog.locator(".up-version").count() == 2)
    first = dialog.locator(".up-version").first
    check("em cartões por assunto, sem a lista de arquivos", first.locator(".up-card h4").all_inner_texts() == ["Consultas de banco", "Guia"], first.locator(".up-card h4").all_inner_texts())  # fmt: skip
    check("as notas não entram como HTML", pg.evaluate("() => !window.__invadiu") and dialog.locator(".up-card img").count() == 0)  # fmt: skip
    _shot(pg, "nova", DIALOG)
    dialog.get_by_role("button", name="Atualizar agora").click()
    dialog.locator(".up-progress").wait_for(timeout=5000)
    pg.wait_for_timeout(500)
    _shot(pg, "baixando", DIALOG)
    install = dialog.get_by_role("button", name="Instalar e reabrir")
    install.wait_for(timeout=10000)
    _shot(pg, "pronta", DIALOG)
    pg.evaluate(
        "() => { window.prodataConfirmClose = async () => false; }"
    )  # Cancelar na pergunta dos não salvos
    install.click()
    pg.wait_for_timeout(500)
    sent = [json.loads(c[2])["instalar"] for c in state["calls"] if c[1] == "instalar"]
    check("cancelar ao fechar desmarca a instalação", sent == [True, False], sent)

    state.update(step=0, end="erro")
    button.click()
    dialog.get_by_role("button", name="Atualizar agora").click()
    dialog.locator(".up-error").wait_for(timeout=10000)
    check("download que não confere: motivo e Tentar de novo", "não confere" in dialog.inner_text() and dialog.get_by_role("button", name="Tentar de novo").is_visible())  # fmt: skip
    pg.keyboard.press("Escape")

    state["info"] = _info(tipo="portatil", pode_instalar=False)
    button.click()
    dialog.locator(".up-why").wait_for(timeout=5000)
    check("portátil: explica e aponta a página", "portátil" in dialog.inner_text() and dialog.get_by_role("button", name="Atualizar agora").count() == 0)  # fmt: skip
    pg.keyboard.press("Escape")

    state["info"] = _info(nova=None, pode_instalar=False, versoes=_info()["versoes"][:1])
    button.click()
    dialog.locator(".up-head.ok").wait_for(timeout=5000)
    check("em dia", "está em dia" in dialog.inner_text())
    _shot(pg, "em-dia", DIALOG)
    pg.keyboard.press("Escape")

    state["info"] = None
    button.click()
    dialog.locator(".up-fail").wait_for(timeout=5000)
    check("sem internet: o motivo e Tentar de novo", "Confira a internet" in dialog.inner_text())
    state["info"] = _info()
    dialog.get_by_role("button", name="Tentar de novo").click()
    dialog.locator(".up-head.new").wait_for(timeout=5000)
    check("tentar de novo busca outra vez", True)


def manual(pg: Page) -> None:
    """O Manual só fala da atualização na marca que tem de onde se atualizar, na busca e no capítulo."""
    has = pg.evaluate("() => document.documentElement.dataset.marcaAtualiza") == "sim"
    pg.locator("#topActions button[title^='Manual']").click()
    pg.wait_for_selector(".manual:not([hidden])")
    pg.locator(".manual-find").fill("Atualizar o programa")
    pg.wait_for_timeout(500)
    hits = pg.locator(".manual-hit b").all_inner_texts()
    check("a busca do Manual segue a marca", ("Atualizar o programa" in hits) == has, hits)
    pg.locator(".manual-find").fill("Primeira execução")
    pg.wait_for_timeout(500)
    pg.locator(".manual-hit").first.click()
    pg.wait_for_timeout(800)
    text = pg.locator(".manual-text").inner_text()
    check("o capítulo abriu", "Duas formas de usar" in text)
    check("o capítulo segue a marca", ("Buscar atualização" in text) == has)
    check("com a figura só onde ela existe", pg.locator('.manual-text img[data-img="atualizar.png"]').count() == int(has))  # fmt: skip


CHECKS_075 = {"marcar": marcar, "atualizar": atualizar, "manual": manual}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_075)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_075)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
