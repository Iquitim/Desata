// Janela do fluxo de exemplo (spec 074): ao abrir a demonstração ou um exemplo do guia, diz o que ele é, com um
// esquema do que ele faz. Não aparece ao reabrir as abas se aquele exemplo já foi apresentado, nem nas lições.

import { brand } from './brand.js';
import { h, persist, storage } from './dom.js';
import { icon } from './icons.js';
import { openDialog } from './ui.js';

const MUTE = 'prodata.exemplo.silenciar';
const SEEN = 'prodata.exemplo.vistos';
export const NEW_FLOW_EVENT = 'prodata:novo-fluxo';

/** Exemplo do programa: a demonstração e os exemplos do guia. As lições (licao_) têm o próprio cartão. */
export const isExample = (workflow) => workflow?.id === 'demo_pipeline_360' || String(workflow?.id || '').startsWith('exemplo_');

const SOURCE_TYPES = /^io\.(?!output)/;
const OUTPUT_TYPES = /^(io\.output|bi\.)/;

/** As caixas do fluxo em três grupos: de onde vêm os dados, o que é feito com eles e o que sai. */
export function flowParts(workflow) {
  const nodes = workflow.nodes || [];
  const label = (n) => n.label || n.type;
  return {
    sources: nodes.filter((n) => SOURCE_TYPES.test(n.type)).map(label),
    steps: nodes.filter((n) => !SOURCE_TYPES.test(n.type) && !OUTPUT_TYPES.test(n.type)).map(label),
    outputs: nodes.filter((n) => OUTPUT_TYPES.test(n.type)).map(label),
  };
}

/** Quando mostrar: `mode` true ao abrir (biblioteca, arquivo, Experimentar, primeira vez); 'retorno' ao reabrir as abas. */
export function shouldIntroduce(workflow, mode) {
  if (!mode || !isExample(workflow) || storage(MUTE, false)) return false;
  if (navigator.webdriver && !window.__exemploAviso) return false; // conferências e prints automáticos
  return mode !== 'retorno' || !storage(SEEN, []).includes(workflow.id);
}

function column(title, items, ic) {
  const shown = items.slice(0, 3);
  return h('div', { class: 'ex-col' },
    h('div', { class: 'ex-col-head' }, icon(ic, 14), h('b', {}, title)),
    h('ul', {}, shown.map((t) => h('li', {}, t)),
      items.length > shown.length ? h('li', { class: 'ex-more' }, `+ ${items.length - shown.length}`) : null,
      items.length ? null : h('li', { class: 'ex-more' }, '—')));
}

export function introduceExample(workflow, mode) {
  if (!shouldIntroduce(workflow, mode)) return null;
  persist(SEEN, [...new Set([...storage(SEEN, []), workflow.id])]);
  const parts = flowParts(workflow);
  const mute = h('input', { type: 'checkbox' });
  const arrow = () => h('span', { class: 'ex-arrow', 'aria-hidden': 'true' }, icon('chevron-right', 16));
  const body = h('div', { class: 'ex-intro' },
    h('p', { class: 'ex-lead' }, h('b', {}, workflow.name || 'Exemplo'),
      ` mostra as funcionalidades do ${brand.nome} com dados de exemplo.`),
    h('div', { class: 'ex-scheme', role: 'img', 'aria-label': 'O que o exemplo faz: de onde vêm os dados, o que é feito com eles e o que sai' },
      column('De onde vêm', parts.sources, 'database'), arrow(),
      column(`O que é feito (${parts.steps.length})`, parts.steps, 'settings'), arrow(),
      column('O que sai', parts.outputs, 'chart')),
    h('ul', { class: 'ex-tips' },
      h('li', {}, 'Mexa à vontade: o exemplo não é gravado sozinho e nada nele altera os seus fluxos.'),
      h('li', {}, 'Clique numa caixa para ver a configuração e o resultado dela.'),
      h('li', {}, 'Para começar o seu, use ', h('b', {}, 'Novo fluxo'), '.')),
    h('label', { class: 'ex-mute' }, mute, ' Não mostrar de novo'));
  const finish = () => { if (mute.checked) persist(MUTE, true); };
  const dlg = openDialog({
    title: 'Fluxo de exemplo',
    size: 'md',
    body,
    onClose: finish,
    actions: [
      h('button', { type: 'button', class: 'btn', onclick: () => { dlg.close(); document.dispatchEvent(new CustomEvent(NEW_FLOW_EVENT)); } },
        icon('file-plus', 14), ' Novo fluxo'),
      h('button', { type: 'button', class: 'btn btn-primary', onclick: () => dlg.close() }, 'Explorar o exemplo'),
    ],
  });
  dlg.el.classList.add('ex-dialog');
  dlg.el.querySelector('.dialog-footer .btn-primary')?.focus(); // Enter explora o exemplo
  return dlg;
}
