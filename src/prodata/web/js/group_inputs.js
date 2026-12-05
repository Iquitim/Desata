// Entradas de um ponto de várias entradas (spec 060, RF-6042): a lista dos fios na ordem, para reordenar, ver os dados
// que chegam e desligar. A ordem é a das linhas no Union e a das tabelas no Multiple Join (a #1 é a base).

import { removeEdge, reorderGroup } from './actions.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { openResultsOnClick } from './layout.js';
import { groupEdges, inputGroups, inspect, node, store, toolOf } from './store.js';

const sourceName = (e) => {
  const from = node(e.source);
  const spec = toolOf(from);
  const many = (spec?.outputs || []).length > 1;
  const port = spec?.outputs.find((p) => p.id === e.sourceHandle);
  return `${from?.label || spec?.name || e.source}${many && port ? ` [${port.label}]` : ''}`;
};

function rowsOf(e) {
  const tele = store.execution?.edge_telemetry?.[e.id];
  return tele && !store.pending.has(e.source) && tele.kind === 'data' ? `${fmt.int(tele.row_count)} linha(s)` : '';
}

function move(n, g, edges, from, to) {
  if (to < 0 || to >= edges.length || from === to) return;
  const ids = edges.map((e) => e.id);
  const [moved] = ids.splice(from, 1);
  ids.splice(to, 0, moved);
  reorderGroup(n.id, g.id, ids);
}

function entryRow(n, g, edges, e, i, { base }) {
  const row = h('li', {
    class: 'gi-row', draggable: 'true', dataset: { edge: e.id, index: String(i) },
    ondragstart: (ev) => { ev.dataTransfer.setData('text/x-gi', String(i)); ev.dataTransfer.effectAllowed = 'move'; row.classList.add('dragging'); },
    ondragend: () => row.classList.remove('dragging'),
    ondragover: (ev) => { if (ev.dataTransfer.types.includes('text/x-gi')) { ev.preventDefault(); row.classList.add('over'); } },
    ondragleave: () => row.classList.remove('over'),
    ondrop: (ev) => {
      ev.preventDefault();
      row.classList.remove('over');
      move(n, g, edges, Number(ev.dataTransfer.getData('text/x-gi')), i);
    },
  },
  h('span', { class: 'gi-grip', 'aria-hidden': 'true' }, icon('grip', 12)),
  h('span', { class: 'gi-num' }, `#${i + 1}`),
  h('span', { class: 'gi-text' },
    h('span', { class: 'gi-name ellipsis', title: sourceName(e) }, sourceName(e),
      base && i === 0 ? h('span', { class: 'gi-base' }, 'base') : null),
    h('span', { class: 'gi-rows' }, rowsOf(e))),
  h('span', { class: 'gi-actions' },
    button({ icon: 'arrow-up', title: 'Subir na ordem', variant: 'ghost', size: 'sm', disabled: i === 0, onClick: () => move(n, g, edges, i, i - 1) }),
    button({ icon: 'arrow-down', title: 'Descer na ordem', variant: 'ghost', size: 'sm', disabled: i === edges.length - 1, onClick: () => move(n, g, edges, i, i + 1) }),
    button({ icon: 'eye', title: 'Ver os dados que chegam', variant: 'ghost', size: 'sm',
      onClick: () => { inspect(e.source, e.sourceHandle, { nodeId: n.id, port: e.targetHandle }); openResultsOnClick(); } }),
    button({ icon: 'x', title: 'Desligar esta entrada', variant: 'ghost', size: 'sm', onClick: () => removeEdge(e.id) })));
  return row;
}

/** O bloco Entradas do painel da caixa, para cada ponto de várias entradas dela. `base`: a #1 tem papel próprio. */
export function groupInputsBlock(n, { base = false } = {}) {
  const groups = [...inputGroups(n).values()];
  if (!groups.length) return null;
  return h('div', { class: 'pad gi-wrap' }, groups.map((g) => {
    const edges = groupEdges(n.id, g.id);
    return h('section', { class: 'gi-block', dataset: { group: g.id } },
      h('div', { class: 'row space-between' },
        h('h4', { class: 'gi-title' }, 'Entradas'),
        h('span', { class: 'gi-count' }, `${edges.length} de até ${g.members.length}`)),
      edges.length
        ? h('ol', { class: 'gi-list' }, edges.map((e, i) => entryRow(n, g, edges, e, i, { base })))
        : null,
      h('p', { class: 'field-help' }, icon('info', 12), edges.length < 2
        ? ' Ligue quantos fios quiser no ponto de entrada da caixa. Cada fio ganha um número: a ordem dos fios é a ordem das entradas.'
        : ' Arraste as linhas ou use ↑ ↓ para mudar a ordem.'));
  }));
}
