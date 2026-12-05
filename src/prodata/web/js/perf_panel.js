// Painel de desempenho (spec 051, RF-5121..5127): a janela flutuante com a memória do programa, o fluxo aberto, a
// linha do tempo, os avisos e o histórico. Só lê: aberto ou fechado, não muda a execução. Spec 061: de onde vem cada
// resultado guardado (Onde está a memória), Limpar e o resumo na barra de status.

import { api } from './api.js';
import { fmt, h, persist, storage } from './dom.js';
import { icon } from './icons.js';
import { on, store } from './store.js';
import { catColor, goToNode, historyTab, nodeName, timelineTab, warningsTab } from './perf_panel_parts.js';

const KEY = 'prodata.perfPanel';
const MIN_W = 340;
const MIN_H = 300;
const SAMPLES = 120; // 2 minutos, um por segundo (RF-5122)
const TABS = [['now', 'Agora'], ['timeline', 'Linha do tempo'], ['warnings', 'Avisos'], ['history', 'Histórico']];
const APPROX = 'Aproximado: medido pelo programa inteiro, inclui o que outras partes usaram ao mesmo tempo';

let prefs = { w: 430, h: 540, x: null, y: null, tab: 'now', ...(storage(KEY, {}) || {}) };
let win = null;
let pill = null;
let content = null;
let tabBar = null;
let timer = null;
let focusId = null;
let minimized = false;
const samples = [];

const save = () => persist(KEY, { w: prefs.w, h: prefs.h, x: prefs.x, y: prefs.y, tab: prefs.tab });

export const panelOpen = () => Boolean(win);

export function togglePanel() {
  if (win) closePanel();
  else openPanel();
}

/** Abre o painel (RF-5121). `node`: aberto pelo verso de uma caixa, mostra o cartão dela em Agora. */
export function openPanel({ node = null } = {}) {
  if (node) { focusId = node; prefs.tab = 'now'; }
  if (!win) build();
  minimized = false;
  win.hidden = false;
  pill.hidden = true;
  place();
  startPolling();
  draw();
}

export function closePanel() {
  stopPolling();
  win?.remove();
  pill?.remove();
  win = null;
  pill = null;
  focusId = null;
}

function minimize() {
  minimized = true;
  win.hidden = true;
  pill.hidden = false;
  drawPill();
}

function build() {
  tabBar = h('div', { class: 'pp-tabs', role: 'tablist', 'aria-label': 'Seções do painel de desempenho' });
  content = h('div', { class: 'pp-body', role: 'tabpanel' });
  const header = h('div', { class: 'pp-head' },
    h('span', { class: 'pp-title' }, icon('gauge', 15), 'Desempenho'),
    h('button', { type: 'button', class: 'pp-btn pp-clear', title: 'Limpar: apagar os resultados guardados de todos os fluxos', 'aria-label': 'Limpar a memória',
      onclick: () => import('./perf_memory.js').then((m) => m.clearAll()) }, icon('trash', 14), h('span', {}, 'Limpar')),
    h('button', { type: 'button', class: 'pp-btn', title: 'Pôr o resumo na barra de status', 'aria-label': 'Pôr o resumo do desempenho na barra de status',
      onclick: () => import('./perf_status.js').then((m) => m.showStatusSummary(true)) }, icon('panel', 14)),
    h('button', { type: 'button', class: 'pp-btn', title: 'Minimizar', 'aria-label': 'Minimizar o painel de desempenho', onclick: minimize }, icon('minimize', 14)),
    h('button', { type: 'button', class: 'pp-btn', title: 'Fechar (Ctrl+Shift+P)', 'aria-label': 'Fechar o painel de desempenho', onclick: closePanel }, icon('x', 14)));
  win = h('section', { class: 'pp-window', role: 'dialog', 'aria-label': 'Painel de desempenho', style: { width: `${prefs.w}px`, height: `${prefs.h}px` } },
    header, tabBar, content);
  pill = h('button', { type: 'button', class: 'pp-pill', hidden: true, title: 'Abrir o painel de desempenho', onclick: () => openPanel() });
  document.body.append(win, pill);
  dragBy(header);
  const el = win;
  new ResizeObserver(() => {
    if (win !== el || el.hidden) return; // fechado ou minimizado: o tamanho guardado fica como estava
    prefs.w = Math.round(el.offsetWidth);
    prefs.h = Math.round(el.offsetHeight);
    save();
  }).observe(el);
}

