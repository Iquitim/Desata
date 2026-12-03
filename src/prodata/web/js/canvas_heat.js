// Mapa de calor (spec 051, RF-5131..5134): cada caixa com valor ganha um halo e uma faixa no tom da escala, relativa ao
// fluxo (por quantis); a legenda no canto do canvas diz a métrica, a escala e desliga.

import { fmt, h } from './dom.js';
import { icon } from './icons.js';
import { nodeResult, on, store } from './store.js';
import { HEAT_METRICS, heatMetric, setHeatMetric } from './perf_state.js';

const LEVELS = 5;

/** O valor de uma caixa na métrica, ou `null` quando não tem (não executada; do cache, no tempo). */
export function heatValue(id, metric = heatMetric()) {
  const res = nodeResult(id);
  if (!res || !metric) return null;
  const ports = Object.values(res.metrics?.ports || {});
  if (metric === 'time') return res.status === 'executed' ? res.elapsed_ms || 0 : null;
  if (res.status !== 'executed' && res.status !== 'cached') return null;
  if (metric === 'memory') return ports.length ? ports.reduce((s, p) => s + p.bytes, 0) : null;
  return ports.length ? ports.reduce((s, p) => s + (p.rows || 0), 0) : null;
}

export const heatText = (value, metric = heatMetric()) => (metric === 'time' ? fmt.ms(value)
  : metric === 'memory' ? fmt.bytes(value) : `${fmt.int(value)} linhas`);

/** id → { value, level } das caixas com valor; o nível de 1 a 5 por quantis (a maior no 5, iguais no mesmo nível). */
export function heatLevels(metric = heatMetric()) {
  const out = new Map();
  if (!metric || !store.workflow) return out;
  const values = store.workflow.nodes.map((n) => [n.id, heatValue(n.id, metric)]).filter(([, v]) => v !== null);
  const sorted = [...new Set(values.map(([, v]) => v))].sort((a, b) => a - b);
  for (const [id, value] of values) {
    const rank = sorted.indexOf(value);
    const level = sorted.length === 1 ? LEVELS : 1 + Math.round((rank / (sorted.length - 1)) * (LEVELS - 1));
    out.set(id, { value, level });
  }
  return out;
}

let levels = new Map();
/** Recalculado uma vez por desenho (canvas_nodes.renderNodes). */
export function refreshHeat() { levels = heatLevels(); }
export const heatOf = (id) => levels.get(id) || null;

/** Para a dica do cartão: "Mapa de calor · Tempo: 4,8 s (o maior do fluxo)". */
export function heatTitle(id) {
  const hit = heatOf(id);
  if (!hit) return null;
  const top = hit.level === LEVELS && [...levels.values()].every((x) => x.value <= hit.value);
  return `Mapa de calor · ${HEAT_METRICS[heatMetric()]}: ${heatText(hit.value)}${top ? ' (o maior do fluxo)' : ''}`;
}

// ------------------------------------------------------------------ legenda (RF-5133)

let legend = null;

function drawLegend() {
  if (!legend) return;
  const metric = heatMetric();
  legend.hidden = !metric; // dentro do canvas: fora do Designer, some com ele
  document.body.dataset.heat = metric || '';
  if (!metric) return;
  const values = [...heatLevels(metric).values()].map((x) => x.value);
  const min = values.length ? Math.min(...values) : 0;
  const max = values.length ? Math.max(...values) : 0;
  legend.replaceChildren(
    h('div', { class: 'heat-head' },
      h('span', { class: 'heat-title' }, icon('flame', 13), 'Mapa de calor'),
      h('button', {
        type: 'button', class: 'heat-close', title: 'Desligar o mapa de calor', 'aria-label': 'Desligar o mapa de calor',
        onclick: () => setHeatMetric(null),
      }, icon('x', 11))),
    h('div', { class: 'heat-metrics', role: 'radiogroup', 'aria-label': 'Métrica do mapa de calor' },
      Object.entries(HEAT_METRICS).map(([key, label]) => h('button', {
        type: 'button', role: 'radio', class: 'heat-metric', 'aria-checked': String(metric === key), dataset: { metric: key },
        onclick: () => setHeatMetric(key),
      }, label))),
    values.length ? h('div', { class: 'heat-scale' },
      h('div', { class: 'heat-steps', role: 'img', 'aria-label': `Do menor (${heatText(min)}) ao maior (${heatText(max)}), em cinco tons` },
        Array.from({ length: LEVELS }, (_, i) => h('span', { style: { background: `var(--heat-${i + 1})` } }))),
      h('div', { class: 'heat-range' }, h('span', {}, heatText(min)), h('span', {}, heatText(max))))
      : h('p', { class: 'heat-empty' }, 'Execute o fluxo para pintar as caixas.'));
}

/** A legenda no canto de baixo à esquerda, acima da barra do canvas (o minimapa fica embaixo à direita). */
export function initHeatLegend(root) {
  legend = h('div', { class: 'heat-legend', hidden: true, onpointerdown: (e) => e.stopPropagation() });
  root.append(legend);
  for (const event of ['heat', 'execution', 'workflow:loaded']) on(event, drawLegend);
  drawLegend();
}
