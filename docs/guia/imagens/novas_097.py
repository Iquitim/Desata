"""Capturas da 0.9.7 (specs 051 a 057): vai crescendo a cada tarefa com tela; no fechamento da versão, gera os prints
nas duas marcas e nos dois temas.

Por enquanto (spec 052 T03–T07):
- ``execucao-fluxo``: diálogo **Execução do fluxo…** com tempo máximo e memória por caixa;
- ``caixa-limites-avancado``: seção **Avançado** de uma caixa (Tempo máximo, Memória máxima, Rodar isolada);
- ``limite-erro``: caixa parada por limite de memória, com sugestão e botão **Mudar o limite**;
- ``retomar-continuar``: fluxo parado com erro oferecendo **Continuar de onde parou** (menu, aviso e caixa);
- ``retomar-disco``: caixa reaproveitada do disco após reabrir, mostrando ``do disco, da execução de HH:MM``;
- ``fila-execucao``: aba B na fila esperando a aba A, com selo ``na fila``, barra ``Na fila: 1º, depois de ...`` e **Sair da fila**;
- ``parar-no-meio``: barra de status com a mensagem de Parar em caixa no processo principal e botão **Parando…**;
- ``memoria-pergunta``: a pergunta antes de ler uma fonte que não cabe (spec 053 T01), com a régua da leitura contra o
  que cabe. A pergunta real é provada pela conferência de tela ``memoria_estimada`` (servidor com pouca memória); aqui
  a janela é aberta com os números de um computador de 16 GB, no formato que o motor manda.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

Shot = Callable[..., None]


def part_097(pg: Any, tmp: Path, shot: Shot) -> None:
    del tmp
    steps: list[tuple[str, Callable[[], None]]] = [
        ("limites_fluxo", lambda: _limites_fluxo(pg, shot)),
        ("caixa_avancado", lambda: _caixa_avancado(pg, shot)),
        ("limite_erro", lambda: _limite_erro(pg, shot)),
        ("retomar_continuar", lambda: _retomar_continuar(pg, shot)),
        ("retomar_disco", lambda: _retomar_disco(pg, shot)),
        ("fila_execucao", lambda: _fila_execucao(pg, shot)),
        ("parar_no_meio", lambda: _parar_no_meio(pg, shot)),
        ("memoria_pergunta", lambda: _memoria_pergunta(pg, shot)),
        ("modo_execucao", lambda: _modo_execucao(pg, shot)),
        ("progresso_plano", lambda: _progresso_plano(pg, shot)),
    ]
    only = os.environ.get("IMAGENS_097")  # para refazer só algumas etapas: IMAGENS_097=limites_fluxo
    for name, step in steps:
        if not only or name in only.split(","):
            step()


# ---------------------------------------------------------------- auxiliares


def _quiet(pg: Any) -> None:
    pg.evaluate(
        "() => document.querySelectorAll('.toast, .canvas-hint, .bi-hover, .run-notice').forEach((e) => e.remove())"
    )


def _new_flow(pg: Any) -> None:
    active = pg.locator(".wf-tab.active", has_text="Novo fluxo")
    if active.count():
        active.locator(".wf-tab-close").dispatch_event("click")
        pg.wait_for_timeout(400)
        ask = pg.locator("dialog[open] button", has_text="Não salvar")
        if ask.count():
            ask.click()
        pg.wait_for_timeout(500)
    pg.locator(".top-menu", has_text="Arquivo").click()
    pg.locator(".menu .menu-item", has_text="Novo fluxo").click()
    pg.wait_for_timeout(600)


def _configure(pg: Any, node_id: str) -> None:
    pg.evaluate("id => window.__S.select(id)", node_id)
    pg.locator("#leftPanel .tab[data-tab=config]").click()
    pg.wait_for_timeout(400)


# ---------------------------------------------------------------- spec 052 T04: limites e Execução do fluxo


def _limites_fluxo(pg: Any, shot: Shot) -> None:
    """RF-5231: diálogo Execução do fluxo… aberto pelo menu do botão Executar."""
    _new_flow(pg)
    pg.locator("#topActions .run-arrow").click()
    pg.locator(".menu .menu-item", has_text="Execução do fluxo").click()
    dlg = pg.locator("dialog[open]")
    dlg.wait_for(timeout=10000)
    dlg.locator(".run-cfg-preset", has_text="15 min").click()
    dlg.locator(".run-cfg-preset", has_text="2 GB").click()
    pg.wait_for_timeout(400)
    _quiet(pg)
    shot(dlg, "execucao-fluxo")
    dlg.locator("button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)


def _caixa_avancado(pg: Any, shot: Shot) -> None:
    """RF-5232: seção Avançado da caixa com Tempo máximo, Memória máxima e Rodar isolada."""
    _new_flow(pg)
    nid = pg.evaluate(
        """() => window.__A.addNode('prep.sort', 260, 180, {
          sorts: [{ column: 'valor', descending: true }],
          limit_seconds: 300, limit_memory_mb: 1024, isolate: true,
        }).id"""
    )
    _configure(pg, nid)
    adv = pg.locator("#leftPanel details.form-section", has_text="Avançado")
    adv.locator("summary").click()
    adv.scroll_into_view_if_needed()
    pg.wait_for_timeout(400)
    _quiet(pg)
    shot(pg.locator("#leftPanel"), "caixa-limites-avancado")


def _limite_erro(pg: Any, shot: Shot) -> None:
    """RF-5234: caixa parada por limite de memória, com sugestão e botão Mudar o limite."""
    _new_flow(pg)
    nid = pg.evaluate(
        "() => window.__A.addNode('prep.sort', 260, 180, { sorts: [{ column: 'valor', descending: true }] }).id"
    )
    _configure(pg, nid)
    pg.evaluate(
        """(id) => {
          window.__S.store.execution = {
            workflow_id: window.__S.store.workflow.id,
            total_elapsed_ms: 1840,
            node_results: {
              [id]: {
                status: 'error',
                error: 'Passou do limite de memória de 2 GB (pico 2,3 GB).',
                annotation: 'Passou do limite de memória',
                elapsed_ms: 1840,
                anchors: {},
                extra: {
                  limit_hit: {
                    kind: 'memory',
                    scope: 'workflow',
                    limit: 2048,
                    peak_bytes: 2469606195,
                    peak_exact: true,
                    hint: 'Filtre linhas ou escolha só as colunas necessárias antes desta caixa, ou aumente o limite.',
                  },
                },
              },
            },
            edge_telemetry: {}, bi_widgets: [], logs: [], perf_warnings: [],
          };
          window.__S.emit('execution');
        }""",
        nid,
    )
    pg.locator("#leftPanel .banner-error button", has_text="Mudar o limite").wait_for(timeout=10000)
    pg.wait_for_timeout(400)
    _quiet(pg)
    shot(pg.locator("#leftPanel"), "limite-erro")


# ---------------------------------------------------------------- spec 052 T05: retomar e cache em disco


def _build_resume_flow(pg: Any) -> dict[str, str]:
    _new_flow(pg)
    ids: dict[str, str] = pg.evaluate(
        """() => {
          const A = window.__A;
          const a = A.addNode('io.text_input', 100, 180, {
            table: { columns: ['valor'], rows: [['10'], ['20']] }, __label: 'Base',
          }).id;
          const b = A.addNode('prep.select', 360, 180, { __label: 'Preparar' }).id;
          const c = A.addNode('prep.formula', 620, 180, {
            formulas: [{ target: 'new', column: 'dobro', type: 'Auto', expression: '[sumiu] * 2' }],
            __label: 'Calcular',
          }).id;
          const d = A.addNode('prep.select', 880, 180, { __label: 'Final' }).id;
          A.connect(a, 'out', b, 'in');
          A.connect(b, 'out', c, 'in');
          A.connect(c, 'out', d, 'in');
          return { a, b, c, d };
        }"""
    )
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.locator("#topActions button.btn-primary", has_text="Executar").click()
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running",
        timeout=20000,
    )
    pg.wait_for_timeout(400)
    return ids


def _retomar_continuar(pg: Any, shot: Shot) -> None:
    """RF-5242: fluxo parado com erro oferecendo Continuar de onde parou no menu, no aviso e na caixa."""
    ids = _build_resume_flow(pg)
    _configure(pg, ids["c"])
    pg.locator("#topActions .run-arrow").click()
    pg.locator(".menu .menu-item", has_text="Continuar de onde parou").wait_for(timeout=5000)
    pg.evaluate(
        "() => document.querySelectorAll('.toast, .canvas-hint, .bi-hover').forEach((e) => e.remove())"
    )
    pg.wait_for_timeout(400)
    shot(pg, "retomar-continuar")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)


def _retomar_disco(pg: Any, shot: Shot) -> None:
    """RF-5241: caixa reaproveitada do disco após reabrir, com horário da execução anterior."""
    ids = _build_resume_flow(pg)
    pg.evaluate(
        """(id) => window.__S.mutate((wf) => {
          wf.nodes.find((n) => n.id === id).config.formulas[0].expression = '[valor] * 2';
        }, { affects: [id] })""",
        ids["c"],
    )
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.locator("#topActions .run-arrow").click()
    pg.locator(".menu .menu-item", has_text="Continuar de onde parou").click()
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running",
        timeout=20000,
    )
    pg.wait_for_timeout(400)
    pg.evaluate(
        """(id) => {
          const r = window.__S.store.execution.node_results[id];
          r.status = 'cached';
          r.extra = { ...(r.extra || {}), from_disk: true, disk_note: 'do disco, da execução de 14:32' };
          window.__S.emit('execution');
        }""",
        ids["b"],
    )
    _configure(pg, ids["b"])
    pg.wait_for_timeout(400)
    _quiet(pg)
    shot(pg.locator("#leftPanel"), "retomar-disco")


# ---------------------------------------------------------------- spec 052 T07: fila e Parar no meio


def _fila_execucao(pg: Any, shot: Shot) -> None:
    """RF-5201: fluxo B esperando o fluxo A na fila, com selo na aba, barra de status e Sair da fila."""
    _new_flow(pg)
    id_a: str = pg.evaluate(
        """() => {
          const A = window.__A;
          window.__S.mutate((wf) => { wf.name = 'Vendas do mês'; });
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['1']] }, __label: 'Base' }).id;
          const s = A.addNode('prep.select', 380, 180, { __label: 'Consolidar' }).id;
          A.connect(a, 'out', s, 'in');
          return window.__S.store.workflow.id;
        }"""
    )
    pg.locator(".wf-tab-new").click()
    pg.wait_for_timeout(400)
    id_b: str = pg.evaluate(
        """() => {
          const A = window.__A;
          window.__S.mutate((wf) => { wf.name = 'Relatório'; });
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['10'], ['20']] }, __label: 'Dados' }).id;
          const s = A.addNode('prep.select', 380, 180, { __label: 'Saída' }).id;
          A.connect(a, 'out', s, 'in');
          return window.__S.store.workflow.id;
        }"""
    )
    pg.evaluate("() => { window.__old = window.__S.store.execution; }")
    pg.locator("#topActions button.btn-primary", has_text="Executar").click()
    pg.wait_for_function(
        "() => window.__S.store.execution !== window.__old && !window.__S.store.running", timeout=15000
    )
    pg.evaluate(
        """async ([a, b]) => {
          const Q = await import('/static/js/run_queue_ui.js');
          Q.beginRun(a, 'Vendas do mês');
          Q.updateRunProgress(a, { active: true, running: 's', done: {}, order: ['a', 's'] });
          Q.beginRun(b, 'Relatório');
          Q.updateRunProgress(b, { active: true, running: null, done: {}, order: ['a', 's'], queue: { position: 1, waiting_for: 'Vendas do mês' } });
        }""",
        [id_a, id_b],
    )
    pg.wait_for_timeout(400)
    _quiet(pg)
    shot(pg, "fila-execucao")
    pg.evaluate(
        """async ([a, b]) => {
          const Q = await import('/static/js/run_queue_ui.js');
          Q.endRun(b); Q.endRun(a);
        }""",
        [id_a, id_b],
    )


def _parar_no_meio(pg: Any, shot: Shot) -> None:
    """RF-5222: barra de status real durante Parar numa caixa no processo principal."""
    pg.wait_for_function("() => !window.__S.store.running", timeout=20000)
    _new_flow(pg)
    q_id: str = pg.evaluate(
        """() => {
          const A = window.__A;
          const a = A.addNode('io.text_input', 120, 180, { table: { columns: ['v'], rows: [['1']] }, __label: 'Base' }).id;
          const q = A.addNode('transform.sql_query', 380, 180, {
            sql: 'SELECT COUNT(*) AS n FROM range(900000000) t(i) WHERE i % 7 = 3',
            __label: 'Consolidação SQL',
          }).id;
          const c = A.addNode('prep.select', 640, 180, { __label: 'Final' }).id;
          A.connect(a, 'out', q, 'in'); A.connect(q, 'out', c, 'in');
          return q;
        }"""
    )
    pg.locator("#topActions .run-main").click()
    pg.wait_for_function("(id) => window.__S.store.progress?.running === id", arg=q_id, timeout=15000)
    pg.locator("#topActions .run-main").click()
    pg.locator("#statusbar .status-left", has_text="Parando depois de Consolidação SQL").wait_for(
        timeout=8000
    )
    _quiet(pg)
    shot(pg, "parar-no-meio")
    pg.wait_for_function("() => !window.__S.store.running", timeout=30000)


# ---------------------------------------------------------------- spec 053 T01: estimativa antes de ler


def _memoria_pergunta(pg: Any, shot: Shot) -> None:
    """RF-5302: a pergunta antes de ler um CSV de 9,4 GB num computador de 16 GB (cabem 3,9 GB agora)."""
    pg.wait_for_function("() => !window.__S.store.running", timeout=20000)
    _new_flow(pg)
    pg.evaluate(
        """() => {
          const id = window.__A.addNode('io.input_data', 300, 200, { dataset: 'transacoes_vendas.csv', __label: 'Transações de vendas' }).id;
          const gb = 1024 ** 3;
          const message = 'Esta leitura deve ocupar cerca de 9,4 GB (amostra de 61.440 linhas), mais do que cabe agora na '
            + 'memória para os resultados (3,9 GB, de 15,6 GB do computador). Acima disso o computador passa a usar o disco '
            + 'como memória e tudo fica muito lento. Use um limite de linhas na fonte ou filtre na origem (na consulta, ou um '
            + 'arquivo menor), use o modo grande volume (em Execução do fluxo…), ou escolha Continuar assim mesmo.';
          import('/static/js/memory_ask.js').then((m) => m.askMemory({ node_results: { [id]: { status: 'error', error: message,
            extra: { pergunta_memoria: { estimado: 9.4 * gb, memoria: 15.6 * gb, limite: 3.9 * gb,
              metodo: 'amostra de 61.440 linhas', titulo: 'Esta leitura pode não caber na memória', dica: '',
              grande_volume: true } } } } }));
        }"""
    )
    dlg = pg.locator("dialog[open]", has=pg.locator(".mem-bar"))
    dlg.wait_for(timeout=5000)
    pg.evaluate(
        "() => window.__S.select(null)"
    )  # o cartão do arquivo de exemplo não aparece ao lado da pergunta
    _quiet(pg)
    shot(pg, "memoria-pergunta")
    dlg.locator("button", has_text="Parar").click()


def _modo_execucao(pg: Any, shot: Shot) -> None:
    """RF-5311, RF-5314: Execução do fluxo… com os três modos e a lista da caixa que trabalha com a tabela inteira."""
    pg.wait_for_function("() => !window.__S.store.running", timeout=20000)
    _new_flow(pg)
    pg.evaluate(
        """() => {
          const A = window.__A;
          const a = A.addNode('io.input_data', 160, 200, { dataset: 'transacoes_vendas.csv', __label: 'Transações de vendas' }).id;
          const s = A.addNode('transform.summarize', 440, 140, { group_by: ['uf'], aggregations: [{ agg: 'count_all' }] }).id;
          const m = A.addNode('prep.multirow', 440, 300, { recipe: 'diff', base: 'valor', column: 'variacao', __label: 'Variação diária' }).id;
          A.connect(a, 'out', s, 'in');
          A.connect(a, 'out', m, 'in');
        }"""
    )
    pg.locator("#topActions .run-arrow").click()
    pg.locator(".menu .menu-item", has_text="Execução do fluxo").click()
    dlg = pg.locator("dialog[open]", has=pg.locator(".rm-modes"))
    dlg.wait_for(timeout=10000)
    dlg.locator(".rm-whole-box").first.wait_for(timeout=10000)
    _quiet(pg)
    shot(dlg, "modo-execucao")
    dlg.locator("button", has_text="Cancelar").click()
    pg.wait_for_timeout(300)


def _progresso_plano(pg: Any, shot: Shot) -> None:
    """RF-5331, RF-5332: no grande volume, as três caixas do plano juntas, com a barra fina e a porcentagem na barra de
    status. 6 mi de linhas de verdade; o servidor do gerador tem a pausa por lote (PRODATA_CONFERIR_LOTE_MS)."""
    import tempfile

    import polars as pl

    folder = Path(tempfile.mkdtemp(prefix="guia-progresso-"))
    csv = folder / "transacoes_grandes.csv"
    n = pl.int_range(0, 6_000_000)
    pl.LazyFrame().select(
        n.alias("id"), pl.format("U{}", n % 27).alias("uf"), (n * 1.5).alias("valor")
    ).sink_csv(csv, separator=";")
    pg.request.post(
        pg.url.split("/#")[0].rstrip("/") + "/api/datasets",
        multipart={"file": {"name": csv.name, "mimeType": "text/csv", "buffer": csv.read_bytes()}},
        timeout=300000,
    )
    pg.wait_for_function("() => !window.__S.store.running", timeout=20000)
    _new_flow(pg)
    pg.evaluate(
        """() => {
          const A = window.__A;
          window.__S.mutate((wf) => { wf.execution = { mode: 'large' }; });
          const a = A.addNode('io.input_data', 160, 220, { dataset: 'transacoes_grandes.csv', __label: 'Transações do ano' }).id;
          const f = A.addNode('prep.formula', 420, 220, { formulas: [{ column: 'com_imposto', expression: '[valor] * 1.1' }], __label: 'Valor com imposto' }).id;
          const s = A.addNode('transform.summarize', 680, 220, { group_by: ['uf'],
            aggregations: [{ column: 'com_imposto', agg: 'sum', alias: 'total' }], __label: 'Total por UF' }).id;
          A.connect(a, 'out', f, 'in');
          A.connect(f, 'out', s, 'in');
        }"""
    )
    pg.wait_for_timeout(600)
    pg.evaluate(
        "() => { if (!window.__S.store.running) import('/static/js/canvas_state.js').then((CS) => CS.state.handlers.run()); }"
    )
    pg.wait_for_function(
        "() => Number(document.querySelector('.node .node-progress')?.getAttribute('aria-valuenow') || 0) >= 30",
        timeout=120000,
    )
    _quiet(pg)
    shot(pg, "progresso-plano")
    pg.wait_for_function("() => !window.__S.store.running", timeout=300000)
