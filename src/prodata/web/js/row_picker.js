// "Outra linha" (spec 063, RF-6321..6323): a referência a qualquer distância, sem decorar a escrita.
// A pessoa escolhe a direção, a distância e a coluna, vê na régua de qual linha vem o valor e insere [Row-2:valor].

import { button, h } from './dom.js';
import { icon } from './icons.js';

export const MAX_DISTANCE = 100;
const RULER = 3; // a régua mostra da linha −3 à +3

const clamp = (k) => Math.min(MAX_DISTANCE, Math.max(1, Math.round(Number(k)) || 1));
const lines = (k) => (k === 1 ? '1 linha' : `${k} linhas`);

/** O texto que entra na fórmula: `[Row-2:valor]`. */
export const rowRef = (direction, distance, column) => `[Row${direction === 'below' ? '+' : '-'}${clamp(distance)}:${column}]`;

/** "o valor de 2 linhas acima" */
export const rowPhrase = (direction, distance, column) => `o ${column ? `[${column}]` : 'valor'} de ${lines(clamp(distance))} ${direction === 'below' ? 'abaixo' : 'acima'}`;

/** A dica da referência no editor (RF-6323): "2 linhas acima, no mesmo grupo". Fora do limite, o erro. */
export function rowTip(text, grouped = false) {
  const m = /^\[Row([+-])(\d+):([^\]]+)\]$/i.exec(String(text || '').trim());
  if (!m) return '';
  const k = Number(m[2]);
  if (k === 0 || k > MAX_DISTANCE) return `A distância precisa estar entre 1 e ${MAX_DISTANCE} linhas.`;
  return `[${m[3].trim()}] de ${lines(k)} ${m[1] === '+' ? 'abaixo' : 'acima'}, ${grouped ? 'no mesmo grupo' : 'na tabela inteira'}`;
}

/**
 * As casas da régua, de cima para baixo: `{ offset, label, kind }`. A linha atual é `current`; a escolhida, `picked`.
 * Além de 3, a régua corta com "…" e mostra a escolhida na ponta.
 */
export function rulerCells(direction, distance) {
  const k = clamp(distance);
  const picked = direction === 'below' ? k : -k;
  const cells = [];
  for (let o = -RULER; o <= RULER; o += 1) cells.push({ offset: o, label: o === 0 ? 'esta linha' : `${o > 0 ? '+' : '−'}${Math.abs(o)}`, kind: o === 0 ? 'current' : o === picked ? 'picked' : '' });
  if (Math.abs(picked) > RULER) {
    const far = { offset: picked, label: `${picked > 0 ? '+' : '−'}${k}`, kind: 'picked' };
    const gap = { offset: null, label: '…', kind: 'gap' };
    return picked < 0 ? [far, gap, ...cells.slice(1)] : [...cells.slice(0, -1), gap, far];
  }
  return cells;
}

let open = null;

/** O painel, logo abaixo do botão. `insert(texto)` escreve no cursor do editor. */
export function openRowPicker(anchor, columns, insert) {
  open?.close();
  const cols = columns();
  const state = { direction: 'above', distance: 1, column: cols[0]?.name || '' };
  const ruler = h('div', { class: 'rp-ruler', role: 'img' });
  const phrase = h('p', { class: 'rp-phrase' });
  const distance = h('input', { class: 'input input-sm rp-distance', type: 'number', min: 1, max: MAX_DISTANCE, value: 1, 'aria-label': 'Quantas linhas de distância' });
  const column = h('select', { class: 'input input-sm', 'aria-label': 'Coluna' },
    cols.length ? cols.map((c) => h('option', { value: c.name }, c.name)) : h('option', { value: '' }, 'Execute o fluxo para ver as colunas'));
  const side = (value, label, iconName) => h('button', { type: 'button', class: 'segment', dataset: { direction: value }, onclick: () => { state.direction = value; draw(); } }, icon(iconName, 12), label);
  const sides = h('div', { class: 'segmented rp-sides', role: 'group', 'aria-label': 'Direção' }, side('above', 'Acima', 'arrow-up'), side('below', 'Abaixo', 'arrow-down'));
  const add = button({ icon: 'plus', label: 'Inserir', size: 'sm', variant: 'primary', onClick: () => { if (state.column) { insert(rowRef(state.direction, state.distance, state.column)); close(); } } });
  const draw = () => {
    sides.querySelectorAll('.segment').forEach((b) => b.classList.toggle('active', b.dataset.direction === state.direction));
    ruler.replaceChildren(...rulerCells(state.direction, state.distance).map((c) => h('span', { class: ['rp-cell', c.kind && `rp-${c.kind}`] }, c.label)));
    ruler.setAttribute('aria-label', `O valor vem de ${lines(clamp(state.distance))} ${state.direction === 'below' ? 'abaixo' : 'acima'}`);
    phrase.replaceChildren(h('code', {}, rowRef(state.direction, state.distance, state.column || 'coluna')), `, ${rowPhrase(state.direction, state.distance, state.column)}`);
    add.disabled = !state.column;
  };
  distance.addEventListener('input', () => { state.distance = clamp(distance.value); draw(); });
  distance.addEventListener('change', () => { distance.value = String(state.distance); });
  column.addEventListener('change', () => { state.column = column.value; draw(); });
  const el = h('div', { class: 'row-picker', role: 'dialog', 'aria-label': 'Outra linha' },
    h('div', { class: 'rp-head' }, h('b', {}, 'Outra linha'), h('span', { class: 'field-help' }, 'De qual linha vem o valor')),
    h('div', { class: 'rp-grid' },
      h('label', { class: 'field-label' }, 'Direção'), sides,
      h('label', { class: 'field-label' }, 'Distância'), h('div', { class: 'row' }, distance, h('span', { class: 'field-help' }, `linhas (1 a ${MAX_DISTANCE})`)),
      h('label', { class: 'field-label' }, 'Coluna'), column),
    ruler, phrase,
    h('div', { class: 'row space-between' }, button({ label: 'Cancelar', size: 'sm', variant: 'ghost', onClick: () => close() }), add));
  const outside = (e) => { if (!el.contains(e.target) && e.target !== anchor) close(); };
  const keys = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  function close() { el.remove(); document.removeEventListener('pointerdown', outside, true); open = null; }
  el.addEventListener('keydown', keys);
  (anchor.closest('dialog') || document.body).append(el);
  const r = anchor.getBoundingClientRect();
  const w = Math.min(300, innerWidth - 16);
  el.style.left = `${Math.max(8, Math.min(r.left, innerWidth - w - 8))}px`;
  el.style.top = `${Math.max(8, Math.min(r.bottom + 4, innerHeight - 330))}px`;
  document.addEventListener('pointerdown', outside, true);
  open = { close };
  draw();
  distance.focus();
  distance.select();
}
