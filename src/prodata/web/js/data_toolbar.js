// A barra da lista da vista Dados (spec 066, RF-6631..6633 e RF-6641..6643): Lista ou Cartões e um botão com o
// agrupamento e a ordem, ao lado da busca; os filtros numa segunda linha que rola de lado, com os ativos em etiquetas;
// a contagem "12 de 340 fontes"; a dica das pastas e a sugestão de arquivar em linhas discretas; a faixa Recentes; o
// caminho da pasta aberta sozinha. Só desenha: o que cada botão faz chega por `ctx`.

import { FILTER_KINDS, STATES, UPDATED } from './data_filters.js';
import { KINDS } from './data_sources.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { showMenu } from './ui.js';

export const MODES = { folders: ['Pastas', 'folder-closed'], kinds: ['Tipos', 'stack'], flows: ['Fluxos', 'workflow'] };
export const SORTS = {
  name: 'Nome', used: 'Mais usadas', recent: 'Mais recentes', updated: 'Atualizada', size: 'Tamanho', rows: 'Linhas',
  kind: 'Tipo', folder: 'Pasta',
};

const at = (e) => { const r = e.currentTarget.getBoundingClientRect(); return [r.left, r.bottom + 4]; };

/** Lista ou Cartões e o botão de agrupar e ordenar, à direita da busca. */
export function viewControls(ctx) {
  const seg = (view, label, iconName) => h('button', {
    type: 'button', role: 'radio', class: 'dl-view-btn', 'aria-checked': String(ctx.view === view), title: label, 'aria-label': label,
    onclick: () => ctx.setView(view),
  }, icon(iconName, 14));
  const [modeLabel, modeIcon] = MODES[ctx.prefs.mode];
  return [
    h('div', { class: 'dl-view', role: 'radiogroup', 'aria-label': 'Jeito de mostrar' },
      seg('list', 'Lista', 'rows'), seg('cards', 'Cartões', 'cards')),
    h('button', {
      type: 'button', class: 'dl-options', title: `Agrupado por ${modeLabel.toLowerCase()}, em ordem de ${SORTS[ctx.prefs.sort].toLowerCase()}. Clique para mudar`,
      'aria-haspopup': 'menu', onclick: (e) => showMenu(...at(e), optionsMenu(ctx)),
    }, icon(modeIcon, 13), h('span', {}, modeLabel), icon('sort', 12)),
  ];
}

function optionsMenu(ctx) {
  const { prefs } = ctx;
  return [
    { label: 'Agrupar por', icon: 'group', value: MODES[prefs.mode][0], submenu: () => Object.entries(MODES).map(([k, [label, ic]]) => ({
      label, icon: ic, checked: prefs.mode === k, radio: true, onSelect: () => ctx.setMode(k) })) },
    { label: 'Ordenar por', icon: 'sort', value: SORTS[prefs.sort], submenu: () => [
      ...Object.entries(SORTS).map(([k, label]) => ({ label, checked: prefs.sort === k, radio: true, onSelect: () => ctx.setSort(k) })),
      'separator',
      { label: 'Inverter a ordem', icon: 'repeat', onSelect: () => ctx.setSort(prefs.sort, true) },
    ] },
    'separator',
    { label: 'Recolher tudo', icon: 'chevron-right', onSelect: () => ctx.collapseAll(true) },
    { label: 'Abrir tudo', icon: 'chevron-down', onSelect: () => ctx.collapseAll(false) },
    { label: 'Juntar arquivos em séries', checked: prefs.series, title: 'fechamento_jan.csv … fechamento_dez.csv numa linha só', onSelect: () => ctx.toggleSeries() },
    prefs.tipDone ? { label: 'Mostrar a dica das pastas', icon: 'info', onSelect: () => ctx.showTip() } : null,
  ].filter(Boolean);
}

/**
 * Um filtro com várias escolhas: o menu reabre depois de cada clique, para marcar outra. `items()` lê a barra como
 * está agora (a lista foi redesenhada com o filtro novo).
 */
function pickMenu(x, y, items) {
  const wrap = () => items().map((it) => (typeof it === 'string' || !it.onSelect ? it
    : { ...it, onSelect: () => { it.onSelect(); requestAnimationFrame(() => showMenu(x, y, wrap())); } }));
  showMenu(x, y, wrap());
}

