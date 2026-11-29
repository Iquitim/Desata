// Faixa do título acima da tabela (spec 057, RF-5732..5734): "A linha 1 parece um título… · Usar". Nada muda
// sozinho: só com Usar. Dispensar esconde a faixa daquela fonte e aba neste computador. Na vista Dados, Usar fica
// lembrado e a próxima caixa criada daquela fonte (e aba) já vem com a tabela começando na linha certa.

import { button, h, persist, storage } from './dom.js';
import { icon } from './icons.js';

const DISMISSED = 'prodata.titulo.dispensado';
const REMEMBERED = 'prodata.titulo.usar';
const key = (dataset, sheet) => `${dataset}#${sheet || ''}`;

export const dismissed = (dataset, sheet) => (storage(DISMISSED, []) || []).includes(key(dataset, sheet));

function dismiss(dataset, sheet) {
  persist(DISMISSED, [...new Set([...(storage(DISMISSED, []) || []), key(dataset, sheet)])].slice(-200));
}

/** `Pular linhas iniciais` lembrado na vista Dados para esta fonte e aba, ou null. */
export const rememberedSkip = (dataset, sheet) => (storage(REMEMBERED, {}) || {})[key(dataset, sheet)] ?? null;

export function rememberSkip(dataset, sheet, skip) {
  persist(REMEMBERED, { ...(storage(REMEMBERED, {}) || {}), [key(dataset, sheet)]: skip });
}

/** Configuração de uma caixa nova com o que foi lembrado (só quando a caixa ainda não diz nada). */
export function withHeaderHint(dataset, sheet, config = {}) {
  const skip = rememberedSkip(dataset, sheet);
  return skip !== null && config.skip_rows === undefined ? { ...config, skip_rows: skip } : config;
}

/**
 * A faixa. `guess`: `{ skip_rows, title }` do servidor; `onUse(skip)` aplica. Devolve null quando não há o que
 * sugerir ou a pessoa dispensou.
 */
export function headerBanner(guess, { dataset, sheet, onUse, useLabel = 'Usar' }) {
  if (!guess || dismissed(dataset, sheet)) return null;
  const k = guess.skip_rows;
  const what = k === 1 ? 'A linha 1 parece um título' : `As linhas 1 a ${k} parecem título ou observação`;
  const el = h('div', { class: 'header-hint', role: 'status' },
    icon('info', 15),
    h('span', { class: 'header-hint-text' },
      h('b', {}, what), guess.title ? ` (“${guess.title}”).` : '.', ` A tabela começa na linha ${k + 1}.`),
    button({ label: useLabel, icon: 'check', size: 'sm', variant: 'primary', onClick: () => { el.remove(); onUse(k); } }),
    button({ label: 'Dispensar', size: 'sm', variant: 'ghost', onClick: () => { dismiss(dataset, sheet); el.remove(); } }));
  return el;
}
