// Painel "Dados" do Designer (spec 028, RF-2806): só buscar e arrastar fontes ao canvas.
// Cadastrar, editar e excluir ficam na vista Dados; cada fonte tem o atalho "Abrir em Dados".
// Spec 060 (RF-6021, RF-6022): marcar várias (Ctrl/Shift+clique, a caixa de seleção, Shift+↓ ou arrastando o mouse pela
// coluna dos ícones) e colocar todas de uma vez.

import { addApiNode } from './apis.js';
import { DND_DATASET, DND_SHEET, DND_SOURCES } from './canvas.js';
import { dropSource } from './excel_sheets.js';
import { addQueryNode } from './connections.js';
import { allSources, KINDS, matches, sheetChildren } from './data_sources.js';
import { addInputNode } from './datasets.js';
import { markable, openMultiInsert, sourcesByKey } from './multi_insert.js';
import { addFolderNode } from './folder_sources.js';
import { addPdfNode } from './pdf_sources.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { attachLasso, rangeFrom } from './lasso.js';
import { flatTree } from './data_tree.js';
import { colorOf, folderPath, folders } from './organization.js';
import { on } from './store.js';

const PANEL_KINDS = ['file', 'folder', 'pdf', 'query', 'api'];

// Fontes marcadas, na ordem em que foram marcadas (a ordem das entradas no Union e no Join), e a última clicada.
let marked = [];
let anchor = null;
let redraw = () => {};
let lasso = { pending: () => false };
const keyboard = { anchor: null, base: [] }; // Shift+↓ / Shift+↑

function setMarked(keys) {
  marked = keys;
  redraw();
}

/** Ctrl+clique alterna; Shift+clique marca do último clicado até esta, na ordem da lista (RF-6021). */
function toggle(source, { range = false } = {}, visible = []) {
  if (range && anchor) {
    const keys = visible.filter(markable).map((s) => s.key);
    const [a, b] = [keys.indexOf(anchor), keys.indexOf(source.key)].sort((x, y) => x - y);
    if (a >= 0 && b >= 0) { setMarked([...marked, ...keys.slice(a, b + 1).filter((k) => !marked.includes(k))]); anchor = source.key; return; }
  }
  anchor = source.key;
  setMarked(marked.includes(source.key) ? marked.filter((k) => k !== source.key) : [...marked, source.key]);
}

