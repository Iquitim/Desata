// Estado único da aplicação + eventos + histórico (desfazer/refazer).
//
// Regra: toda alteração do workflow passa por `mutate()`, que registra o histórico,
// marca nós afetados como pendentes e emite 'workflow:changed'.

import { columnsAfter } from './datetime_columns.js';
import { predictedColumns, typeFor } from './formula_chain.js';

// Esquema previsto antes de executar (specs 063 e 069)
const FORMULA_TOOLS = new Set(['prep.formula', 'prep.multirow', 'prep.datetime']);
const listeners = new Map();
const HISTORY_LIMIT = 100;
const COALESCE_MS = 800;

export const store = {
  catalog: null,
  tools: {}, // type -> spec
  datasets: [],
  connections: [],
  queries: [], // consultas de banco da aba Dados (spec 009)
  apis: [],
  jiraConnections: [],
  jiraQueries: [],
  fabricSources: [], // spec 064
  constants: [], // constantes compartilhadas, da vista Dados (spec 028)
  folderSources: [], // pastas de arquivos da vista Dados (spec 035)
  pdfSources: [], // leitores de PDF da vista Dados (spec 037)
  organization: { folders: [], sources: {} }, // pastas, nomes de exibição e descrições da vista Dados (spec 034)
  workflow: null,
  filePath: null, // arquivo .prodata.json fora da biblioteca, quando aberto/salvo por "Salvar como"
  space: null, // espaço da equipe de onde o fluxo veio (spec 047): { id, nome }; null = biblioteca ou arquivo
  readonly: null, // aberto só para ver (spec 047, RF-4722): { motivo, editando }; null = edita normalmente

  savedSnapshot: '',
  execution: null,
  running: false,
  progress: null, // andamento da execução em curso (spec 018)
  trust: null, // abertura protegida (spec 028): { workflowId, protected, summary }
  pending: new Set(), // nós alterados desde a última execução
  // nodeIds: todas as caixas selecionadas; nodeId só quando há exatamente uma (spec 012).
  selection: { nodeId: null, edgeId: null, containerId: null, nodeIds: [] },
  // via: inspecionando a entrada de uma caixa ({ nodeId, port }) em vez da saída de nodeId.
  inspect: { nodeId: null, anchor: null, via: null },
  view: 'designer',
};

const history = { undo: [], redo: [], lastKey: null, lastAt: 0 };

export function on(event, fn) {
  if (!listeners.has(event)) listeners.set(event, new Set());
  listeners.get(event).add(fn);
  return () => listeners.get(event).delete(fn);
}

export function emit(event, payload) {
  for (const fn of listeners.get(event) || []) fn(payload);
}

// ------------------------------------------------------------------ workflow

const snapshot = () => JSON.stringify(store.workflow);

export function loadWorkflow(workflow, { saved = true, payload = {} } = {}) {
  store.workflow = workflow;
  store.savedSnapshot = saved ? snapshot() : '';
  store.execution = null;
  store.pending = new Set(workflow.nodes.map((n) => n.id));
  store.selection = { nodeId: null, edgeId: null, containerId: null, nodeIds: [] };
  store.inspect = { nodeId: null, anchor: null, via: null };
  history.undo = [];
  history.redo = [];
  emit('workflow:loaded', payload);
  emit('dirty', isDirty());
}

export const isDirty = () => store.workflow && snapshot() !== store.savedSnapshot;

export function markSaved() {
  store.savedSnapshot = snapshot();
  emit('dirty', false);
}

/**
 * Aplica uma alteração. `key` agrupa digitação contínua no mesmo campo em um
 * único passo de desfazer. `affects` lista nós cujo resultado fica desatualizado.
 */
let grouped = false;

/** Várias mudanças num passo só do desfazer (spec 060, RF-6026): criar várias caixas, fios e a etapa de uma vez. */
export function oneStep(fn) {
  if (store.readonly) { emit('readonly:blocked'); return undefined; }
  if (grouped) return fn();
  history.undo.push(snapshot());
  if (history.undo.length > HISTORY_LIMIT) history.undo.shift();
  history.redo = [];
  grouped = true;
  try {
    return fn();
  } finally {
    grouped = false;
    history.lastKey = null;
  }
}

