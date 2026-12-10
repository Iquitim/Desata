// Spec 066: o que a lista da vista Dados mostra, como uma árvore de grupos (Fixadas, pastas e subpastas, tipos,
// fluxos, Sem pasta, Arquivadas), séries e fontes. Os Cartões desenham a árvore; a Lista a achata em linhas de altura
// fixa e desenha só as que aparecem. Só contas: o que depende da tela chega por `o`, para os testes no Node.

import { childrenOf, MAX_DEPTH } from './data_tree.js';
import { groupSeries } from './data_series.js';

const byTitle = (a, b) => a.title.localeCompare(b.title, 'pt-BR', { sensitivity: 'base', numeric: true });
const text = (a, b) => String(a || '').localeCompare(String(b || ''), 'pt-BR', { sensitivity: 'base', numeric: true });

/** Para cada ordem, a direção que o primeiro clique usa: nomes de A a Z, números e datas do maior para o menor. */
export const SORT_DIR = { name: 1, kind: 1, folder: 1, used: -1, recent: -1, size: -1, rows: -1, updated: -1 };

/**
 * A comparação de duas fontes. `deps`: uses(s) → número de fluxos, recency(s), size(s), rows(s), updated(s),
 * folder(s) → caminho da pasta, kind(s) → nome do tipo. Empate: pelo nome.
 */
export function comparator(sort, dir, deps) {
  const value = {
    used: deps.uses, recent: deps.recency, size: deps.size, rows: deps.rows, updated: deps.updated,
  }[sort];
  const d = dir < 0 ? -1 : 1;
  if (value) return (a, b) => d * ((value(a) || 0) - (value(b) || 0)) || byTitle(a, b);
  if (sort === 'kind') return (a, b) => d * text(deps.kind(a), deps.kind(b)) || byTitle(a, b);
  if (sort === 'folder') return (a, b) => d * text(deps.folder(a), deps.folder(b)) || byTitle(a, b);
  return (a, b) => d * byTitle(a, b);
}

const sourceNode = (source, depth, o) => ({
  type: 'source', key: source.key, source, depth,
  children: (o.sheetsOf?.(source) || []).map((sheet) => ({ type: 'sheet', key: sheet.key, source: sheet, depth: depth + 1 })),
});

/** As fontes de um grupo, com as séries no lugar da primeira fonte de cada uma (a ordem pedida continua valendo). */
function leaves(items, depth, where, o) {
  const { series } = groupSeries(items, o.series || {});
  const seriesOf = new Map();
  for (const s of series) for (const it of s.items) seriesOf.set(it.source.key, s);
  const out = [];
  const done = new Set();
  for (const source of items) {
    const s = seriesOf.get(source.key);
    if (!s) { out.push(sourceNode(source, depth, o)); continue; }
    if (done.has(s.id)) continue;
    done.add(s.id);
    const id = `series:${where}:${s.id}`;
    out.push({
      type: 'series', id, series: s, depth, closed: o.closed(id, true), defaultClosed: true, count: s.items.length,
      alert: s.items.some((it) => o.problem(it.source)),
      children: s.items.map((it) => ({ ...sourceNode(it.source, depth + 1, o), part: it.label })),
    });
  }
  return out;
}

function group(id, fields, children, o, closedByDefault = false) {
  const count = fields.count ?? children.reduce((n, c) => n + (c.type === 'group' || c.type === 'series' ? c.count : 1), 0);
  return {
    type: 'group', id, depth: 0, closed: o.closed(id, closedByDefault), defaultClosed: closedByDefault, empty: null, drop: null,
    folder: null, alert: children.some((c) => c.alert || (c.source && o.problem(c.source))), ...fields, count, children,
  };
}

/** Uma pasta com as subpastas e as fontes. Some quando a lista está filtrada e não sobra nada dentro. */
function folderNode(folder, depth, rest, o) {
  const subs = depth + 1 < MAX_DEPTH + 1
    ? childrenOf(o.folders, folder.id).map((f) => folderNode(f, depth + 1, rest, o)).filter(Boolean) : [];
  const own = rest.filter((s) => s.info?.folder === folder.id);
  const node = group(folder.id, {
    title: folder.name, color: o.colorOf(folder), icon: 'folder-closed', folder, depth,
    drop: { kind: 'folder', id: folder.id }, empty: 'folder',
  }, [...subs, ...leaves(own, depth + 1, folder.id, o)], o);
  return o.narrowed && !node.count ? null : node;
}

/** Ajusta a profundidade de uma subárvore (Ver só esta pasta: as filhas sobem para o primeiro nível). */
function lift(nodes, by) {
  for (const n of nodes) {
    n.depth -= by;
    if (n.children) lift(n.children, by);
  }
  return nodes;
}