function item(source, openInData, visible) {
  const kind = KINDS[source.kind];
  const can = markable(source);
  const on = marked.includes(source.key);
  const add = () => (source.kind === 'file' ? (dropSource(source.id, source.sheet || null) || addInputNode(source.id)) : source.kind === 'folder' ? addFolderNode(source.raw) : source.kind === 'pdf' ? addPdfNode(source.raw)
    : source.kind === 'query' ? addQueryNode(source.raw) : addApiNode(source.raw));
  return h('div', {
    class: ['dataset-item', source.parentKey && 'dataset-sheet', source.gone && 'gone', on && 'marked'], draggable: source.draggable ? 'true' : 'false',
    dataset: { key: source.key },
    title: source.draggable ? 'Arraste para o canvas para criar um Input Data' : source.loop ? 'Use o + para criar um API Loop' : source.state.label,
    ondragstart: (e) => {
      if (!source.draggable || lasso.pending()) { e.preventDefault(); return; } // pela coluna dos ícones, marca
      e.dataTransfer.setData(DND_DATASET, source.dragValue);
      if (source.sheet) e.dataTransfer.setData(DND_SHEET, source.sheet); // a caixa já lê esta aba (spec 056)
      if (on && marked.length > 1) e.dataTransfer.setData(DND_SOURCES, JSON.stringify(marked)); // leva todas as marcadas
      e.dataTransfer.effectAllowed = 'copy';
    },
  },
  h('span', { class: 'dataset-icon', style: { color: kind.color } },
    h('input', {
      type: 'checkbox', class: 'dataset-check', checked: on, disabled: !can, 'aria-label': `Marcar ${source.title}`,
      title: can ? 'Marcar para colocar várias no fluxo de uma vez' : source.loop ? 'O API Loop precisa de uma entrada: coloque com o +' : source.multiSheet ? 'Marque as abas, logo abaixo' : 'Esta fonte não pode ser usada agora',
      onclick: (e) => { e.preventDefault(); if (can) toggle(source, { range: e.shiftKey }, visible); },
    }),
    icon(source.loop ? 'repeat' : source.parentKey ? 'table' : kind.icon, source.parentKey ? 14 : 16)),
  h('button', {
    type: 'button', class: 'dataset-main', title: 'Abrir em Dados (Ctrl+clique marca)',
    onclick: (e) => {
      if ((e.ctrlKey || e.metaKey || e.shiftKey) && can) { toggle(source, { range: e.shiftKey }, visible); return; }
      if (!e.ctrlKey && !e.metaKey && !e.shiftKey) openInData(source.key);
    },
  },
    h('span', { class: 'dataset-name' }, source.title),
    h('span', { class: 'dataset-meta' }, source.info.label && !source.parentKey ? `${source.name} · ${source.meta}` : source.meta)),
  h('div', { class: 'dataset-actions' },
    button({ icon: 'plus', title: source.loop ? 'Adicionar API Loop ao fluxo' : source.sheet ? `Adicionar a aba ${source.sheet} ao fluxo` : 'Adicionar ao fluxo', size: 'sm', variant: 'ghost', disabled: source.kind === 'pdf' ? !source.draggable : source.state.tone === 'err' || source.gone, onClick: add }),
    button({ icon: 'chevron-right', title: 'Abrir em Dados', size: 'sm', variant: 'ghost', onClick: () => openInData(source.key) })));
}

/**
 * Com pastas na vista Dados, o painel agrupa por pasta, na mesma ordem e com as subpastas pelo caminho
 * (Financeiro › Fechamento, spec 066); sem pastas, por tipo (spec 034). As arquivadas só aparecem na busca, no fim.
 */
function groupsOf(sources, query) {
  const byName = (a, b) => a.title.localeCompare(b.title, 'pt-BR', { sensitivity: 'base' });
  const live = sources.filter((s) => !s.info.archived);
  const archived = query.trim() ? [['Arquivadas', null, sources.filter((s) => s.info.archived).sort(byName)]] : [];
  if (!folders().length) return [...PANEL_KINDS.map((kind) => [KINDS[kind].title, null, live.filter((s) => s.kind === kind)]), ...archived];
  const known = new Set(folders().map((f) => f.id));
  return [
    ...flatTree(folders()).map(({ folder: f }) => [folderPath(f.id), colorOf(f), live.filter((s) => s.info.folder === f.id).sort(byName)]),
    ['Sem pasta', null, live.filter((s) => !known.has(s.info.folder)).sort(byName)],
    ...archived,
  ];
}