export function mutate(fn, { key = null, affects = [], structural = false } = {}) {
  if (store.readonly) { emit('readonly:blocked'); return; } // aberto só para ver (spec 047): nada muda
  const now = Date.now();
  const coalesce = key && key === history.lastKey && now - history.lastAt < COALESCE_MS;
  if (!coalesce && !grouped) {
    history.undo.push(snapshot());
    if (history.undo.length > HISTORY_LIMIT) history.undo.shift();
    history.redo = [];
  }
  history.lastKey = key;
  history.lastAt = now;

  fn(store.workflow);
  compactGroups(store.workflow);
  markPending(affects);
  emit('workflow:changed', { structural });
  emit('dirty', isDirty());
}

/**
 * Ajuste automático que não é ação do usuário (ex.: layout do dashboard montado ao abrir um fluxo antigo):
 * fica fora do desfazer e não marca como "não salvo" um fluxo que estava salvo.
 */
export function silently(fn) {
  const wasDirty = isDirty();
  fn(store.workflow);
  if (!wasDirty) store.savedSnapshot = snapshot();
}

/** Para gestos contínuos (arrastar): registra um passo de desfazer agora e confirma no fim. */
export function checkpoint() {
  if (store.readonly) return;
  history.undo.push(snapshot());
  history.redo = [];
  history.lastKey = null;
}

export function commit({ affects = [], structural = false } = {}) {
  markPending(affects);
  emit('workflow:changed', { structural });
  emit('dirty', isDirty());
}

function restore(serialized) {
  store.workflow = JSON.parse(serialized);
  const ids = new Set(store.workflow.nodes.map((n) => n.id));
  if (!ids.has(store.selection.nodeId)) store.selection.nodeId = null;
  store.selection.nodeIds = (store.selection.nodeIds || []).filter((id) => ids.has(id));
  store.selection.edgeId = null;
  if (!(store.workflow.containers || []).some((c) => c.id === store.selection.containerId)) store.selection.containerId = null;
  markPending(store.workflow.nodes.map((n) => n.id));
  history.lastKey = null;
  emit('workflow:changed', { structural: true });
  emit('selection');
  emit('dirty', isDirty());
}

export function undo() {
  if (store.readonly) { emit('readonly:blocked'); return false; }
  if (!history.undo.length) return false;
  history.redo.push(snapshot());
  restore(history.undo.pop());
  return true;
}

export function redo() {
  if (store.readonly) { emit('readonly:blocked'); return false; }
  if (!history.redo.length) return false;
  history.undo.push(snapshot());
  restore(history.redo.pop());
  return true;
}

export const canUndo = () => history.undo.length > 0;

// ------------------------------------------------------------------ abas (spec 010)

/** Tudo o que pertence a um fluxo aberto, inclusive o histórico de desfazer (privado deste módulo). */
export function snapshotState() {
  return {
    workflow: store.workflow,
    savedSnapshot: store.savedSnapshot,
    execution: store.execution,
    pending: store.pending,
    selection: store.selection,
    inspect: store.inspect,
    filePath: store.filePath,
    space: store.space,
    readonly: store.readonly,
    undo: history.undo,
    redo: history.redo,
  };
}

/** Reativa um fluxo congelado por snapshotState(). `payload` segue no evento workflow:loaded (ex.: { view }). */
export function restoreState(state, payload = {}) {
  Object.assign(store, {
    workflow: state.workflow,
    savedSnapshot: state.savedSnapshot,
    execution: state.execution,
    pending: state.pending,
    selection: state.selection,
    inspect: state.inspect,
    filePath: state.filePath,
    space: state.space || null,
    readonly: state.readonly || null,
  });
  history.undo = state.undo;
  history.redo = state.redo;
  history.lastKey = null;
  emit('workflow:loaded', payload);
  emit('execution');
  emit('selection');
  emit('inspect');
  emit('dirty', isDirty());
  emit('file');
}
export const canRedo = () => history.redo.length > 0;

