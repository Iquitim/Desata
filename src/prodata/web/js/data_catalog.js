// Catálogo das fontes no cliente (spec 066, RF-6632): os nomes das colunas e o número de linhas de cada fonte, que o
// servidor guarda quando um fluxo lê a fonte ou quando lê o arquivo em segundo plano. Só nomes e contagens.

import { api } from './api.js';
import { emit } from './store.js';

export const catalog = { entries: {}, loaded: false };
let scanned = false;

export async function refreshCatalog() {
  try {
    catalog.entries = (await api.sourceCatalog()).entries || {};
    catalog.loaded = true;
    emit('catalog');
  } catch { /* sem catálogo, a busca por coluna só não acha nada */ }
}

/** Uma vez por sessão, pede ao servidor para ler os arquivos que mudaram, e busca de novo quando ele termina. */
export async function scanCatalogOnce() {
  if (scanned) return;
  scanned = true;
  try {
    const { pending } = await api.scanCatalog();
    if (pending) setTimeout(refreshCatalog, Math.min(15000, 1500 + pending * 300));
  } catch { /* fica com o que já está guardado */ }
}

const entryOf = (source) => (source.usageKey ? catalog.entries[source.usageKey] : null);

/** Os nomes das colunas da fonte (uma aba do Excel: as do arquivo, que é o que o catálogo guarda). */
export const columnsOf = (source) => entryOf(source)?.columns || [];

/** Quantas linhas a fonte tem, quando se sabe: a aba pelo tamanho guardado, a consulta do Jira pela última carga. */
export function rowsOf(source) {
  if (source.sheet && source.raw?.sheet_sizes?.[source.sheet]) return source.raw.sheet_sizes[source.sheet][0];
  if (source.kind === 'jira' && Number.isFinite(source.raw?.rows)) return source.raw.rows;
  const n = entryOf(source)?.rows;
  return Number.isFinite(n) ? n : null;
}
