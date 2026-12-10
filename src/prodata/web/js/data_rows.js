// A Lista da vista Dados (spec 066, RF-6601..6605): uma linha de altura fixa por fonte, colunas conforme a largura,
// o cabeçalho que ordena e o menu que escolhe as colunas. Com milhares de fontes, só as linhas que aparecem (e uma
// folga em volta) existem na tela: a altura total é reservada e as linhas são postas na posição certa.

import { cellOf, hitNote, titleWithHit } from './data_cells.js';
import { gapsText } from './data_series.js';
import { KINDS } from './data_sources.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { isPicked } from './data_pick.js';

export const ROW_H = 28;
const MARGIN = 12; // linhas desenhadas além das visíveis, em cima e embaixo

/** As colunas, a partir de que largura da lista aparecem e a ordem que o clique no cabeçalho usa. */
export const COLUMNS = [
  { id: 'name', label: 'Nome', sort: 'name', from: 0 },
  { id: 'kind', label: 'Tipo', sort: 'kind', from: 560, width: '96px' },
  { id: 'used', label: 'Usada por', sort: 'used', from: 560, width: '92px' },
  { id: 'updated', label: 'Atualizada', sort: 'updated', from: 560, width: '96px' },
  { id: 'size', label: 'Tamanho', sort: 'size', from: 760, width: '82px', num: true },
  { id: 'rows', label: 'Linhas', sort: 'rows', from: 760, width: '82px', num: true },
  { id: 'folder', label: 'Pasta', sort: 'folder', from: 900, width: 'minmax(110px, 0.6fr)' },
];

/** As colunas que cabem nessa largura, sem as que a pessoa escondeu. Abaixo de 560 px, a linha compacta. */
export const columnsFor = (width, hidden = []) => COLUMNS.filter((c) => c.id === 'name' || (width >= c.from && !hidden.includes(c.id)));
export const gridOf = (cols) => ['minmax(160px, 1fr)', ...cols.slice(1).map((c) => c.width)].join(' ');

const indent = (depth) => ({ '--depth': String(depth) });

function stateBadge(source) {
  if (source.state.tone === 'ok') return null;
  return h('span', { class: ['dv-state', `tone-${source.state.tone}`] }, source.state.label);
}

/**
 * `ctx`: columns() → as colunas da vez; hit(source); selectedKey; bindItem(el, source, readers); toggle(node);
 * groupMenu(node, x, y); seriesMenu(node, x, y); groupDrop(el, node); folderDrag(el, folder); newFolder();
 * sortBy(colId); sort ({ sort, dir }); columnsMenu(x, y).
 */