// ------------------------------------------------------------------ consultas

export const node = (id) => store.workflow?.nodes.find((n) => n.id === id) || null;
export const toolOf = (n) => (n ? store.tools[n.type] : null);

/** `when` olha um campo da configuração, ou um campo de cada item de uma lista: "rules[].values_from". */
function whenMatches(config, key, values) {
  const [list, field] = key.split('[].');
  if (field === undefined) return values.includes(config?.[key]);
  return (config?.[list] || []).some((item) => values.includes(item?.[field]));
}

/** Ponto de várias entradas (spec 060): as portas do grupo (in1, in2…) viram uma só na tela, com o id do grupo. */
export function inputGroups(n) {
  const groups = new Map();
  for (const p of toolOf(n)?.inputs || []) {
    if (!p.group) continue;
    if (!groups.has(p.group)) groups.set(p.group, { id: p.group, label: '', title: 'Entradas', kind: p.kind, group: p.group, members: [], required: true });
    groups.get(p.group).members.push(p.id);
  }
  return groups;
}

/** O grupo de uma porta (pelo id do grupo ou de uma das portas dele), ou null. */
export function groupOf(n, portId) {
  for (const g of inputGroups(n).values()) if (g.id === portId || g.members.includes(portId)) return g;
  return null;
}

/** Os fios ligados num grupo, na ordem (#1, #2…). */
export function groupEdges(nodeId, group) {
  const g = groupOf(node(nodeId), group);
  if (!g) return [];
  const rank = (e) => g.members.indexOf(e.targetHandle);
  return store.workflow.edges.filter((e) => e.target === nodeId && rank(e) >= 0).sort((a, b) => rank(a) - rank(b));
}

/** A porta como aparece na tela: a do grupo, para um fio ligado numa porta do grupo. */
export function visualPort(n, portId) {
  return groupOf(n, portId)?.id ?? portId;
}

/** Sem buracos na ordem: depois de desligar #2, o #3 vira #2 (RF-6042). Roda a cada mudança do fluxo. */
function compactGroups(wf) {
  for (const n of wf.nodes) {
    for (const g of inputGroups(n).values()) {
      const wired = wf.edges.filter((e) => e.target === n.id && g.members.includes(e.targetHandle))
        .sort((a, b) => g.members.indexOf(a.targetHandle) - g.members.indexOf(b.targetHandle));
      wired.forEach((e, i) => { if (g.members[i]) e.targetHandle = g.members[i]; });
    }
  }
}

/** Entradas à mostra: as fixas, as extras ligadas e a próxima livre, quando a configuração permite (spec 021).
 * As portas de um grupo (spec 060) viram uma só, no lugar da primeira. */
export function visibleInputs(n) {
  const inputs = toolOf(n)?.inputs || [];
  const groups = inputGroups(n);
  const used = new Set(store.workflow.edges.filter((e) => e.target === n.id).map((e) => e.targetHandle));
  let offered = false;
  return inputs.flatMap((p) => {
    if (!p.group) return [p];
    const g = groups.get(p.group);
    return g.members[0] === p.id ? [g] : [];
  }).filter((p) => {
    if (p.group || !p.when) return true;
    if (used.has(p.id)) return true;
    const allowed = Object.entries(p.when).every(([k, values]) => whenMatches(n.config, k, values));
    if (!allowed || offered) return false;
    offered = true;
    return true;
  });
}
/** Saídas à mostra: as fixas e as extras que a configuração liga (ex.: U do Join, spec 042) ou que têm fio. */
export function visibleOutputs(n) {
  const outputs = toolOf(n)?.outputs || [];
  const used = new Set(store.workflow.edges.filter((e) => e.source === n.id).map((e) => e.sourceHandle));
  return outputs.filter((p) => !p.when || used.has(p.id) || Object.entries(p.when).every(([k, values]) => whenMatches(n.config, k, values)));
}
export const nodeResult = (id) => store.execution?.node_results?.[id] || null;

