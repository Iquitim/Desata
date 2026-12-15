// Abas de fluxos (spec 010). A aba ativa vive no `store`; as outras ficam congeladas
// (fluxo, execução, desfazer/refazer, seleção e posição do canvas) até serem reativadas.

import { getView } from './canvas.js';
import { persist, storage, uid } from './dom.js';
import { introduceExample } from './example_intro.js';
import { emit, isDirty, loadWorkflow, restoreState, snapshotState, store } from './store.js';

const TABS_KEY = 'prodata.tabs';
const tabs = []; // { key, frozen: estado congelado ou null (ativa), view }
let active = -1;

export const tabCount = () => tabs.length;
export const activeIndex = () => active;

const stateOf = (i) => (i === active ? snapshotState() : tabs[i].frozen);

export function tabInfo(i) {
  const st = stateOf(i);
  const dirty = i === active ? isDirty() : JSON.stringify(st.workflow) !== st.savedSnapshot;
  return { key: tabs[i].key, id: st.workflow?.id || null, name: st.workflow?.name || 'Sem nome', dirty, filePath: st.filePath,
    space: st.space || null, readonly: st.readonly || null };
}

/** Estado de cada aba, com a chave estável dela nesta sessão (recuperação, spec 055). */
export const tabStates = () => tabs.map((tab, i) => ({ key: tab.key, active: i === active, state: stateOf(i), dirty: tabInfo(i).dirty }));

export const anyDirty = () => tabs.some((_, i) => tabInfo(i).dirty);
export const dirtyTabs = () => tabs.map((_, i) => i).filter((i) => tabInfo(i).dirty);

/** Aba que já mostra este fluxo (pelo arquivo, pelo espaço da equipe ou, na biblioteca, pelo id). */
export function findTab(workflowId, filePath = null, spaceId = null) {
  return tabs.findIndex((_, i) => {
    const st = stateOf(i);
    if (filePath || st.filePath) return Boolean(filePath && st.filePath && st.filePath.toLowerCase() === filePath.toLowerCase());
    if (spaceId || st.space) return Boolean(spaceId && st.space?.id === spaceId && st.workflow?.id === workflowId);
    return st.workflow?.id === workflowId && Boolean(st.savedSnapshot);
  });
}

function freeze() {
  if (active < 0) return;
  tabs[active].frozen = snapshotState();
  tabs[active].view = getView();
}

/** Aba nova e intocada (sem caixas e sem alterações) pode ser reaproveitada. */
function activeIsPristine() {
  const wf = store.workflow;
  return Boolean(wf) && !wf.nodes.length && !(wf.containers || []).length && !store.filePath && !store.space && !isDirty();
}

/** `intro`: true ao abrir de fato, 'retorno' ao reabrir as abas da sessão (spec 074, a janela do exemplo). */
export function openTab(workflow, { saved = true, filePath = null, space = null, intro = false } = {}) {
  if (active < 0 || !activeIsPristine()) {
    freeze();
    tabs.push({ key: uid('t'), frozen: null, view: null });
    active = tabs.length - 1;
  }
  store.filePath = filePath;
  store.space = space;
  loadWorkflow(workflow, { saved });
  changed();
  if (intro) introduceExample(workflow, intro);
}

export function switchTab(i) {
  if (i === active || !tabs[i]) return;
  freeze();
  active = i;
  const tab = tabs[i];
  const state = tab.frozen;
  tab.frozen = null;
  restoreState(state, { view: tab.view });
  changed();
}

/** Remove a aba sem perguntar nada (quem chama já resolveu as alterações). */
export function removeTab(i) {
  if (tabs.length <= 1) return false;
  tabs.splice(i, 1);
  if (i === active) {
    active = Math.min(i, tabs.length - 1);
    const tab = tabs[active];
    const state = tab.frozen;
    tab.frozen = null;
    restoreState(state, { view: tab.view });
  } else if (i < active) {
    active -= 1;
  }
  changed();
  return true;
}

/** Abas com origem (biblioteca ou arquivo) são lembradas para a próxima abertura do programa. */
export function persistTabs() {
  const items = [];
  let activeItem = 0;
  tabs.forEach((_, i) => {
    const st = stateOf(i);
    let item = null;
    if (st.filePath) item = { kind: 'file', path: st.filePath };
    else if (st.space && st.workflow) item = { kind: 'space', space: st.space.id, name: st.space.nome, id: st.workflow.id };
    else if (st.savedSnapshot && st.workflow) item = { kind: 'library', id: st.workflow.id };
    if (!item) return;
    if (i === active) activeItem = items.length;
    items.push(item);
  });
  persist(TABS_KEY, { items, active: activeItem });
}

export function findTabById(workflowId) {
  return tabs.findIndex((_, i) => stateOf(i)?.workflow?.id === workflowId);
}

/** Grava o resultado de uma execução que terminou enquanto o usuário estava olhando outra aba (spec 052). */
export function setTabExecution(workflowId, report) {
  for (let i = 0; i < tabs.length; i += 1) {
    if (i === active) continue;
    const frozen = tabs[i].frozen;
    if (frozen?.workflow?.id !== workflowId) continue;
    frozen.execution = report;
    const ran = Object.keys(report?.node_results || {});
    if (frozen.pending instanceof Set) for (const id of ran) frozen.pending.delete(id);
    return true;
  }
  return false;
}

/** As abas de fundo esquecem a execução (spec 061): de um fluxo só, ou de todos (`workflowId` nulo). */
export function forgetTabExecutions(workflowId = null) {
  tabs.forEach((tab, i) => {
    const frozen = tab.frozen;
    if (i === active || !frozen?.workflow || (workflowId && frozen.workflow.id !== workflowId)) return;
    frozen.execution = null;
    frozen.pending = new Set(frozen.workflow.nodes.map((n) => n.id));
  });
}

export const savedTabs = () => storage(TABS_KEY, null);

function changed() {
  persistTabs();
  emit('tabs');
}
