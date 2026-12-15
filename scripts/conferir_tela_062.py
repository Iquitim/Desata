"""Conferências da tela da spec 062 (datas, horas e durações), com os ajudantes e o servidor do ``conferir_tela.py``.

    uv run --with playwright python scripts/conferir_tela_062.py                 # todas
    uv run --with playwright python scripts/conferir_tela_062.py caixa_data_hora  # só algumas

Rode nas duas marcas (``PRODATA_MARCA`` com a pública e com a privada): os prints saem na pasta temporária com o
nome da marca. Conferências: caixa_data_hora (os oito cartões, a prévia, o verso), juntar_pelo_dia (Join) e
grafico_hora (o eixo agrupado por mês e a duração no gráfico e no KPI), tipos_e_grade, formato_hora e
filtro_hora (o Filter pela hora do dia).
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

import conferir_tela as base
from playwright.sync_api import Locator, Page

check = base.check
BRAND = os.environ.get("PRODATA_MARCA", "desata")

CHAMADOS = """id,texto,abre,fecha,dia,hora_txt,entrada
1,06/03/2026 17:00,2026-03-06 17:00:00,2026-03-09 09:30:00,2026-03-06,08:15,08:00
2,09/03/2026 10:00,2026-03-09 10:00:00,2026-03-09 14:30:00,2026-03-07,,22:30
3,31/12/2026 23:59,2026-12-31 23:59:00,2027-01-04 09:00:00,2026-01-31,25:00,05:59
4,xx,2026-01-31 12:00:00,2026-01-30 12:00:00,2026-02-28,7h30,12:00
"""

WEEK = [
    {"day": d, "on": d < 5, "start": "08:00", "end": "18:00", "lunch_start": "12:00", "lunch_end": "13:00"}
    for d in range(7)
]
CARDS = {
    "convert": {"column": "texto"},
    "parts": {
        "column": "abre",
        "parts": [{"part": p} for p in ("date", "weekday_name", "hour", "year_month")],
    },
    "diff": {"start": "abre", "end": "fecha", "unit": "hours"},
    "shift": {"column": "dia", "amount": 1, "shift_unit": "business_days"},
    "round": {"column": "abre", "period": "15min", "round_mode": "nearest"},
    "combine": {"date_column": "dia", "time_column": "hora_txt"},
    "bands": {"column": "entrada"},
    "business": {"start": "abre", "end": "fecha", "unit": "hours", "schedule": WEEK},
}


def _shot(pg: Page, name: str, selector: str = "#leftPanel") -> None:
    shot = Path(tempfile.gettempdir()) / f"conferir-062-{BRAND}-{name}.png"
    pg.locator(selector).screenshot(path=str(shot))
    print(f"      print: {shot}")


def _flow(pg: Page) -> None:
    pg.evaluate(base.UPLOAD, ["c062_chamados.csv", CHAMADOS])
    base.new_flow(pg)
    pg.evaluate(
        """() => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 120, { dataset: 'c062_chamados.csv', __label: 'Chamados' }).id;
        const d = A.addNode('prep.datetime', 360, 120, { recipe: 'convert', column: 'texto' }).id;
        A.connect(i, 'out', d, 'in'); window.__dt = d; }"""
    )
    base.run(pg)


def _set(pg: Page, recipe: str, extra: dict[str, object]) -> None:
    pg.evaluate(
        """([recipe, extra]) => window.__S.mutate((wf) => { const n = wf.nodes.find((k) => k.id === window.__dt);
        n.config = { steps: [{ recipe, ...extra }] }; })""",
        [recipe, extra],
    )
    base.run(pg)
    base.configure(pg, pg.evaluate("() => window.__dt"))
    pg.wait_for_timeout(500)


def caixa_data_hora(pg: Page) -> None:
    """RF-6241..6250 e RF-6262: os oito cartões com os campos de cada um, a prévia com antes e depois e o verso."""
    _flow(pg)
    for recipe, extra in CARDS.items():
        _set(pg, recipe, extra)
        status = pg.evaluate("() => window.__S.nodeResult(window.__dt)?.status")
        cards = pg.locator(".dt-cards .mr-card").count()
        active = pg.locator(".dt-cards .mr-card.active").get_attribute("data-recipe")
        check(f"{recipe}: executou, oito cartões e o escolhido aceso", status in ("executed", "cached") and cards == 8 and active == recipe,
              (status, cards, active))  # fmt: skip
        pg.locator(".explainer .x-table").first.wait_for(timeout=10000)
        tables = pg.locator(".explainer .x-table .x-title").all_inner_texts()
        lit = pg.locator(".explainer td.x-to").count()
        check(f"{recipe}: a prévia mostra antes e depois, com o resultado em destaque",
              [t.lower() for t in tables[:2]] == ["antes", "depois"] and lit > 0, (tables, lit))  # fmt: skip
        _shot(pg, recipe)
    _set(pg, "convert", CARDS["convert"])
    found = pg.locator(".dt-found").inner_text()
    facts = pg.locator(".explainer .x-chip").all_inner_texts()
    check("conversão: o formato achado e as contas", "%d/%m/%Y %H:%M" in found and any("não converteu" in f for f in facts),
          (found, facts))  # fmt: skip
    _set(pg, "parts", CARDS["parts"])
    boxes = pg.locator(".dt-part input[type=checkbox]").count()
    checked = pg.locator(".dt-part input[type=checkbox]:checked").count()
    check(
        "partes: uma caixa por parte, as escolhidas marcadas", boxes == 13 and checked == 4, (boxes, checked)
    )
    _set(pg, "bands", CARDS["bands"])
    segments = pg.locator(".dt-ruler .dt-band").count()
    check("faixas: a régua das 24 horas com as quatro faixas", segments == 4, segments)
    pg.locator(".dt-band-row .dt-clock").nth(1).fill("05:00")
    pg.wait_for_timeout(300)
    width = pg.evaluate("() => document.querySelectorAll('.dt-ruler .dt-band')[0].style.width")
    check("faixas: mudar um começo redesenha a régua sem perder o campo", width.startswith("20.8"), width)
    _shot(pg, "faixas-editor", ".dt-bands-editor")
    _set(pg, "business", CARDS["business"])
    rows = pg.locator(".dt-week-row:not(.head)").count()
    off = pg.locator(".dt-week-row.off").count()
    check("expediente: sete dias, fim de semana desligado", rows == 7 and off == 2, (rows, off))
    pg.locator(".dt-week-row:not(.head)").first.locator(".dt-clock").nth(2).fill("07:00")
    pg.wait_for_timeout(300)
    problem = pg.locator(".dt-problem:not([hidden])").first.inner_text()
    check("expediente: almoço fora do expediente avisa na hora", "dentro do expediente" in problem, problem)
    _shot(pg, "expediente-erro")
    _shot(pg, "expediente-tabela", ".dt-week")
    # O verso conta o que a caixa fez.
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.setFlipOn(true))")
    _set(pg, "diff", CARDS["diff"])
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => P.flipAll())")
    pg.wait_for_timeout(700)
    facts = pg.evaluate(
        "() => document.querySelector(`[data-id=\"${window.__dt}\"] .nb-facts`)?.textContent || ''"
    )
    check("verso: quantas linhas ficaram negativas", "1 negativa" in facts, facts)
    pg.evaluate("() => import('/static/js/perf_state.js').then((P) => { P.flipAll(); P.setFlipOn(false); })")


def juntar_pelo_dia(pg: Page) -> None:
    """RF-6233: a opção Juntar pelo dia só aparece com chaves de data, e a junção casa pelo dia."""
    pg.evaluate(base.UPLOAD, ["c062_cotacao.csv", "dia,valor\n2026-03-06,5.1\n2026-03-09,5.2\n"])
    _flow(pg)
    pg.evaluate(
        """() => { const A = window.__A; const ids = window.__S.store.workflow.nodes.map((n) => n.id);
        const c = A.addNode('io.input_data', 80, 320, { dataset: 'c062_cotacao.csv', __label: 'Cotação' }).id;
        const j = A.addNode('transform.join', 620, 200, { keys: [{ left: 'abre', right: 'dia' }] }).id;
        A.connect(ids[0], 'out', j, 'L'); A.connect(c, 'out', j, 'R'); window.__join = j; }"""
    )
    base.run(pg)
    base.configure(pg, pg.evaluate("() => window.__join"))
    shown = pg.locator(".field-toggle", has_text="Juntar pelo dia").count()
    error = pg.evaluate("() => window.__S.nodeResult(window.__join)?.error || ''")
    check("Join data e hora × data: a opção aparece e o erro diz o que fazer", shown == 1 and "Juntar pelo dia" in error,
          (shown, error))  # fmt: skip
    _shot(pg, "join-pelo-dia")
    pg.locator(".field-toggle", has_text="Juntar pelo dia").locator("label.switch").click()
    base.run(pg)
    rows = pg.evaluate("() => window.__S.nodeResult(window.__join)?.anchors?.J?.row_count")
    check("marcada, a junção casa pelo dia", rows == 2, rows)
    pg.evaluate(
        """() => window.__S.mutate((wf) => { wf.nodes.find((n) => n.id === window.__join).config.keys = [{ left: 'id', right: 'valor' }]; })"""
    )
    base.configure(pg, pg.evaluate("() => window.__join"))
    hidden = pg.locator(".field-toggle", has_text="Juntar pelo dia").count()
    check("chaves que não são de data: a opção some", hidden == 0, hidden)


def grafico_hora(pg: Page) -> None:
    """RF-6214: o eixo de data e hora agrupado por mês, a duração somada e formatada, e o KPI da duração."""
    pg.evaluate(base.UPLOAD, ["c062_tempo.csv", CHAMADOS])
    base.new_flow(pg)
    pg.evaluate(
        """() => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 120, { dataset: 'c062_tempo.csv', __label: 'Chamados' }).id;
        const d = A.addNode('prep.datetime', 340, 120, { recipe: 'diff', start: 'abre', end: 'fecha', unit: 'duration', target: 'tempo' }).id;
        const c = A.addNode('bi.chart', 600, 60, { title: 'Tempo por mês', chart_type: 'bar', x_column: 'abre', x_period: 'month',
          y_column: 'tempo', agg: 'sum', sort: 'label' }).id;
        const k = A.addNode('bi.kpi_card', 600, 220, { title: 'Tempo total', column: 'tempo', metric: 'sum' }).id;
        A.connect(i, 'out', d, 'in'); A.connect(d, 'out', c, 'in'); A.connect(d, 'out', k, 'in');
        window.__chart = c; window.__kpi = k; }"""
    )
    base.run(pg)
    w = pg.evaluate("() => window.__S.nodeResult(window.__chart)?.extra?.bi_widget")
    labels = [s["label"] for s in (w or {}).get("series", [])]
    check(
        "o gráfico agrupa por mês, na ordem do tempo", labels == ["jan/2026", "mar/2026", "dez/2026"], labels
    )
    check(
        "a duração vai somada em segundos, com o formato de duração",
        (w or {}).get("value_kind") == "duration",
        w,
    )
    base.configure(pg, pg.evaluate("() => window.__chart"))
    shown = pg.locator(".field-label", has_text="Agrupar o tempo por").count()
    check("com a coluna de data e hora no eixo, aparece o agrupamento", shown == 1, shown)
    _shot(pg, "grafico-campos")
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.locator(".chart-body .x-tick").first.wait_for(timeout=20000)
    ticks = pg.evaluate(
        "() => [...document.querySelectorAll('.chart-body .x-tick')].map((e) => e.textContent)"
    )
    y_ticks = pg.evaluate(
        "() => [...document.querySelectorAll('.chart-body .y-tick')].map((e) => e.textContent)"
    )
    check(
        "o eixo Y da duração anda em horas", bool(y_ticks) and all(y.endswith(" h") for y in y_ticks), y_ticks
    )
    check(
        "o eixo do dashboard mostra os meses, sem o texto técnico",
        "mar/2026" in ticks and not any("2026-" in x for x in ticks),
        ticks,
    )
    kpi = pg.locator(".kpi-value").first.inner_text()
    # jan: -24:00:00; mar: 64:30:00 + 4:30:00; dez: 81:01:00 → 126:01:00
    check("o indicador mostra a duração total como duração", kpi.replace(" ", "") == "126:01:00", kpi)
    before = pg.evaluate("() => (window.__S.store.workflow.dashboard?.filters || []).length")
    marks = pg.locator(".chart-body [data-cat]")
    if marks.count():
        marks.first.click()
        pg.wait_for_timeout(300)
    after = pg.evaluate("() => (window.__S.store.workflow.dashboard?.filters || []).length")
    check("clicar num mês não cria um filtro que esvaziaria a página", before == after, (before, after))
    pg.wait_for_timeout(800)  # o fim da troca de tela
    _shot(pg, "grafico-dashboard", "#dashboard")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    base.configure(pg, pg.evaluate("() => window.__chart"))
    pg.locator(".field", has_text="Categoria (eixo X)").locator("select").select_option("id")
    pg.wait_for_timeout(300)
    hidden = pg.locator(".field-label", has_text="Agrupar o tempo por").count()
    check("com uma coluna que não é de tempo, o agrupamento some", hidden == 0, hidden)


def _tempo_flow(pg: Page, dataset: str) -> None:
    """Chamados → DateTime (tempo entre abre e fecha, em duração): data e hora, hora e duração na mesma tabela."""
    pg.evaluate(base.UPLOAD, [dataset, CHAMADOS])
    base.new_flow(pg)
    pg.evaluate(
        """(dataset) => { const A = window.__A;
        const i = A.addNode('io.input_data', 80, 120, { dataset, __label: 'Chamados' }).id;
        const d = A.addNode('prep.datetime', 340, 120, { recipe: 'diff', start: 'abre', end: 'fecha', unit: 'duration', target: 'tempo' }).id;
        A.connect(i, 'out', d, 'in'); window.__in = i; window.__dt = d; }""",
        dataset,
    )
    base.run(pg)
    pg.evaluate("() => { window.__S.select(window.__dt); window.__S.inspect(window.__dt); }")
    pg.locator("#results .tabs .tab[data-tab=data]").click()
    pg.locator("#results .data-table tbody tr").first.wait_for(timeout=15000)


def _first_row(pg: Page) -> dict[str, str]:
    names = pg.locator("#results .data-table th .th-name").all_inner_texts()
    cells = pg.locator("#results .data-table tbody tr").first.locator("td:not(.rownum)").all_inner_texts()
    return dict(zip(names, cells, strict=False))


def _header(pg: Page, column: str) -> Locator:
    return pg.locator(
        "#results .data-table th", has=pg.locator(".th-name", has_text=re.compile(f"^{column}$"))
    )


def tipos_e_grade(pg: Page) -> None:
    """RF-6211 e RF-6262: os rótulos dos tipos e a grade com data e hora, hora e duração no jeito brasileiro."""
    _tempo_flow(pg, "c062_grade.csv")
    kinds = {c: _header(pg, c).locator(".th-type").inner_text() for c in ("abre", "entrada", "tempo")}
    check(
        "os tipos no cabeçalho: data/hora, hora e duração",
        kinds == {"abre": "data/hora", "entrada": "hora", "tempo": "duração"},
        kinds,
    )
    tip = _header(pg, "tempo").locator(".th-type").get_attribute("title") or ""
    check("a dica do tipo diz por extenso", "quanto tempo levou" in tip, tip)
    row = _first_row(pg)
    shown = (row.get("abre"), row.get("entrada"), row.get("tempo"))
    check(
        "a grade mostra 06/03/2026 17:00, 08:00 e 64:30:00",
        shown == ("06/03/2026 17:00", "08:00", "64:30:00"),
        shown,
    )
    names = pg.locator("#results .data-table th .th-name").all_inner_texts()
    cell = (
        pg.locator("#results .data-table tbody tr").first.locator("td:not(.rownum)").nth(names.index("tempo"))
    )
    words = cell.get_attribute("title") or ""
    check("a dica da duração vai por extenso", "2 dias, 16 h 30 min" in words, words)
    _shot(pg, "grade", "#results")


def _format_dialog(pg: Page, column: str) -> Locator:
    _header(pg, column).click(button="right")
    pg.locator(".menu .menu-item", has_text="Formato de exibição").click()
    dlg = pg.locator("dialog[open]", has=pg.locator(".cf-dialog"))
    dlg.wait_for(timeout=5000)
    return dlg


def formato_hora(pg: Page) -> None:
    """RF-6212: os formatos de coluna de hora e de duração, com a prévia e o selo no cabeçalho."""
    _tempo_flow(pg, "c062_formato.csv")
    dlg = _format_dialog(pg, "tempo")
    suggested = dlg.locator(".cf-kind.on").get_attribute("data-kind")
    check("coluna de duração: o diálogo já sugere Duração", suggested == "duration", suggested)
    dlg.locator("select[aria-label='Formato da duração']").select_option("minutes")
    preview = dlg.locator(".cf-table").inner_text()
    check("prévia em minutos", "3.870 min" in preview, preview)
    _shot(pg, "formato-duracao", "dialog[open]")
    dlg.locator(".dialog-footer button", has_text="Aplicar").click()
    dlg = _format_dialog(pg, "entrada")
    check(
        "coluna de hora: o diálogo já sugere Hora",
        dlg.locator(".cf-kind.on").get_attribute("data-kind") == "time",
    )
    dlg.locator("select[aria-label='Formato da hora']").select_option("ampm")
    dlg.locator(".dialog-footer button", has_text="Aplicar").click()
    pg.wait_for_timeout(300)
    row = _first_row(pg)
    badges = sorted(pg.locator("#results .th-fmt").all_inner_texts())
    check("a grade usa os formatos, com os selos min e AM/PM", (row.get("tempo"), row.get("entrada")) == ("3.870 min", "8:00 AM")
          and badges == ["AM/PM", "min"], (row, badges))  # fmt: skip


def filtro_hora(pg: Page) -> None:
    """RF-6231, RF-6232 e RF-6262: o Filter com hora mostra só os operadores da hora e passa a meia-noite."""
    _tempo_flow(pg, "c062_filtro.csv")
    fid = pg.evaluate(
        """() => { const A = window.__A; const f = A.addNode('prep.filter', 600, 120, {}).id;
        A.connect(window.__dt, 'out', f, 'in'); window.__filter = f; return f; }"""
    )
    base.run(pg)
    base.configure(pg, fid)

    def field(label: str) -> Locator:
        return pg.locator(
            "#leftPanel .field", has=pg.locator(".field-label", has_text=re.compile(f"^{label}$"))
        )

    field("Coluna").locator("select").select_option("entrada")
    pg.wait_for_timeout(300)
    ops = field("Operador").locator("select option").all_inner_texts()
    check("coluna de hora: o operador da hora do dia aparece e o 'contém' some",
          "pela hora do dia (entre)" in ops and not any("contém" in o for o in ops), ops)  # fmt: skip
    field("Operador").locator("select").select_option("time_between")
    pg.wait_for_timeout(300)
    field("Valor").locator("input[type=time]").fill("22:00")
    field("Até").locator("input[type=time]").fill("06:00")
    field("Até").locator("input[type=time]").dispatch_event("change")
    pg.wait_for_timeout(300)
    help_text = field("Até").inner_text()
    check("o campo Até explica que passa a meia-noite", "passa a meia-noite" in help_text, help_text)
    _shot(pg, "filtro-hora")
    base.run(pg)
    kept = pg.evaluate("() => window.__S.nodeResult(window.__filter)?.anchors?.T?.row_count")
    check("das 22:00 às 06:00: 22:30 e 05:59 ficam", kept == 2, kept)


CHECKS_062 = {
    "tipos_e_grade": tipos_e_grade,
    "formato_hora": formato_hora,
    "filtro_hora": filtro_hora,
    "caixa_data_hora": caixa_data_hora,
    "juntar_pelo_dia": juntar_pelo_dia,
    "grafico_hora": grafico_hora,
}


def main() -> int:
    chosen = sys.argv[1:] or list(CHECKS_062)
    base.CHECKS.clear()
    base.CHECKS.update(CHECKS_062)
    sys.argv = [sys.argv[0], *chosen]
    return base.main()


if __name__ == "__main__":
    sys.exit(main())
