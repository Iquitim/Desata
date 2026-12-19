// Seletor de fontes (spec 041, RF-4120..4124): o cartão da fonte no Input Data e a janela grande, como a de abrir
// arquivo do Windows: pastas da vista Dados à esquerda, a lista no centro e a prévia à direita.

import { api } from './api.js';
import { button, fmt, h, persist, storage } from './dom.js';
import { icon } from './icons.js';
import { attachLasso, rangeFrom } from './lasso.js';
import { outputText } from './pdf_labels.js';
import { API_PREFIX, displayName, FOLDER_PREFIX, FABRIC_PREFIX, JIRA_PREFIX, PDF_PREFIX, QUERY_PREFIX, sourceKey, store } from './store.js';
import { openDialog } from './ui.js';

const RECENT_KEY = 'prodata.picker.recent';
const VIEW_KEY = 'prodata.picker.view';
const PICKABLE = ['file', 'folder', 'pdf', 'query', 'api', 'jira', 'fabric'];
const MAX_RECENT = 12;

/** Cada fonte que pode ir no Input Data, já com o valor que a caixa grava (uma linha por saída do PDF). */
function pickables(sources) {
  const out = [];
  for (const s of sources) {
    if (!PICKABLE.includes(s.kind)) continue;
    if (s.kind === 'pdf') {
      const outputs = s.raw.status?.outputs || ['campos'];
      const draft = Boolean(s.raw.status?.draft);
      for (const o of outputs) {
        out.push({ ...s, value: `${PDF_PREFIX}${s.id}/${o}`, title: `${s.title} · ${outputText(o)[0]}`, output: o,
          blocked: draft ? 'Leitor ainda em rascunho: conclua na vista Dados' : null });
      }
      continue;
    }
    const value = s.kind === 'file' ? s.raw.name : s.kind === 'folder' ? `${FOLDER_PREFIX}${s.id}`
      : s.kind === 'query' ? `${QUERY_PREFIX}${s.id}` : s.kind === 'api' ? `${API_PREFIX}${s.id}` : `${JIRA_PREFIX}${s.id}`;
    const blocked = s.loop ? 'Esta API pede um valor por linha: use a caixa API Loop'
      : s.state.tone === 'err' ? `Não funciona agora: ${s.state.label}` : null;
    out.push({ ...s, value, blocked });
  }
  return out;
}

const recent = () => { const r = storage(RECENT_KEY, []); return Array.isArray(r) ? r : []; };
const remember = (value) => persist(RECENT_KEY, [value, ...recent().filter((v) => v !== value)].slice(0, MAX_RECENT));

// ---------------------------------------------------------------- cartão no Input Data

const KIND_OF_VALUE = (v) => (!v ? null : v.startsWith(FOLDER_PREFIX) ? 'folder' : v.startsWith(PDF_PREFIX) ? 'pdf'
  : v.startsWith(QUERY_PREFIX) ? 'query' : v.startsWith(API_PREFIX) ? 'api' : v.startsWith(JIRA_PREFIX) ? 'jira' : v.startsWith(FABRIC_PREFIX) ? 'fabric' : 'file');
const KIND_INFO = {
  file: ['file', 'Arquivo', 'var(--cat-inout)'], folder: ['directory', 'Pasta de arquivos', 'var(--cat-inout)'],
  pdf: ['file-plus', 'Leitor de PDF', 'var(--cat-inout)'], query: ['server', 'Consulta de banco', 'var(--cat-transform)'],
  api: ['globe', 'API', 'var(--cat-ml)'], jira: ['list', 'Consulta do Jira', 'var(--cat-transform)'],
  fabric: ['warehouse', 'Microsoft Fabric', 'var(--cat-transform)'],
};

