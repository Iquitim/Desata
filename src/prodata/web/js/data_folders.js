// Lista organizada da vista Dados (spec 034, RF-3401..3407 e RF-3430..3432): pastas por assunto, fixadas,
// filtros com contagem e ordem. Arrastar um cartão até a pasta move a fonte. Várias de uma vez (spec 061, RF-6111):
// Ctrl+clique, Shift+clique, Shift+↓/↑, espaço, Ctrl+A, a caixa de seleção no ícone e o retângulo do mouse.

import { allSources, hasProblem, isUnused, KINDS, matches, sheetChildren, usageText, usesOf } from './data_sources.js';
import { removeSourcesDialog } from './data_remove.js';
import { flowGroups, readersText, refreshTabUsage } from './flow_usage.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { attachLasso, rangeFrom } from './lasso.js';
import { changeSources, colorOf, deleteFolder, folderDialog, folderOf, folders, moveFolder, moveItems } from './organization.js';
import { store } from './store.js';
import { showMenu } from './ui.js';

const DND_KEYS = 'application/x-prodata-sources';
const PREFS = 'prodata.dados.lista';
const OPENED = 'prodata.dados.abertas';
const FILTERS = [
  ['all', 'Todas', null],
  ['problem', 'Com problema', 'alert'],
  ['unused', 'Sem uso', 'clock'],
  ['pinned', 'Fixadas', 'star'],
];
const SORTS = { name: 'Nome', used: 'Mais usadas', recent: 'Mais recentes' };
const TEST = { all: () => true, problem: hasProblem, unused: isUnused, pinned: (s) => s.info.pinned };

function load(key, fallback) {
  try { return { ...fallback, ...JSON.parse(localStorage.getItem(key) || '{}') }; } catch { return { ...fallback }; }
}
function keep(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* sem armazenamento: só não lembra */ }
}

// Preferências de quem usa este computador: modo, ordem, pastas recolhidas, dica dispensada.
const prefs = load(PREFS, { mode: 'folders', sort: 'name', collapsed: [], tipDone: false });
const opened = load(OPENED, {});
const state = { filter: 'all', picked: new Set(), anchor: null };
const keyboard = { anchor: null, base: [] }; // Shift+↓ / Shift+↑
const savePrefs = () => keep(PREFS, prefs);

/** Lembra quando a fonte foi aberta, para "Mais recentes". */
export function markOpened(key) {
  opened[key] = Date.now();
  const recent = Object.entries(opened).sort((a, b) => b[1] - a[1]).slice(0, 200);
  keep(OPENED, Object.fromEntries(recent));
}

function recency(source) {
  const file = source.kind === 'file' && source.raw.modified_at ? Date.parse(source.raw.modified_at) : 0;
  return Math.max(file, opened[source.key] || 0);
}

const byName = (a, b) => a.title.localeCompare(b.title, 'pt-BR', { sensitivity: 'base' });
const ORDER = {
  name: byName,
  used: (a, b) => usesOf(b).length - usesOf(a).length || byName(a, b),
  recent: (a, b) => recency(b) - recency(a) || byName(a, b),
};

/** O que vai junto ao arrastar ou mover: as marcadas, se esta for uma delas; senão, só esta. */
const keysFor = (source) => (state.picked.has(source.key) ? [...state.picked] : [source.key]);
/** Depois de agir sobre as marcadas, a marcação acaba: a próxima ação vale só para a fonte clicada. */
const unpick = () => state.picked.clear();

const sourcesOf = (keys) => { const all = allSources(); return keys.map((k) => all.find((s) => s.key === k)).filter(Boolean); };

const toolName = (type) => store.tools[type]?.name || type;

/**
 * `ctx`: selectedKey, onOpen(key, opts), refresh() (atualiza as fontes depois de excluir), openFlow(id) e goToTab(i)
 * (Por fluxo).
 * Devolve o elemento da lista e `draw(search)`.
 */
