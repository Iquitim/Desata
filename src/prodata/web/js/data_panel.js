// Painel "Dados" do Designer (spec 028, RF-2806): só buscar e arrastar fontes ao canvas.
// Cadastrar, editar e excluir ficam na vista Dados; cada fonte tem o atalho "Abrir em Dados".

import { addApiNode } from './apis.js';
import { DND_DATASET, DND_SHEET } from './canvas.js';
import { dropSource } from './excel_sheets.js';
import { addQueryNode } from './connections.js';
import { allSources, KINDS, matches, sheetChildren } from './data_sources.js';
import { addInputNode } from './datasets.js';
import { addFolderNode } from './folder_sources.js';
import { addPdfNode } from './pdf_sources.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { colorOf, folders } from './organization.js';
import { on } from './store.js';

const PANEL_KINDS = ['file', 'folder', 'pdf', 'query', 'api'];

function item(source, openInData) {
  const kind = KINDS[source.kind];
  const add = () => (source.kind === 'file' ? (dropSource(source.id, source.sheet || null) || addInputNode(source.id)) : source.kind === 'folder' ? addFolderNode(source.raw) : source.kind === 'pdf' ? addPdfNode(source.raw)
    : source.kind === 'query' ? addQueryNode(source.raw) : addApiNode(source.raw));
  return h('div', {
    class: ['dataset-item', source.parentKey && 'dataset-sheet', source.gone && 'gone'], draggable: source.draggable ? 'true' : 'false',
    title: source.draggable ? 'Arraste para o canvas para criar um Input Data' : source.loop ? 'Use o + para criar um API Loop' : source.state.label,
    ondragstart: (e) => {
      if (!source.draggable) { e.preventDefault(); return; }
      e.dataTransfer.setData(DND_DATASET, source.dragValue);
      if (source.sheet) e.dataTransfer.setData(DND_SHEET, source.sheet); // a caixa já lê esta aba (spec 056)
      e.dataTransfer.effectAllowed = 'copy';
    },
  },
  h('span', { class: 'dataset-icon', style: { color: kind.color } }, icon(source.loop ? 'repeat' : source.parentKey ? 'table' : kind.icon, source.parentKey ? 14 : 16)),
  h('button', { type: 'button', class: 'dataset-main', title: 'Abrir em Dados', onclick: () => openInData(source.key) },
    h('span', { class: 'dataset-name' }, source.title),
    h('span', { class: 'dataset-meta' }, source.info.label && !source.parentKey ? `${source.name} · ${source.meta}` : source.meta)),
  h('div', { class: 'dataset-actions' },
    button({ icon: 'plus', title: source.loop ? 'Adicionar API Loop ao fluxo' : source.sheet ? `Adicionar a aba ${source.sheet} ao fluxo` : 'Adicionar ao fluxo', size: 'sm', variant: 'ghost', disabled: source.kind === 'pdf' ? !source.draggable : source.state.tone === 'err' || source.gone, onClick: add }),
    button({ icon: 'chevron-right', title: 'Abrir em Dados', size: 'sm', variant: 'ghost', onClick: () => openInData(source.key) })));
}

/** Com pastas na vista Dados, o painel agrupa por pasta, na mesma ordem; sem pastas, por tipo (spec 034). */
function groupsOf(sources) {
  const byName = (a, b) => a.title.localeCompare(b.title, 'pt-BR', { sensitivity: 'base' });
  if (!folders().length) return PANEL_KINDS.map((kind) => [KINDS[kind].title, null, sources.filter((s) => s.kind === kind)]);
  const known = new Set(folders().map((f) => f.id));
  return [
    ...folders().map((f) => [f.name, colorOf(f), sources.filter((s) => s.info.folder === f.id).sort(byName)]),
    ['Sem pasta', null, sources.filter((s) => !known.has(s.info.folder)).sort(byName)],
  ];
}

/** `openInData(key)`: leva à vista Dados com a fonte escolhida. */
export function renderSourcesPanel(root, { openInData }) {
  let query = '';
  const list = h('div', { class: 'dataset-list' });
  const draw = () => {
    // A busca acha também pelo nome da aba (spec 056, RF-5613): o arquivo aparece com as abas dele.
    const sources = allSources().filter((s) => PANEL_KINDS.includes(s.kind) && (matches(s, query) || sheetChildren(s).some((c) => c.sheet.toLowerCase().includes(query.trim().toLowerCase()))));
    list.replaceChildren(...(sources.length
      ? groupsOf(sources).flatMap(([title, color, items]) => (items.length
        ? [h('div', { class: 'panel-subtitle', style: color ? { '--folder': color } : null }, title), ...items.flatMap((s) => [item(s, openInData), ...sheetChildren(s).map((c) => item(c, openInData))])]
        : []))
      : [h('p', { class: 'muted pad' }, query ? 'Nenhuma fonte encontrada.' : 'Nenhuma fonte ainda. Cadastre na vista Dados.')]));
  };
  for (const event of ['datasets', 'queries', 'apis', 'connections', 'organization', 'folders', 'pdfs']) on(event, draw);
  root.replaceChildren(
    h('div', { class: 'pad stack-sm' },
      h('input', { type: 'search', class: 'input input-search', placeholder: 'Buscar fonte', 'aria-label': 'Buscar fonte', oninput: (e) => { query = e.target.value; draw(); } }),
      button({ icon: 'database', label: 'Gerenciar em Dados', size: 'sm', onClick: () => openInData(null) }),
      h('p', { class: 'field-help' }, 'Arraste uma fonte para o canvas, ou solte um arquivo do computador direto nele.')),
    list);
  draw();
}
