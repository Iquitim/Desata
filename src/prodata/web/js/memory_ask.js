// Leitura que não cabe na memória (spec 049, RF-4957; spec 053, RF-5302): a caixa para antes de ler e a pessoa
// escolhe Parar, Continuar assim mesmo ou Usar o modo grande volume (só quando ajuda: a fonte lê em partes). Acima do
// que cabe, o computador usa o disco como memória e tudo fica lento. A resposta vale só para a execução seguinte: na
// próxima vez, o programa pergunta de novo. O título, a dica e o limite vêm do motor (o CNPJ usa 1/4 da memória do
// computador e a dica do filtro na fonte).

import { button, h } from './dom.js';
import { icon } from './icons.js';
import { node } from './store.js';
import { openDialog } from './ui.js';

const size = (n) => (n >= 1024 ** 3
  ? `${(n / 1024 ** 3).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} GB`
  : `${Math.max(1, Math.round(n / 1024 ** 2)).toLocaleString('pt-BR')} MB`);

/**
 * A barra: a leitura contra o que cabe agora (a memória do computador fica na mensagem). Com 64 GB de memória e uma
 * leitura de alguns gigabytes, a régua do computador inteiro deixaria as duas medidas espremidas no começo. Quando o
 * que cabe é 1/4 da memória (o padrão, e sempre no CNPJ), a marca diz isso.
 */
function bar(estimate, memory, limit) {
  const quarter = Math.abs(limit * 4 - memory) <= memory * 0.01;
  const scale = Math.max(estimate, limit) * 1.15;
  const pct = Math.min(100, (estimate / scale) * 100);
  const mark = Math.min(100, (limit / scale) * 100);
  const fits = `Cabe agora: ${size(limit)}${quarter ? ' (1/4 da memória)' : ''}`;
  return h('div', { class: 'mem-bar', role: 'img', 'aria-label': `A leitura deve ocupar ${size(estimate)}; cabem ${size(limit)} de ${size(memory)} de memória` },
    h('div', { class: 'mem-track' },
      h('span', { class: ['mem-fill', estimate > limit && 'is-high'], style: { width: `${Math.max(2, pct)}%` } }),
      h('span', { class: 'mem-mark', style: { left: `${mark}%` }, title: fits })),
    h('div', { class: 'mem-legend' },  // a memória do computador já está na mensagem e na descrição da barra
      h('span', {}, `Leitura: cerca de ${size(estimate)}`),
      h('span', { class: 'mem-quarter' }, fits)));
}

/**
 * Depois de executar: as caixas que pararam com a pergunta de memória. Devolve ``{ allowed, mode }``: os ids
 * liberados (Continuar assim mesmo), ``mode: 'large'`` (Usar o modo grande volume) ou nada escolhido (Parar). Uma
 * pergunta por vez, com o nome da caixa. ``null`` quando nenhuma caixa perguntou.
 */
export async function askMemory(report) {
  const asks = Object.entries(report?.node_results || {}).filter(([, r]) => r.extra?.pergunta_memoria);
  if (!asks.length) return null;
  const [id, result] = asks[0];
  const ask = result.extra.pergunta_memoria;
  const limit = ask.limite || ask.memoria / 4;
  const label = node(id)?.label || id;
  const large = asks.some(([, r]) => r.extra.pergunta_memoria.grande_volume);
  return new Promise((resolve) => {
    let answer = { allowed: [], mode: null };
    const { close } = openDialog({
      title: ask.titulo || 'Esta leitura pode não caber na memória',
      size: 'md',
      body: h('div', { class: 'stack-sm mem-ask' },
        h('p', {}, h('b', {}, label), ': ', result.error),
        bar(ask.estimado, ask.memoria, limit),
        ask.dica ? h('p', { class: 'field-help' }, icon('info', 12), ` ${ask.dica}`) : null,
        large ? h('div', { class: 'mem-large' }, icon('stack', 14),
          h('span', {}, h('b', {}, 'Usar o modo grande volume'), ' lê e calcula em partes, sem trazer a tabela inteira para a memória. Vale só para esta execução; para sempre, escolha o modo em Execução do fluxo…')) : null,
        asks.length > 1 ? h('p', { class: 'field-help' }, `Outras ${asks.length - 1} caixa(s) também pararam: a resposta vale para todas.`) : null),
      actions: [
        button({ label: 'Parar', variant: large ? '' : 'primary', onClick: () => close() }),
        button({ label: 'Continuar assim mesmo', onClick: () => { answer = { allowed: asks.map(([n]) => n), mode: null }; close(); } }),
        large ? button({ icon: 'stack', label: 'Usar o modo grande volume', variant: 'primary', onClick: () => { answer = { allowed: [], mode: 'large' }; close(); } }) : null,
      ].filter(Boolean),
      onClose: () => resolve(answer),
    });
  });
}
