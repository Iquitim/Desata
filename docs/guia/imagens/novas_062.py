"""Capturas da spec 062 (datas, horas e durações), para o guia, nas duas marcas e nos dois temas.

- ``tempo-tipos``: a grade com data e hora, hora e duração, e os rótulos dos tipos no cabeçalho;
- ``datetime-cartoes``: a caixa DateTime com os oito cartões;
- ``datetime-convert`` … ``datetime-business``: o antes e depois de cada cartão, com os dados de chamados;
- ``datetime-faixas``: as faixas de horário com a régua das 24 horas;
- ``datetime-expediente``: o expediente da semana, com o almoço;
- ``tempo-formato``: o formato de coluna da duração (em minutos), com a prévia;
- ``filtro-hora``: o Filter pela hora do dia, das 22:00 às 06:00;
- ``grafico-hora`` e ``kpi-duracao``: o tempo de atendimento por dia e o tempo médio, no dashboard.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from typing import Any

Shot = Callable[..., None]

UPLOAD = """async ([name, text]) => { const fd = new FormData(); fd.append('file', new File([text], name, { type: 'text/csv' }));
  fd.append('overwrite', 'true'); await fetch('/api/datasets', { method: 'POST', body: fd }); }"""

CHAMADOS = """id,aberto_texto,aberto_em,fechado_em,dia,hora_txt,entrada
1,06/03/2026 17:00,2026-03-06 17:00:00,2026-03-09 09:30:00,2026-03-06,08:15,07:40
2,09/03/2026 10:05,2026-03-09 10:05:00,2026-03-09 14:30:00,2026-03-09,13:20,22:30
3,2026-03-10 08:30,2026-03-10 08:30:00,2026-03-10 11:45:00,2026-03-10,09:00,05:55
4,11/03/2026 12:10,2026-03-11 12:10:00,2026-03-12 16:00:00,2026-03-11,17:45,12:10
5,12/03/2026 18:40,2026-03-12 18:40:00,2026-03-13 08:20:00,2026-03-12,10:30,18:40
6,a confirmar,2026-03-13 09:15:00,2026-03-16 10:00:00,2026-03-13,14:05,15:20
"""

CARDS: dict[str, dict[str, Any]] = {
    "convert": {"column": "aberto_texto"},
    "parts": {
        "column": "aberto_em",
        "parts": [{"part": p} for p in ("date", "weekday_name", "hour", "year_month")],
    },
    "diff": {"start": "aberto_em", "end": "fechado_em", "unit": "hours"},
    "shift": {"column": "dia", "amount": 2, "shift_unit": "business_days"},
    "round": {"column": "aberto_em", "period": "hour", "round_mode": "nearest"},
    "combine": {"date_column": "dia", "time_column": "hora_txt"},
    "bands": {"column": "entrada"},
    "business": {
        "start": "aberto_em",
        "end": "fechado_em",
        "unit": "hours",
        "schedule": [
            {
                "day": d,
                "on": d < 5,
                "start": "08:00",
                "end": "18:00",
                "lunch_start": "12:00",
                "lunch_end": "13:00",
            }
            for d in range(7)
        ],
    },
}


def part_062(pg: Any, shot: Shot) -> None:
    steps: list[tuple[str, Callable[[], None]]] = [
        ("caixa", lambda: _caixa(pg, shot)),
        ("grade", lambda: _grade(pg, shot)),
        ("filtro", lambda: _filtro(pg, shot)),
        ("grafico", lambda: _grafico(pg, shot)),
    ]
    pg.evaluate(UPLOAD, ["chamados_suporte.csv", CHAMADOS])
    only = os.environ.get("IMAGENS_062")  # para refazer só algumas etapas: IMAGENS_062=caixa
    for name, step in steps:
        if not only or name in only.split(","):
            step()


# ---------------------------------------------------------------- auxiliares


def _quiet(pg: Any) -> None:
    pg.evaluate(
        "() => document.querySelectorAll('.toast, .canvas-hint, .bi-hover, .run-notice').forEach((e) => e.remove())"
    )


def _new_flow(pg: Any) -> None:
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)


def _run(pg: Any) -> None:
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.evaluate("() => import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run())")
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=120000
    )
    pg.wait_for_timeout(600)


def _configure(pg: Any, node_id: str) -> None:
    pg.evaluate("id => window.__S.select(id)", node_id)
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(500)


def _flow(pg: Any, extra: str = "") -> dict[str, str]:
    """Chamados → DateTime; ``extra`` liga mais caixas depois da DateTime (variável ``d``)."""
    _new_flow(pg)
    ids: dict[str, str] = pg.evaluate(
        f"""() => {{ const A = window.__A; const out = {{}};
        const i = A.addNode('io.input_data', 80, 160, {{ dataset: 'chamados_suporte.csv', __label: 'Chamados' }}).id;
        const d = A.addNode('prep.datetime', 360, 160, {{ recipe: 'diff', start: 'aberto_em', end: 'fechado_em',
          unit: 'duration', target: 'tempo', __label: 'Tempo de atendimento' }}).id;
        A.connect(i, 'out', d, 'in'); out.i = i; out.d = d; {extra} return out; }}"""
    )
    _run(pg)
    return ids


def _set(pg: Any, node_id: str, recipe: str, config: dict[str, Any]) -> None:
    pg.evaluate(
        """([id, recipe, config]) => window.__S.mutate((wf) => { const n = wf.nodes.find((k) => k.id === id);
        n.config = { steps: [{ recipe, ...config }] }; })""",
        [node_id, recipe, config],
    )
    _run(pg)
    _configure(pg, node_id)


# ---------------------------------------------------------------- a caixa DateTime


def _caixa(pg: Any, shot: Shot) -> None:
    ids = _flow(pg)
    for recipe, config in CARDS.items():
        _set(pg, ids["d"], recipe, config)
        pg.locator("#leftPanel .explainer .x-table").first.wait_for(timeout=15000)
        pg.wait_for_timeout(400)
        _quiet(pg)
        if recipe == "convert":
            shot(pg.locator("#leftPanel"), "datetime-cartoes")
        shot(pg.locator("#leftPanel .explainer").first, f"datetime-{recipe}")
        if recipe == "bands":
            shot(pg.locator("#leftPanel .field", has=pg.locator(".dt-bands-editor")).last, "datetime-faixas")
        if recipe == "business":
            shot(pg.locator("#leftPanel .field", has=pg.locator(".dt-week")).last, "datetime-expediente")


# ---------------------------------------------------------------- a grade e o formato de coluna


def _header(pg: Any, column: str) -> Any:
    return pg.locator(
        "#results .data-table th", has=pg.locator(".th-name", has_text=re.compile(f"^{column}$"))
    )


def _grade(pg: Any, shot: Shot) -> None:
    ids = _flow(pg)
    pg.evaluate("id => { window.__S.select(id); window.__S.inspect(id); }", ids["d"])
    pg.locator("#results .tabs .tab[data-tab=data]").click()
    pg.locator("#results .data-table tbody tr").first.wait_for(timeout=15000)
    pg.locator("#results button[title^='Expandir a tabela']").click()  # a tabela larga, sem cortar colunas
    pg.wait_for_timeout(500)
    # só as colunas de tempo, na ordem da explicação
    pg.evaluate(
        """() => { const keep = new Set(['id', 'aberto_em', 'fechado_em', 'entrada', 'tempo']);
        const table = document.querySelector('#results .data-table');
        const names = [...table.querySelectorAll('thead th')].map((th) => th.querySelector('.th-name')?.textContent ?? '#');
        table.querySelectorAll('tr').forEach((tr) => [...tr.children].forEach((cell, i) => {
          if (names[i] !== '#' && !keep.has(names[i])) cell.remove(); }));
        table.querySelectorAll('colgroup').forEach((c) => c.remove());
        table.querySelectorAll('th, td').forEach((c) => { c.style.width = 'auto'; c.style.minWidth = '0'; c.style.maxWidth = 'none'; });
        Object.assign(table.style, { width: 'auto', minWidth: '0', tableLayout: 'auto' }); }"""  # no tamanho do conteúdo, legível no guia
    )
    _quiet(pg)
    shot(pg.locator("#results .data-table"), "tempo-tipos")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(400)
    pg.locator("#results .tabs .tab[data-tab=data]").click()  # a grade inteira de volta
    pg.locator("#results .data-table tbody tr").first.wait_for(timeout=15000)
    _header(pg, "tempo").click(button="right")
    pg.locator(".menu .menu-item", has_text="Formato de exibição").click()
    dlg = pg.locator("dialog[open]", has=pg.locator(".cf-dialog"))
    dlg.wait_for(timeout=5000)
    dlg.locator("select[aria-label='Formato da duração']").select_option("minutes")
    pg.wait_for_timeout(300)
    shot(dlg, "tempo-formato")
    dlg.locator(".dialog-footer button", has_text="Cancelar").click()


# ---------------------------------------------------------------- o Filter com hora


def _filtro(pg: Any, shot: Shot) -> None:
    ids = _flow(
        pg,
        """const f = A.addNode('prep.filter', 640, 160, { mode: 'simple', column: 'entrada', operator: 'time_between',
          value: '22:00', value2: '06:00', __label: 'Fora do horário' }).id; A.connect(d, 'out', f, 'in'); out.f = f;""",
    )
    _configure(pg, ids["f"])
    _quiet(pg)
    shot(pg.locator("#leftPanel"), "filtro-hora")


# ---------------------------------------------------------------- o gráfico e o indicador


def _grafico(pg: Any, shot: Shot) -> None:
    _flow(
        pg,
        """const c = A.addNode('bi.chart', 640, 80, { title: 'Tempo de atendimento por dia', chart_type: 'bar',
          x_column: 'aberto_em', x_period: 'day', y_column: 'tempo', agg: 'sum', sort: 'label' }).id;
        const k = A.addNode('bi.kpi_card', 640, 260, { title: 'Tempo médio de atendimento', column: 'tempo', metric: 'mean' }).id;
        A.connect(d, 'out', c, 'in'); A.connect(d, 'out', k, 'in');""",
    )
    pg.locator("#viewSwitch .segment[data-view=dashboard]").click()
    pg.locator(".chart-body .x-tick").first.wait_for(timeout=20000)
    pg.wait_for_timeout(900)
    _quiet(pg)
    shot(pg.locator(".dash-item", has_text="Tempo de atendimento por dia"), "grafico-hora")
    shot(pg.locator(".dash-item", has_text="Tempo médio de atendimento"), "kpi-duracao")
    pg.locator("#viewSwitch .segment[data-view=designer]").click()
