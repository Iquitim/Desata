// Preferências da lista da vista Dados (spec 034 e spec 066), guardadas neste computador: o jeito de mostrar, o
// agrupamento, a ordem, as pastas recolhidas, as colunas, a largura, as séries separadas, as Recentes e a sugestão
// de arquivar. Nada disso muda um fluxo.

const PREFS = 'prodata.dados.lista';
const OPENED = 'prodata.dados.abertas';
const RECENT = 'prodata.dados.recentes';
export const RECENT_MAX = 8;

export function load(key, fallback) {
  try { return { ...fallback, ...JSON.parse(localStorage.getItem(key) || '{}') }; } catch { return { ...fallback }; }
}
export function keep(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* sem armazenamento: só não lembra */ }
}

/**
 * `mode`: agrupamento (folders, kinds, flows). `view`: cards, list ou null (sozinho: Lista com 30 fontes ou mais).
 * `sort` e `dir` (1 crescente, -1 decrescente). `collapsed`: grupos recolhidos; `expanded`: os que nascem recolhidos
 * (séries e Arquivadas) e a pessoa abriu. `hidden`: colunas escondidas. `width`: largura da lista (0 = a de sempre).
 * `series`: agrupar em séries; `separated`: as séries desfeitas. `recentClosed`: a faixa Recentes recolhida.
 * `suggestedAt`: quando a sugestão de arquivar apareceu pela última vez.
 */
export const prefs = load(PREFS, {
  mode: 'folders', view: null, sort: 'name', dir: 1, collapsed: [], expanded: [], tipDone: false, hidden: [], width: 0,
  series: true, separated: [], recentClosed: false, suggestedAt: 0,
});
export const savePrefs = () => keep(PREFS, prefs);

export const AUTO_LIST = 30;
/** O jeito de mostrar: o escolhido, ou a Lista quando há muitas fontes. */
export const viewOf = (total) => prefs.view || (total >= AUTO_LIST ? 'list' : 'cards');

const opened = load(OPENED, {});
const recent = { list: (() => { try { return JSON.parse(localStorage.getItem(RECENT) || '[]'); } catch { return []; } })() };

function touch(key) {
  recent.list = [key, ...recent.list.filter((k) => k !== key)].slice(0, 40);
  keep(RECENT, recent.list);
}

/** Lembra quando a fonte foi aberta, para "Mais recentes" e para a faixa Recentes. */
export function markOpened(key) {
  opened[key] = Date.now();
  const kept = Object.entries(opened).sort((a, b) => b[1] - a[1]).slice(0, 200);
  for (const k of Object.keys(opened)) delete opened[k];
  Object.assign(opened, Object.fromEntries(kept));
  keep(OPENED, opened);
  touch(key);
}

/** A fonte foi posta num fluxo: entra nas Recentes (RF-6641). */
export const markUsed = (key) => touch(key);

/** As chaves das Recentes, da mais nova para a mais velha. */
export const recentKeys = () => [...recent.list];

/** Quando a pessoa abriu a fonte pela última vez neste computador (0 = não lembra). */
export const openedAt = (key) => opened[key] || 0;

/** O grupo está fechado? Os que nascem recolhidos (`closedByDefault`) só abrem quando a pessoa abre. */
export const isClosed = (id, closedByDefault = false) => (closedByDefault ? !prefs.expanded.includes(id) : prefs.collapsed.includes(id));

export function toggleGroup(id, closedByDefault = false) {
  const list = closedByDefault ? 'expanded' : 'collapsed';
  prefs[list] = prefs[list].includes(id) ? prefs[list].filter((x) => x !== id) : [...prefs[list], id];
  savePrefs();
}

/** Recolher tudo e Abrir tudo (RF-6612): `ids`, os grupos que aparecem agora. */
export function setAllClosed(ids, closed) {
  prefs.collapsed = closed ? [...new Set([...prefs.collapsed, ...ids])] : prefs.collapsed.filter((x) => !ids.includes(x));
  if (closed) prefs.expanded = prefs.expanded.filter((x) => !x.startsWith('series:')); // as séries fecham junto
  savePrefs();
}
