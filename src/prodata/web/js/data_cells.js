// As colunas da Lista da vista Dados (spec 066, RF-6602) e o destaque da busca (RF-6632): o que cada fonte mostra em
// Tipo, Tamanho, Linhas, Usada por, Atualizada e Pasta, e a mesma conta para ordenar.

import { whenDay, whenStamp } from './date_style.js';
import { catalog, columnsOf, rowsOf } from './data_catalog.js';
import { searchHit, updatedAt } from './data_filters.js';
import { openedAt } from './data_prefs.js';
import { KINDS, usesOf } from './data_sources.js';
import { fmt, h } from './dom.js';
import { folderPath } from './organization.js';

const FORMATS = { csv: 'CSV', excel: 'Excel', parquet: 'Parquet', json: 'JSON', ndjson: 'JSON Lines', arrow: 'Arrow' };
const DAY = 86400000;

export const kindLabel = (s) => (s.kind === 'file' ? FORMATS[s.raw?.format] || 'Arquivo' : KINDS[s.kind]?.one || s.kind)
  .replace(/^./, (c) => c.toUpperCase());
export const sizeOf = (s) => (s.kind === 'file' && !s.sheet ? s.raw?.size_bytes || 0 : 0);
export const updatedOf = (s) => updatedAt(s, catalog.entries);
export const pathOf = (s) => folderPath(s.info?.folder || '');
/** A última vez que a fonte apareceu: aberta aqui, o arquivo mudou ou um fluxo leu. */
export const recencyOf = (s) => Math.max(updatedOf(s), openedAt(s.key));

/** "hoje", "ontem", "há 5 dias", "12/03/2026". */
export function whenText(ms, now = Date.now()) {
  if (!ms) return '';
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  if (ms >= start.getTime()) return 'hoje';
  const days = Math.ceil((start.getTime() - ms) / DAY);
  if (days <= 1) return 'ontem';
  if (days < 30) return `há ${days} dias`;
  return whenDay(ms);
}

/** As contas que a ordenação usa (data_model.comparator). */
export const sortDeps = {
  uses: (s) => usesOf(s).length, recency: recencyOf, size: sizeOf, rows: (s) => rowsOf(s) ?? -1, updated: updatedOf,
  folder: pathOf, kind: kindLabel,
};

/** O texto de uma célula: { text, title }. */
export function cellOf(source, col) {
  if (col === 'kind') return { text: kindLabel(source) };
  if (col === 'size') { const n = sizeOf(source); return { text: n ? fmt.bytes(n) : '—' }; }
  if (col === 'rows') { const n = rowsOf(source); return { text: n === null ? '—' : fmt.int(n), title: n === null ? 'Ainda não lido: aparece depois que um fluxo ler a fonte' : null }; }
  if (col === 'used') {
    const uses = usesOf(source);
    return { text: uses.length ? `${uses.length} fluxo${uses.length > 1 ? 's' : ''}` : 'sem uso', title: uses.map((u) => u.workflow).join('\n') || null, none: !uses.length };
  }
  if (col === 'updated') {
    const ms = updatedOf(source);
    return { text: whenText(ms) || '—', title: ms ? whenStamp(ms) : 'Ainda não lida por um fluxo' };
  }
  if (col === 'folder') { const p = pathOf(source); return { text: p || '—', title: p || null }; }
  return { text: source.title };
}

/** As dependências da busca ampliada (data_filters.searchHit). */
export const searchDeps = { folderPath: pathOf, uses: (s) => usesOf(s), columns: columnsOf };

export const hitOf = (source, query) => (query.trim() ? searchHit(source, query, searchDeps) : null);

const FIELDS = { name: 'nome original', meta: 'detalhe', description: 'descrição', owner: 'responsável', folder: 'pasta', flow: 'fluxo', column: 'coluna' };

/** O texto com o trecho achado em destaque. */
export function marked(text, start, end) {
  if (end <= start) return text;
  return [text.slice(0, start), h('mark', { class: 'dl-mark' }, text.slice(start, end)), text.slice(end)];
}

/** O nome da fonte, com o destaque quando a busca achou no nome. */
export const titleWithHit = (source, hit) => (hit?.field === 'title' ? marked(source.title, hit.start, hit.end) : source.title);

/** Onde a busca achou, quando não foi no nome: "coluna: cnpj", "fluxo: Fechamento". */
export function hitNote(hit) {
  if (!hit || hit.field === 'title' || hit.field === 'all') return null;
  return h('span', { class: 'dl-hit', title: `Achada pelo ${FIELDS[hit.field] || hit.field}` },
    `${FIELDS[hit.field] || hit.field}: `, marked(hit.text.length > 60 ? `${hit.text.slice(0, 60)}…` : hit.text, Math.min(hit.start, 60), Math.min(hit.end, 60)));
}