function kindItems(ctx) {
  const { filters, counts } = ctx;
  return Object.entries(FILTER_KINDS).filter(([k]) => counts.kinds[k] || filters.kinds.includes(k)).map(([k, label]) => ({
    label: `${label} (${counts.kinds[k] || 0})`, checked: filters.kinds.includes(k),
    onSelect: () => ctx.setFilters({ kinds: filters.kinds.includes(k) ? filters.kinds.filter((x) => x !== k) : [...filters.kinds, k] }),
  }));
}

function flowItems(ctx) {
  const { filters, counts } = ctx;
  if (!counts.flows.length) return [{ note: 'Nenhum fluxo usa as fontes ainda' }];
  return counts.flows.map((f) => ({
    label: `${f.name} (${f.n})`, icon: 'workflow', checked: filters.flows.includes(f.id),
    onSelect: () => ctx.setFilters({ flows: filters.flows.includes(f.id) ? filters.flows.filter((x) => x !== f.id) : [...filters.flows, f.id] }),
  }));
}

const updatedItems = (ctx) => Object.entries(UPDATED).map(([k, label]) => ({
  label: `${label} (${ctx.counts.updated[k] || 0})`, checked: ctx.filters.updated === k, radio: true,
  onSelect: () => ctx.setFilters({ updated: ctx.filters.updated === k ? null : k }),
}));

/** Um filtro: sem escolha, um botão "Tipo ▾"; com escolha, a etiqueta "Tipo: Excel, API ×". */
function filterButton(ctx, { id, label, chosen, items, multi }) {
  const open = (e) => {
    const [x, y] = at(e);
    if (multi) pickMenu(x, y, () => items(ctx.current())); else showMenu(x, y, items(ctx));
  };
  if (!chosen.length) {
    return h('button', { type: 'button', class: 'org-chip dl-filter', dataset: { filter: id }, 'aria-haspopup': 'menu', onclick: open },
      label, icon('chevron-down', 11));
  }
  const text = chosen.length > 2 ? `${chosen.slice(0, 2).join(', ')} e mais ${chosen.length - 2}` : chosen.join(', ');
  return h('span', { class: 'dl-tag', dataset: { filter: id } },
    h('button', { type: 'button', class: 'dl-tag-label', 'aria-haspopup': 'menu', title: `${label}: ${chosen.join(', ')}`, onclick: open },
      h('span', { class: 'dl-tag-key' }, `${label}:`), ` ${text}`),
    h('button', { type: 'button', class: 'dl-tag-x', title: `Tirar o filtro ${label}`, 'aria-label': `Tirar o filtro ${label}`,
      onclick: () => ctx.setFilters({ [id]: id === 'updated' ? null : [] }) }, icon('x', 11)));
}

/** A segunda linha: a situação (Todas, Com problema, Sem uso, Fixadas) e os filtros Tipo, Fluxo e Atualizada. */
export function filterRow(ctx) {
  const { filters, counts } = ctx;
  const states = STATES.map(([k, label, ic]) => {
    const n = counts.states[k] || 0;
    if (k !== 'all' && !n && filters.state !== k) return null;
    return h('button', {
      type: 'button', role: 'radio', class: ['org-chip', `org-chip-${k}`], 'aria-checked': String(filters.state === k),
      onclick: () => ctx.setFilters({ state: filters.state === k ? 'all' : k }),
    }, ic ? icon(ic, 12) : null, label, h('b', {}, String(n)));
  });
  const flowName = (id) => counts.flows.find((f) => f.id === id)?.name || id;
  return h('div', { class: 'dl-filters org-chips', role: 'group', 'aria-label': 'Filtrar fontes' },
    h('span', { class: 'dl-states', role: 'radiogroup', 'aria-label': 'Situação' }, states),
    filterButton(ctx, { id: 'kinds', label: 'Tipo', chosen: filters.kinds.map((k) => FILTER_KINDS[k] || k), items: kindItems, multi: true }),
    filterButton(ctx, { id: 'flows', label: 'Fluxo', chosen: filters.flows.map(flowName), items: flowItems, multi: true }),
    filterButton(ctx, { id: 'updated', label: 'Atualizada', chosen: filters.updated ? [UPDATED[filters.updated]] : [], items: updatedItems }),
    counts.archived ? h('button', {
      type: 'button', class: 'org-chip dl-archived-chip', 'aria-pressed': String(filters.archived),
      title: 'As arquivadas não entram na busca nem nos filtros, a não ser com esta opção',
      onclick: () => ctx.setFilters({ archived: !filters.archived }),
    }, icon(filters.archived ? 'check' : 'archive', 12), 'Incluir arquivadas', h('b', {}, String(counts.archived))) : null);
}

