// Parar e Sair da fila (spec 041 e spec 052, RF-5201, RF-5221..5222): enquanto o fluxo executa,
// o botão Executar vira Parar; se ainda está esperando a vez na fila, vira Sair da fila.

import { api } from './api.js';
import { emit, on, store } from './store.js';
import { toast } from './ui.js';
import { runNoticeOn } from './run_notice.js';
import { isWorkflowQueued, isWorkflowStopping, leaveQueue, markStopping } from './run_queue_ui.js';

export const isStopping = () => isWorkflowStopping(store.workflow?.id);

export function stopRun() {
  const wfId = store.workflow?.id;
  if (!wfId || !store.running) return;
  if (isWorkflowQueued(wfId)) {
    leaveQueue(wfId);
    return;
  }
  if (!markStopping(wfId)) return;
  api.cancelRun(wfId).catch(() => {});
}

// Depois de parar: avisa quantas caixas ficaram de fora.
on('execution', () => {
  const results = Object.values(store.execution?.node_results || {});
  const stopped = results.filter((r) => r.extra?.stopped).length;
  const hadOk = results.some((r) => r.status === 'executed' || r.status === 'cached');
  if (stopped && !runNoticeOn()) {
    toast('Execução interrompida', {
      detail: `${stopped} caixa(s) não executaram.`,
      actions: hadOk ? [{ label: 'Continuar de onde parou', onClick: () => emit('run:resume') }] : [],
    });
  }
});
