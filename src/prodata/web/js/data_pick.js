// Marcar várias fontes na vista Dados (spec 061, RF-6111; spec 066, RF-6604), igual nos Cartões e na Lista:
// Ctrl+clique, Shift+clique, Shift+↓/↑, espaço, Ctrl+A, a caixa de seleção e o retângulo do mouse. A ordem é a do
// modelo da lista (data_model), e não a do que está desenhado: na Lista, só as linhas visíveis existem na tela.

import { rangeFrom } from './lasso.js';

/** As marcadas sobrevivem a um redesenho da vista (a lista é refeita a cada mudança). */
const state = { picked: new Set(), anchor: null };
const keyboard = { anchor: null, base: [] }; // Shift+↓ / Shift+↑

let hooks = { order: () => [], selected: () => null, changed: () => {} };

/** A lista que está na tela diz a ordem das fontes, qual está aberta e o que repintar quando a marcação muda. */
export function bindPicker(next) { hooks = { ...hooks, ...next }; }

export const picked = () => [...state.picked];
export const isPicked = (key) => state.picked.has(key);
export const pickedCount = () => state.picked.size;

export function setPicked(keys, { fromKeyboard = false } = {}) {
  state.picked = new Set(keys);
  if (!fromKeyboard) keyboard.anchor = null;
  hooks.changed();
}

/** Depois de agir sobre as marcadas, a marcação acaba: a próxima ação vale só para a fonte clicada. */
export function unpick() { state.picked.clear(); }

/** As fontes que sumiram (excluídas, arquivadas fora da vista) saem das marcadas. */
export function prune(live) { for (const k of state.picked) if (!live.has(k)) state.picked.delete(k); }

/** O que vai junto ao arrastar ou mover: as marcadas, se esta for uma delas; senão, só esta. */
export const keysFor = (key) => (state.picked.has(key) ? [...state.picked] : [key]);

export function togglePick(key) {
  const next = new Set(state.picked);
  if (next.has(key)) next.delete(key); else next.add(key);
  state.anchor = key;
  setPicked([...next]);
}

/** Clique simples: abre a fonte e a marcação acaba; ela vira o ponto de partida do próximo Shift+clique. */
export function startAt(key) { state.picked.clear(); state.anchor = key; }

/** Shift+clique: da última marcada (ou da aberta) até aqui, na ordem da lista; com Ctrl, soma às marcadas. */
export function pickRange(key, add) {
  const keys = hooks.order();
  const open = hooks.selected();
  const from = keys.includes(state.anchor) ? state.anchor : keys.includes(open) ? open : key;
  const [a, b] = [keys.indexOf(from), keys.indexOf(key)].sort((x, y) => x - y);
  const range = keys.slice(a, b + 1);
  setPicked(add ? [...state.picked, ...range.filter((k) => !state.picked.has(k))] : range);
}

/** Shift+↓ / Shift+↑: do ponto de partida até onde o foco chegou. */
export function pickByKeyboard(from, to) {
  setPicked(rangeFrom(keyboard, hooks.order(), from, to, [...state.picked]), { fromKeyboard: true });
}

/** Outra tecla qualquer: o próximo Shift+seta começa de novo. */
export function resetKeyboard() { keyboard.anchor = null; }
