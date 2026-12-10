// Lista organizada da vista Dados (spec 034, spec 061 e spec 066): pastas e subpastas, fixadas, séries de arquivos,
// Recentes e Arquivadas, filtros combinados e busca ampliada, em Cartões ou na Lista com colunas. Arrastar uma fonte
// até a pasta move a fonte; arrastar uma pasta a põe dentro de outra. Várias de uma vez: Ctrl+clique, Shift+clique,
// Shift+↓/↑, espaço, Ctrl+A, a caixa de seleção no ícone e o retângulo do mouse (data_pick.js).

import { hitOf, pathOf, sortDeps, titleWithHit, hitNote, updatedOf } from './data_cells.js';
import { activeCount, applyFilters, countsFor, FILTER_KINDS, filterKind, noFilters, STATES, UPDATED } from './data_filters.js';
import { DND_FOLDER, folderDrag, folderMenu, moveInto, seriesMenu } from './data_folder_menu.js';
import { buildTree, comparator, flatten, flowTree, groupIds, pickableKeys, SORT_DIR } from './data_model.js';
import {
  bindPicker, isPicked, keysFor, pickByKeyboard, picked, pickedCount, pickRange, prune, resetKeyboard, setPicked, startAt,
  togglePick, unpick,
} from './data_pick.js';
import { isClosed, markUsed, openedAt, prefs, recentKeys, RECENT_MAX, savePrefs, setAllClosed, toggleGroup, viewOf } from './data_prefs.js';
import { columnsFor, gridOf, headerRow, rowRenderer, virtualList } from './data_rows.js';
import { allSources, hasProblem, isUnused, KINDS, sheetChildren, usageText, usage, usesOf } from './data_sources.js';
import { gapsText } from './data_series.js';
import { pathOf as folderChain, sourcesIn } from './data_tree.js';
import { countLine, filterRow, recentStrip, scopeBar, suggestLine, tipLine, viewControls } from './data_toolbar.js';
import { removeSourcesDialog } from './data_remove.js';
import { flowGroups, readersText, refreshTabUsage } from './flow_usage.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { attachLasso } from './lasso.js';
import { changeSources, colorOf, folderDialog, folderOf, folders, moveItems } from './organization.js';
import { store } from './store.js';
import { showMenu, toast } from './ui.js';

export { markOpened } from './data_prefs.js';

const DND_KEYS = 'application/x-prodata-sources';
const DAY = 86400000;
const STALE_DAYS = 90;
const SUGGEST_MIN = 10;
const SUGGEST_EVERY = 7 * DAY;

/** O que vale enquanto o programa está aberto: os filtros, a pasta aberta sozinha e a sugestão desta sessão. */
const state = { filters: noFilters(), scope: null, suggest: null };

const sourcesOf = (keys) => { const all = allSources(); return keys.map((k) => all.find((s) => s.key === k)).filter(Boolean); };
const toolName = (type) => store.tools[type]?.name || type;
const filterDeps = { hasProblem, isUnused, uses: (s) => usesOf(s), updatedAt: updatedOf, kindOf: filterKind };
const at = (e) => { const r = e.currentTarget.getBoundingClientRect(); return [r.left, r.bottom + 4]; };

/** As fontes paradas: sem uso, sem abrir e sem mudar há mais de 90 dias, fora das arquivadas (RF-6643). */
export function staleSources(all, now = Date.now()) {
  if (!usage.loaded) return [];
  return all.filter((s) => !s.info.archived && isUnused(s) && now - Math.max(openedAt(s.key), updatedOf(s)) > STALE_DAYS * DAY);
}

/** Os fluxos que aparecem no filtro Fluxo, com a contagem. */
function flowOptions(sources, filters) {
  const names = new Map();
  for (const s of sources) for (const u of usesOf(s)) names.set(u.workflow_id || u.workflow, u.workflow);
  const counts = countsFor(sources, filters, 'flows', [...names.keys()], filterDeps);
  return [...names].map(([id, name]) => ({ id, name, n: counts[id] }))
    .filter((f) => f.n || filters.flows.includes(f.id))
    .sort((a, b) => a.name.localeCompare(b.name, 'pt-BR', { sensitivity: 'base' }));
}

