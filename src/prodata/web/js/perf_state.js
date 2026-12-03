// Desempenho na tela (spec 051): as opções de Exibir (lembradas neste computador) e o lado de cada caixa (só da tela:
// não vai no arquivo do fluxo nem marca "não salvo").

import { persist, storage } from './dom.js';
import { emit, store } from './store.js';

const FLIP_KEY = 'prodata.view.flip';
let flipEnabled = storage(FLIP_KEY, false) === true;
const flipped = new Set();

/** Exibir → Desempenho nas caixas (RF-5111): desligado, a caixa e a barra ficam como sempre. */
export const flipOn = () => flipEnabled;

export function setFlipOn(value) {
  flipEnabled = !!value;
  persist(FLIP_KEY, flipEnabled);
  if (!flipEnabled) flipped.clear();
  emit('flip');
}

export const isFlipped = (id) => flipEnabled && flipped.has(id);

export function toggleFlip(id) {
  if (flipped.has(id)) flipped.delete(id);
  else flipped.add(id);
  emit('flip');
}

/** As caixas do fluxo aberto estão todas viradas? */
export function allFlipped() {
  const nodes = store.workflow?.nodes || [];
  return nodes.length > 0 && nodes.every((n) => flipped.has(n.id));
}

/** Virar todas (RF-5112): se todas já estão viradas, desvira. */
export function flipAll() {
  if (!flipEnabled) return;
  if (allFlipped()) flipped.clear();
  else for (const n of store.workflow?.nodes || []) flipped.add(n.id);
  emit('flip');
}

// ------------------------------------------------------------------ mapa de calor (RF-5131..5134)

const HEAT_KEY = 'prodata.view.heat';
export const HEAT_METRICS = { time: 'Tempo', memory: 'Memória', rows: 'Linhas' };
let heat = HEAT_METRICS[storage(HEAT_KEY, null)] ? storage(HEAT_KEY, null) : null;

/** A métrica do mapa de calor, ou `null` (desligado, o padrão). */
export const heatMetric = () => heat;

export function setHeatMetric(metric) {
  heat = HEAT_METRICS[metric] ? metric : null;
  persist(HEAT_KEY, heat);
  emit('heat');
}