export function descendants(id) {
  const out = new Set();
  const stack = [id];
  while (stack.length) {
    const current = stack.pop();
    for (const e of store.workflow.edges) {
      if (e.source === current && !out.has(e.target)) {
        out.add(e.target);
        stack.push(e.target);
      }
    }
  }
  return out;
}

function markPending(ids) {
  for (const id of ids) {
    store.pending.add(id);
    for (const d of descendants(id)) store.pending.add(d);
  }
}

/** Colunas que chegam a um nó (por porta), a partir da última execução. */
export function upstreamColumns(nodeId, portId = null, depth = 0) {
  const seen = new Map();
  for (const e of store.workflow.edges) {
    if (e.target !== nodeId) continue;
    if (portId && e.targetHandle !== portId) continue;
    const anchor = nodeResult(e.source)?.anchors?.[e.sourceHandle];
    for (const c of predicted(e.source, anchor, depth) || anchor?.columns || []) if (!seen.has(c.name)) seen.set(c.name, c);
  }
  return [...seen.values()];
}

/**
 * Specs 063 e 069: a Formula, a Multi-Row e a DateTime mudadas e ainda não executadas já mostram às caixas de baixo as
 * colunas que vão criar, com o tipo de cada uma. Fora isso (ou fundo demais), vale o que a última execução deu.
 */
function predicted(sourceId, anchor, depth) {
  const source = store.workflow.nodes.find((n) => n.id === sourceId);
  if (!FORMULA_TOOLS.has(source?.type) || depth > 20 || (anchor && !store.pending.has(sourceId))) return null;
  const base = upstreamColumns(sourceId, 'in', depth + 1);
  if (!base.length && !anchor) return null;
  if (source.type === 'prep.datetime') return columnsAfter(source.config?.steps || [], base.length ? base : anchor.columns).map(({ name, type }) => ({ name, type }));
  return predictedColumns(base.length ? base : anchor.columns, source.config?.formulas || [], typeFor(sourceId));
}

/** Visuais de BI de nós que ainda existem e estão ativos (spec 010, RF-1005). */
export function liveWidgets() {
  const alive = new Set((store.workflow?.nodes || []).filter((n) => !n.disabled).map((n) => n.id));
  return (store.execution?.bi_widgets || []).filter((w) => alive.has(w.node_id));
}

/** Os resultados guardados foram apagados (spec 061, RF-6132): as caixas voltam a "não executadas". */
export function forgetExecution() {
  store.execution = null;
  store.pending = new Set((store.workflow?.nodes || []).map((n) => n.id));
  emit('execution');
}

export function setExecution(report, ranIds) {
  store.execution = mergeExecution(store.execution, report);
  for (const id of ranIds) store.pending.delete(id);
  emit('execution');
}

/** "Executar até aqui" só devolve parte dos nós: preserva o resultado dos demais. */
function mergeExecution(previous, report) {
  if (!previous || previous.workflow_id !== report.workflow_id) return report;
  const node_results = { ...previous.node_results, ...report.node_results };
  const edge_telemetry = { ...previous.edge_telemetry, ...report.edge_telemetry };
  const ran = new Set(Object.keys(report.node_results));
  const bi_widgets = [
    ...previous.bi_widgets.filter((w) => !ran.has(w.node_id)),
    ...report.bi_widgets,
  ];
  return { ...report, node_results, edge_telemetry, bi_widgets };
}