/** Dentro da janela do programa, onde a pessoa deixou (ou no canto de cima à direita, na primeira vez). */
function place() {
  const w = Math.max(MIN_W, Math.min(prefs.w, window.innerWidth - 16));
  const hgt = Math.max(MIN_H, Math.min(prefs.h, window.innerHeight - 16));
  const x = prefs.x ?? window.innerWidth - w - 24;
  const y = prefs.y ?? 96;
  prefs.x = Math.max(8, Math.min(x, window.innerWidth - w - 8));
  prefs.y = Math.max(8, Math.min(y, window.innerHeight - 48));
  Object.assign(win.style, { left: `${prefs.x}px`, top: `${prefs.y}px`, width: `${w}px`, height: `${hgt}px` });
}

function dragBy(handle) {
  handle.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || e.target.closest('button')) return;
    const start = { x: e.clientX, y: e.clientY, left: prefs.x, top: prefs.y };
    handle.setPointerCapture(e.pointerId);
    const move = (ev) => {
      prefs.x = start.left + ev.clientX - start.x;
      prefs.y = start.top + ev.clientY - start.y;
      place();
    };
    const up = () => {
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', up);
      save();
    };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', up);
  });
}

// ------------------------------------------------------------------ memória do programa, a cada segundo (RF-5122)

function startPolling() {
  if (timer) return;
  const tick = async () => {
    if (!win || (win.hidden && !minimized)) return;
    try {
      const m = await api.programMemory();
      samples.push({ t: Date.now(), ...m });
      if (samples.length > SAMPLES) samples.shift();
    } catch { return; }
    if (minimized) drawPill();
    else if (prefs.tab === 'now') {
      drawProgram();
      if (samples.length % 5 === 0) content?.querySelector('.pp-mem')?.refresh?.();
    }
  };
  tick();
  timer = setInterval(tick, 1000);
}

function stopPolling() {
  clearInterval(timer);
  timer = null;
}

const latest = () => samples[samples.length - 1] || null;

function drawPill() {
  const m = latest();
  pill.replaceChildren(icon('gauge', 14), h('span', {}, 'Desempenho'), m ? h('b', {}, fmt.bytes(m.programa_ram)) : null);
}

// ------------------------------------------------------------------ desenho

function draw() {
  if (!win) return;
  tabBar.replaceChildren(...TABS.map(([key, label]) => h('button', {
    type: 'button', role: 'tab', class: 'pp-tab', 'aria-selected': String(prefs.tab === key), dataset: { tab: key },
    onclick: () => { prefs.tab = key; save(); draw(); },
  }, label, key === 'warnings' && store.execution?.perf_warnings?.length ? h('span', { class: 'pp-count' }, String(store.execution.perf_warnings.length)) : null)));
  if (prefs.tab === 'timeline') content.replaceChildren(timelineTab());
  else if (prefs.tab === 'warnings') content.replaceChildren(warningsTab());
  else if (prefs.tab === 'history') content.replaceChildren(historyTab());
  else {
    const memory = h('div', { class: 'pp-mem' });
    content.replaceChildren(...[nodeCard(), h('div', { class: 'pp-program' }), flowSection(), memory].filter(Boolean));
    import('./perf_memory.js').then((m) => { if (memory.isConnected) memory.replaceWith(m.memorySection()); });
  }
  if (prefs.tab === 'now') drawProgram();
}

function bar(parts, title) {
  return h('span', { class: 'pp-bar', role: 'img', 'aria-label': title, title },
    ...parts.map(([cls, share]) => h('span', { class: cls, style: { width: `${Math.max(0, Math.min(100, share * 100))}%` } })));
}