export function rowRenderer(ctx) {
  const more = (title, onMenu) => button({ icon: 'more', title, size: 'sm', variant: 'ghost',
    onClick: (e) => { e.stopPropagation(); const r = e.currentTarget.getBoundingClientRect(); onMenu(r.left, r.bottom + 4); } });

  function groupRow(node) {
    const el = h('div', {
      class: ['dl-row', 'dl-group', node.folder && 'is-folder', node.closed && 'closed'], role: 'treeitem', tabindex: '-1',
      'aria-expanded': String(!node.closed), 'aria-level': String(node.depth + 1), dataset: { group: node.id },
      style: { ...indent(node.depth), '--folder': node.color }, onclick: () => ctx.toggle(node),
      oncontextmenu: node.folder ? (e) => { e.preventDefault(); ctx.groupMenu(node, e.clientX, e.clientY); } : null,
    },
    icon(node.closed ? 'chevron-right' : 'chevron-down', 13),
    h('span', { class: 'dl-group-icon' }, icon(node.icon, 14)),
    h('strong', { class: 'ellipsis' }, node.title),
    node.flow?.active ? h('span', { class: 'org-flow-badge tone-info' }, 'aberto') : null,
    node.flow?.dirty ? h('span', { class: 'org-flow-badge tone-warn' }, 'não salvo') : null,
    node.alert && node.closed ? h('span', { class: 'dl-alert', title: 'Alguma fonte aqui dentro tem problema' }) : null,
    h('span', { class: 'org-count' }, String(node.count)),
    node.folder ? more(`Opções da pasta ${node.title}`, (x, y) => ctx.groupMenu(node, x, y)) : null,
    node.flow && !node.flow.active ? more(`Opções do fluxo ${node.title}`, (x, y) => ctx.groupMenu(node, x, y)) : null);
    if (node.drop) ctx.groupDrop(el, node);
    if (node.folder) ctx.folderDrag(el, node.folder);
    return el;
  }

  function seriesRow(node) {
    const s = node.series;
    const gaps = gapsText(s.gaps);
    return h('div', {
      class: ['dl-row', 'dl-series', node.closed && 'closed'], role: 'treeitem', tabindex: '-1', 'aria-expanded': String(!node.closed),
      dataset: { group: node.id }, style: indent(node.depth), title: `${s.summary}${gaps ? `\n${gaps}` : ''}`,
      onclick: () => ctx.toggle(node), oncontextmenu: (e) => { e.preventDefault(); ctx.seriesMenu(node, e.clientX, e.clientY); },
    },
    icon(node.closed ? 'chevron-right' : 'chevron-down', 13),
    h('span', { class: 'dl-series-icon', style: { '--kind': KINDS.file.color } }, icon('stack', 14)),
    h('strong', { class: 'mono ellipsis' }, s.template),
    h('span', { class: 'dl-series-meta ellipsis' }, `${s.items.length} arquivos · ${s.items[0].label} a ${s.items.at(-1).label}`),
    gaps ? h('span', { class: 'dl-gaps' }, gaps) : null,
    node.alert ? h('span', { class: 'dl-alert', title: 'Algum arquivo da série tem problema' }) : null,
    more(`Opções da série ${s.template}`, (x, y) => ctx.seriesMenu(node, x, y)));
  }

  function sourceRow(node) {
    const { source } = node;
    const sheet = node.type === 'sheet';
    const cols = ctx.columns();
    const hit = ctx.hit(source);
    const kind = KINDS[source.kind];
    const use = cols.length > 1 ? null : cellOf(source, 'used'); // linha compacta: o uso em poucas palavras
    const name = h('span', { class: 'dl-name' },
      h('span', { class: 'dl-icon dv-card-icon', style: { '--kind': sheet ? 'var(--cat-inout)' : kind.color } },
        sheet ? null : h('input', { type: 'checkbox', class: 'dv-card-check', checked: isPicked(source.key), tabindex: '-1', 'aria-hidden': 'true',
          title: 'Marcar (para mover, fixar, arquivar ou excluir várias de uma vez)' }),
        icon(sheet ? 'table' : kind.icon, 14)),
      node.part ? h('span', { class: 'dl-part' }, node.part) : null,
      h('span', { class: 'dl-title ellipsis' }, titleWithHit(source, hit)),
      source.info?.pinned && !sheet ? h('span', { class: 'org-star', title: 'Fixada no topo' }, icon('star', 11)) : null,
      stateBadge(source),
      hitNote(hit),
      use ? h('span', { class: ['dl-use', use.none && 'none'], title: use.title || null }, use.text) : null);
    const cells = cols.slice(1).map((c) => {
      const v = cellOf(source, c.id);
      return h('span', { class: ['dl-cell', c.num && 'num', v.none && 'none'], title: v.title || null }, v.text);
    });
    const el = h('div', {
      class: ['dl-row', 'dl-item', sheet && 'dl-sheet', ctx.selectedKey === source.key && 'active', isPicked(source.key) && 'picked', source.gone && 'gone'],
      role: 'treeitem', tabindex: '0', dataset: { key: source.key }, style: indent(node.depth),
      'aria-selected': String(isPicked(source.key)),
    }, name, ...cells);
    ctx.bindItem(el, source, { sheet, readers: node.readers });
    return el;
  }

  const emptyRow = (node) => h('div', { class: 'dl-row dl-empty', style: indent(node.depth) },
    node.kind === 'loose' ? 'Tudo organizado em pastas' : [icon('download', 13), 'Arraste fontes para cá']);

  const newRow = () => h('button', { type: 'button', class: 'dl-row dl-new org-new-folder', onclick: () => ctx.newFolder() }, icon('plus', 13), 'Nova pasta');

  return (row) => (row.type === 'group' ? groupRow(row) : row.type === 'series' ? seriesRow(row)
    : row.type === 'empty' ? emptyRow(row) : row.type === 'new-folder' ? newRow() : sourceRow(row));
}