/** Prefixo das fontes do Input Data que são consultas de banco (spec 009). */
export const QUERY_PREFIX = 'sql:';
export const API_PREFIX = 'api:';
export const JIRA_PREFIX = 'jira:';
export const FABRIC_PREFIX = 'fabric:';
export const FOLDER_PREFIX = 'folder:';
export const PDF_PREFIX = 'pdf:';
const API_PLACEHOLDER = /\{([^{}"':\r\n]+)\}/g;
/** Colunas que uma API pede, como {sigla}: sem elas, ela precisa do API Loop. */
export function placeholdersOf(d) {
  const texts = [d.url, d.method === 'POST' ? d.body : '',
    ...[...(d.params || []), ...(d.headers || [])].filter((p) => !p.secret).map((p) => p.value)];
  return [...new Set(texts.flatMap((t) => [...(t || '').matchAll(API_PLACEHOLDER)].map((m) => m[1])))];
}
export const apiOf = (source) => (source?.startsWith(API_PREFIX)
  ? store.apis.find((a) => a.id === source.slice(API_PREFIX.length)) || null : null);
export const queryOf = (source) => (source?.startsWith(QUERY_PREFIX)
  ? store.queries.find((q) => q.id === source.slice(QUERY_PREFIX.length)) || null : null);

export const jiraOf = (source) => (source?.startsWith(JIRA_PREFIX)
  ? store.jiraQueries.find((q) => q.id === source.slice(JIRA_PREFIX.length)) || null : null);

export const fabricOf = (source) => (source?.startsWith(FABRIC_PREFIX)
  ? store.fabricSources.find((s) => s.id === source.slice(FABRIC_PREFIX.length)) || null : null);

/** Nome amigável de uma fonte: nome da consulta ou arquivo sem extensão. */
/** Chave da vista Dados (`file:…`, `query:…`) para o valor de fonte que um fluxo guarda (spec 034). */
export function sourceKey(value) {
  if (!value) return null;
  if (value.startsWith(QUERY_PREFIX)) return `query:${value.slice(QUERY_PREFIX.length)}`;
  if ([API_PREFIX, JIRA_PREFIX, FOLDER_PREFIX, FABRIC_PREFIX].some((p) => value.startsWith(p))) return value;
  if (value.startsWith(PDF_PREFIX)) return `${PDF_PREFIX}${value.slice(PDF_PREFIX.length).split('/')[0]}`; // a fonte, não a saída
  return `file:${value}`;
}

/** Nome de exibição dado na vista Dados, ou '' quando a fonte usa o nome original. */
export const displayName = (key) => store.organization.sources[key]?.label || '';

export function sourceLabel(source) {
  const shown = displayName(sourceKey(source));
  if (shown) return shown;
  if (source?.startsWith(QUERY_PREFIX)) return queryOf(source)?.name || 'Consulta de banco';
  if (source?.startsWith(API_PREFIX)) return apiOf(source)?.name || 'API';
  if (source?.startsWith(JIRA_PREFIX)) return jiraOf(source)?.name || 'Jira';
  if (source?.startsWith(FABRIC_PREFIX)) return fabricOf(source)?.nome || 'Microsoft Fabric';
  if (source?.startsWith(FOLDER_PREFIX)) return store.folderSources.find((f) => `${FOLDER_PREFIX}${f.id}` === source)?.name || 'Pasta de arquivos';
  if (source?.startsWith(PDF_PREFIX)) {
    const [id, output = 'campos'] = source.slice(PDF_PREFIX.length).split('/');
    const name = store.pdfSources.find((p) => p.id === id)?.name || 'Leitor de PDF';
    return output === 'campos' ? name : `${name} · ${output.startsWith('itens_') ? output.slice(6) : output}`;
  }
  return (source || '').replace(/\.[^.]+$/, '');
}

export function select(nodeId = null, edgeId = null, containerId = null) {
  store.selection = { nodeId, edgeId, containerId, nodeIds: nodeId ? [nodeId] : [] };
  emit('selection');
}

/** Seleção múltipla (spec 012). Com uma só caixa, equivale a select(id). */
export function selectMany(ids) {
  const unique = [...new Set(ids)].filter((id) => node(id));
  if (unique.length <= 1) {
    select(unique[0] || null);
    return;
  }
  store.selection = { nodeId: null, edgeId: null, containerId: null, nodeIds: unique };
  emit('selection');
}

export const selectedIds = () => store.selection.nodeIds || [];
export const isSelected = (id) => selectedIds().includes(id);

export function toggleSelected(id) {
  const ids = selectedIds();
  selectMany(ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]);
}

export function inspect(nodeId, anchor = null, via = null) {
  const spec = toolOf(node(nodeId));
  const outputs = spec?.outputs || [];
  const valid = outputs.some((o) => o.id === anchor);
  store.inspect = { nodeId, anchor: valid ? anchor : outputs[0]?.id || null, via };
  emit('inspect');
}