/** Contagens dos filtros: a situação aparece sempre; Tipo, Fluxo e Atualizada só quando o menu abre. */
function countsOf(searched, filters, archived) {
  const memo = {};
  const lazy = (key, fn) => () => { if (!(key in memo)) memo[key] = fn(); return memo[key]; };
  const kinds = lazy('kinds', () => countsFor(searched, filters, 'kinds', Object.keys(FILTER_KINDS), filterDeps));
  const flows = lazy('flows', () => flowOptions(searched, filters));
  const updated = lazy('updated', () => countsFor(searched, filters, 'updated', Object.keys(UPDATED), filterDeps));
  return {
    states: countsFor(searched, filters, 'state', STATES.map(([k]) => k), filterDeps), archived,
    get kinds() { return kinds(); }, get flows() { return flows(); }, get updated() { return updated(); },
  };
}

/**
 * `ctx`: selectedKey, onOpen(key, opts), refresh(), openFlow(id), goToTab(i), showDesigner(), search e onSearch(text)
 * (a busca é lembrada pela vista), wide e setWide(on) (a Lista ampliada).
 * Devolve o elemento da lista e `draw()`.
 */
export function organizedList(ctx) {
  const el = h('div', { class: 'org-list' });
  let search = ctx.search || '';
  let rows = []; // a árvore em linhas, na ordem da tela (Cartões e Lista)
  let view = 'cards';
  let cols = columnsFor(0);
  let current = null; // o contexto da barra como está agora (os menus de várias escolhas releem)

  const input = h('input', {
    type: 'search', class: 'input input-search', value: search, 'aria-label': 'Buscar fontes',
    placeholder: 'Buscar fonte, pasta, coluna…', title: 'Acha também pela descrição, pelo responsável e pelos fluxos. coluna:cnpj acha as fontes com a coluna cnpj',
    oninput: (e) => { search = e.target.value; ctx.onSearch?.(search); draw(); },
  });
  const controls = h('span', { class: 'dl-controls' });
  const barRest = h('div', { class: 'dl-bar-rest' });
  const bar = h('div', { class: 'dl-bar' }, h('div', { class: 'dl-bar-top' }, input, controls), barRest);
  const content = h('div', { class: 'dl-content' });
  el.append(bar, content);

  const vlist = virtualList({ scroller: () => el.closest('.dv-list'), render: (row) => renderRow(row) }); // a coluna da lista rola
  const sortCtx = () => ({ sort: prefs.sort, dir: prefs.dir });
  const renderRow = rowRenderer({
    columns: () => cols, hit: (s) => hitOf(s, search), get selectedKey() { return ctx.selectedKey; },
    bindItem, toggle, groupMenu, seriesMenu: (node, x, y) => seriesMenu(node, x, y, seriesCtx), groupDrop: dropTarget, folderDrag,
    newFolder: () => folderDialog(), sortBy, get sort() { return sortCtx(); }, columnsMenu,
  });

  const redraw = () => draw();
  function toggle(node) { toggleGroup(node.id, node.defaultClosed); redraw(); }
  function sortBy(sort, invert = false) {
    if (invert || prefs.sort === sort) prefs.dir = -prefs.dir;
    else { prefs.sort = sort; prefs.dir = SORT_DIR[sort] || 1; }
    savePrefs();
    redraw();
  }
  function columnsMenu(x, y) {
    showMenu(x, y, [
      { heading: 'Colunas' },
      ...columnsFor(10000).slice(1).map((c) => ({
        label: c.label, checked: !prefs.hidden.includes(c.id), disabled: !columnsFor(el.clientWidth).some((k) => k.id === c.id) && !prefs.hidden.includes(c.id),
        title: 'Com a lista estreita, as colunas aparecem conforme a largura: arraste a divisória ou amplie a lista',
        onSelect: () => { prefs.hidden = prefs.hidden.includes(c.id) ? prefs.hidden.filter((k) => k !== c.id) : [...prefs.hidden, c.id]; savePrefs(); redraw(); },
      })),
    ]);
  }

  // ---- marcar: a ordem é a das linhas (data_pick), igual nos Cartões e na Lista
  bindPicker({
    order: () => pickableKeys(rows),
    selected: () => ctx.selectedKey,
    changed: () => {
      if (view === 'list') vlist.repaintPicks();
      else {
        for (const c of el.querySelectorAll('.dv-card-item')) {
          const on = isPicked(c.dataset.key);
          c.classList.toggle('picked', on);
          c.setAttribute('aria-pressed', String(on));
          const box = c.querySelector('.dv-card-check');
          if (box) box.checked = on;
        }
      }
      el.classList.toggle('marking', pickedCount() > 0);
      el.querySelector('.org-picked')?.remove();
      if (pickedCount()) el.append(pickedBar());
    },
  });

  /** Clique, menu e arrastar de uma fonte: o mesmo no cartão e na linha. */
  function bindItem(node, source, { sheet = false, readers = null } = {}) {
    node.draggable = !sheet;
    node.title = sheet ? (source.gone ? `A aba ${source.sheet} não está mais no arquivo` : `Aba ${source.sheet} de ${source.raw.name}`)
      : `${source.info.label ? `${source.title}\nNome original: ${source.name}` : source.name}${readers ? `\n${readersText(readers, toolName)}` : ''}\nCtrl+clique ou espaço marca; Shift+clique marca até aqui`;
    node.addEventListener('click', (e) => {
      if (e.target.closest('.dv-card-check')) {
        e.stopPropagation();
        if (e.shiftKey) pickRange(source.key, true); else togglePick(source.key);
        return;
      }
      if (sheet) { ctx.onOpen(source.key); return; }
      if (e.shiftKey) { pickRange(source.key, e.ctrlKey || e.metaKey); return; }
      if (e.ctrlKey || e.metaKey) { togglePick(source.key); return; }
      startAt(source.key);
      ctx.onOpen(source.key);
    });
    if (sheet) return;
    node.addEventListener('contextmenu', (e) => { e.preventDefault(); itemMenu(source, e.clientX, e.clientY); });
    node.addEventListener('dragstart', (e) => {
      if (lasso.pending()) { e.preventDefault(); return; } // pela coluna dos ícones, marca
      const keys = keysFor(source.key);
      e.dataTransfer.setData(DND_KEYS, JSON.stringify(keys));
      e.dataTransfer.effectAllowed = 'move';
      el.classList.add('dragging');
      const ghost = h('span', { class: 'org-drag-ghost' }, icon(KINDS[source.kind].icon, 14), keys.length > 1 ? `${keys.length} fontes` : source.title);
      document.body.append(ghost);
      e.dataTransfer.setDragImage(ghost, 12, 12);
      setTimeout(() => ghost.remove(), 0);
    });
    node.addEventListener('dragend', () => el.classList.remove('dragging'));
  }

  /** Arquivar tira da vista sem excluir: os fluxos continuam lendo a fonte (RF-6642). */
  async function archive(keys, on) {
    unpick();
    if (!(await changeSources(keys, { archived: on }))) return;
    const n = keys.length;
    toast(on ? `${n} fonte${n > 1 ? 's' : ''} arquivada${n > 1 ? 's' : ''}` : `${n} fonte${n > 1 ? 's' : ''} de volta à lista`, {
      kind: 'success', detail: on ? 'Os fluxos continuam funcionando. Elas ficam no grupo Arquivadas, no fim da lista.' : '',
    });
  }

  function itemMenu(source, x, y) {
    const keys = keysFor(source.key);
    const list = sourcesOf(keys);
    const pinned = list.every((s) => s.info.pinned);
    const archived = list.every((s) => s.info.archived);
    showMenu(x, y, [
      keys.length > 1 ? { heading: `${keys.length} fontes marcadas` } : { label: 'Abrir', icon: 'eye', onSelect: () => ctx.onOpen(source.key) },
      { label: pinned ? 'Desafixar' : 'Fixar no topo', icon: 'star', onSelect: () => { unpick(); changeSources(keys, { pinned: !pinned }); } },
      { label: 'Mover para…', icon: 'folder-closed', onSelect: () => showMenu(x, y, moveItems(keys, keys.length > 1 ? null : source.info.folder, unpick)) },
      keys.length > 1 ? null : { label: 'Dar um nome de exibição', icon: 'edit', onSelect: () => ctx.onOpen(source.key, { rename: true }) },
      keys.length > 1 ? null : { label: isPicked(source.key) ? 'Desmarcar' : 'Marcar', icon: 'check', onSelect: () => togglePick(source.key) },
      { label: archived ? 'Desarquivar' : 'Arquivar', icon: 'archive', title: archived ? 'Volta para a pasta de antes' : 'Tira da lista sem excluir: os fluxos continuam funcionando',
        onSelect: () => archive(keys, !archived) },
      'separator',
      { label: keys.length > 1 ? `Excluir as ${keys.length} marcadas…` : 'Excluir…', icon: 'trash', danger: true, onSelect: () => removePicked(keys) },
    ].filter(Boolean));
  }

  /** Soltar fontes (ou uma pasta) num grupo. A área acende enquanto algo passa por cima. */
  function dropTarget(target, node) {
    const { drop } = node;
    const takesFolder = drop.kind === 'folder' || drop.kind === 'loose';
    const accepts = (types) => types.includes(DND_KEYS) || (takesFolder && types.includes(DND_FOLDER));
    target.addEventListener('dragover', (e) => {
      if (!accepts(e.dataTransfer.types)) return;
      e.preventDefault();
      e.stopPropagation(); // a subpasta acende, não a pasta de fora
      e.dataTransfer.dropEffect = 'move';
      target.classList.add('drop-over');
    });
    target.addEventListener('dragleave', (e) => { if (!target.contains(e.relatedTarget)) target.classList.remove('drop-over'); });
    target.addEventListener('drop', (e) => {
      target.classList.remove('drop-over');
      const folderId = e.dataTransfer.getData(DND_FOLDER);
      if (folderId && takesFolder) {
        e.preventDefault();
        e.stopPropagation();
        const parent = drop.kind === 'folder' ? drop.id : '';
        if (folderId !== parent && (folderOf(folderId)?.parent || '') !== parent) moveInto(folderId, parent);
        return;
      }
      const raw = e.dataTransfer.getData(DND_KEYS);
      if (!raw) return;
      e.preventDefault();
      e.stopPropagation();
      unpick();
      const keys = JSON.parse(raw);
      const back = sourcesOf(keys).some((s) => s.info.archived) ? { archived: false } : {}; // tirar da Arquivadas
      if (drop.kind === 'folder') changeSources(keys, { folder: drop.id, ...back });
      else if (drop.kind === 'loose') changeSources(keys, { folder: '', ...back });
      else if (drop.kind === 'pinned') changeSources(keys, { pinned: true, ...back });
      else if (drop.kind === 'archived') archive(keys, true);
    });
    return target;
  }

  function groupMenu(node, x, y) {
    if (node.folder) { folderMenu(node.folder, x, y, { setScope, refresh: () => ctx.refresh?.() }); return; }
    const { flow } = node;
    if (!flow || flow.active) return;
    showMenu(x, y, [{ label: flow.open ? 'Ir para a aba' : 'Abrir o fluxo', icon: flow.open ? 'arrow' : 'folder',
      onSelect: () => (flow.open ? ctx.goToTab?.(flow.tab) : ctx.openFlow?.(flow.workflow_id)) }]);
  }

  const seriesCtx = {
    stack: async (sources) => {
      const { placeSources, sourcesByKey } = await import('./multi_insert.js');
      const ok = sourcesByKey(sources.map((s) => s.key));
      if (!ok.length) { toast('Nenhum arquivo da série pode ir para o fluxo agora', { kind: 'warn' }); return; }
      placeSources(ok, 'union');
      for (const s of ok) markUsed(s.key);
      ctx.showDesigner?.();
    },
    pick: (keys) => setPicked(keys),
    separate: (id) => { prefs.separated = [...new Set([...prefs.separated, id])]; savePrefs(); redraw(); toast('Série separada. Para juntar de novo: menu da lista, Juntar arquivos em séries', { kind: 'info' }); },
  };

  function setScope(id) {
    state.scope = id;
    unpick();
    redraw();
    (el.closest('.dv-list') || el).scrollTop = 0;
  }

  /** Excluir as marcadas (RF-6112): a mesma janela, com o que acontece com cada tipo e os fluxos afetados. */
  async function removePicked(keys) {
    if (await removeSourcesDialog(sourcesOf(keys), { refresh: () => ctx.refresh?.() })) unpick();
  }

  // ---- Cartões
  function card(source, readers = null) {
    const kind = KINDS[source.kind];
    const n = usesOf(source).length;
    const path = prefs.mode !== 'folders' ? pathOf(source) : '';
    const on = isPicked(source.key);
    const hit = hitOf(source, search);
    const node = h('div', {
      role: 'button', tabindex: '0', dataset: { key: source.key },
      class: ['dv-card-item', ctx.selectedKey === source.key && 'active', on && 'picked'], 'aria-pressed': String(on),
    },
    h('span', { class: 'dv-card-icon', style: { '--kind': kind.color } },
      h('input', { type: 'checkbox', class: 'dv-card-check', checked: on, tabindex: '-1', 'aria-hidden': 'true',
        title: 'Marcar (para mover, fixar, arquivar ou excluir várias de uma vez)' }),
      icon(kind.icon, 17)),
    h('span', { class: 'dv-card-name' },
      h('strong', { class: 'ellipsis' }, titleWithHit(source, hit)),
      source.info.pinned ? h('span', { class: 'org-star', title: 'Fixada no topo' }, icon('star', 12)) : null),
    h('span', { class: ['dv-state', `tone-${source.state.tone}`] }, source.state.label),
    h('span', { class: 'dv-card-meta ellipsis' },
      source.info.label ? [h('span', { class: 'mono org-original' }, source.name), ' · '] : null, source.meta),
    hitNote(hit),
    readers ? h('span', { class: 'dv-card-readers ellipsis', title: readersText(readers, toolName) }, icon('workflow', 11), readersText(readers, toolName)) : null,
    h('span', { class: 'dv-card-foot' },
      h('span', { class: ['dv-card-use', !n && 'none'] }, readers && !n ? 'ainda não salva em nenhum fluxo' : usageText(source)),
      path ? h('span', { class: 'org-folder-pill', style: { '--folder': colorOf(folderOf(source.info.folder)) }, title: path }, path) : null));
    bindItem(node, source, { readers });
    return node;
  }

  /** Aba do Excel embaixo do arquivo (spec 056, RF-5611): menor, recuada, abre o detalhe da aba. */
  function sheetCard(sheet) {
    const n = usesOf(sheet).length;
    const node = h('button', {
      type: 'button', dataset: { key: sheet.key },
      class: ['dv-card-item', 'dv-sheet-item', ctx.selectedKey === sheet.key && 'active', sheet.gone && 'gone'],
    },
    h('span', { class: 'dv-sheet-branch', 'aria-hidden': 'true' }),
    h('span', { class: 'dv-card-icon', style: { '--kind': 'var(--cat-inout)' } }, icon('table', 14)),
    h('span', { class: 'dv-card-name' }, h('strong', { class: 'ellipsis' }, sheet.sheet)),
    h('span', { class: ['dv-state', `tone-${sheet.state.tone}`] }, sheet.state.label),
    h('span', { class: 'dv-card-meta ellipsis' }, sheet.meta, ' · ', h('span', { class: ['dv-card-use', !n && 'none'] }, usageText(sheet))));
    bindItem(node, sheet, { sheet: true });
    return node;
  }

  function cardHead(node, extra) {
    return h('div', { class: ['org-folder-title', node.folder && 'is-folder'], style: { '--folder': node.color } },
      h('button', { type: 'button', class: 'org-toggle', 'aria-expanded': String(!node.closed), onclick: () => toggle(node),
        title: node.closed ? 'Mostrar' : 'Recolher' },
      icon(node.closed ? 'chevron-right' : 'chevron-down', 14),
      ...extra,
      node.alert && node.closed ? h('span', { class: 'dl-alert', title: 'Alguma fonte aqui dentro tem problema' }) : null,
      h('span', { class: 'org-count' }, String(node.count))));
  }

  function cardGroup(node) {
    const { flow } = node;
    const head = cardHead(node, [
      h('span', { class: 'org-folder-icon' }, icon(node.icon, 15)),
      h('strong', { class: 'ellipsis' }, node.title),
      ...(flow ? [flow.active ? ['aberto', 'info'] : flow.open ? ['em outra aba', 'info'] : null, flow.dirty ? ['não salvo', 'warn'] : null]
        .filter(Boolean).map(([text, tone]) => h('span', { class: ['org-flow-badge', `tone-${tone}`] }, text)) : []),
    ]);
    if (flow && !flow.active) {
      head.append(button({ icon: flow.open ? 'arrow' : 'folder', label: flow.open ? 'Ir para a aba' : 'Abrir o fluxo', size: 'sm', variant: 'ghost',
        dataset: { action: 'open-flow' }, onClick: () => (flow.open ? ctx.goToTab?.(flow.tab) : ctx.openFlow?.(flow.workflow_id)) }));
    }
    if (node.folder) {
      head.append(button({ icon: 'more', title: `Opções da pasta ${node.title}`, size: 'sm', variant: 'ghost',
        onClick: (e) => groupMenu(node, ...at(e)) }));
      head.addEventListener('contextmenu', (e) => { e.preventDefault(); groupMenu(node, e.clientX, e.clientY); });
      folderDrag(head, node.folder);
    }
    const empty = node.empty === 'loose' ? h('div', { class: 'org-empty-drop' }, 'Tudo organizado em pastas')
      : node.empty ? h('div', { class: 'org-empty-drop' }, icon('download', 14), 'Arraste fontes para cá') : null;
    const body = node.closed ? null : node.children.length ? node.children.flatMap(cardNode) : empty;
    const section = h('section', { class: ['org-group', node.closed && 'closed', node.depth && 'org-sub'], dataset: { group: node.id } }, head, body);
    return node.drop ? dropTarget(section, node) : section;
  }

  function cardSeries(node) {
    const s = node.series;
    const gaps = gapsText(s.gaps);
    const head = cardHead(node, [
      h('span', { class: 'org-folder-icon' }, icon('stack', 15)),
      h('span', { class: 'org-series-name' }, h('strong', { class: 'mono ellipsis' }, s.template),
        h('small', { class: 'ellipsis' }, `${s.items[0].label} a ${s.items.at(-1).label}`, gaps ? h('span', { class: 'dl-gaps' }, ` · ${gaps}`) : null)),
    ]);
    head.style.setProperty('--folder', KINDS.file.color);
    head.append(button({ icon: 'more', title: `Opções da série ${s.template}`, size: 'sm', variant: 'ghost',
      onClick: (e) => seriesMenu(node, ...at(e), seriesCtx) }));
    head.addEventListener('contextmenu', (e) => { e.preventDefault(); seriesMenu(node, e.clientX, e.clientY, seriesCtx); });
    return h('section', { class: ['org-group', 'org-series', node.closed && 'closed'], dataset: { group: node.id }, title: s.summary },
      head, node.closed ? null : node.children.flatMap(cardNode));
  }

  function cardNode(node) {
    if (node.type === 'group') return [cardGroup(node)];
    if (node.type === 'series') return [cardSeries(node)];
    if (node.type === 'new-folder') return [h('button', { type: 'button', class: 'org-new-folder', onclick: () => folderDialog() }, icon('plus', 14), 'Nova pasta')];
    return [card(node.source, node.readers), ...node.children.map((c) => sheetCard(c.source))];
  }

  /** A barra das marcadas, embaixo da lista (aparecer em cima empurraria as fontes no meio do retângulo). */
  function pickedBar() {
    const keys = picked();
    const list = sourcesOf(keys);
    const linked = list.some((s) => (s.kind === 'file' && s.raw.linked_path) || s.kind === 'folder');
    const archived = list.length && list.every((s) => s.info.archived);
    return h('div', { class: 'org-picked', role: 'status' },
      h('strong', {}, `${keys.length} marcada${keys.length > 1 ? 's' : ''}`),
      button({ icon: 'folder-closed', label: 'Mover para', size: 'sm',
        onClick: (e) => { const r = e.currentTarget.getBoundingClientRect(); showMenu(r.left, r.top - 4, moveItems(keys, null, unpick)); } }),
      button({ icon: 'star', label: 'Fixar', size: 'sm', onClick: () => { unpick(); changeSources(keys, { pinned: true }); } }),
      button({ icon: 'archive', label: archived ? 'Desarquivar' : 'Arquivar', size: 'sm', dataset: { action: 'archive' }, onClick: () => archive(keys, !archived) }),
      button({ icon: 'trash', label: linked ? 'Excluir / remover vínculo' : 'Excluir', size: 'sm', variant: 'ghost', dataset: { action: 'remove' },
        onClick: () => removePicked(keys) }),
      button({ icon: 'x', title: 'Desmarcar todas (Esc)', size: 'sm', variant: 'ghost', onClick: () => setPicked([]) }));
  }

  // ---- a barra
  function setFilters(change) {
    state.filters = { ...state.filters, ...change };
    unpick();
    redraw();
  }
  const barContext = (extra) => ({
    ...extra, view, prefs, filters: state.filters, current: () => current,
    setView: (v) => { prefs.view = v; savePrefs(); redraw(); },
    setMode: (mode) => { prefs.mode = mode; savePrefs(); redraw(); if (mode === 'flows') refreshTabUsage().then(redraw); }, // as abas como estão agora
    setSort: (sort, invert = false) => sortBy(sort, invert),
    collapseAll: (closed) => { setAllClosed(groupIds(extra.tree), closed); redraw(); },
    toggleSeries: () => { prefs.series = !prefs.series; if (prefs.series) prefs.separated = []; savePrefs(); redraw(); },
    showTip: () => { prefs.tipDone = false; savePrefs(); redraw(); },
    setFilters,
    clearFilters: () => setFilters({ ...noFilters(), archived: state.filters.archived }),
  });

  function suggestion(all, narrowed) {
    if (narrowed || state.scope || state.suggest === 'off') return null;
    const stale = staleSources(all);
    if (stale.length < SUGGEST_MIN) return null;
    if (state.suggest !== 'on') {
      if (Date.now() - (prefs.suggestedAt || 0) < SUGGEST_EVERY) return null;
      state.suggest = 'on'; // fica nesta sessão até a pessoa decidir; a próxima, só daqui a uma semana
      prefs.suggestedAt = Date.now();
      savePrefs();
    }
    return suggestLine({
      count: stale.length,
      review: () => {
        state.suggest = 'off';
        setFilters({ state: 'unused', updated: 'old90' });
        toast('Estas são as fontes sem uso e paradas há mais de 90 dias', { kind: 'info', detail: 'Marque as que quer tirar da lista (Ctrl+A marca todas) e use Arquivar. Os fluxos não mudam.' });
      },
      dismiss: () => { state.suggest = 'off'; redraw(); },
    });
  }

  function draw() {
    const all = allSources();
    prune(new Set(all.map((s) => s.key)));
    if (state.scope && !folderOf(state.scope)) state.scope = null;
    const scoped = state.scope ? sourcesIn(folders(), all, state.scope) : all;
    const query = search.trim();
    const searched = query ? scoped.filter((s) => hitOf(s, search)) : scoped;
    const f = state.filters;
    if (f.state !== 'all' && !applyFilters(searched, { ...noFilters(), state: f.state, archived: f.archived }, filterDeps).length) {
      state.filters = { ...f, state: 'all' }; // a situação ficou vazia (a última fonte com problema foi resolvida)
    }
    const filters = state.filters;
    const cmp = comparator(prefs.sort, prefs.dir, sortDeps);
    const passed = applyFilters(searched, filters, filterDeps).sort(cmp);
    const main = passed.filter((s) => !s.info.archived);
    const narrowed = Boolean(query) || activeCount(filters) > 0;
    const archivedAll = scoped.filter((s) => s.info.archived);
    const archived = state.scope ? [] : filters.archived ? passed.filter((s) => s.info.archived) : narrowed ? [] : archivedAll.sort(cmp);
    const o = {
      mode: prefs.mode, folders: folders(), kinds: KINDS, colorOf, problem: hasProblem, sheetsOf: sheetChildren,
      // buscando com Incluir arquivadas, o grupo Arquivadas abre sozinho: o que a busca achou fica à vista
      closed: (id, byDefault) => (id === 'archived' && filters.archived && narrowed ? false : isClosed(id, byDefault)),
      narrowed, scope: state.scope, pinnedOnly: filters.state === 'pinned', series: { off: !prefs.series, separated: prefs.separated }, archived,
    };
    const tree = prefs.mode === 'flows'
      ? flowTree(flowGroups(applyFilters(scoped, filters, filterDeps).filter((s) => !s.info.archived).sort(cmp), search, (s, q) => !q.trim() || Boolean(hitOf(s, q))), o)
      : buildTree(main, o);
    rows = flatten(tree);
    view = viewOf(all.length);
    cols = view === 'list' ? columnsFor(el.clientWidth || 300, prefs.hidden) : columnsFor(0);
    el.classList.toggle('dl-list-mode', view === 'list');
    el.style.setProperty('--dl-cols', gridOf(cols));

    current = barContext({ tree, counts: countsOf(searched, filters, archivedAll.length), narrowed, shown: main.length, total: scoped.filter((s) => !s.info.archived).length, active: activeCount(filters) });
    controls.replaceChildren(...viewControls(current));
    barRest.replaceChildren(...[
      filterRow(current),
      countLine(current),
      view === 'list' && cols.length > 1 && rows.length ? headerRow({ columns: () => cols, sort: sortCtx(), sortBy, columnsMenu }) : null,
    ].filter(Boolean));

    const recent = narrowed || state.scope ? [] : recentKeys().map((k) => all.find((s) => s.key === k)).filter((s) => s && !s.info.archived).slice(0, RECENT_MAX);
    const showTip = prefs.mode === 'folders' && !folders().length && all.length >= 5 && !prefs.tipDone && !narrowed;
    const scopePath = state.scope ? folderChain(folders(), state.scope) : [];
    const empty = h('p', { class: 'muted pad' }, prefs.mode === 'flows' ? 'Nenhum fluxo usa as fontes que aparecem.'
      : state.scope ? 'Nenhuma fonte nesta pasta com essa busca e esses filtros.' : 'Nenhuma fonte encontrada.');
    const hasRows = rows.some((r) => r.type !== 'new-folder');
    content.replaceChildren(...[
      state.scope ? scopeBar({ path: scopePath, color: colorOf(scopePath.at(-1)), setScope }) : null,
      recent.length ? recentStrip({
        items: recent, closed: prefs.recentClosed, selectedKey: ctx.selectedKey, onOpen: (key) => ctx.onOpen(key),
        toggle: () => { prefs.recentClosed = !prefs.recentClosed; savePrefs(); redraw(); },
      }) : null,
      showTip ? tipLine({ newFolder: () => folderDialog(), closeTip: () => { prefs.tipDone = true; savePrefs(); redraw(); } }) : null,
      suggestion(all, narrowed),
      view === 'list' ? (hasRows ? vlist.body : empty) : h('div', { class: 'dv-groups' }, hasRows ? tree.flatMap(cardNode) : [empty, ...tree.flatMap(cardNode)]),
      pickedCount() ? pickedBar() : null,
    ].filter(Boolean));
    if (view === 'list') vlist.setRows(rows);
    el.classList.toggle('marking', pickedCount() > 0);
  }

  // A largura muda (divisória, Lista ampliada, janela): as colunas acompanham.
  let lastWidth = 0;
  new ResizeObserver(() => {
    const w = el.clientWidth;
    if (view !== 'list' || !w || Math.abs(w - lastWidth) < 4) return;
    lastWidth = w;
    if (columnsFor(w, prefs.hidden).length !== cols.length) redraw(); else vlist.paint();
  }).observe(el);

  // Segurar e arrastar pela coluna dos ícones ou pelo espaço entre as fontes desenha o retângulo; pelo nome, a fonte
  // vai para uma pasta, como antes. Na Lista, o retângulo conta as linhas pela posição, mesmo as que não estão desenhadas.
  const lasso = attachLasso(el, {
    items: () => [...el.querySelectorAll('.dv-card-item:not(.dv-sheet-item)')], field: 'key',
    hits: (rect) => (view === 'list' ? vlist.hits(rect, el) : null),
    get: () => picked(), set: (keys) => setPicked(keys),
    canStart: (e) => Boolean(e.target.closest('.dv-card-icon')) || (Boolean(e.target.closest('.dv-groups, .dl-body'))
      && !e.target.closest('.dv-card-item, .dl-row, .org-folder-title, .org-new-folder, .org-tip, button, input, select')),
    stopNative: true,
  });

  el.addEventListener('keydown', (e) => {
    if (e.target.matches?.('input, select, textarea')) {
      if (e.key === 'ArrowDown' && e.target === input) { e.preventDefault(); focusKey(rows.find((r) => r.type === 'source')?.key); } // da busca para a lista
      return;
    }
    if (e.key === 'Escape' && pickedCount()) { e.stopPropagation(); setPicked([]); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'a') { // todas as que aparecem, com a busca e os filtros
      e.preventDefault();
      setPicked(pickableKeys(rows));
      return;
    }
    const here = e.target.closest?.('.dv-card-item, .dl-item');
    if (!here) return;
    const keys = rows.filter((r) => r.type === 'source' || r.type === 'sheet').map((r) => r.key);
    const pos = keys.indexOf(here.dataset.key);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { // as setas andam entre as fontes; com Shift, marcam
      e.preventDefault();
      const to = keys[Math.max(0, Math.min(keys.length - 1, pos + (e.key === 'ArrowDown' ? 1 : -1)))];
      if (e.shiftKey) pickByKeyboard(here.dataset.key, to); else resetKeyboard();
      focusKey(to);
    } else if (e.key === ' ' && !here.classList.contains('dv-sheet-item') && !here.classList.contains('dl-sheet')) { // espaço marca e desmarca
      e.preventDefault();
      togglePick(here.dataset.key);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      here.click();
    } else if (e.key !== 'Shift') resetKeyboard();
  });

  function focusKey(key) {
    if (!key) return;
    if (view === 'list') vlist.focusKey(key);
    else el.querySelector(`.dv-card-item[data-key="${CSS.escape(key)}"]`)?.focus();
  }

  return { el, draw };
}
