// Desempenho nas caixas (spec 051, RF-5111..5116): o botão de virar, o verso da caixa e Virar todas na barra do canvas.
// O verso fica no cartão, de costas; virar só troca a classe no elemento que já existe, para o giro acontecer.

import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { nodeResult, on, store } from './store.js';
import { nodeEls } from './canvas_state.js';
import { allFlipped, flipAll, flipOn, isFlipped, toggleFlip } from './perf_state.js';
import { datetimeFacts } from './datetime_recipes.js';
import { multirowFacts } from './multirow_recipes.js';

const ORIGINS = {
  executed: 'executada', cache: 'do cache', frozen: 'do ponto de cache', held: 'pulada pelo cache', disk: 'do disco',
};
const APPROX = 'Aproximado: medido pelo programa inteiro, inclui o que outras partes usaram ao mesmo tempo';
const EXACT = 'Exato: a caixa rodou num processo separado, só dela';

// Caixas que empilham as entradas: a saída é a soma delas, e isso não é multiplicar (engine/perf_warnings.py, STACKING).
const STACKING = new Set(['transform.union']);

/** As linhas de cada entrada da caixa (vários fios no mesmo ponto contam um a um). */
function inputRows(id) {
  const rows = [];
  for (const e of store.workflow?.edges || []) {
    if (e.target !== id) continue;
    const anchor = nodeResult(e.source)?.anchors?.[e.sourceHandle];
    if (anchor?.kind === 'data') rows.push(anchor.row_count || 0);
  }
  return rows;
}

/** Com o que comparar a saída: a soma no Union, a maior entrada nas outras. O mesmo critério do aviso. */
const baselineOf = (type, rows) => (!rows.length ? 0 : STACKING.has(type) ? rows.reduce((a, b) => a + b, 0) : Math.max(...rows));

const sizeOf = (res) => Object.values(res?.metrics?.ports || {}).reduce((s, p) => s + p.bytes, 0);
const maxima = new WeakMap(); // por relatório: a caixa mais lenta e o maior resultado do fluxo

