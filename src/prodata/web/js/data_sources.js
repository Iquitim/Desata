// Fontes de dados num só formato (spec 028): arquivos, consultas, APIs e conexões, com tipo, situação e uso.
// A vista Dados e o painel lateral do Designer leem daqui, para mostrarem sempre a mesma coisa.

import { api } from './api.js';
import { placeholdersOf } from './apis.js';
import { showValue, TYPES } from './constants.js';
import { fmt } from './dom.js';
import { folderOf, infoOf } from './organization.js';
import { pdfMeta, pdfState, pdfUsable } from './pdf_sources.js';
import { API_PREFIX, FABRIC_PREFIX, FOLDER_PREFIX, JIRA_PREFIX, PDF_PREFIX, QUERY_PREFIX, store } from './store.js';

export const KINDS = {
  file: { title: 'Arquivos', one: 'arquivo', color: 'var(--cat-inout)', icon: 'file' },
  folder: { title: 'Pastas de arquivos', one: 'pasta de arquivos', color: 'var(--cat-inout)', icon: 'directory' },
  pdf: { title: 'Leitores de PDF', one: 'leitor de PDF', color: 'var(--cat-inout)', icon: 'file-plus' },
  query: { title: 'Consultas de banco', one: 'consulta', color: 'var(--cat-transform)', icon: 'server' },
  api: { title: 'APIs', one: 'API', color: 'var(--cat-ml)', icon: 'globe' },
  jira: { title: 'Consultas do Jira', one: 'consulta do Jira', color: 'var(--cat-transform)', icon: 'list' },
  jiraconn: { title: 'Conexões com o Jira', one: 'conexão com o Jira', color: 'var(--cat-org)', icon: 'link' },
  fabric: { title: 'Microsoft Fabric', one: 'fonte do Microsoft Fabric', color: 'var(--cat-transform)', icon: 'warehouse' }, // spec 064
  conn: { title: 'Conexões com bancos', one: 'conexão', color: 'var(--cat-org)', icon: 'database' },
  const: { title: 'Constantes', one: 'constante compartilhada', color: 'var(--cat-bi)', icon: 'hash' },
  public: { title: 'Dados públicos', one: 'dados públicos', color: 'var(--cat-inout)', icon: 'landmark' }, // pasta própria (spec 049)
};

/** Os fluxos que usam uma fonte do catálogo Dados públicos, com quaisquer escolhas (spec 049). */
export const publicUses = (sourceId) => usage.map[`publica:${sourceId}`] || [];

const JIRA_TABLES = { issues: 'Demandas', history: 'Histórico', comments: 'Comentários' };
const FORMAT_LABELS = { csv: 'CSV', excel: 'Excel', parquet: 'Parquet', json: 'JSON', ndjson: 'JSON Lines', arrow: 'Arrow' };
const DB_LABELS = { postgres: 'PostgreSQL', mssql: 'SQL Server', sqlserver: 'SQL Server', odbc: 'ODBC' };

/** Onde cada fonte é usada, nos fluxos da biblioteca. Atualizado ao abrir a vista e depois de salvar. */
export const usage = { map: {}, loaded: false };

export async function refreshUsage() {
  try {
    usage.map = await api.usage();
  } catch {
    usage.map = {};
  }
  usage.loaded = true;
  return usage.map;
}

const ok = { label: 'ok', tone: 'ok' };

/** Situação curta para o cartão: quantos arquivos, ou o que está errado. */
export function folderState(source) {
  const st = source.status || {};
  if (st.missing) return { label: 'pasta não encontrada', tone: 'err' };
  if (st.error) return { label: 'padrão inválido', tone: 'err' };
  if (!st.files) return { label: 'nenhum arquivo', tone: 'warn' };
  return { label: `${st.files} arquivo${st.files > 1 ? 's' : ''}`, tone: 'ok' };
}

function hostOf(url) {
  try { return new URL(url.replace(/\{[^}]*\}/g, 'x')).hostname; } catch { return url; }
}