/** Minigráfico dos últimos 2 minutos: a RAM do programa e o disco dos resultados. */
function sparkline() {
  const w = 300;
  const hgt = 44;
  const top = Math.max(1, ...samples.map((s) => Math.max(s.programa_ram, s.resultados_disco)));
  // Nos primeiros segundos, a linha estica pelos pontos que já existem (com um ponto só, uma linha reta).
  const span = Math.max(1, samples.length - 1);
  const line = (key) => (samples.length === 1 ? [samples[0], samples[0]] : samples)
    .map((s, i) => `${(i / span) * w},${hgt - (s[key] / top) * (hgt - 4) - 2}`).join(' ');
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${w} ${hgt}`);
  svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('class', 'pp-spark');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Memória do programa nos últimos 2 minutos');
  for (const [key, cls] of [['resultados_disco', 'disk'], ['programa_ram', 'ram']]) {
    const p = document.createElementNS(ns, 'polyline');
    p.setAttribute('points', line(key));
    p.setAttribute('class', cls);
    svg.append(p);
  }
  return svg;
}

function drawProgram() {
  const host = content?.querySelector('.pp-program');
  if (!host) return;
  const m = latest();
  if (!m) { host.replaceChildren(h('h3', { class: 'pp-h' }, 'Programa'), h('p', { class: 'pp-muted' }, 'Lendo a memória do programa…')); return; }
  const running = store.running ? (store.progress?.running_all || (store.progress?.running ? [store.progress.running] : [])) : [];
  host.replaceChildren(...[
    h('h3', { class: 'pp-h' }, 'Programa', h('span', { class: 'pp-live', title: 'Atualizado a cada segundo enquanto o painel está aberto' }, 'ao vivo')),
    h('div', { class: 'pp-row' }, h('span', {}, 'Na memória do computador (RAM)'), h('b', {}, `${fmt.bytes(m.programa_ram)} de ${fmt.bytes(m.memoria_computador)}`)),
    bar([['ram', m.programa_ram / m.memoria_computador]], `O programa ocupa ${fmt.bytes(m.programa_ram)} dos ${fmt.bytes(m.memoria_computador)} do computador`),
    h('div', { class: 'pp-row' }, h('span', {}, 'Resultados na RAM'), h('b', {}, `${fmt.bytes(m.resultados_ram)} · limite ${fmt.bytes(m.limite_resultados)}`)),
    bar([['ram', m.resultados_ram / Math.max(1, m.limite_resultados)]], 'Os resultados guardados na memória, até o limite: acima dele, os mais antigos vão para o disco'),
    h('div', { class: 'pp-row' }, h('span', {}, 'Fora da RAM (resultados no disco)'), h('b', {}, fmt.bytes(m.resultados_disco))),
    h('div', { class: 'pp-spark-box' }, sparkline(),
      h('div', { class: 'pp-legend' }, h('span', { class: 'ram' }, 'programa na RAM'), h('span', { class: 'disk' }, 'resultados no disco'), h('span', { class: 'pp-muted' }, samples.length >= SAMPLES ? 'últimos 2 minutos' : `últimos ${samples.length} s`))),
    running.length ? h('p', { class: 'pp-now' }, icon('play', 12), `Rodando agora: ${running.map(nodeName).join(', ')}`) : null,
  ].filter(Boolean));
}

function stat(label, value, title = '') {
  return h('div', { class: 'pp-stat', title }, h('span', {}, label), h('b', {}, value));
}

/** O fluxo aberto, da última execução (RF-5123). */
function flowSection() {
  const report = store.execution?.workflow_id && store.execution.workflow_id !== store.workflow?.id ? null : store.execution;
  const results = Object.entries(report?.node_results || {});
  if (!results.length) {
    return h('div', { class: 'pp-flow' }, h('h3', { class: 'pp-h' }, 'Fluxo'), h('p', { class: 'pp-muted' }, 'Execute o fluxo para ver o tempo e a memória de cada caixa.'));
  }
  const withMetrics = results.filter(([, r]) => r.metrics);
  const sizeOf = (r) => Object.values(r.metrics?.ports || {}).reduce((s, p) => s + p.bytes, 0);
  const ram = withMetrics.reduce((s, [, r]) => s + Object.values(r.metrics.ports).reduce((a, p) => a + (p.in_memory ? p.bytes : 0), 0), 0);
  const disk = withMetrics.reduce((s, [, r]) => s + Object.values(r.metrics.ports).reduce((a, p) => a + (!p.in_memory && p.on_disk ? p.bytes : 0), 0), 0);
  const peaks = withMetrics.map(([, r]) => r.metrics);
  const peak = Math.max(0, ...peaks.map((m) => m.peak_bytes));
  const exact = peaks.length > 0 && peaks.every((m) => m.peak_exact);
  const cached = results.filter(([, r]) => r.status === 'cached').length;
  const spilled = withMetrics.filter(([, r]) => r.metrics.spilled).length;
  const executed = results.filter(([, r]) => r.status === 'executed');
  const slow = [...executed].sort((a, b) => b[1].elapsed_ms - a[1].elapsed_ms).slice(0, 5);
  const big = [...withMetrics].filter(([, r]) => sizeOf(r) > 0).sort((a, b) => sizeOf(b[1]) - sizeOf(a[1])).slice(0, 5);
  const top = (rows, value, max, label) => h('ol', { class: 'pp-top', 'aria-label': label }, rows.map(([id, r]) => h('li', {},
    h('button', { type: 'button', class: 'pp-link', title: 'Mostrar a caixa no canvas', dataset: { id }, onclick: () => goToNode(id) }, nodeName(id)),
    h('span', { class: 'pp-mini' }, h('span', { style: { width: `${(value(r) / (max || 1)) * 100}%`, background: catColor(id) } })),
    h('b', {}, label === 'Mais lentas' ? fmt.ms(r.elapsed_ms) : fmt.bytes(sizeOf(r))))));
  return h('div', { class: 'pp-flow' },
    h('h3', { class: 'pp-h' }, 'Fluxo', h('span', { class: 'pp-muted ellipsis' }, `última execução de ${store.workflow?.name || 'este fluxo'}`)),
    h('div', { class: 'pp-stats' },
      stat('Tempo total', fmt.ms(report.total_elapsed_ms)),
      stat('Pico do programa', `${exact ? '' : '~ '}${fmt.bytes(peak)}`, exact ? '' : APPROX),
      stat('Resultados', `${fmt.bytes(ram)} RAM · ${fmt.bytes(disk)} disco`, 'Na hora da execução: o que ficou na memória e o que ficou só no disco'),
      stat('Do cache', String(cached), 'Caixas que não precisaram executar: o resultado guardado ainda valia'),
      stat('Foram para o disco', String(spilled), 'Resultados que saíram da memória durante a execução')),
    slow.length ? h('div', {}, h('h4', { class: 'pp-h4' }, 'Mais lentas'), top(slow, (r) => r.elapsed_ms, slow[0][1].elapsed_ms, 'Mais lentas')) : null,
    big.length ? h('div', {}, h('h4', { class: 'pp-h4' }, 'Mais ocupam'), top(big, sizeOf, sizeOf(big[0][1]), 'Mais ocupam')) : null);
}

const PLACES = (p) => (p.in_memory && p.on_disk ? 'RAM e disco' : p.in_memory ? 'RAM' : p.on_disk ? 'só no disco' : '—');
const ORIGINS = { executed: 'executada', cache: 'do cache', frozen: 'do ponto de cache', held: 'pulada pelo cache', disk: 'do disco' };

/** Esta caixa: aberta pelo verso dela (RF-5115). */
function nodeCard() {
  const res = focusId && store.execution?.node_results?.[focusId];
  if (!res) return null;
  const m = res.metrics;
  const warnings = (store.execution?.perf_warnings || []).filter((w) => w.node_id === focusId);
  const cores = m && res.elapsed_ms > 0 ? m.cpu_ms / res.elapsed_ms : 0;
  return h('div', { class: 'pp-card' },
    h('div', { class: 'pp-card-head' },
      h('span', { class: 'pp-dot', style: { background: catColor(focusId) } }),
      h('b', {}, nodeName(focusId)),
      h('button', { type: 'button', class: 'pp-btn', title: 'Tirar o destaque desta caixa', 'aria-label': 'Fechar o cartão da caixa', onclick: () => { focusId = null; draw(); } }, icon('x', 12))),
    h('div', { class: 'pp-stats' },
      stat('Tempo', fmt.ms(res.elapsed_ms)),
      m ? stat('CPU', `${fmt.ms(m.cpu_ms)} · ${fmt.number(cores, 1)} núcleo(s)`, `Usou ${fmt.number(cores, 1)} núcleos em média. ${APPROX}`) : null,
      m ? stat('Pico', `${m.peak_exact ? '' : '~ '}${fmt.bytes(m.peak_delta)}`, m.peak_exact ? 'Exato: a caixa rodou num processo separado' : APPROX) : null,
      stat('Origem', ORIGINS[m?.origin] || res.status)),
    m && Object.keys(m.ports).length ? h('table', { class: 'pp-table' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Saída'), h('th', {}, 'Linhas × colunas'), h('th', {}, 'Tamanho'), h('th', {}, 'Onde'))),
      h('tbody', {}, Object.entries(m.ports).map(([port, p]) => h('tr', {},
        h('td', {}, port), h('td', {}, `${fmt.int(p.rows)} × ${p.cols}`), h('td', {}, fmt.bytes(p.bytes)), h('td', {}, PLACES(p)))))) : null,
    warnings.map((w) => h('p', { class: 'pp-warn' }, icon('alert', 12), w.text)));
}

// ------------------------------------------------------------------ ligações

on('execution', () => { if (win && !minimized) draw(); });
on('memory:cleared', () => { if (win && !minimized && prefs.tab === 'now') draw(); });
on('running', () => { if (win && !minimized && prefs.tab === 'now') drawProgram(); });
on('workflow:loaded', () => { focusId = null; if (win && !minimized) draw(); });
window.addEventListener('resize', () => { if (win && !win.hidden) place(); });
// Ctrl+Shift+P abre e fecha o painel (RF-5121), de qualquer vista.
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'p') {
    e.preventDefault();
    togglePanel();
  }
});