/**
 * A árvore da lista. `sources`: as que passaram pela busca e pelos filtros, já na ordem; `o.archived`: as arquivadas
 * que aparecem no grupo do fim. Outros campos de `o`: mode (folders, kinds), folders, kinds ({ título, cor, ícone }
 * por tipo), colorOf(folder), closed(id, closedByDefault), problem(s), sheetsOf(s), narrowed, scope (id da pasta
 * aberta sozinha), pinnedOnly e series ({ off, separated }).
 */
export function buildTree(sources, o) {
  const out = [];
  const folders = o.folders || [];
  const known = new Set(folders.map((f) => f.id));
  if (o.scope && known.has(o.scope)) { // Ver só esta pasta (RF-6613): as subpastas e as fontes dela, sem os outros grupos
    const node = folderNode(folders.find((f) => f.id === o.scope), 0, sources, o);
    return node ? lift(node.children, 1) : [];
  }
  const pinned = sources.filter((s) => s.info?.pinned);
  const rest = o.pinnedOnly ? [] : sources.filter((s) => !s.info?.pinned);
  if (pinned.length) {
    out.push(group('pinned', { title: 'Fixadas', color: 'var(--warn)', icon: 'star', drop: { kind: 'pinned' } },
      pinned.map((s) => sourceNode(s, 1, o)), o));
  }
  if (o.mode === 'kinds' || !folders.length) { // sem pasta nenhuma, o modo Pastas agrupa por tipo, como antes
    for (const [kind, meta] of Object.entries(o.kinds)) {
      const items = rest.filter((s) => s.kind === kind);
      if (items.length) out.push(group(`kind:${kind}`, { title: meta.title, color: meta.color, icon: meta.icon }, leaves(items, 1, `kind:${kind}`, o), o));
    }
    if (o.mode !== 'kinds' && !o.narrowed) out.push({ type: 'new-folder', id: 'new-folder', depth: 0 });
  } else {
    const roots = folders.filter((f) => !f.parent || !known.has(f.parent));
    for (const f of roots) { const node = folderNode(f, 0, rest, o); if (node) out.push(node); }
    const loose = rest.filter((s) => !known.has(s.info?.folder || ''));
    if (loose.length || !o.narrowed) {
      out.push(group('loose', { title: 'Sem pasta', color: 'var(--text-3)', icon: 'stack', drop: { kind: 'loose' }, empty: 'loose' },
        leaves(loose, 1, 'loose', o), o));
    }
    if (!o.narrowed) out.push({ type: 'new-folder', id: 'new-folder', depth: 0 });
  }
  if (o.archived?.length) {
    out.push(group('archived', { title: 'Arquivadas', color: 'var(--text-3)', icon: 'archive', drop: { kind: 'archived' } },
      o.archived.map((s) => sourceNode(s, 1, o)), o, true));
  }
  return out;
}

/** Por fluxo (spec 061): um grupo por fluxo, com as caixas que leem cada fonte; Sem uso no fim. */
export function flowTree({ flows, unused }, o) {
  const out = flows.map((flow) => {
    const id = `flow:${flow.open ? `tab:${flow.tab}` : flow.workflow_id}`;
    return group(id, { title: flow.name, color: flow.open ? 'var(--accent)' : 'var(--text-3)', icon: 'workflow', flow },
      flow.items.map((it) => ({ ...sourceNode(it.source, 1, o), readers: it.readers })), o);
  });
  if (unused.length) out.push(group('flow:unused', { title: 'Sem uso', color: 'var(--text-3)', icon: 'clock' }, unused.map((s) => sourceNode(s, 1, o)), o));
  return out;
}

/** A árvore em linhas, na ordem da tela: o que está dentro de um grupo ou série fechada fica de fora. */
export function flatten(nodes, out = []) {
  for (const n of nodes) {
    out.push(n);
    if (n.type === 'source') out.push(...n.children);
    else if ((n.type === 'group' || n.type === 'series') && !n.closed) {
      if (!n.children.length && n.empty) out.push({ type: 'empty', id: `${n.id}:empty`, kind: n.empty, depth: n.depth + 1, parent: n });
      flatten(n.children, out);
    }
  }
  return out;
}

/** Os ids dos grupos (pastas, tipos, fluxos), em qualquer nível, para Recolher tudo e Abrir tudo. */
export function groupIds(nodes, out = []) {
  for (const n of nodes) {
    if (n.type === 'group' && !n.defaultClosed) out.push(n.id);
    if (n.children && n.type !== 'source') groupIds(n.children, out);
  }
  return out;
}

/** As chaves das fontes que podem ser marcadas, na ordem das linhas (sem as abas do Excel, sem repetir). */
export const pickableKeys = (rows) => [...new Set(rows.filter((r) => r.type === 'source').map((r) => r.key))];

/** Todas as fontes da árvore, abertas ou não (Marcar todos de uma série, contagens). */
export function sourcesOfTree(nodes, out = []) {
  for (const n of nodes) {
    if (n.type === 'source') out.push(n.source);
    else if (n.children) sourcesOfTree(n.children, out);
  }
  return out;
}