/** "12 de 340 fontes", com Limpar filtros, quando a busca ou um filtro está valendo. */
export function countLine(ctx) {
  if (!ctx.narrowed) return null;
  return h('div', { class: 'dl-count', role: 'status' },
    h('span', {}, h('b', {}, String(ctx.shown)), ` de ${ctx.total} fonte${ctx.total === 1 ? '' : 's'}`),
    ctx.active ? h('button', { type: 'button', class: 'link-btn', onclick: () => ctx.clearFilters() }, 'Limpar filtros') : null);
}

/** A dica das pastas, numa linha só, que fecha e só volta pelo menu (RF-6633). */
export function tipLine(ctx) {
  return h('div', { class: 'org-tip dl-tip' },
    icon('folder-closed', 14),
    h('span', {}, h('strong', {}, 'Organize por assunto: '), 'junte arquivos, consultas e APIs do mesmo tema numa pasta. Os fluxos não mudam.'),
    button({ icon: 'plus', label: 'Criar pasta', size: 'sm', variant: 'ghost', onClick: () => ctx.newFolder() }),
    button({ icon: 'x', title: 'Fechar a dica (volta pelo menu da lista)', size: 'sm', variant: 'ghost', onClick: () => ctx.closeTip() }));
}

/** A sugestão de arquivar (RF-6643): uma linha, uma vez por semana no máximo; a decisão é da pessoa. */
export function suggestLine(ctx) {
  return h('div', { class: 'dl-suggest', role: 'status' },
    icon('archive', 14),
    h('span', {}, h('b', {}, `${ctx.count} fontes`), ' paradas há mais de 90 dias, sem uso em nenhum fluxo'),
    button({ label: 'Revisar', size: 'sm', onClick: () => ctx.review() }),
    button({ icon: 'x', title: 'Agora não', size: 'sm', variant: 'ghost', onClick: () => ctx.dismiss() }));
}

/** A faixa Recentes (RF-6641): as últimas 8 abertas ou postas num fluxo; recolhível. */
export function recentStrip(ctx) {
  const { items, closed } = ctx;
  return h('section', { class: ['dl-recent', closed && 'closed'], 'aria-label': 'Recentes' },
    h('button', { type: 'button', class: 'dl-recent-head', 'aria-expanded': String(!closed), onclick: () => ctx.toggle() },
      icon(closed ? 'chevron-right' : 'chevron-down', 12), icon('clock', 12), 'Recentes', h('span', { class: 'org-count' }, String(items.length))),
    closed ? null : h('div', { class: 'dl-recent-list' }, items.map((s) => h('button', {
      type: 'button', class: ['dl-recent-chip', ctx.selectedKey === s.key && 'active'], dataset: { key: s.key }, title: s.name,
      style: { '--kind': KINDS[s.kind].color }, onclick: () => ctx.onOpen(s.key),
    }, icon(KINDS[s.kind].icon, 12), h('span', { class: 'ellipsis' }, s.title)))));
}

/** Ver só esta pasta (RF-6613): o caminho, com Voltar; cada pedaço do caminho abre aquela pasta. */
export function scopeBar(ctx) {
  return h('div', { class: 'dl-scope', style: { '--folder': ctx.color } },
    button({ icon: 'chevron-left', label: 'Voltar', size: 'sm', variant: 'ghost', onClick: () => ctx.setScope(null) }),
    h('nav', { class: 'dl-path', 'aria-label': 'Caminho da pasta' }, ctx.path.flatMap((f, i) => [
      i ? h('span', { class: 'dl-path-sep', 'aria-hidden': 'true' }, '›') : null,
      i === ctx.path.length - 1 ? h('strong', { 'aria-current': 'page' }, icon('folder-closed', 13), f.name)
        : h('button', { type: 'button', class: 'link-btn', onclick: () => ctx.setScope(f.id) }, f.name),
    ])));
}