/**
 * Usos de uma fonte: por fluxo, com as caixas que a leem e o que vem depois. `map`: o índice da biblioteca, ou o de
 * um fluxo só (uma aba aberta, spec 061), com o mesmo formato.
 */
export function usesOf(source, map = usage.map) {
  if (source.kind === 'pdf') return pdfUses(source.id, map);
  if (source.sheet) return sheetUses(source, map);
  if (source.kind !== 'conn') return map[source.usageKey] || [];
  // Conexão: é usada pelas consultas dela, e cada consulta pelos seus fluxos.
  const byFlow = new Map();
  for (const q of store.queries.filter((x) => x.connection === source.id)) {
    for (const entry of map[`${QUERY_PREFIX}${q.id}`] || []) {
      const seen = byFlow.get(entry.workflow_id);
      if (seen) {
        seen.readers.push(...entry.readers);
        seen.downstream.push(...entry.downstream.filter((d) => !seen.downstream.some((x) => x.id === d.id)));
      } else {
        byFlow.set(entry.workflow_id, { ...entry, readers: [...entry.readers], downstream: [...entry.downstream] });
      }
    }
  }
  return [...byFlow.values()];
}

/** Aba do Excel (spec 056): só as caixas que leem aquela aba (caixa sem aba lê a primeira do arquivo). */
function sheetUses(source, map) {
  const first = source.raw.sheets?.[0];
  const reads = (r) => (r.sheets?.length ? r.sheets.includes(source.sheet) : source.sheet === first);
  return (map[source.usageKey] || [])
    .map((entry) => ({ ...entry, readers: entry.readers.filter(reads) }))
    .filter((entry) => entry.readers.length);
}

/** Leitor de PDF: os fluxos que leem qualquer saída dele (`pdf:<id>/campos`, `pdf:<id>/itens_…`). */
function pdfUses(id, map) {
  const byFlow = new Map();
  for (const [key, entries] of Object.entries(map)) {
    if (key !== `${PDF_PREFIX}${id}` && !key.startsWith(`${PDF_PREFIX}${id}/`)) continue;
    for (const entry of entries) {
      const seen = byFlow.get(entry.workflow_id);
      if (seen) {
        seen.readers.push(...entry.readers);
        seen.downstream.push(...entry.downstream.filter((d) => !seen.downstream.some((x) => x.id === d.id)));
      } else {
        byFlow.set(entry.workflow_id, { ...entry, readers: [...entry.readers], downstream: [...entry.downstream] });
      }
    }
  }
  return [...byFlow.values()];
}

/** "Vendas › lh_vendas › dbo.pedidos": onde a fonte do Fabric lê (spec 064, RF-6412). */
export function fabricWhere(f) {
  const head = `${f.workspace.nome || f.workspace.id} › ${f.item.nome || f.item.id}`;
  if (f.tipo === 'tabela') return `${head} › ${f.esquema}.${f.tabela}`;
  if (f.tipo === 'consulta') return `${head} › consulta`;
  return `${head} › Files/${f.caminho}`.replace(/\/$/, '');
}

