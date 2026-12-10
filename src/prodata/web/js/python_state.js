// Caixa Python (spec 065, RF-6511): quais caixas do fluxo aberto aguardam aprovação neste computador, e o aviso ao
// servidor de que o código foi escrito aqui. Quem decide é o servidor: a tela só pergunta e mostra o selo.

import { api } from './api.js';
import { debounce } from './dom.js';
import { emit, on, store } from './store.js';

export const PYTHON = 'code.python';
const pending = new Set();
let asked = 0;

const hasPython = () => (store.workflow?.nodes || []).some((n) => n.type === PYTHON);

/** A caixa está aguardando aprovação (selo na caixa e no painel). */
export const isWaiting = (nodeId) => pending.has(nodeId);

/** Pergunta de novo ao servidor quais caixas aguardam aprovação. */
export async function refreshPending() {
  const wf = store.workflow;
  const ticket = ++asked;
  if (!wf || !hasPython()) {
    if (pending.size) { pending.clear(); emit('python'); }
    return;
  }
  try {
    const { pendentes } = await api.pythonPending(wf);
    if (ticket !== asked) return; // chegou uma resposta mais nova
    const before = [...pending].join();
    pending.clear();
    pendentes.forEach((id) => pending.add(id));
    if (before !== [...pending].join()) emit('python');
  } catch {
    // sem resposta, o selo fica como estava; a execução confere de novo no servidor
  }
}

const later = debounce(refreshPending, 700);

// O que o servidor já sabe de cada caixa: a configuração da última mudança contada. A aprovação do "escrito aqui"
// encadeia a partir dela (a configuração de antes precisa estar aprovada).
const base = new Map();
const keyOf = (nodeId) => `${store.workflow?.id}|${nodeId}`;
const sendLater = new Map(); // caixa → { timer, send }

/** O editor da caixa mudou a configuração (código, arquivos, bibliotecas…): avisa o servidor, com atraso. */
export function noteWritten(nodeId, config) {
  const key = keyOf(nodeId);
  if (!base.has(key)) base.set(key, structuredClone(config));
  clearTimeout(sendLater.get(key)?.timer);
  const snapshot = structuredClone(config);
  const send = async () => {
    sendLater.delete(key);
    const wf = store.workflow;
    if (!wf) return;
    try {
      const answer = await api.pythonWritten(wf.id, nodeId, snapshot, base.get(key));
      base.set(key, snapshot);
      if (answer.aprovado === pending.has(nodeId)) await refreshPending(); // o selo mudou
    } catch {
      // o servidor confere de novo ao executar
    }
  };
  sendLater.set(key, { timer: setTimeout(send, 600), send });
}

/** Antes de testar ou executar: o que foi escrito aqui chega ao servidor antes da conferência. */
export async function flushWritten() {
  const waiting = [...sendLater.values()];
  waiting.forEach((w) => clearTimeout(w.timer));
  await Promise.allSettled(waiting.map((w) => w.send()));
}

/** O painel abriu: a configuração de agora é a base das próximas mudanças. */
export function startEditing(nodeId, config) {
  const key = keyOf(nodeId);
  if (!base.has(key)) base.set(key, structuredClone(config)); // com envio pendente, a base é a de antes dele
}

/** Caixas coladas ou duplicadas: o servidor aprova se o mesmo código já está aprovado neste computador. */
export async function notePasted(nodes) {
  const wf = store.workflow;
  const python = nodes.filter((n) => n.type === PYTHON);
  if (!wf || !python.length) return;
  await Promise.allSettled(python.map((n) => api.pythonWritten(wf.id, n.id, n.config, null)));
  refreshPending();
}

on('workflow:loaded', () => { base.clear(); refreshPending(); });
on('workflow:changed', ({ structural } = {}) => { if (structural) later(); });
on('execution', later);
