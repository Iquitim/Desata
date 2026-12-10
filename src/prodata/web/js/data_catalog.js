// Catálogo das fontes no cliente (spec 066, RF-6632): os nomes das colunas e o número de linhas de cada fonte, que o
// servidor guarda quando um fluxo lê a fonte ou quando lê o arquivo em segundo plano. Só nomes e contagens.

import { api } from './api.js';
import { emit } from './store.js';

export const catalog = { entries: {}, loaded: false };
let scanning = null;

export async function refreshCatalog() {
  try {
    catalog.entries = (await api.sourceCatalog()).entries || {};
    catalog.loaded = true;
    emit('catalog');
  } catch { /* sem catálogo, a busca por coluna só não acha nada */ }
}

/**
 * Pede ao servidor para ler os arquivos novos ou que mudaram, e busca o catálogo de novo enquanto ele lê. Vale ao
 * abrir a vista e a cada mudança nos arquivos (um arquivo enviado com o programa aberto também ganha colunas e
 * linhas). Para quando não falta nada ou quando uma leitura inteira não diminui o que falta: um arquivo que não abre
 * fica de fora.
 */
export function scanCatalog() {
  if (scanning) return scanning;
  scanning = (async () => {
    try {
      let left = Infinity;
      for (let turn = 0; turn < 60; turn += 1) {
        const { pending, started } = await api.scanCatalog();
        if (!pending) break;
        await new Promise((ok) => { setTimeout(ok, Math.min(6000, 1200 + pending * 250)); });
        await refreshCatalog();
        // `started`: a leitura que acabou de rodar começou nesta volta; se nem assim falta menos, o que sobrou não abre
        if (started && pending >= left) break;
        left = Math.min(left, pending);
      }
    } catch { /* fica com o que já está guardado */ }
    scanning = null;
  })();
  return scanning;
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