/** `openInData(key)`: leva à vista Dados com a fonte escolhida. */
export function renderSourcesPanel(root, { openInData }) {
  let query = '';
  const list = h('div', { class: 'dataset-list' });
  const bar = h('div', { class: 'dataset-bar', role: 'region', 'aria-label': 'Fontes marcadas' });
  const drawBar = () => {
    const chosen = sourcesByKey(marked);
    if (chosen.length !== marked.length) marked = chosen.map((s) => s.key); // excluída ou com erro: sai da marcação
    bar.hidden = !marked.length;
    list.classList.toggle('marking', marked.length > 0); // marcando: as caixas de seleção ficam à vista
    bar.replaceChildren(
      h('span', { class: 'dataset-bar-count' }, marked.length === 1 ? '1 fonte marcada' : `${marked.length} fontes marcadas`),
      button({ icon: 'plus', label: 'Inserir no fluxo', size: 'sm', variant: 'primary', onClick: () => { const all = sourcesByKey(marked); setMarked([]); openMultiInsert(all); } }),
      button({ label: 'Desmarcar', size: 'sm', variant: 'ghost', onClick: () => setMarked([]) }));
  };
  const draw = () => {
    // A busca acha também pelo nome da aba (spec 056, RF-5613): o arquivo aparece com as abas dele.
    const sources = allSources().filter((s) => PANEL_KINDS.includes(s.kind) && (matches(s, query) || sheetChildren(s).some((c) => c.sheet.toLowerCase().includes(query.trim().toLowerCase()))));
    const groups = groupsOf(sources, query);
    const visible = groups.flatMap(([, , items]) => items.flatMap((s) => [s, ...sheetChildren(s)]));
    list.replaceChildren(...(sources.length
      ? groups.flatMap(([title, color, items]) => (items.length
        ? [h('div', { class: 'panel-subtitle', style: color ? { '--folder': color } : null }, title), ...items.flatMap((s) => [s, ...sheetChildren(s)].map((x) => item(x, openInData, visible)))]
        : []))
      : [h('p', { class: 'muted pad' }, query ? 'Nenhuma fonte encontrada.' : 'Nenhuma fonte ainda. Cadastre na vista Dados.')]));
    drawBar();
  };
  redraw = draw;
  for (const event of ['datasets', 'queries', 'apis', 'connections', 'organization', 'folders', 'pdfs']) on(event, draw);
  root.replaceChildren(
    h('div', { class: 'pad stack-sm' },
      h('input', { type: 'search', class: 'input input-search', placeholder: 'Buscar fonte', 'aria-label': 'Buscar fonte', oninput: (e) => { query = e.target.value; draw(); } }),
      button({ icon: 'database', label: 'Gerenciar em Dados', size: 'sm', onClick: () => openInData(null) }),
      h('p', { class: 'field-help' }, 'Arraste uma fonte para o canvas, ou solte um arquivo do computador direto nele. Para marcar várias: Ctrl+clique, Shift+↓ ou arraste o mouse pela coluna dos ícones.')),
    list, bar);
  const markableEls = () => [...list.querySelectorAll('.dataset-item')].filter((el) => sourcesByKey([el.dataset.key]).length);
  // Arrastar pela coluna dos ícones ou pelo espaço vazio desenha o retângulo; pelo nome, a fonte vai para o canvas.
  lasso = attachLasso(list, {
    items: markableEls, field: 'key', get: () => marked, set: (keys) => { keyboard.anchor = null; setMarked(keys); },
    canStart: (e) => !e.target.closest('.dataset-main, .dataset-actions'),
    stopNative: true,
  });
  const focusKey = (k) => list.querySelector(`.dataset-item[data-key="${CSS.escape(k)}"] .dataset-main`)?.focus();
  root.onkeydown = (e) => {
    if (e.key === 'Escape' && marked.length && !e.target.matches?.('input[type=search]')) { e.stopPropagation(); setMarked([]); return; }
    const here = e.target.closest?.('.dataset-main') && e.target.closest('.dataset-item');
    if (!here) return;
    const all = [...list.querySelectorAll('.dataset-item')].map((el) => el.dataset.key);
    const at = all.indexOf(here.dataset.key);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { // as setas andam entre as fontes; com Shift, marcam
      e.preventDefault();
      const to = all[Math.max(0, Math.min(all.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))];
      if (e.shiftKey) {
        const keys = markableEls().map((el) => el.dataset.key);
        setMarked(rangeFrom(keyboard, keys, here.dataset.key, to, marked));
        anchor = to;
      } else keyboard.anchor = null;
      focusKey(to);
    } else if (e.key === ' ') { // espaço marca e desmarca a fonte com o foco
      e.preventDefault();
      const [source] = sourcesByKey([here.dataset.key]);
      if (source) { keyboard.anchor = null; toggle(source); focusKey(source.key); }
    } else if (e.key !== 'Shift') keyboard.anchor = null;
  };
  draw();
}
