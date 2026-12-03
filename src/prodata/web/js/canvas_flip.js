// Desempenho nas caixas (spec 051, RF-5111..5116): o botão de virar, o verso da caixa e Virar todas na barra do canvas.
// O verso fica no cartão, de costas; virar só troca a classe no elemento que já existe, para o giro acontecer.

import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { nodeResult, on, store } from './store.js';
import { nodeEls } from './canvas_state.js';
import { allFlipped, flipAll, flipOn, isFlipped, toggleFlip } from './perf_state.js';

const ORIGINS = {
  executed: 'executada', cache: 'do cache', frozen: 'do ponto de cache', held: 'pulada pelo cache', disk: 'do disco',
};
const APPROX = 'Aproximado: medido pelo programa inteiro, inclui o que outras partes usaram ao mesmo tempo';
const EXACT = 'Exato: a caixa rodou num processo separado, só dela';

/** A maior entrada da caixa, em linhas: o mesmo critério do aviso "linhas se multiplicaram" (engine/perf_warnings.py). */
function biggestInput(id) {
  let best = 0;
  for (const e of store.workflow?.edges || []) {
    if (e.target !== id) continue;
    const anchor = nodeResult(e.source)?.anchors?.[e.sourceHandle];
    if (anchor?.kind === 'data') best = Math.max(best, anchor.row_count || 0);
  }
  return best;
}

/** Os números do verso de uma caixa, ou `{ state: 'none' }` antes de executar. */
export function backNumbers(id) {
  const res = nodeResult(id);
  if (!res || res.status === 'skipped' || res.status === 'disabled') return { state: 'none' };
  const warnings = (store.execution?.perf_warnings || []).filter((w) => w.node_id === id).map((w) => w.text);
  if (res.status === 'error') {
    return { state: 'error', ms: res.elapsed_ms || 0, reason: String(res.error || 'Erro').split('\n')[0].slice(0, 90), warnings };
  }
  const m = res.metrics || {};
  const ports = Object.values(m.ports || {});
  const ram = ports.reduce((s, p) => s + (p.in_memory ? p.bytes : 0), 0);
  const disk = ports.reduce((s, p) => s + (!p.in_memory && p.on_disk ? p.bytes : 0), 0);
  const rowsIn = m.input_rows || 0;
  const biggest = biggestInput(id) || rowsIn;
  const rowsOut = ports.reduce((s, p) => s + (p.rows || 0), 0);
  return {
    state: 'ok', ms: res.elapsed_ms || 0, ram, disk, total: ram + disk, peak: m.peak_delta || 0, exact: !!m.peak_exact,
    rowsIn, biggest, rowsOut, multiplied: biggest > 0 && rowsOut > 2 * biggest, origin: m.origin || (res.status === 'cached' ? 'cache' : 'executed'),
    warnings,
  };
}

/** Para a chave de redesenho da caixa: muda quando a opção ou os números do verso mudam (não o lado virado). */
export const flipKey = (id) => (flipOn() ? JSON.stringify(backNumbers(id)) : null);

/** O botão de virar no canto do cartão (RF-5112). Não seleciona nem arrasta a caixa. */
export function flipButton(n) {
  if (!flipOn()) return null;
  const name = n.label || n.type;
  return h('button', {
    type: 'button', class: 'node-flip', 'aria-pressed': String(isFlipped(n.id)),
    title: isFlipped(n.id) ? 'Voltar para a frente da caixa' : 'Ver o desempenho desta caixa',
    'aria-label': `Desempenho de ${name}`,
    onclick: (ev) => { ev.stopPropagation(); toggleFlip(n.id); },
    onpointerdown: (ev) => ev.stopPropagation(),
  }, icon('gauge', 12));
}

const pct = (part, total) => (total > 0 ? `${(part / total) * 100}%` : '0%');

function memoryBar(b) {
  const title = b.total
    ? `Resultado: ${fmt.bytes(b.total)} · ${fmt.bytes(b.ram)} na memória (RAM) · ${fmt.bytes(b.disk)} só no disco (na hora da execução)`
    : 'Esta caixa não guarda resultado';
  return h('div', { class: 'nb-mem', title },
    h('span', { class: 'nb-bar', role: 'img', 'aria-label': title },
      h('span', { class: 'nb-ram', style: { width: pct(b.ram, b.total) } }),
      h('span', { class: 'nb-disk', style: { width: pct(b.disk, b.total) } })),
    h('span', { class: 'nb-total' }, b.total ? fmt.bytes(b.total) : '—'));
}