/** As referências das pilhas (RF-5113): o maior tempo entre as executadas e o maior resultado do fluxo. */
function flowMaxima() {
  const report = store.execution;
  if (!report) return { ms: 0, bytes: 0 };
  if (!maxima.has(report)) {
    const results = Object.values(report.node_results || {});
    maxima.set(report, {
      ms: Math.max(0, ...results.filter((r) => r.status === 'executed').map((r) => r.elapsed_ms || 0)),
      bytes: Math.max(0, ...results.map(sizeOf)),
    });
  }
  return maxima.get(report);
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
  const type = store.workflow?.nodes?.find((x) => x.id === id)?.type || '';
  const inputs = inputRows(id);
  const biggest = baselineOf(type, inputs) || rowsIn;
  // a saída U do Join repete L, J e R empilhadas: não entra na conta do que saiu, e o "multiplicou" olha a maior porta
  const rowsOut = Object.entries(m.ports || {}).reduce((s, [k, p]) => s + (k === 'U' ? 0 : p.rows || 0), 0);
  const topPort = Math.max(0, ...ports.map((p) => p.rows || 0)); // linhas da maior porta de saída
  const top = flowMaxima();
  const executed = res.status === 'executed';
  return {
    state: 'ok', ms: res.elapsed_ms || 0, executed, ram, disk, total: ram + disk, peak: m.peak_delta || 0, exact: !!m.peak_exact,
    rowsIn, biggest, rowsOut, topPort, inputs: inputs.length, stacking: STACKING.has(type), multiplied: biggest > 0 && topPort > 2 * biggest, origin: m.origin || (executed ? 'executed' : 'cache'),
    // as pilhas: esta caixa em relação à mais lenta e ao maior resultado do fluxo
    timeShare: executed && top.ms > 0 ? (res.elapsed_ms || 0) / top.ms : 0,
    memShare: top.bytes > 0 ? (ram + disk) / top.bytes : 0,
    slowest: top.ms, largest: top.bytes,
    warnings,
    // o que a caixa Data e hora fez (spec 062) e as linhas sem a vizinha da Multi-Row (spec 063)
    facts: [...datetimeFacts(res.extra?.datetime), ...multirowFacts(res.extra?.multirow)].map((f) => f.text),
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

const MIN_FILL = 0.06; // com valor, a pilha nunca some de vez
const fill = (share) => (share > 0 ? Math.max(MIN_FILL, Math.min(1, share)) : 0);
const pctText = (share) => `${fmt.number(share * 100, share < 0.1 && share > 0 ? 1 : 0)}%`;

/** As duas pilhas verticais (RF-5113): tempo e memória, cada uma em relação à maior do fluxo. */
function stacks(b) {
  const timeTitle = !b.executed ? 'Tempo: veio do cache, não executou agora'
    : `Tempo: ${fmt.ms(b.ms)}, ${pctText(b.timeShare)} da mais lenta do fluxo (${fmt.ms(b.slowest)})`;
  const memTitle = b.total
    ? `Memória: ${fmt.bytes(b.total)}, ${pctText(b.memShare)} do maior resultado do fluxo (${fmt.bytes(b.largest)}) · ${fmt.bytes(b.ram)} na RAM · ${fmt.bytes(b.disk)} só no disco`
    : 'Memória: esta caixa não guarda resultado';
  const memFill = fill(b.memShare);
  const ramPart = b.total ? memFill * (b.ram / b.total) : 0;
  return h('div', { class: 'nb-stacks' },
    h('span', { class: 'nb-col', title: timeTitle }, icon('clock', 9),
      h('span', { class: ['nb-stack', 'time', !b.executed && 'cached'], role: 'img', 'aria-label': timeTitle },
        h('span', { class: 'nb-fill', style: { height: `${fill(b.timeShare) * 100}%` } }))),
    h('span', { class: 'nb-col', title: memTitle }, icon('database', 9),
      h('span', { class: 'nb-stack mem', role: 'img', 'aria-label': memTitle },
        h('span', { class: 'nb-disk', style: { height: `${memFill * 100}%` } }),
        h('span', { class: 'nb-ram', style: { height: `${ramPart * 100}%` } }))));
}

function warnBadge(b) {
  if (!b.warnings?.length) return null;
  return h('span', { class: 'nb-warn', title: b.warnings.join('\n') }, icon('alert', 10), String(b.warnings.length));
}

/** O verso (RF-5113, RF-5114): o mesmo tamanho da frente; recolhida, só as pilhas e o tempo. */
export function nodeBack(n) {
  if (!flipOn()) return null;
  const b = backNumbers(n.id);
  const compact = !!n.collapsed;
  // com as pilhas à vista, o relógio já está em cima da pilha do tempo: o número vai sem ícone
  const time = (label, withIcon = false) => h('span', { class: 'nb-time', title: label }, withIcon ? icon('clock', 11) : null, fmt.ms(b.ms));
  let body;
  if (b.state === 'none') {
    body = [h('span', { class: 'nb-empty' }, compact ? '—' : 'Ainda não executada')];
  } else if (b.state === 'error') {
    body = compact ? [time('Tempo até o erro')] : [h('div', { class: 'nb-text' },
      h('div', { class: 'nb-row' }, time('Tempo até o erro', true), h('span', { class: 'nb-origin err' }, 'erro'), warnBadge(b)),
      h('div', { class: 'nb-reason', title: b.reason }, b.reason))];
  } else if (compact) {
    body = [stacks(b), h('span', { class: 'nb-time', title: 'Tempo da última execução' }, fmt.ms(b.ms))];
  } else {
    const ratio = b.biggest > 0 ? b.topPort / b.biggest : 0;
    const several = b.biggest !== b.rowsIn; // mais de uma entrada: a seta compara com a maior, como o aviso
    const from = b.stacking && b.inputs > 1 ? ` de ${b.inputs} entradas, empilhadas` : several ? ` (a maior entrada: ${fmt.int(b.biggest)})` : '';
    const said = `${fmt.int(b.rowsIn)} linhas entraram${from} e ${fmt.int(b.rowsOut)} saíram`;
    const size = b.total ? (b.disk ? `${fmt.bytes(b.total)} · ${fmt.bytes(b.disk)} no disco` : fmt.bytes(b.total)) : 'sem resultado';
    body = [stacks(b), h('div', { class: 'nb-text' },
      h('div', { class: 'nb-row' }, time(b.executed ? 'Tempo da última execução' : 'Tempo quando executou de verdade'),
        b.origin !== 'executed' ? h('span', { class: ['nb-origin', b.origin], title: `Origem do resultado: ${ORIGINS[b.origin] || b.origin}` }, ORIGINS[b.origin] || b.origin) : null,
        warnBadge(b)),
      h('div', { class: 'nb-row nb-small' },
        h('span', { class: 'nb-size', title: 'Tamanho do resultado (e quanto ficou só no disco)' }, size),
        b.peak > 0 ? h('span', { class: 'nb-peak', title: `Pico de memória durante a caixa. ${b.exact ? EXACT : APPROX}.` },
          icon('gauge', 10), `${b.exact ? '' : '~'}${fmt.bytes(b.peak)}`) : null),
      h('div', { class: 'nb-row nb-small' },
        h('span', { class: ['nb-rows', b.multiplied && 'up'], title: b.multiplied ? `As linhas se multiplicaram: ${said}` : said },
          `${fmt.compact(b.biggest)} → ${fmt.compact(b.rowsOut)}`,
          b.multiplied ? h('b', {}, ` ×${fmt.number(ratio, ratio >= 10 || Number.isInteger(Math.round(ratio * 10) / 10) ? 0 : 1)}`) : null)),
      b.facts.length ? h('div', { class: 'nb-row nb-small nb-facts', title: b.facts.join(' · ') }, b.facts.join(' · ')) : null)];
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
