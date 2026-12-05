// Resumo do desempenho na barra de status (spec 061, RF-6141..6143): a RAM do programa, os resultados em relação ao
// limite e o Limpar, no rodapé da janela. Um × tira; o painel e o menu Exibir põem de volta. A escolha fica neste
// computador.

import { api } from './api.js';
import { fmt, h, persist, storage } from './dom.js';
import { icon } from './icons.js';
import { on, store } from './store.js';

const KEY = 'prodata.perfStatus';
const EVERY = 2000; // ms, só enquanto está à vista (RF-6143)

let host = null;
let timer = null;
let last = null;

export const statusSummaryOn = () => storage(KEY, false) === true;

/** Põe (ou tira) o resumo e guarda a escolha. */
export function showStatusSummary(show) {
  persist(KEY, Boolean(show));
  apply();
}

/** O tom do resumo e o motivo (RF-6142): vermelho abaixo de 5% de memória livre; âmbar abaixo de 10% ou com os
 * resultados acima de 80% do limite. */
export function toneOf(m) {
  if (!m) return { tone: '', why: '' };
  const free = m.memoria_computador && m.memoria_livre ? m.memoria_livre / m.memoria_computador : null;
  const used = m.limite_resultados ? m.resultados_ram / m.limite_resultados : 0;
  const freeText = free === null ? '' : `O computador tem só ${fmt.bytes(m.memoria_livre)} de memória livre (${Math.round(free * 100)}%).`;
  if (free !== null && free < 0.05) return { tone: 'danger', why: `${freeText} Limpar ou fechar outros programas evita travar.` };
  const reasons = [];
  if (free !== null && free < 0.1) reasons.push(freeText);
  if (used > 0.8) reasons.push(`Os resultados na RAM estão em ${Math.round(used * 100)}% do limite: os mais antigos vão para o disco.`);
  return reasons.length ? { tone: 'warn', why: reasons.join(' ') } : { tone: '', why: '' };
}

function draw() {
  if (!host) return;
  const m = last;
  const share = m?.memoria_computador ? Math.round((m.programa_ram / m.memoria_computador) * 100) : null;
  const { tone, why } = toneOf(m);
  host.className = ['ps-sum', tone && `tone-${tone}`].filter(Boolean).join(' ');
  host.dataset.tone = tone || 'ok';
  const text = m
    ? `RAM ${fmt.bytes(m.programa_ram)}${share === null ? '' : ` (${share}%)`} · Resultados ${fmt.bytes(m.resultados_ram)} de ${fmt.bytes(m.limite_resultados)}`
    : 'Lendo a memória…';
  const title = [why, 'Abrir o painel de desempenho'].filter(Boolean).join('\n');
  host.replaceChildren(
    h('button', {
      type: 'button', class: 'ps-main', title,
      onclick: () => import('./perf_panel.js').then((p) => p.openPanel()),
    }, icon(tone ? 'alert' : 'gauge', 12), h('span', { class: 'ellipsis' }, text)),
    h('button', {
      type: 'button', class: 'ps-clear', disabled: store.running,
      title: store.running ? 'Espere a execução terminar' : 'Limpar: apaga os resultados guardados de todos os fluxos',
      onclick: () => import('./perf_memory.js').then((p) => p.clearAll()).then(() => tick()),
    }, icon('trash', 12), 'Limpar'),
    h('button', {
      type: 'button', class: 'ps-close', 'aria-label': 'Tirar o resumo da barra de status',
      title: 'Tirar o resumo (o painel de desempenho e o menu Exibir põem de volta)',
      onclick: () => showStatusSummary(false),
    }, '×'));
}

async function tick() {
  if (!host || host.hidden || document.hidden) return;
  try { last = await api.programMemory(); } catch { return; }
  draw();
}

function apply() {
  if (!host) return;
  const show = statusSummaryOn();
  host.hidden = !show;
  clearInterval(timer);
  timer = null;
  if (!show) return;
  draw();
  tick();
  timer = setInterval(tick, EVERY);
}

/** Põe o lugar do resumo no começo do lado direito da barra de status (sem empurrar o que já está nela). */
export function mountStatusSummary(parent) {
  host = h('span', { class: 'ps-sum', role: 'status', hidden: true });
  parent.prepend(host);
  apply();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
  on('running', draw);
  on('memory:cleared', tick);
}
