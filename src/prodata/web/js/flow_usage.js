// Fontes agrupadas por fluxo na vista Dados (spec 061, RF-6151..6153): os fluxos salvos na biblioteca e os abertos
// nas abas, do jeito que estão agora. O uso das abas vem do servidor, com a mesma regra do índice da biblioteca
// (inclusive as constantes); a aba substitui o que o índice dizia daquele fluxo.

import { api } from './api.js';
import { usage, usesOf } from './data_sources.js';
import { store } from './store.js';
import { activeIndex, tabInfo, tabStates } from './tabs.js';

let tabUses = []; // [{ tab, workflow_id, name, active, dirty, map: {fonte: [uso]} }]

const fold = (text) => text.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** Lê o uso das abas abertas (ao entrar na vista Dados e ao trocar para Por fluxo). */
export async function refreshTabUsage() {
  const tabs = tabStates().map((t, i) => ({ i, wf: i === activeIndex() ? store.workflow : t.state?.workflow })).filter((t) => t.wf);
  if (!tabs.length) { tabUses = []; return tabUses; }
  let answer = [];
  try { answer = await api.openUsage(tabs.map((t) => t.wf)); } catch { return tabUses; } // sem a resposta: fica o que havia
  tabUses = tabs.map((t, n) => {
    const info = tabInfo(t.i);
    const uses = answer[n]?.uses || {};
    return {
      tab: t.i, workflow_id: t.wf.id || '', name: info.name, active: t.i === activeIndex(), dirty: info.dirty,
      map: Object.fromEntries(Object.entries(uses).map(([key, entry]) => [key, [entry]])),
    };
  });
  return tabUses;
}

/** O índice da biblioteca separado por fluxo: `{workflow_id: {name, map}}`. */
function libraryFlows() {
  const flows = new Map();
  for (const [key, entries] of Object.entries(usage.map)) {
    for (const entry of entries) {
      const flow = flows.get(entry.workflow_id) || { workflow_id: entry.workflow_id, name: entry.workflow, map: {} };
      (flow.map[key] ||= []).push(entry);
      flows.set(entry.workflow_id, flow);
    }
  }
  return flows;
}

/**
 * Os grupos de Por fluxo: aba ativa, outras abas, depois a biblioteca por nome; cada grupo com as fontes e as caixas
 * que as leem. `query`: a busca da lista; acha pela fonte ou pelo nome do fluxo. Devolve `{ flows, unused }`.
 */
export function flowGroups(sources, query = '', matches = () => true) {
  const library = libraryFlows();
  const open = [...tabUses].sort((a, b) => Number(b.active) - Number(a.active) || a.tab - b.tab);
  const openIds = new Set(open.map((t) => t.workflow_id).filter(Boolean));
  const saved = [...library.values()].filter((f) => !openIds.has(f.workflow_id))
    .sort((a, b) => a.name.localeCompare(b.name, 'pt-BR', { sensitivity: 'base' }));
  const q = fold(query.trim());
  const used = new Set();
  const flows = [];
  for (const flow of [...open.map((t) => ({ ...t, open: true })), ...saved.map((f) => ({ ...f, open: false, tab: -1 }))]) {
    const items = [];
    for (const source of sources) {
      const uses = usesOf(source, flow.map);
      if (!uses.length) continue;
      used.add(source.key);
      items.push({ source, readers: uses.flatMap((u) => u.readers) });
    }
    if (!items.length) continue;
    const byName = q && fold(flow.name).includes(q);
    const shown = byName ? items : items.filter((it) => matches(it.source, query));
    if (shown.length) flows.push({ ...flow, items: shown, total: items.length });
  }
  const unused = sources.filter((s) => !used.has(s.key) && s.kind !== 'jiraconn' && matches(s, query));
  return { flows, unused };
}

/** "Input Data · Clientes": as caixas do fluxo que leem a fonte (RF-6153). */
export function readersText(readers, toolName = (type) => type) {
  const seen = [];
  for (const r of readers) {
    const text = [toolName(r.type), r.label].filter(Boolean).join(' · ');
    if (!seen.includes(text)) seen.push(text);
  }
  return seen.length > 2 ? `${seen.slice(0, 2).join(', ')} e mais ${seen.length - 2}` : seen.join(', ');
}