export function organizedList(ctx) {
  const el = h('div', { class: 'org-list' });
  let search = '';
  const cards = () => [...el.querySelectorAll('.dv-card-item:not(.dv-sheet-item)')]; // as que podem ser marcadas, na ordem da tela
  const keysOnScreen = () => [...new Set(cards().map((c) => c.dataset.key))]; // Por fluxo: a mesma fonte em vários grupos

  /** Marcar só repinta os cartões e a barra: a lista não é refeita, o foco e a rolagem ficam onde estão. */
  function setPicked(keys) {
    state.picked = new Set(keys);
    for (const c of el.querySelectorAll('.dv-card-item')) {
      const on = state.picked.has(c.dataset.key);
      c.classList.toggle('picked', on);
      c.setAttribute('aria-pressed', String(on));
      const box = c.querySelector('.dv-card-check');
      if (box) box.checked = on;
    }
    el.classList.toggle('marking', state.picked.size > 0);
    el.querySelector('.org-picked')?.remove();
    if (state.picked.size) el.append(pickedBar());
  }
  const togglePick = (key) => {
    const next = new Set(state.picked);
    next.has(key) ? next.delete(key) : next.add(key);
    state.anchor = key;
    keyboard.anchor = null;
    setPicked([...next]);
  };
  /** Shift+clique: da última marcada (ou da aberta) até aqui, na ordem da tela; com Ctrl, soma às marcadas. */
  const pickRange = (key, add) => {
    const keys = keysOnScreen();
    const from = keys.includes(state.anchor) ? state.anchor : keys.includes(ctx.selectedKey) ? ctx.selectedKey : key;
    const [a, b] = [keys.indexOf(from), keys.indexOf(key)].sort((x, y) => x - y);
    const range = keys.slice(a, b + 1);
    keyboard.anchor = null;
    setPicked(add ? [...state.picked, ...range.filter((k) => !state.picked.has(k))] : range);
  };
  const focusCard = (key) => el.querySelector(`.dv-card-item[data-key="${CSS.escape(key)}"]`)?.focus();

  const redraw = () => draw(search);
  const toggle = (id) => {
    prefs.collapsed = prefs.collapsed.includes(id) ? prefs.collapsed.filter((x) => x !== id) : [...prefs.collapsed, id];
    savePrefs();
    redraw();
  };

  /** `readers`: em Por fluxo, as caixas do fluxo que leem a fonte (RF-6153). */
  function card(source, readers = null) {
    const kind = KINDS[source.kind];
    const n = usesOf(source).length;
    const folder = prefs.mode === 'kinds' ? folderOf(source.info.folder) : null;
    const on = state.picked.has(source.key);
    return h('div', {
      role: 'button', tabindex: '0', draggable: 'true', dataset: { key: source.key },
      class: ['dv-card-item', ctx.selectedKey === source.key && 'active', on && 'picked'],
      title: `${source.info.label ? `${source.title}\nNome original: ${source.name}` : source.name}\nCtrl+clique ou espaço marca; Shift+clique marca até aqui`,
      'aria-pressed': String(on),
      onclick: (e) => {
        if (e.shiftKey) { pickRange(source.key, e.ctrlKey || e.metaKey); return; }
        if (e.ctrlKey || e.metaKey) { togglePick(source.key); return; }
        state.picked.clear();
        state.anchor = source.key;
        ctx.onOpen(source.key);
      },
      oncontextmenu: (e) => { e.preventDefault(); cardMenu(source, e.clientX, e.clientY); },
      ondragstart: (e) => {
        if (lasso.pending()) { e.preventDefault(); return; } // pela coluna dos ícones, marca
        const keys = keysFor(source);
        e.dataTransfer.setData(DND_KEYS, JSON.stringify(keys));
        e.dataTransfer.effectAllowed = 'move';
        el.classList.add('dragging');
        const ghost = h('span', { class: 'org-drag-ghost' }, icon(kind.icon, 14), keys.length > 1 ? `${keys.length} fontes` : source.title);
        document.body.append(ghost);
        e.dataTransfer.setDragImage(ghost, 12, 12);
        setTimeout(() => ghost.remove(), 0);
      },
      ondragend: () => el.classList.remove('dragging'),
    },
    h('span', { class: 'dv-card-icon', style: { '--kind': kind.color } },
      h('input', { type: 'checkbox', class: 'dv-card-check', checked: on, tabindex: '-1', 'aria-hidden': 'true',
        title: 'Marcar (para mover, fixar ou excluir várias de uma vez)',
        onclick: (e) => { e.stopPropagation(); if (e.shiftKey) pickRange(source.key, true); else togglePick(source.key); } }),
      icon(kind.icon, 17)),
    h('span', { class: 'dv-card-name' },
      h('strong', { class: 'ellipsis' }, source.title),
      source.info.pinned ? h('span', { class: 'org-star', title: 'Fixada no topo' }, icon('star', 12)) : null),
    h('span', { class: ['dv-state', `tone-${source.state.tone}`] }, source.state.label),
    h('span', { class: 'dv-card-meta ellipsis' },
      source.info.label ? [h('span', { class: 'mono org-original' }, source.name), ' · '] : null, source.meta),
    readers ? h('span', { class: 'dv-card-readers ellipsis', title: readersText(readers, toolName) }, icon('workflow', 11), readersText(readers, toolName)) : null,
    h('span', { class: 'dv-card-foot' },
      h('span', { class: ['dv-card-use', !n && 'none'] }, readers && !n ? 'ainda não salva em nenhum fluxo' : usageText(source)),
      folder ? h('span', { class: 'org-folder-pill', style: { '--folder': colorOf(folder) } }, folder.name) : null));
  }

  /** Aba do Excel embaixo do arquivo (spec 056, RF-5611): menor, recuada, abre o detalhe da aba. */
  function sheetCard(sheet) {
    const n = usesOf(sheet).length;
    return h('button', {
      type: 'button', dataset: { key: sheet.key },
      class: ['dv-card-item', 'dv-sheet-item', ctx.selectedKey === sheet.key && 'active', sheet.gone && 'gone'],
      title: sheet.gone ? `A aba ${sheet.sheet} não está mais no arquivo` : `Aba ${sheet.sheet} de ${sheet.raw.name}`,
      onclick: () => ctx.onOpen(sheet.key),
    },
    h('span', { class: 'dv-sheet-branch', 'aria-hidden': 'true' }),
    h('span', { class: 'dv-card-icon', style: { '--kind': 'var(--cat-inout)' } }, icon('table', 14)),
    h('span', { class: 'dv-card-name' }, h('strong', { class: 'ellipsis' }, sheet.sheet)),
    h('span', { class: ['dv-state', `tone-${sheet.state.tone}`] }, sheet.state.label),
    h('span', { class: 'dv-card-meta ellipsis' }, sheet.meta, ' · ', h('span', { class: ['dv-card-use', !n && 'none'] }, usageText(sheet))));
  }

  function cardMenu(source, x, y) {
    const keys = keysFor(source);
    const pinned = keys.every((k) => allSources().find((s) => s.key === k)?.info.pinned);
    showMenu(x, y, [
      keys.length > 1 ? { heading: `${keys.length} fontes marcadas` } : { label: 'Abrir', icon: 'eye', onSelect: () => ctx.onOpen(source.key) },
      { label: pinned ? 'Desafixar' : 'Fixar no topo', icon: 'star', onSelect: () => { unpick(); changeSources(keys, { pinned: !pinned }); } },
      { label: 'Mover para…', icon: 'folder-closed', onSelect: () => showMenu(x, y, moveItems(keys, keys.length > 1 ? null : source.info.folder, unpick)) },
      keys.length > 1 ? null : { label: 'Dar um nome de exibição', icon: 'edit', onSelect: () => ctx.onOpen(source.key, { rename: true }) },
      keys.length > 1 ? null : { label: state.picked.has(source.key) ? 'Desmarcar' : 'Marcar', icon: 'check', onSelect: () => togglePick(source.key) },
      'separator',
      { label: keys.length > 1 ? `Excluir as ${keys.length} marcadas…` : 'Excluir…', icon: 'trash', danger: true, onSelect: () => removePicked(keys) },
    ].filter(Boolean));
  }

  /** Soltar cartões aqui faz `onDrop(keys)`. A área acende enquanto algo passa por cima. */
  function dropTarget(node, onDrop) {
    node.addEventListener('dragover', (e) => {
      if (!e.dataTransfer.types.includes(DND_KEYS)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      node.classList.add('drop-over');
    });
    node.addEventListener('dragleave', (e) => { if (!node.contains(e.relatedTarget)) node.classList.remove('drop-over'); });
    node.addEventListener('drop', (e) => {
      node.classList.remove('drop-over');
      const raw = e.dataTransfer.getData(DND_KEYS);
      if (!raw) return;
      e.preventDefault();
      unpick();
      onDrop(JSON.parse(raw));
    });
    return node;
  }

  function folderMenu(folder, x, y, index) {
    const list = folders();
    showMenu(x, y, [
      { label: 'Renomear ou mudar a cor', icon: 'edit', onSelect: () => folderDialog(folder, { count: countIn(folder.id) }) },
      { label: 'Mover para cima', icon: 'arrow-up', disabled: index === 0, onSelect: () => moveFolder(folder.id, index - 1) },
      { label: 'Mover para baixo', icon: 'arrow-down', disabled: index === list.length - 1, onSelect: () => moveFolder(folder.id, index + 1) },
      'separator',
      { label: 'Excluir pasta', icon: 'trash', danger: true, onSelect: () => removeFolder(folder) },
    ]);
  }

  const countIn = (id) => allSources().filter((s) => s.info.folder === id).length;

  /** Excluir pasta (RF-6101): vazia sai sem pergunta; com fontes, a escolha Só a pasta / A pasta e as fontes. */
  async function removeFolder(folder) {
    const inside = allSources().filter((s) => s.info.folder === folder.id);
    if (!inside.length) { await deleteFolder(folder.id); return; }
    await removeSourcesDialog(inside, { folder, deleteFolder: () => deleteFolder(folder.id), refresh: () => ctx.refresh?.() });
  }

  /** Excluir as marcadas (RF-6112): a mesma janela, com o que acontece com cada tipo e os fluxos afetados. */
  async function removePicked(keys) {
    if (await removeSourcesDialog(sourcesOf(keys), { refresh: () => ctx.refresh?.() })) unpick();
  }

  /** Um grupo da lista. `folder`: pasta de verdade (tem menu e cor); `drop`: o que soltar aqui faz. */
  function group({ id, title, items, color, iconName, folder = null, index = 0, drop = null, empty = null, badges = [], action = null, render = null }) {
    const closed = prefs.collapsed.includes(id);
    const head = h('div', { class: ['org-folder-title', folder && 'is-folder'], style: { '--folder': color } },
      h('button', { type: 'button', class: 'org-toggle', 'aria-expanded': String(!closed), onclick: () => toggle(id),
        title: closed ? 'Mostrar' : 'Recolher' },
      icon(closed ? 'chevron-right' : 'chevron-down', 14),
      h('span', { class: 'org-folder-icon' }, icon(iconName, 15)),
      h('strong', { class: 'ellipsis' }, title),
      badges.map(([text, tone]) => h('span', { class: ['org-flow-badge', `tone-${tone}`] }, text)),
      h('span', { class: 'org-count' }, String(items.length))),
      action,
      folder ? button({ icon: 'more', title: `Opções da pasta ${folder.name}`, size: 'sm', variant: 'ghost',
        onClick: (e) => { const r = e.currentTarget.getBoundingClientRect(); folderMenu(folder, r.left, r.bottom + 4, index); } }) : null);
    const body = closed ? null : items.length ? items.flatMap(render || ((s) => [card(s), ...sheetChildren(s).map(sheetCard)])) : empty;
    const section = h('section', { class: ['org-group', closed && 'closed'], dataset: { group: id } }, head, body);
    return drop ? dropTarget(section, drop) : section;
  }

  /** Dica da primeira pasta: aparece com 5 fontes ou mais e nenhuma pasta, até a pessoa dispensar (RF-3407). */
  function tip() {
    const chips = [['file', 'extrato.xlsx'], ['query', 'Saldos do ERP'], ['api', 'Cotação do dia']];
    return h('section', { class: 'org-tip' },
      h('div', { class: 'org-tip-art', 'aria-hidden': 'true' },
        h('div', { class: 'org-tip-chips' }, chips.map(([k, label]) => h('span', { class: 'org-tip-chip', style: { '--kind': KINDS[k].color } }, icon(KINDS[k].icon, 11), label))),
        h('span', { class: 'org-tip-arrow' }, icon('arrow-down', 14)),
        h('span', { class: 'org-tip-folder' }, icon('folder-closed', 14), 'Numerário', h('b', {}, '3'))),
      h('div', { class: 'org-tip-text' },
        h('strong', {}, 'Organize por assunto'),
        h('p', {}, 'Junte arquivos, consultas e APIs do mesmo tema numa pasta. Os fluxos continuam iguais.')),
      h('div', { class: 'row' },
        button({ icon: 'plus', label: 'Criar a primeira pasta', size: 'sm', variant: 'primary', onClick: () => folderDialog() }),
        button({ label: 'Agora não', size: 'sm', variant: 'ghost', onClick: () => { prefs.tipDone = true; savePrefs(); redraw(); } })));
  }

  function toolbar() {
    const seg = (mode, label, iconName) => h('button', {
      type: 'button', role: 'radio', class: 'org-seg', 'aria-checked': String(prefs.mode === mode),
      onclick: () => {
        prefs.mode = mode; savePrefs(); redraw();
        if (mode === 'flows') refreshTabUsage().then(redraw); // as abas como estão agora
      },
    }, icon(iconName, 13), label);
    return h('div', { class: 'org-toolbar' },
      h('div', { class: 'org-segmented', role: 'radiogroup', 'aria-label': 'Agrupar a lista' },
        seg('folders', 'Pastas', 'folder-closed'), seg('kinds', 'Tipos', 'stack'), seg('flows', 'Fluxos', 'workflow')),
      h('label', { class: 'org-sort', title: 'Ordenar' }, icon('sort', 13),
        h('select', { 'aria-label': 'Ordenar fontes', onchange: (e) => { prefs.sort = e.target.value; savePrefs(); redraw(); } },
          Object.entries(SORTS).map(([k, label]) => h('option', { value: k, selected: k === prefs.sort }, label)))));
  }

  function chips(base) {
    return h('div', { class: 'org-chips', role: 'radiogroup', 'aria-label': 'Filtrar fontes' }, FILTERS.map(([k, label, ic]) => {
      const n = base.filter(TEST[k]).length;
      if (k !== 'all' && !n && state.filter !== k) return null;
      return h('button', {
        type: 'button', role: 'radio', class: ['org-chip', `org-chip-${k}`], 'aria-checked': String(state.filter === k),
        onclick: () => { state.filter = state.filter === k ? 'all' : k; redraw(); },
      }, ic ? icon(ic, 12) : null, label, h('b', {}, String(n)));
    }));
  }

  /** A barra das marcadas, embaixo da lista (aparecer em cima empurraria os cartões no meio do retângulo). */
  function pickedBar() {
    const keys = [...state.picked];
    const linked = sourcesOf(keys).some((s) => (s.kind === 'file' && s.raw.linked_path) || s.kind === 'folder');
    return h('div', { class: 'org-picked', role: 'status' },
      h('strong', {}, `${keys.length} marcada${keys.length > 1 ? 's' : ''}`),
      button({ icon: 'folder-closed', label: 'Mover para', size: 'sm',
        onClick: (e) => { const r = e.currentTarget.getBoundingClientRect(); showMenu(r.left, r.top - 4, moveItems(keys, null, unpick)); } }),
      button({ icon: 'star', label: 'Fixar', size: 'sm', onClick: () => { unpick(); changeSources(keys, { pinned: true }); } }),
      button({ icon: 'trash', label: linked ? 'Excluir / remover vínculo' : 'Excluir', size: 'sm', variant: 'ghost', dataset: { action: 'remove' },
        onClick: () => removePicked(keys) }),
      button({ icon: 'x', title: 'Desmarcar todas (Esc)', size: 'sm', variant: 'ghost', onClick: () => setPicked([]) }));
  }

  /** Por fluxo (RF-6151..6153): um grupo por fluxo que usa fontes, com as abas abertas primeiro; Sem uso no fim. */
  function flowView(pool) {
    const { flows, unused } = flowGroups(pool, search, matches);
    const out = flows.map((flow) => group({
      id: `flow:${flow.open ? `tab:${flow.tab}` : flow.workflow_id}`, title: flow.name, items: flow.items,
      color: flow.open ? 'var(--accent)' : 'var(--text-3)', iconName: 'workflow',
      badges: [flow.active ? ['aberto', 'info'] : flow.open ? ['em outra aba', 'info'] : null, flow.dirty ? ['não salvo', 'warn'] : null].filter(Boolean),
      action: flow.active ? null : button({
        icon: flow.open ? 'arrow' : 'folder', label: flow.open ? 'Ir para a aba' : 'Abrir o fluxo', size: 'sm', variant: 'ghost',
        dataset: { action: 'open-flow' },
        onClick: () => (flow.open ? ctx.goToTab?.(flow.tab) : ctx.openFlow?.(flow.workflow_id)),
      }),
      render: (it) => [card(it.source, it.readers)],
    }));
    if (unused.length) out.push(group({ id: 'flow:unused', title: 'Sem uso', items: unused, color: 'var(--text-3)', iconName: 'clock' }));
    if (!out.length) out.push(h('p', { class: 'muted pad' }, 'Nenhum fluxo usa as fontes que aparecem.'));
    return out;
  }

  function groups(sources, narrowed) {
    const pinned = sources.filter((s) => s.info.pinned);
    const rest = state.filter === 'pinned' ? [] : sources.filter((s) => !s.info.pinned);
    const out = [];
    if (pinned.length) {
      out.push(group({ id: 'pinned', title: 'Fixadas', items: pinned, color: 'var(--warn)', iconName: 'star',
        drop: (keys) => changeSources(keys, { pinned: true }) }));
    }
    const newFolder = () => h('button', { type: 'button', class: 'org-new-folder', onclick: () => folderDialog() }, icon('plus', 14), 'Nova pasta');
    // Sem nenhuma pasta ainda, o modo Pastas continua agrupando por tipo, como antes, e oferece a primeira pasta.
    if (prefs.mode === 'kinds' || !folders().length) {
      for (const [kind, meta] of Object.entries(KINDS)) {
        const items = rest.filter((s) => s.kind === kind);
        if (items.length) out.push(group({ id: `kind:${kind}`, title: meta.title, items, color: meta.color, iconName: meta.icon }));
      }
      if (prefs.mode === 'folders' && !narrowed) out.push(newFolder());
      return out;
    }
    const known = new Set(folders().map((f) => f.id));
    folders().forEach((folder, index) => {
      const items = rest.filter((s) => s.info.folder === folder.id);
      if (narrowed && !items.length) return;
      out.push(group({
        id: folder.id, title: folder.name, items, color: colorOf(folder), iconName: 'folder-closed', folder, index,
        drop: (keys) => changeSources(keys, { folder: folder.id }),
        empty: h('div', { class: 'org-empty-drop' }, icon('download', 14), 'Arraste fontes para cá'),
      }));
    });
    const loose = rest.filter((s) => !known.has(s.info.folder));
    if (loose.length || !narrowed) {
      out.push(group({
        id: 'loose', title: 'Sem pasta', items: loose, color: 'var(--text-3)', iconName: 'stack',
        drop: (keys) => changeSources(keys, { folder: '' }),
        empty: h('div', { class: 'org-empty-drop' }, 'Tudo organizado em pastas'),
      }));
    }
    if (!narrowed) out.push(newFolder());
    return out;
  }

  function draw(text = search) {
    search = text;
    const all = allSources();
    const live = new Set(all.map((s) => s.key));
    for (const key of state.picked) if (!live.has(key)) state.picked.delete(key);
    const base = all.filter((s) => matches(s, search));
    if (!base.some(TEST[state.filter]) && state.filter !== 'all') state.filter = 'all';
    const sources = base.filter(TEST[state.filter]).sort(ORDER[prefs.sort]);
    const pool = all.filter(TEST[state.filter]).sort(ORDER[prefs.sort]); // Por fluxo: a busca acha também pelo fluxo
    const narrowed = Boolean(search.trim()) || state.filter !== 'all';
    const showTip = prefs.mode === 'folders' && !folders().length && all.length >= 5 && !prefs.tipDone && !narrowed;
    el.replaceChildren(...[
      toolbar(),
      chips(base),
      showTip ? tip() : null,
      h('div', { class: 'dv-groups' }, prefs.mode === 'flows' ? flowView(pool)
        : sources.length ? groups(sources, narrowed) : h('p', { class: 'muted pad' }, 'Nenhuma fonte encontrada.')),
      state.picked.size ? pickedBar() : null,
    ].filter(Boolean));
    el.classList.toggle('marking', state.picked.size > 0);
  }

  // Segurar e arrastar pela coluna dos ícones ou pelo espaço entre os cartões desenha o retângulo; pelo nome, a fonte
  // vai para uma pasta, como antes.
  const lasso = attachLasso(el, {
    items: cards, field: 'key', get: () => [...state.picked], set: (keys) => { keyboard.anchor = null; setPicked(keys); },
    canStart: (e) => Boolean(e.target.closest('.dv-card-icon')) || (Boolean(e.target.closest('.dv-groups'))
      && !e.target.closest('.dv-card-item, .org-folder-title, .org-new-folder, .org-tip, button, input, select')),
    stopNative: true,
  });

  el.addEventListener('keydown', (e) => {
    if (e.target.matches?.('input, select, textarea')) return;
    if (e.key === 'Escape' && state.picked.size) { e.stopPropagation(); setPicked([]); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'a') { // todas as que aparecem, com a busca e o filtro
      e.preventDefault();
      keyboard.anchor = null;
      setPicked(keysOnScreen());
      return;
    }
    const here = e.target.closest?.('.dv-card-item');
    if (!here) return;
    const all = [...el.querySelectorAll('.dv-card-item')].map((c) => c.dataset.key);
    const at = all.indexOf(here.dataset.key);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { // as setas andam entre as fontes; com Shift, marcam
      e.preventDefault();
      const to = all[Math.max(0, Math.min(all.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))];
      if (e.shiftKey) setPicked(rangeFrom(keyboard, keysOnScreen(), here.dataset.key, to, [...state.picked]));
      else keyboard.anchor = null;
      focusCard(to);
    } else if (e.key === ' ' && !here.classList.contains('dv-sheet-item')) { // espaço marca e desmarca
      e.preventDefault();
      togglePick(here.dataset.key);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      here.click();
    } else if (e.key !== 'Shift') keyboard.anchor = null;
  });
  return { el, draw };
}