/** Nome que a pessoa vê para um valor gravado, e se ele existe neste computador. */
function describe(value) {
  const kind = KIND_OF_VALUE(value);
  if (!kind) return null;
  const id = value.slice(value.indexOf(':') + 1);
  const found = {
    file: () => store.datasets.find((d) => d.name === value),
    folder: () => store.folderSources.find((f) => f.id === id),
    pdf: () => store.pdfSources.find((p) => p.id === id.split('/')[0]),
    query: () => store.queries.find((q) => q.id === id),
    api: () => store.apis.find((a) => a.id === id),
    jira: () => store.jiraQueries.find((q) => q.id === id),
    fabric: () => store.fabricSources.find((s) => s.id === id),
  }[kind]();
  const base = displayName(sourceKey(kind === 'pdf' ? `${PDF_PREFIX}${id.split('/')[0]}` : value)) || found?.name || found?.nome || (kind === 'file' ? value : id);
  const name = kind === 'pdf' ? `${base} · ${outputText(id.split('/')[1] || 'campos')[0]}` : base;
  return { kind, name, found: Boolean(found), raw: found };
}

/**
 * Campo Fonte do Input Data: o cartão com a fonte escolhida e o botão Trocar, que abre o seletor.
 * `extras`: os botões que já existiam ao lado (prévia, nova consulta). `onPickMany(fontes)`: escolher várias de uma
 * vez (spec 060, RF-6027); sem ele, a janela escolhe uma só.
 */
export function sourceCard(value, set, extras = [], { onPickMany = null } = {}) {
  const d = describe(value);
  const open = () => openSourcePicker({ value, onPick: set, onPickMany });
  if (!d) {
    return h('div', { class: 'src-card empty' },
      h('span', { class: 'src-card-icon' }, icon('database', 16)),
      h('span', { class: 'src-card-text' }, h('b', {}, 'Nenhuma fonte escolhida'), h('small', {}, 'Escolha entre as fontes da vista Dados')),
      button({ icon: 'folder', label: 'Escolher', size: 'sm', variant: 'primary', onClick: open }));
  }
  const [ic, label, color] = KIND_INFO[d.kind];
  const meta = d.kind === 'file' && d.raw ? `${label} · ${fmt.bytes(d.raw.size_bytes)}` : label;
  return h('div', { class: ['src-card', !d.found && 'missing'], style: { '--src-color': color } },
    h('span', { class: 'src-card-icon' }, icon(ic, 16)),
    h('span', { class: 'src-card-text', title: value },
      h('b', {}, d.name),
      h('small', {}, d.found ? meta : 'não encontrada neste computador')),
    button({ icon: 'folder', label: 'Trocar', size: 'sm', title: 'Escolher outra fonte', onClick: open }),
    ...extras);
}

// ---------------------------------------------------------------- a janela

/**
 * Abre o seletor. `onPick(value)` recebe o valor que a caixa grava. `value`: a fonte atual, que já vem selecionada.
 * `kinds`: limitar os tipos (ex.: só arquivos, em "Usar uma fonte daqui"). `onPickMany(fontes)`: com ele, Ctrl+clique,
 * Shift+clique e a caixa de seleção marcam várias, e "Escolher N fontes" entrega as marcadas na ordem (RF-6027).
 */