/** O cabeçalho das colunas: clicar ordena, de novo inverte; o botão do fim escolhe as colunas. */
export function headerRow(ctx) {
  const cols = ctx.columns();
  return h('div', { class: 'dl-head', role: 'row', style: { '--dl-cols': gridOf(cols) } },
    cols.map((c) => {
      const on = ctx.sort.sort === c.sort;
      return h('button', {
        type: 'button', class: ['dl-head-cell', c.num && 'num', on && 'on'], role: 'columnheader',
        'aria-sort': on ? (ctx.sort.dir < 0 ? 'descending' : 'ascending') : 'none',
        title: on ? 'Clique para inverter a ordem' : `Ordenar por ${c.label.toLowerCase()}`, onclick: () => ctx.sortBy(c.sort),
      }, c.label, on ? icon(ctx.sort.dir < 0 ? 'arrow-down' : 'arrow-up', 11) : null);
    }),
    button({ icon: 'columns', title: 'Escolher as colunas', size: 'sm', variant: 'ghost', dataset: { action: 'columns' },
      onClick: (e) => { const r = e.currentTarget.getBoundingClientRect(); ctx.columnsMenu(r.left, r.bottom + 4); } }));
}

/**
 * A lista virtual. `scroller()`: o elemento que rola (a coluna da lista); `render(row)`: o elemento de uma linha.
 * Devolve o corpo e as funções para trocar as linhas, repintar a marcação e levar o foco a uma fonte.
 */
export function virtualList({ scroller, render }) {
  const body = h('div', { class: 'dl-body', role: 'tree', 'aria-label': 'Fontes' });
  let rows = [];
  let shown = [-1, -1];
  let frame = 0;
  let bound = null;

  function paint(force = false) {
    const sc = scroller();
    if (!sc || !body.isConnected) return;
    const top = body.getBoundingClientRect().top - sc.getBoundingClientRect().top;
    const start = Math.max(0, Math.floor(-top / ROW_H) - MARGIN);
    const end = Math.min(rows.length, Math.ceil((sc.clientHeight - top) / ROW_H) + MARGIN);
    if (!force && start === shown[0] && end === shown[1]) return;
    const focused = document.activeElement?.closest?.('.dl-item')?.dataset.key;
    shown = [start, end];
    body.replaceChildren(...rows.slice(start, end).map((row, i) => {
      const el = render(row);
      el.style.top = `${(start + i) * ROW_H}px`;
      return el;
    }));
    if (focused && body.contains(document.activeElement) === false) body.querySelector(`.dl-item[data-key="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  }
  const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => paint()); };

  function attach() {
    const sc = scroller();
    if (!sc || bound === sc) return;
    bound?.removeEventListener('scroll', schedule);
    sc.addEventListener('scroll', schedule, { passive: true });
    bound = sc;
  }

  return {
    body,
    setRows(next) {
      rows = next;
      body.style.height = `${rows.length * ROW_H}px`;
      attach();
      paint(true);
    },
    paint: () => { attach(); paint(true); },
    /** Marcar não refaz as linhas: só as classes, para o foco e a rolagem ficarem onde estão. */
    repaintPicks() {
      for (const el of body.querySelectorAll('.dl-item')) {
        const on = isPicked(el.dataset.key);
        el.classList.toggle('picked', on);
        el.setAttribute('aria-selected', String(on));
        const box = el.querySelector('.dv-card-check');
        if (box) box.checked = on;
      }
    },
    /** Rola até a linha (se ainda não está desenhada) e põe o foco nela. */
    focusKey(key) {
      const at = rows.findIndex((r) => r.key === key);
      const sc = scroller();
      if (at < 0 || !sc) return;
      const top = body.getBoundingClientRect().top - sc.getBoundingClientRect().top + at * ROW_H;
      if (top < ROW_H * 2) sc.scrollTop += top - ROW_H * 2;
      else if (top > sc.clientHeight - ROW_H * 2) sc.scrollTop += top - sc.clientHeight + ROW_H * 2;
      paint(true);
      body.querySelector(`.dl-item[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
    },
    /** O retângulo do mouse (lasso), em coordenadas de `box`: as fontes das linhas que ele toca, mesmo fora da tela. */
    hits(rect, box) {
      const offset = body.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
      const a = Math.max(0, Math.floor((rect.t - offset) / ROW_H));
      const b = Math.min(rows.length - 1, Math.floor((rect.b - offset) / ROW_H));
      const out = [];
      for (let i = a; i <= b; i += 1) if (rows[i]?.type === 'source') out.push(rows[i].key);
      return out;
    },
    rows: () => rows,
  };
}
