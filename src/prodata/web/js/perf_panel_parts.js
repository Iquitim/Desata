// As abas do painel de desempenho (spec 051): Linha do tempo (RF-5124), Avisos (RF-5125) e Histórico (RF-5126,
// RF-5154, RF-5155). Só leem o relatório da última execução e o histórico deste computador.

import { api } from './api.js';
import { saveDownload } from './desktop.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { emit, select, store, toolOf } from './store.js';
import { confirmDialog, toast, toastError } from './ui.js';

export function nodeName(id) {
  const node = store.workflow?.nodes.find((n) => n.id === id);
  return node ? node.label || toolOf(node)?.name || node.type : id;
}

export function catColor(id) {
  const node = store.workflow?.nodes.find((n) => n.id === id);
  return `var(--cat-${toolOf(node)?.category || 'prep'})`;
}

/** Leva à caixa: seleciona e mostra no canvas. */
export function goToNode(id) {
  if (!store.workflow?.nodes.some((n) => n.id === id)) return;
  select(id);
  emit('reveal:node', { id });
}

const empty = (text) => h('p', { class: 'pp-muted pp-empty' }, text);

// ------------------------------------------------------------------ linha do tempo (RF-5124)

/** Uma barra por caixa executada, na ordem do relatório, começando quando a caixa começou: as que rodaram juntas
 * (spec 054) aparecem lado a lado no tempo. Sem `started_ms` (relatório antigo), em cascata. */
export function timelineRows(report) {
  const rows = [];
  let cursor = 0;
  for (const [id, r] of Object.entries(report?.node_results || {})) {
    if (r.status !== 'executed') continue;
    const started = r.metrics?.started_ms;
    const start = Number.isFinite(started) && started > 0 ? started : cursor;
    rows.push({ id, start, ms: r.elapsed_ms || 0, peak: r.metrics?.peak_delta || 0, exact: !!r.metrics?.peak_exact });
    cursor = Math.max(cursor, start + (r.elapsed_ms || 0));
  }
  return rows;
}

