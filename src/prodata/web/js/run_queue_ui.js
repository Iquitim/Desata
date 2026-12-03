// Fila de execução por aba, barra de status e Sair da fila (spec 052, RF-5201..5203, RF-5221..5222).
//
// Cada aba pode disparar sua execução sem travar a navegação das outras abas. A que pede enquanto outra roda
// entra na fila do servidor: ganha selo "na fila" na aba, "Na fila: Nº, depois de X" na barra de status e o
// botão Executar vira "Sair da fila".

import { api } from './api.js';
import { emit, on, store } from './store.js';

/** Execuções ativas por workflow.id: { workflowId, name, progress, stopping, leftQueue }. */
const activeRuns = new Map();

export function runEntry(workflowId = store.workflow?.id) {
  return workflowId ? activeRuns.get(workflowId) || null : null;
}

export function isWorkflowRunning(workflowId = store.workflow?.id) {
  return Boolean(runEntry(workflowId));
}

export function isWorkflowQueued(workflowId = store.workflow?.id) {
  return Boolean(runEntry(workflowId)?.progress?.queue);
}

export function isWorkflowStopping(workflowId = store.workflow?.id) {
  return Boolean(runEntry(workflowId)?.stopping);
}

export function beginRun(workflowId, name) {
  const entry = { workflowId, name: name || workflowId, progress: null, stopping: false, leftQueue: false };
  activeRuns.set(workflowId, entry);
  syncActiveRun();
  return entry;
}

export function updateRunProgress(workflowId, progress) {
  const entry = activeRuns.get(workflowId);
  if (!entry) return;
  entry.progress = progress;
  if (progress?.cancelling) entry.stopping = true;
  syncActiveRun();
}

export function endRun(workflowId) {
  activeRuns.delete(workflowId);
  syncActiveRun();
}

export function markStopping(workflowId = store.workflow?.id) {
  const entry = runEntry(workflowId);
  if (!entry || entry.stopping) return false;
  entry.stopping = true;
  if (entry.progress?.queue) entry.leftQueue = true;
  syncActiveRun();
  return true;
}

export function leaveQueue(workflowId = store.workflow?.id) {
  const entry = runEntry(workflowId);
  if (!entry || !entry.progress?.queue) return false;
  entry.leftQueue = true;
  entry.stopping = true;
  syncActiveRun();
  api.cancelRun(workflowId).catch(() => {});
  return true;
}

/** Mantém `store.running` e `store.progress` alinhados com a aba ativa (e atualiza abas/barra). */
export function syncActiveRun() {
  const cur = runEntry(store.workflow?.id);
  store.running = Boolean(cur);
  store.progress = cur?.progress || null;
  emit('running');
}

/** Texto da barra de status durante execução, fila, espera do agendado ou Parar (RF-5201, RF-5222, RF-5253). */
export function statusRunText(progress = store.progress) {
  if (!progress) return 'Executando…';
  if (progress.queue) {
    const pos = progress.queue.position || 1;
    const ahead = progress.queue.waiting_for;
    return ahead ? `Na fila: ${pos}º, depois de ${ahead}` : `Na fila: ${pos}º`;
  }
  if (progress.waiting_external) {
    return progress.detail || `Esperando a ${progress.waiting_external} terminar…`;
  }
  if (progress.cancelling && progress.detail) {
    return progress.detail;
  }
  if (progress.order?.length) {
    const done = Object.keys(progress.done || {}).length;
    const waiting = progress.waiting_memory?.length || 0; // spec 054: junto com as outras, não caberia
    const memory = waiting ? ` · ${waiting === 1 ? '1 caixa esperando' : `${waiting} caixas esperando`} memória` : '';
    return `Executando… ${done}/${progress.order.length}${progress.detail ? ` · ${progress.detail}` : ''}${memory}`;
  }
  return progress.detail || 'Executando…';
}

/** Rótulo curto na aba quando o fluxo está na fila ou rodando (RF-5201). */
export function tabRunBadge(workflowId) {
  const entry = runEntry(workflowId);
  if (!entry) return null;
  if (entry.progress?.queue) {
    const pos = entry.progress.queue.position;
    const ahead = entry.progress.queue.waiting_for;
    return {
      kind: 'queued',
      label: 'na fila',
      title: ahead ? `Na fila: ${pos}º, depois de ${ahead}` : `Na fila: ${pos}º`,
    };
  }
  if (entry.stopping) {
    return { kind: 'stopping', label: 'parando', title: entry.progress?.detail || 'Parando execução…' };
  }
  return { kind: 'running', label: 'rodando', title: 'Executando…' };
}

on('tabs', syncActiveRun);
on('workflow:loaded', syncActiveRun);
