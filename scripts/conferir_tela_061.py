"""Conferências da tela da spec 061, com os ajudantes e o servidor do ``conferir_tela.py``.

uv run --with playwright python scripts/conferir_tela_061.py            # todas
uv run --with playwright python scripts/conferir_tela_061.py memoria    # só algumas
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Page

check = base.check


def _shots(pg: Page, name: str, target: str | None = None) -> None:
    for theme in ("light", "dark"):
        pg.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        pg.wait_for_timeout(250)
        shot = Path(tempfile.gettempdir()) / f"conferir-{name}-{theme}.png"
        if target:
            pg.locator(target).first.screenshot(path=str(shot))
        else:
            pg.screenshot(path=str(shot))
        print(f"      print: {shot}")
    pg.evaluate("() => document.documentElement.removeAttribute('data-theme')")


def _flow_with_rows(pg: Page, label: str, rows: int) -> str:
    wf = base.new_flow(pg)
    pg.evaluate(
        """([label, n]) => { const A = window.__A;
        A.addNode('io.text_input', 80, 80, { table: { columns: ['a', 'b'],
          rows: Array.from({ length: n }, (_, i) => [String(i), 'linha ' + i]) }, __label: label }); }""",
        [label, rows],
    )
    base.run(pg)
    return wf


def _open_panel(pg: Page) -> None:
    pg.evaluate("() => import('/static/js/perf_panel.js').then((P) => P.openPanel())")
    pg.locator(".pp-window").wait_for(timeout=5000)
    pg.locator(".pp-tab", has_text="Agora").click()
    pg.locator(".pp-mem-flow").first.wait_for(timeout=10000)


def memoria(pg: Page) -> None:
    """RF-6121..6123: as origens (este fluxo, outra aba), os nomes das caixas e o título da última execução."""
    first = _flow_with_rows(pg, "Clientes antigos", 4000)
    second = _flow_with_rows(pg, "Metas novas", 50)
    _open_panel(pg)
    origins = pg.evaluate(
        "() => Object.fromEntries([...document.querySelectorAll('.pp-mem-flow')].map((d) => [d.dataset.workflow, d.dataset.origin]))"
    )
    check(
        "a aba ativa é Este fluxo; a outra aba aparece como Aberto em outra aba",
        origins.get(second) == "here" and origins.get(first) == "tab",
        origins,
    )
    other = pg.locator(f'.pp-mem-flow[data-workflow="{first}"]')
    other.locator("summary").click()
    names = other.locator(".pp-mem-nodes .pp-link").all_inner_texts()
    check("o nome da caixa de outra aba é achado", "Clientes antigos" in names, names)
    pg.locator(".pp-mem").scroll_into_view_if_needed()
    _shots(pg, "061-memoria", ".pp-window")
    other.locator(".pp-mem-nodes .pp-link", has_text="Clientes antigos").click()
    pg.wait_for_timeout(600)
    now = pg.evaluate("() => window.__S.store.workflow.id")
    check("clicar na caixa de outra aba troca para a aba", now == first, now)


def limpar(pg: Page) -> None:
    """RF-6131..6134: a confirmação (o que não muda, o aviso de Continuar de onde parou) e o Limpar de verdade."""
    _flow_with_rows(pg, "Para limpar", 3000)
    pg.evaluate(
        """() => { const ex = window.__S.store.execution; const ids = Object.keys(ex.node_results);
        ex.node_results[ids[0]].extra = { ...(ex.node_results[ids[0]].extra || {}), stopped: true };
        ex.node_results['fantasma'] = { status: 'executed' }; }"""
    )  # parou no meio: tem Continuar de onde parou
    _open_panel(pg)
    pg.locator(".pp-window .pp-clear").click()
    dialog = pg.locator(".dialog", has_text="Limpar a memória?")
    dialog.wait_for(timeout=5000)
    text = dialog.inner_text()
    check(
        "a confirmação diz o que não muda (versões, recuperação, histórico, agendadas)",
        all(w in text for w in ("versões anteriores", "recuperação", "histórico", "execuções agendadas")),
        text,
    )
    check("o aviso de Continuar de onde parou aparece", dialog.locator(".pp-clear-resume").count() == 1, text)
    _shots(pg, "061-limpar", ".dialog")
    dialog.locator("button", has_text="Limpar").last.click()
    pg.locator(".toast", has_text="Liberados").wait_for(timeout=10000)
    pg.wait_for_timeout(400)
    left = pg.evaluate(
        "() => fetch('/api/performance/breakdown').then((r) => r.json()).then((d) => d.fluxos.length)"
    )
    check("depois de limpar não sobra resultado", left == 0, left)
    check(
        "a aba mostra as caixas como não executadas", pg.evaluate("() => window.__S.store.execution === null")
    )


def resumo(pg: Page) -> None:
    """RF-6141..6143: pôr pelo painel, as cores, tirar pelo ×, pôr pelo menu Exibir."""
    _open_panel(pg)
    pg.locator('.pp-window button[aria-label*="barra de status"], .pp-window .pp-to-status').first.click()
    summary = pg.locator("#statusbar .ps-sum")
    summary.locator(".ps-main", has_text="RAM").wait_for(timeout=5000)
    check(
        "o resumo aparece na barra de status com a RAM e os resultados", "Resultados" in summary.inner_text()
    )
    _shots(pg, "061-resumo", "#statusbar")
    tones = pg.evaluate(
        """() => import('/static/js/perf_status.js').then((S) => [
          S.toneOf({ memoria_computador: 100, memoria_livre: 50, resultados_ram: 10, limite_resultados: 100 }).tone,
          S.toneOf({ memoria_computador: 100, memoria_livre: 8, resultados_ram: 10, limite_resultados: 100 }).tone,
          S.toneOf({ memoria_computador: 100, memoria_livre: 50, resultados_ram: 90, limite_resultados: 100 }).tone,
          S.toneOf({ memoria_computador: 100, memoria_livre: 4, resultados_ram: 90, limite_resultados: 100 }).tone])"""
    )
    check(
        "as cores: normal, âmbar (<10%), âmbar (>80% do limite), vermelho (<5%)",
        tones == ["", "warn", "warn", "danger"],
        tones,
    )
    summary.locator(".ps-close").click()
    check("o × tira o resumo", summary.is_hidden())
    pg.locator(".top-menu", has_text="Exibir").click()
    pg.locator(".menu .menu-item", has_text="Resumo do desempenho na barra de status").click()
    check("o menu Exibir põe de volta", summary.is_visible())
    pg.reload()
    pg.locator("#statusbar .ps-sum .ps-main").wait_for(timeout=10000)
    check("a escolha fica guardada", pg.locator("#statusbar .ps-sum").is_visible())


CHECKS_061 = {"memoria": memoria, "limpar": limpar, "resumo": resumo}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_061)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_061)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