/** Quantas caixas rodaram ao mesmo tempo no máximo (para a frase da linha do tempo). */
export function maxTogether(rows) {
  const edges = rows.flatMap((r) => [[r.start, 1], [r.start + r.ms, -1]]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let now = 0;
  let best = 0;
  for (const [, d] of edges) { now += d; best = Math.max(best, now); }
  return best;
}

export function timelineTab() {
  const rows = timelineRows(store.execution);
  if (!rows.length) return empty('Execute o fluxo: cada caixa vira uma barra com o tempo que levou.');
  const end = Math.max(...rows.map((r) => r.start + r.ms), store.execution.total_elapsed_ms || 0, 1);
  const together = maxTogether(rows);
  const ticks = [0, 0.5, 1]; // três marcas: com cinco, os rótulos se encostavam numa janela estreita
  return h('div', { class: 'pp-timeline' },
    h('p', { class: 'pp-muted' }, together > 1 ? `Até ${together} caixas rodaram ao mesmo tempo: as barras lado a lado no tempo.` : 'Uma caixa de cada vez, na ordem em que rodaram.'),
    h('div', { class: 'pp-axis', 'aria-hidden': 'true' }, h('span', {}), h('div', { class: 'pp-axis-track' },
      ticks.map((f) => h('span', { style: { left: `${f * 100}%` } }, fmt.ms(Math.round(end * f)))))),
    rows.map((r) => {
      const title = `${nodeName(r.id)}: começou em ${fmt.ms(r.start)} e levou ${fmt.ms(r.ms)}${r.peak ? ` · pico ${r.exact ? '' : '~ '}${fmt.bytes(r.peak)}` : ''}`;
      return h('button', { type: 'button', class: 'pp-lane', title, onclick: () => goToNode(r.id) },
        h('span', { class: 'pp-lane-name' }, nodeName(r.id)),
        h('span', { class: 'pp-lane-track' }, h('span', {
          class: 'pp-lane-bar', dataset: { id: r.id },
          style: { left: `${(r.start / end) * 100}%`, width: `${Math.max(0.6, (r.ms / end) * 100)}%`, background: catColor(r.id) },
        })),
        h('span', { class: 'pp-lane-ms' }, fmt.ms(r.ms)));
    }));
}

// ------------------------------------------------------------------ avisos (RF-5125)

const WARN_ICONS = { multiplicou: 'alert', dominante: 'clock', memoria: 'gauge', disco: 'database', mais_lenta: 'clock', colunas: 'columns' };

export function warningsTab() {
  const warnings = store.execution?.perf_warnings || [];
  if (!store.execution) return empty('Execute o fluxo para ver os avisos de desempenho.');
  if (!warnings.length) return h('div', { class: 'pp-ok' }, icon('check', 14), 'Nenhum aviso de desempenho nesta execução.');
  return h('ul', { class: 'pp-warnings' }, warnings.map((w) => h('li', {},
    h('button', {
      type: 'button', class: 'pp-warning', disabled: !w.node_id, title: w.node_id ? 'Mostrar a caixa no canvas' : '',
      onclick: () => w.node_id && goToNode(w.node_id),
    },
    h('span', { class: 'pp-warning-icon' }, icon(WARN_ICONS[w.kind] || 'alert', 14)),
    h('span', { class: 'pp-warning-text' }, h('b', {}, w.text), h('span', {}, w.hint))))));
}

// ------------------------------------------------------------------ histórico (RF-5126, RF-5154, RF-5155)

const ORIGIN_NAMES = { manual: 'na tela', agendada: 'agendada', linha_de_comando: 'linha de comando', cli: 'linha de comando' };
const STATUS_NAMES = { ok: 'concluída', erro: 'com erro', parada: 'parada', parcial: 'com avisos' };
const PROFILE_NAMES = { balanced: 'Equilibrado', high: 'Alta performance', low: 'Baixo consumo' };
const ORIGINS = { executed: 'executada', cache: 'do cache', cached: 'do cache', frozen: 'do ponto de cache', held: 'pulada pelo cache', disk: 'do disco', error: 'erro', skipped: 'não executada', disabled: 'desativada' };

const median = (values) => {
  const s = [...values].sort((a, b) => a - b);
  return s.length ? (s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : 0;
};

/** "esta levou o dobro da anterior" (RF-5154): a última comparada com a anterior e com a mediana das outras. */
export function compareText(runs) {
  const [last, previous] = runs;
  if (!last || !previous || !previous.duracao_ms) return '';
  const ratio = last.duracao_ms / previous.duracao_ms;
  const vsPrevious = ratio >= 1.9 && ratio <= 2.1 ? 'o dobro da anterior'
    : ratio >= 1.15 ? `${fmt.number(ratio, 1)}× a anterior`
      : ratio <= 0.87 ? `${fmt.number((1 - ratio) * 100, 0)}% menos que a anterior` : 'quase o mesmo que a anterior';
  const others = runs.slice(1).map((r) => r.duracao_ms).filter((v) => v > 0);
  const med = median(others);
  const vsMedian = med ? ` · mediana das anteriores: ${fmt.ms(Math.round(med * 10) / 10)}` : '';
  return `A última levou ${fmt.ms(last.duracao_ms)}: ${vsPrevious}${vsMedian}.`;
}

function durationsChart(runs) {
  const values = runs.slice(0, 40).reverse().map((r) => r.duracao_ms || 0);
  const top = Math.max(1, ...values);
  return h('div', { class: 'pp-runs-chart', role: 'img', 'aria-label': 'Duração das últimas execuções, da mais antiga para a mais nova' },
    values.map((v, i) => h('span', { style: { height: `${Math.max(4, (v / top) * 100)}%` }, class: i === values.length - 1 && 'last', title: fmt.ms(v) })));
}

function runDetail(run) {
  return h('div', { class: 'pp-run-detail' },
    h('table', { class: 'pp-table' },
      h('thead', {}, h('tr', {}, ['Caixa', 'Tempo', 'Pico', 'Linhas', 'Tamanho', 'Origem'].map((c) => h('th', {}, c)))),
      h('tbody', {}, (run.caixas || []).map((c) => h('tr', { class: c.situacao === 'error' && 'err' },
        h('td', { title: c.tipo }, c.nome), h('td', {}, fmt.ms(c.ms || 0)),
        h('td', {}, c.pico ? `${c.pico_exato ? '' : '~ '}${fmt.bytes(c.pico)}` : '—'),
        h('td', {}, `${fmt.compact(c.linhas_entrada || 0)} → ${fmt.compact(c.linhas_saida || 0)}`),
        h('td', {}, c.bytes ? fmt.bytes(c.bytes) : '—'), h('td', {}, ORIGINS[c.origem] || c.origem))))));
}

export function historyTab() {
  const host = h('div', { class: 'pp-history' }, empty('Lendo o histórico…'));
  const wf = store.workflow;
  if (!wf) { host.replaceChildren(empty('Abra um fluxo para ver as execuções dele.')); return host; }
  let open = null;
  const exportAs = async (format) => {
    try {
      const blob = await api.historyExport(wf.id, format);
      const saved = await saveDownload(`historico-${(wf.name || wf.id).replace(/[\\/:*?"<>|]+/g, ' ').trim()}.${format}`, blob);
      if (saved) toast('Histórico exportado', { kind: 'success', detail: String(saved) });
    } catch (err) { toastError(err, 'Não foi possível exportar o histórico'); }
  };
  const clear = async () => {
    const ok = await confirmDialog({
      title: 'Apagar o histórico?', danger: true, confirm: 'Apagar',
      message: `As execuções registradas de “${wf.name || wf.id}” neste computador somem. O fluxo e os resultados não mudam.`,
    });
    if (!ok) return;
    try { await api.clearHistory(wf.id); toast('Histórico apagado', { kind: 'success' }); load(); } catch (err) { toastError(err, 'Não foi possível apagar o histórico'); }
  };
  const render = (runs) => {
    if (!runs.length) {
      host.replaceChildren(empty('Nenhuma execução registrada ainda. Cada execução feita na tela, agendada ou pela linha de comando entra aqui, só neste computador.'));
      return;
    }
    host.replaceChildren(
      h('p', { class: 'pp-compare' }, compareText(runs) || `${runs.length} execução registrada.`),
      durationsChart(runs),
      h('ul', { class: 'pp-runs' }, runs.slice(0, 60).map((run, i) => h('li', {},
        h('button', {
          type: 'button', class: ['pp-run', open === i && 'open'], 'aria-expanded': String(open === i),
          onclick: () => { open = open === i ? null : i; render(runs); },
        },
        h('span', {}, fmt.date(run.quando)),
        h('span', { class: 'pp-muted' }, ORIGIN_NAMES[run.origem] || run.origem),
        h('b', {}, fmt.ms(run.duracao_ms || 0)),
        h('span', { class: ['pp-status', run.situacao] }, STATUS_NAMES[run.situacao] || run.situacao),
        run.perfil ? h('span', { class: 'pp-muted' }, PROFILE_NAMES[run.perfil] || run.perfil) : null),
        open === i ? runDetail(run) : null))),
      h('div', { class: 'pp-actions' },
        button({ icon: 'download', label: 'Exportar CSV', size: 'sm', variant: 'ghost', onClick: () => exportAs('csv') }),
        button({ icon: 'download', label: 'Exportar JSON', size: 'sm', variant: 'ghost', onClick: () => exportAs('json') }),
        button({ icon: 'trash', label: 'Apagar o histórico', size: 'sm', variant: 'ghost', onClick: clear })),
      h('p', { class: 'pp-muted pp-note' }, 'Só neste computador: nomes das caixas, tempos, contagens e tamanhos. Nenhum valor, nome de coluna ou caminho de arquivo.'));
  };
  const load = () => api.history(wf.id).then(render).catch((err) => host.replaceChildren(empty(`Não foi possível ler o histórico: ${err.message}`)));
  load();
  return host;
}