export async function openSourcePicker({ value = '', onPick, onPickMany = null, kinds = PICKABLE, title = 'Escolher a fonte' } = {}) {
  const [{ allSources, KINDS, refreshUsage, usageText, matches }, { folders, colorOf, folderPath }, { flatTree, subtreeIds }] = await Promise.all([
    import('./data_sources.js'), import('./organization.js'), import('./data_tree.js'),
  ]);
  await refreshUsage().catch(() => {});
  const ui = { scope: 'all', query: '', sort: 'name', view: storage(VIEW_KEY, 'list'), selected: value || null, marked: [], anchor: null };
  let items = [];
  const reload = () => { items = pickables(allSources()).filter((s) => kinds.includes(s.kind)); };
  reload();

  // As arquivadas (spec 066) ficam fora das listas, num item próprio no fim; a que está na caixa aparece sempre.
  const live = (s) => !s.info?.archived || s.value === ui.selected;
  const inFolder = (id) => { const ids = new Set(subtreeIds(folders(), id)); return (s) => ids.has(s.info?.folder || ''); };
  const scopes = () => [
    ['all', 'Todas as fontes', 'database', items.filter(live).length],
    ['pinned', 'Fixadas', 'star', items.filter((s) => live(s) && s.info?.pinned).length],
    ['recent', 'Recentes', 'clock', items.filter((s) => live(s) && recent().includes(s.value)).length],
  ];
  const inScope = (s) => {
    if (ui.scope === 'archived') return Boolean(s.info?.archived);
    if (!live(s)) return false;
    if (ui.scope === 'all') return true;
    if (ui.scope === 'pinned') return s.info?.pinned;
    if (ui.scope === 'recent') return recent().includes(s.value);
    if (ui.scope === 'nofolder') return !s.info?.folder;
    if (ui.scope.startsWith('folder:')) return inFolder(ui.scope.slice(7))(s); // com as subpastas
    if (ui.scope.startsWith('kind:')) return s.kind === ui.scope.slice(5);
    return true;
  };
  const visible = () => {
    const list = items.filter((s) => inScope(s) && matches(s, ui.query));
    const by = { name: (a, b) => a.title.localeCompare(b.title, 'pt-BR'), kind: (a, b) => a.kind.localeCompare(b.kind) || a.title.localeCompare(b.title, 'pt-BR'),
      usage: (a, b) => usageText(b).localeCompare(usageText(a)) || a.title.localeCompare(b.title, 'pt-BR') };
    if (ui.scope === 'recent') return list.sort((a, b) => recent().indexOf(a.value) - recent().indexOf(b.value));
    return list.sort(by[ui.sort]);
  };

  const nav = h('nav', { class: 'sp-nav', 'aria-label': 'Onde procurar' });
  const list = h('div', { class: 'sp-list', role: 'listbox', tabindex: 0, 'aria-label': 'Fontes' });
  const side = h('aside', { class: 'sp-preview', 'aria-live': 'polite' });
  const search = h('input', { class: 'input input-search', type: 'search', placeholder: 'Buscar por nome, descrição, pasta ou fluxo', 'aria-label': 'Buscar fonte',
    oninput: (e) => { ui.query = e.target.value; drawList(); } });
  const sort = h('select', { class: 'input input-sm', 'aria-label': 'Ordenar', onchange: (e) => { ui.sort = e.target.value; drawList(); } },
    [['name', 'Nome'], ['kind', 'Tipo'], ['usage', 'Uso']].map(([v, t]) => h('option', { value: v }, `Ordenar por ${t.toLowerCase()}`)));
  const viewBtn = button({ icon: ui.view === 'grid' ? 'list' : 'dashboard', size: 'sm', variant: 'ghost', title: 'Lista ou ícones',
    onClick: () => { ui.view = ui.view === 'grid' ? 'list' : 'grid'; persist(VIEW_KEY, ui.view); viewBtn.replaceChildren(icon(ui.view === 'grid' ? 'list' : 'dashboard', 14)); drawList(); } });
  const pickBtn = button({ icon: 'check', label: 'Escolher', variant: 'primary', onClick: () => (ui.marked.length > 1 ? chooseMany() : choose(ui.selected)) });
  const markBar = h('div', { class: 'sp-marked', role: 'status', hidden: !onPickMany }); // lugar fixo: marcar não muda a altura da lista (RF-7503)

  let dialog = null;
  const choose = (v) => {
    const s = items.find((x) => x.value === v);
    if (!s || s.blocked) return;
    remember(v);
    dialog?.close();
    onPick?.(v);
  };
  // Várias de uma vez (RF-6027): as marcadas, na ordem em que foram marcadas, no formato das fontes do painel.
  const chooseMany = () => {
    const chosen = ui.marked.map((v) => items.find((x) => x.value === v)).filter((x) => x && !x.blocked);
    if (chosen.length < 2) return;
    chosen.forEach((x) => remember(x.value));
    dialog?.close();
    onPickMany?.(chosen.map((x) => ({ ...x, key: x.value, dragValue: x.value, sheet: x.sheet || null })));
  };
  const drawMarks = () => {
    const n = ui.marked.length;
    for (const el of list.querySelectorAll('.sp-item')) {
      const on = ui.marked.includes(el.dataset.value);
      el.classList.toggle('marked', on);
      const box = el.querySelector('.sp-check');
      if (box) box.checked = on;
    }
    list.classList.toggle('marking', n > 0);
    markBar.classList.toggle('idle', !n);
    if (!n) markBar.replaceChildren(h('span', { class: 'field-help' }, 'Para escolher várias, marque as caixinhas, use Ctrl+clique ou arraste o mouse sobre elas.'));
    else markBar.replaceChildren(h('b', {}, n === 1 ? '1 fonte marcada' : `${n} fontes marcadas`),
      h('span', { class: 'field-help' }, n === 1 ? 'Marque mais uma para colocar as duas no fluxo de uma vez.' : 'Escolher pergunta como colocar no fluxo.'),
      button({ label: 'Desmarcar', size: 'sm', variant: 'ghost', onClick: () => { ui.marked = []; drawMarks(); } }));
    const label = n > 1 ? `Escolher ${n} fontes` : 'Escolher';
    pickBtn.replaceChildren(icon('check', 16), h('span', {}, label));
    pickBtn.title = label;
    pickBtn.setAttribute('aria-label', label);
    const s = items.find((x) => x.value === ui.selected);
    pickBtn.disabled = n > 1 ? false : !s || Boolean(s.blocked);
  };
  const toggle = (v, range = false) => {
    const s = items.find((x) => x.value === v);
    if (!onPickMany || !s || s.blocked) return;
    if (range && ui.anchor) {
      const shown = visible();
      const [a, b] = [shown.findIndex((x) => x.value === ui.anchor), shown.findIndex((x) => x.value === v)].sort((m, n) => m - n);
      const span = a < 0 ? [s] : shown.slice(a, b + 1);
      for (const x of span) if (!x.blocked && !ui.marked.includes(x.value)) ui.marked.push(x.value);
    } else {
      ui.marked = ui.marked.includes(v) ? ui.marked.filter((x) => x !== v) : [...ui.marked, v];
    }
    ui.anchor = v;
    select(v);
    drawMarks();
  };

  const navItem = (id, text, ic, count, color = null, level = 1, title = null) => h('button', {
    type: 'button', class: ['sp-nav-item', ui.scope === id && 'active'], onclick: () => { ui.scope = id; drawNav(); drawList(); },
    style: level > 1 ? { paddingLeft: `${8 + (level - 1) * 14}px` } : null, title, // subpasta recuada (spec 066)
  }, ic ? icon(ic, 14) : h('span', { class: 'sp-dot', style: { background: color } }), h('span', { class: 'ellipsis' }, text), h('small', {}, String(count)));
  const drawNav = () => {
    const kindsHere = PICKABLE.filter((k) => kinds.includes(k) && items.some((s) => s.kind === k));
    nav.replaceChildren(...[
      ...scopes().map(([id, t, ic, n]) => navItem(id, t, ic, n)),
      folders().length ? h('div', { class: 'sp-nav-title' }, 'Pastas') : null,
      ...flatTree(folders()).map(({ folder: f, level }) => navItem(`folder:${f.id}`, f.name, null,
        items.filter((s) => live(s) && inFolder(f.id)(s)).length, colorOf(f), level, level > 1 ? folderPath(f.id) : null)),
      folders().length ? navItem('nofolder', 'Sem pasta', 'folder-closed', items.filter((s) => live(s) && !s.info?.folder).length) : null,
      h('div', { class: 'sp-nav-title' }, 'Tipos'),
      ...kindsHere.map((k) => navItem(`kind:${k}`, KINDS[k].title, KINDS[k].icon, items.filter((s) => live(s) && s.kind === k).length)),
      items.some((s) => s.info?.archived) ? navItem('archived', 'Arquivadas', 'archive', items.filter((s) => s.info?.archived).length) : null,
    ].filter(Boolean));
  };

  const row = (s) => h('div', {
    class: ['sp-item', onPickMany && 'pickable', ui.selected === s.value && 'selected', s.blocked && 'blocked'], role: 'option', 'aria-selected': String(ui.selected === s.value),
    'aria-disabled': s.blocked ? 'true' : null, dataset: { value: s.value }, title: s.blocked || s.title, style: { '--src-color': KINDS[s.kind].color },
    onclick: (e) => {
      if (onPickMany && (e.ctrlKey || e.metaKey || e.shiftKey)) { e.preventDefault(); toggle(s.value, e.shiftKey); return; }
      select(s.value);
    },
    ondblclick: (e) => { if (!e.ctrlKey && !e.metaKey && !e.shiftKey) choose(s.value); },
  },
  onPickMany ? h('input', {
      type: 'checkbox', class: 'sp-check', checked: ui.marked.includes(s.value), disabled: Boolean(s.blocked), 'aria-label': `Marcar ${s.title}`,
      title: s.blocked ? s.blocked : 'Marcar para escolher várias de uma vez (ou Ctrl+clique)',
      // sem preventDefault: ele faz o navegador desfazer a marca que o drawMarks acabou de pôr (RF-7501)
      onclick: (e) => { e.stopPropagation(); toggle(s.value, e.shiftKey); },
      ondblclick: (e) => e.stopPropagation(),
    }) : null,
  h('span', { class: 'sp-item-icon' }, icon(KINDS[s.kind].icon, ui.view === 'grid' ? 22 : 15)),
  // Nos ícones, o nome pode quebrar depois de _ . - (clientes_ | enterprise.csv), não no meio da palavra.
  h('span', { class: 'sp-item-text' }, h('b', { class: 'ellipsis' }, ui.view === 'grid' ? s.title.replace(/([_.\-])/g, '$1​') : s.title), h('small', { class: 'ellipsis' }, s.blocked || s.meta)),
  ui.view === 'list' ? h('span', { class: 'sp-item-kind' }, KINDS[s.kind].one) : null,
  ui.view === 'list' ? h('span', { class: ['sp-item-use', usageText(s) === 'sem uso' && 'muted'] }, usageText(s)) : null);

  const drawList = () => {
    const shown = visible();
    list.className = `sp-list ${ui.view === 'grid' ? 'grid' : ''}`;
    list.replaceChildren(...(shown.length ? shown.map(row) : [h('p', { class: 'sp-empty' }, ui.query ? `Nada encontrado para "${ui.query}".` : 'Nenhuma fonte aqui.')]));
    list.querySelector('.sp-item.selected')?.scrollIntoView({ block: 'nearest' });
    drawMarks();
  };

  let previewSeq = 0;
  const select = (v) => {
    ui.selected = v;
    for (const el of list.querySelectorAll('.sp-item')) {
      const on = el.dataset.value === v;
      el.classList.toggle('selected', on);
      el.setAttribute('aria-selected', String(on));
      if (on) el.scrollIntoView({ block: 'nearest' });
    }
    const s = items.find((x) => x.value === v);
    pickBtn.disabled = ui.marked.length > 1 ? false : !s || Boolean(s.blocked);
    drawPreview(s);
  };

  const drawPreview = (s) => {
    const seq = ++previewSeq;
    if (!s) { side.replaceChildren(h('p', { class: 'muted' }, 'Escolha uma fonte para ver as primeiras linhas.')); return; }
    const table = h('div', { class: 'sp-table' }, h('p', { class: 'muted' }, 'Carregando a prévia…'));
    side.replaceChildren(...[
      h('div', { class: 'sp-preview-head', style: { '--src-color': KINDS[s.kind].color } }, icon(KINDS[s.kind].icon, 18), h('div', {},
        h('b', {}, s.title), h('small', {}, `${KINDS[s.kind].one} · ${s.meta}`))),
      s.info?.description || s.raw?.description ? h('p', { class: 'sp-desc' }, s.info.description || s.raw.description) : null,
      h('p', { class: 'sp-use' }, icon('workflow', 12), ` ${usageText(s)}`),
      s.blocked ? h('p', { class: 'api-warn' }, icon('alert', 13), ` ${s.blocked}`) : null,
      table].filter(Boolean));
    const show = (p) => { if (seq === previewSeq) import('./datasets.js').then(({ previewTable }) => table.replaceChildren(previewTable(p.columns, p.rows.slice(0, 12)))); };
    const fail = (err) => { if (seq === previewSeq) table.replaceChildren(h('p', { class: 'text-error' }, err.message)); };
    if (s.kind === 'file') api.previewDataset(s.raw.name, {}, 20).then(show, fail);
    else if (s.kind === 'folder') api.previewFolder(s.raw, 20).then(show, fail);
    else if (s.kind === 'query') api.previewQuery({ connection: s.raw.connection, mode: s.raw.mode, table: s.raw.table, query: s.raw.query }, 20).then(show, fail);
    else {
      // API, Jira e PDF: a prévia chama a rede ou lê os documentos; só quando a pessoa pedir.
      table.replaceChildren(s.kind === 'api' || s.kind === 'jira'
        ? button({ icon: 'eye', label: s.kind === 'api' ? 'Carregar prévia (chama a API)' : 'Carregar prévia (consulta o Jira)', size: 'sm', onClick: () => {
          table.replaceChildren(h('p', { class: 'muted' }, 'Carregando…'));
          (s.kind === 'api' ? api.previewApi(s.raw, 20) : api.previewJira({ ...s.raw, rows: 20 })).then(show, fail);
        } })
        : h('p', { class: 'muted' }, 'A prévia do PDF fica na vista Dados, com o documento ao lado.'));
    }
  };

  // Teclado: setas andam na lista (com Shift, marcam), espaço marca, Enter escolhe, digitar vai para a busca.
  const keyboard = { anchor: null, base: [] };
  const onKey = (e) => {
    const shown = visible();
    const at = shown.findIndex((s) => s.value === ui.selected);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const next = shown[Math.max(0, Math.min(shown.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))];
      if (!next) return;
      if (e.shiftKey && onPickMany) {
        const keys = shown.filter((s) => !s.blocked).map((s) => s.value);
        ui.marked = rangeFrom(keyboard, keys, ui.selected, next.value, ui.marked);
        ui.anchor = next.value;
      } else keyboard.anchor = null;
      select(next.value);
      drawMarks();
    } else if (e.key === ' ' && e.target === list && onPickMany && ui.selected) {
      e.preventDefault();
      keyboard.anchor = null;
      toggle(ui.selected);
    } else if (e.key === 'Enter' && ui.selected) {
      e.preventDefault();
      choose(ui.selected);
    } else if (e.target === list && e.key.length === 1 && !e.ctrlKey && !e.metaKey) {
      search.focus();
    }
  };
  search.addEventListener('keydown', onKey);
  list.addEventListener('keydown', onKey);
  // Segurar e arrastar o mouse soma às marcadas as fontes que o retângulo toca (RF-6027, RF-7502); as bloqueadas ficam
  // de fora. Na caixinha, o gesto é sempre um clique, mesmo que a mão trema.
  if (onPickMany) {
    attachLasso(list, {
      items: () => [...list.querySelectorAll('.sp-item:not(.blocked)')],
      get: () => ui.marked, add: true, canStart: (e) => !e.target.closest('.sp-check'),
      set: (values) => { ui.marked = values; keyboard.anchor = null; drawMarks(); },
    });
  }

  const afterCreate = async (picked) => { reload(); drawNav(); drawList(); if (picked) select(picked); };
  const createButtons = [
    kinds.includes('file') ? button({ icon: 'upload', label: 'Enviar arquivo', size: 'sm', onClick: async () => {
      const { accept, uploadFiles } = await import('./datasets.js');
      const input = h('input', { type: 'file', accept: accept(), multiple: false });
      input.addEventListener('change', () => uploadFiles([...input.files], { onUploaded: (info) => afterCreate(info.name) }));
      input.click();
    } }) : null,
    kinds.includes('query') ? button({ icon: 'server', label: 'Nova consulta', size: 'sm', onClick: async () => {
      const { openQueryEditor } = await import('./connections.js');
      openQueryEditor({ onSaved: (saved) => afterCreate(`${QUERY_PREFIX}${saved.id}`) });
    } }) : null,
    kinds.includes('api') ? button({ icon: 'globe', label: 'Nova API', size: 'sm', onClick: async () => {
      const { openApiEditor } = await import('./apis.js');
      openApiEditor({ onSaved: (saved) => afterCreate(`${API_PREFIX}${saved.id}`) });
    } }) : null,
  ].filter(Boolean);

  drawNav();
  drawList();
  select(ui.selected);
  const body = h('div', { class: 'sp' },
    nav,
    h('section', { class: 'sp-main' }, h('div', { class: 'sp-bar' }, search, sort, viewBtn), list, markBar,
      h('div', { class: 'sp-create' }, h('span', { class: 'field-help' }, 'Não achou?'), ...createButtons)),
    side);
  dialog = openDialog({ title, body, size: 'xl', actions: [button({ label: 'Cancelar', variant: 'ghost', onClick: () => dialog.close() }), pickBtn] });
  requestAnimationFrame(() => search.focus());
  return dialog;
}