function warnBadge(b) {
  if (!b.warnings?.length) return null;
  return h('span', { class: 'nb-warn', title: b.warnings.join('\n') }, icon('alert', 10), String(b.warnings.length));
}

/** O verso (RF-5113, RF-5114): o mesmo tamanho da frente; recolhida, só o tempo e a barra. */
export function nodeBack(n) {
  if (!flipOn()) return null;
  const b = backNumbers(n.id);
  const compact = !!n.collapsed;
  const time = (label) => h('span', { class: 'nb-time', title: label }, icon('clock', 11), fmt.ms(b.ms));
  let body;
  if (b.state === 'none') {
    body = [h('span', { class: 'nb-empty' }, compact ? '—' : 'Ainda não executada')];
  } else if (b.state === 'error') {
    body = compact ? [time('Tempo até o erro')] : [
      h('div', { class: 'nb-row' }, time('Tempo até o erro'), h('span', { class: 'nb-origin err' }, 'erro'), warnBadge(b)),
      h('div', { class: 'nb-reason', title: b.reason }, b.reason)];
  } else if (compact) {
    body = [time('Tempo da última execução'), memoryBar(b)];
  } else {
    const ratio = b.biggest > 0 ? b.rowsOut / b.biggest : 0;
    const several = b.biggest !== b.rowsIn; // mais de uma entrada: a seta compara com a maior, como o aviso
    const said = `${fmt.int(b.rowsIn)} linhas entraram${several ? ` (a maior entrada: ${fmt.int(b.biggest)})` : ''} e ${fmt.int(b.rowsOut)} saíram`;
    body = [
      h('div', { class: 'nb-row' }, time('Tempo da última execução'),
        h('span', { class: ['nb-origin', b.origin], title: `Origem do resultado: ${ORIGINS[b.origin] || b.origin}` }, ORIGINS[b.origin] || b.origin),
        warnBadge(b)),
      memoryBar(b),
      h('div', { class: 'nb-row nb-small' },
        h('span', {
          class: ['nb-rows', b.multiplied && 'up'],
          title: b.multiplied ? `As linhas se multiplicaram: ${said}` : said,
        }, `${fmt.compact(b.biggest)} → ${fmt.compact(b.rowsOut)}`,
        b.multiplied ? h('b', {}, ` ×${fmt.number(ratio, ratio >= 10 || Number.isInteger(Math.round(ratio * 10) / 10) ? 0 : 1)}`) : null),
        b.peak > 0 ? h('span', { class: 'nb-peak', title: `Pico de memória durante a caixa. ${b.exact ? EXACT : APPROX}.` },
          `${b.exact ? '' : '~'}${fmt.bytes(b.peak)}`) : null),
    ];
  }
  // O clique sem arrastar abre o painel na caixa (RF-5115): tratado no canvas, que segura o ponteiro durante o gesto.
  return h('div', {
    class: ['node-back', compact && 'compact'], 'aria-hidden': String(!isFlipped(n.id)),
    title: 'Clique para ver os detalhes no painel de desempenho',
  }, ...body);
}

/** Depois de virar uma ou todas: troca a classe nas caixas que já estão na tela (a animação acontece aqui). */
export function applyFlip() {
  for (const [id, { el }] of nodeEls) {
    const flipped = isFlipped(id);
    el.classList.toggle('flipped', flipped);
    const btn = el.querySelector(':scope > .node-flip');
    if (btn) {
      btn.setAttribute('aria-pressed', String(flipped));
      btn.title = flipped ? 'Voltar para a frente da caixa' : 'Ver o desempenho desta caixa';
    }
    el.querySelector(':scope > .node-back')?.setAttribute('aria-hidden', String(!flipped));
  }
}

/** Virar todas / Desvirar todas na barra do canvas (RF-5112), só com a opção ligada. Atalho P. */
export function flipToolbarButton() {
  const el = button({ icon: 'gauge', variant: 'ghost', onClick: flipAll });
  el.classList.add('flip-all');
  const draw = () => {
    const all = allFlipped();
    el.hidden = !flipOn();
    el.title = `${all ? 'Desvirar todas as caixas' : 'Virar todas: o desempenho de cada caixa'} (P)`;
    el.setAttribute('aria-label', all ? 'Desvirar todas as caixas' : 'Virar todas as caixas');
    el.setAttribute('aria-pressed', String(all));
  };
  on('flip', draw);
  on('workflow:loaded', draw);
  on('workflow:changed', draw);
  draw();
  return el;
}
