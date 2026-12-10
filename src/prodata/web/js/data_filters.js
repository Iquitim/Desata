// Spec 066, RF-6631..6632: os filtros combinados e a busca ampliada da vista Dados. Só contas: o que cada fonte
// usa (fluxos, problema, colunas) chega por `deps`, para os testes no Node.

const DAY = 86400000;

export const STATES = [
  ['all', 'Todas', null],
  ['problem', 'Com problema', 'alert'],
  ['unused', 'Sem uso', 'clock'],
  ['pinned', 'Fixadas', 'star'],
];

export const UPDATED = {
  today: 'Hoje',
  week: 'Nesta semana',
  old30: 'Há mais de 30 dias',
  old90: 'Há mais de 90 dias',
};

/** Quando a fonte mudou: a data do arquivo ou, nas outras, a última vez que um fluxo a leu (catálogo). */
export function updatedAt(source, catalog = {}) {
  if (source.kind === 'file' && source.raw?.modified_at) return Date.parse(source.raw.modified_at) || 0;
  const read = catalog[source.usageKey]?.read_at;
  return read ? Date.parse(read) || 0 : 0;
}

/** A fonte cai na faixa de "Atualizada"? Sem data, só nas "há mais de": nunca foi lida é velha. */
export function inUpdated(when, key, now = Date.now()) {
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  if (key === 'today') return when >= start.getTime();
  if (key === 'week') return when >= start.getTime() - ((start.getDay() + 6) % 7) * DAY; // desde segunda
  if (key === 'old30') return now - when > 30 * DAY;
  if (key === 'old90') return now - when > 90 * DAY;
  return true;
}

/** "fechamento coluna:cnpj" → { text: 'fechamento', column: 'cnpj' }. */
export function parseQuery(query) {
  let column = '';
  const text = String(query || '').replace(/(?:^|\s)colunas?:\s*("[^"]+"|\S+)/i, (_, c) => { column = c.replace(/"/g, ''); return ' '; });
  return { text: text.trim().toLowerCase(), column: column.toLowerCase() };
}

const fold = (s) => String(s || '').toLowerCase();

/**
 * Onde a busca achou a fonte: `{ field, text, start, end }` (para o destaque), ou null.
 * `deps`: folderPath(source), uses(source) → [{ workflow }], columns(source) → [nomes].
 */
export function searchHit(source, query, deps) {
  const { text, column } = typeof query === 'string' ? parseQuery(query) : query;
  if (column) {
    const cols = deps.columns(source) || [];
    const found = cols.find((c) => fold(c).includes(column));
    if (!found) return null;
    if (!text) return { field: 'column', text: found, start: fold(found).indexOf(column), end: fold(found).indexOf(column) + column.length };
  }
  if (!text) return { field: 'all', text: '', start: 0, end: 0 };
  const info = source.info || {};
  const fields = [
    ['title', source.title], ['name', source.name], ['meta', source.meta], ['description', info.description || source.raw?.description],
    ['owner', info.owner], ['folder', deps.folderPath(source)],
  ];
  for (const [field, value] of fields) {
    const at = fold(value).indexOf(text);
    if (value && at >= 0) return { field, text: String(value), start: at, end: at + text.length };
  }
  const flow = (deps.uses(source) || []).find((u) => fold(u.workflow).includes(text));
  if (flow) return { field: 'flow', text: flow.workflow, start: fold(flow.workflow).indexOf(text), end: fold(flow.workflow).indexOf(text) + text.length };
  const col = (deps.columns(source) || []).find((c) => fold(c).includes(text));
  return col ? { field: 'column', text: col, start: fold(col).indexOf(text), end: fold(col).indexOf(text) + text.length } : null;
}

/** As opções do filtro Tipo, como a pessoa pensa: o Excel separado dos outros arquivos, banco junto com conexão. */
export const FILTER_KINDS = {
  file: 'Arquivo', excel: 'Excel', folder: 'Pasta de arquivos', pdf: 'PDF', db: 'Banco', api: 'API', jira: 'Jira',
  const: 'Constante', public: 'Dados públicos',
};

/** Em qual opção do filtro Tipo a fonte cai. */
export function filterKind(source) {
  if (source.kind === 'file') return source.raw?.format === 'excel' ? 'excel' : 'file';
  if (source.kind === 'query' || source.kind === 'conn') return 'db';
  if (source.kind === 'jiraconn') return 'jira';
  return source.kind;
}

/** Um conjunto de filtros vazio. */
export const noFilters = () => ({ state: 'all', kinds: [], flows: [], updated: null, archived: false });

export const activeCount = (f) => (f.state !== 'all') + f.kinds.length + f.flows.length + Boolean(f.updated);

/**
 * As fontes que passam por todos os filtros (combinados com E; dentro de Tipo ou de Fluxo, com OU).
 * `deps`: hasProblem, isUnused, uses, updatedAt, now e kindOf (sem ele, o tipo da fonte). As arquivadas ficam de fora,
 * a não ser com `archived`.
 */
export function applyFilters(sources, filters, deps) {
  const f = { ...noFilters(), ...filters };
  const test = {
    all: () => true, problem: deps.hasProblem, unused: deps.isUnused, pinned: (s) => Boolean(s.info?.pinned),
  }[f.state] || (() => true);
  const kindOf = deps.kindOf || ((s) => s.kind);
  return sources.filter((s) => (f.archived || !s.info?.archived)
    && test(s)
    && (!f.kinds.length || f.kinds.includes(kindOf(s)))
    && (!f.flows.length || (deps.uses(s) || []).some((u) => f.flows.includes(u.workflow_id || u.workflow)))
    && (!f.updated || inUpdated(deps.updatedAt(s), f.updated, deps.now ?? Date.now())));
}

/** Quantas fontes há em cada opção de um filtro, com os outros filtros valendo (a contagem do menu). */
export function countsFor(sources, filters, key, options, deps) {
  const out = {};
  for (const option of options) {
    const tried = key === 'kinds' || key === 'flows' ? { ...filters, [key]: [option] } : { ...filters, [key]: option };
    out[option] = applyFilters(sources, tried, deps).length;
  }
  return out;
}