/** Todas as fontes, já com o que a tela precisa: nome, detalhe, situação e chave de uso. */
export function allSources() {
  const out = [];
  for (const d of store.datasets) {
    const many = (d.sheets?.length || 0) > 1;
    const only = many && d.chosen?.length === 1 ? d.chosen[0] : null; // uma aba escolhida: o arquivo é aquela aba
    const tabs = many && !only ? ` · ${d.chosen.length} de ${d.sheets.length} abas` : '';
    out.push({
      kind: 'file', key: `file:${d.name}`, id: d.name, usageKey: d.name, name: only ? `${d.name} › ${only}` : d.name, raw: d,
      meta: d.missing ? `não encontrado: ${d.linked_path}`
        : d.linked_path ? `vinculado · ${FORMAT_LABELS[d.format] || d.format}${tabs}`
          : `${FORMAT_LABELS[d.format] || d.format} · ${fmt.bytes(d.size_bytes)}${tabs}`,
      state: d.missing ? { label: 'não encontrado', tone: 'err' } : d.missing_sheets?.length ? { label: 'aba sumiu', tone: 'warn' }
        : d.linked_path ? { label: 'vinculado', tone: 'info' } : ok,
      draggable: !d.missing, dragValue: d.name, sheet: only, multiSheet: many && !only,
    });
  }
  for (const f of store.folderSources) {
    const state = folderState(f);
    out.push({
      kind: 'folder', key: `${FOLDER_PREFIX}${f.id}`, id: f.id, usageKey: `${FOLDER_PREFIX}${f.id}`, name: f.name, raw: f,
      meta: f.status?.missing ? `não encontrada: ${f.folder}` : `${f.pattern} · ${f.folder.split(/[\\/]/).filter(Boolean).pop() || f.folder}`,
      state: state.tone === 'ok' ? { label: state.label, tone: 'ok' } : state,
      draggable: state.tone !== 'err', dragValue: `${FOLDER_PREFIX}${f.id}`,
    });
  }
  for (const p of store.pdfSources) {
    const state = pdfState(p);
    out.push({
      kind: 'pdf', key: `${PDF_PREFIX}${p.id}`, id: p.id, usageKey: `${PDF_PREFIX}${p.id}`, name: p.name, raw: p,
      meta: pdfMeta(p), state, draggable: pdfUsable(p), dragValue: `${PDF_PREFIX}${p.id}/campos`,
    });
  }
  for (const q of store.queries) {
    const conn = store.connections.find((c) => c.id === q.connection);
    out.push({
      kind: 'query', key: `query:${q.id}`, id: q.id, usageKey: `${QUERY_PREFIX}${q.id}`, name: q.name, raw: q,
      meta: `${conn ? conn.name : 'conexão excluída'} · ${q.mode === 'table' ? q.table : 'SQL escrito'}`,
      state: conn ? ok : { label: 'sem conexão', tone: 'err' },
      draggable: Boolean(conn), dragValue: `${QUERY_PREFIX}${q.id}`,
    });
  }
  for (const a of store.apis) {
    const wants = placeholdersOf(a);
    out.push({
      kind: 'api', key: `api:${a.id}`, id: a.id, usageKey: `${API_PREFIX}${a.id}`, name: a.name, raw: a,
      meta: `${hostOf(a.url)}${wants.length ? ` · variável ${wants.map((w) => `{${w}}`).join(', ')}` : ''}`,
      state: a.missing_secrets?.length ? { label: 'falta segredo', tone: 'warn' } : ok,
      draggable: !wants.length, dragValue: `${API_PREFIX}${a.id}`, loop: wants.length > 0,
    });
  }
  for (const q of store.jiraQueries) {
    const conn = store.jiraConnections.find((c) => c.id === q.connection);
    out.push({
      kind: 'jira', key: `jira:${q.id}`, id: q.id, usageKey: `${JIRA_PREFIX}${q.id}`, name: q.name, raw: q,
      meta: `${JIRA_TABLES[q.table]}${q.rows !== null && q.rows !== undefined ? ` · ${fmt.int(q.rows)} linhas` : ''}`,
      state: !conn ? { label: 'sem conexão', tone: 'err' } : !conn.has_token ? { label: 'falta token', tone: 'warn' } : q.interrupted ? { label: 'carga parada', tone: 'warn' } : ok,
      draggable: Boolean(conn), dragValue: `${JIRA_PREFIX}${q.id}`,
    });
  }
  for (const f of store.fabricSources) { // spec 064: o caminho no Fabric; a conta é de quem usa
    const what = { tabela: 'Tabela', arquivo: 'Arquivo', pasta: 'Pasta', consulta: 'Consulta' }[f.tipo];
    out.push({
      kind: 'fabric', key: `${FABRIC_PREFIX}${f.id}`, id: f.id, usageKey: `${FABRIC_PREFIX}${f.id}`, name: f.nome, raw: f,
      meta: `${what} · ${fabricWhere(f)}`, state: ok, draggable: true, dragValue: `${FABRIC_PREFIX}${f.id}`,
    });
  }
  for (const c of store.jiraConnections) {
    out.push({
      kind: 'jiraconn', key: `jiraconn:${c.id}`, id: c.id, usageKey: null, name: c.name, raw: c, meta: c.site,
      state: c.has_token ? ok : { label: 'falta token', tone: 'warn' }, draggable: false,
    });
  }
  for (const c of store.connections) {
    out.push({
      kind: 'conn', key: `conn:${c.id}`, id: c.id, usageKey: null, name: c.name, raw: c,
      meta: c.kind === 'odbc' ? `ODBC · ${c.odbc_dsn}` : `${DB_LABELS[c.kind] || c.kind} · ${c.host}/${c.database}`,
      state: c.has_password ? ok : { label: 'sem senha', tone: 'warn' },
      draggable: false,
    });
  }
  for (const c of store.constants) {
    out.push({
      kind: 'const', key: `const:${c.name}`, id: c.name, usageKey: `const:${c.name}`, name: c.name, raw: c,
      meta: `${TYPES[c.type]} · ${showValue(c)}`, state: ok, draggable: false,
    });
  }
  // Organização (spec 034): o nome de exibição só muda a tela; `name` continua sendo o nome original.
  for (const s of out) {
    s.info = infoOf(s.key);
    s.title = s.info.label || s.name;
  }
  return out;
}

/**
 * Abas de um Excel com várias abas escolhidas (spec 056, RF-5611): itens filhos do arquivo, na ordem do arquivo.
 * As escolhidas que sumiram do arquivo aparecem riscadas, com os fluxos que as usam (RF-5642).
 */
export function sheetChildren(source) {
  const d = source.raw;
  if (source.kind !== 'file' || !source.multiSheet || d.missing) return [];
  const sizes = d.sheet_sizes || {};
  const ordered = [...d.sheets.filter((s) => d.chosen.includes(s)), ...(d.missing_sheets || [])];
  return ordered.map((sheet) => {
    const gone = !d.sheets.includes(sheet);
    const [rows, cols] = sizes[sheet] || [0, 0];
    return {
      ...source, key: `${source.key}#${sheet}`, parentKey: source.key, sheet, multiSheet: false, gone,
      name: `${d.name} › ${sheet}`, title: sheet,
      meta: gone ? 'não está mais no arquivo' : `${fmt.int(rows)} linha${rows === 1 ? '' : 's'} · ${fmt.int(cols)} coluna${cols === 1 ? '' : 's'}`,
      state: gone ? { label: 'aba sumiu', tone: 'err' } : !rows ? { label: 'vazia', tone: 'warn' } : ok,
      draggable: !gone,
    };
  });
}

/** Qualquer fonte pela chave, inclusive uma aba (`file:vendas.xlsx#Fev`). */
export function findSource(key) {
  if (!key) return null;
  const all = allSources();
  const direct = all.find((s) => s.key === key);
  if (direct) return direct;
  const parent = all.find((s) => key.startsWith(`${s.key}#`));
  return parent ? sheetChildren(parent).find((c) => c.key === key) || null : null;
}

/** Algo impede a fonte de funcionar: arquivo sumido, sem conexão, sem senha, sem token, carga parada. */
export const hasProblem = (source) => source.state.tone === 'warn' || source.state.tone === 'err';

/** Nenhum fluxo usa. Conexões com o Jira ficam de fora: quem as usa são as consultas. */
export const isUnused = (source) => usage.loaded && source.kind !== 'jiraconn' && !usesOf(source).length;

/** "usada em 2 fluxos" ou "sem uso": o selo do cartão. */
export function usageText(source) {
  const n = usesOf(source).length;
  return n ? `usada em ${n} fluxo${n > 1 ? 's' : ''}` : 'sem uso';
}

export function matches(source, query) {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  const info = source.info || {};
  const folder = folderOf(info.folder)?.name || '';
  return [source.title, source.name, source.meta, source.raw?.description, info.description, info.owner, folder]
    .filter(Boolean).join(' ').toLowerCase().includes(q)
    || usesOf(source).some((u) => u.workflow.toLowerCase().includes(q));
}
