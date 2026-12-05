// De onde vem cada resultado guardado e o Limpar (spec 061, RF-6121..6124 e RF-6131..6133): o painel de desempenho
// e o resumo da barra de status usam as mesmas funções.

import { api } from './api.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { emit, forgetExecution, store, toolOf } from './store.js';
import { activeIndex, forgetTabExecutions, switchTab, tabInfo, tabStates } from './tabs.js';
import { openDialog, toast, toastError } from './ui.js';
import { goToNode } from './perf_panel_parts.js';

const SHOWN = 6; // caixas por fluxo, das que mais ocupam
const ISOLATED = '_isolada';
const SCHEDULED = 'agendado'; // o cache das execuções agendadas: outro processo, só para ver (RF-6134)
const ORIGIN = { here: 'Este fluxo', tab: 'Aberto em outra aba', closed: 'Fluxo fechado', isolated: 'Caixas isoladas', scheduled: 'Execuções agendadas' };
const UNTOUCHED = 'Não mudam: as versões anteriores, a recuperação dos fluxos, o histórico de execuções, as fontes e o cache das execuções agendadas.';

const total = (f) => f.ram + f.disk + f.frozen_ram + f.frozen_disk;

/** Onde o fluxo está: a aba ativa, outra aba aberta, ou já fechado (o resultado continua guardado). */
function originOf(flow) {
  if (flow.workflow_id === ISOLATED) return { kind: 'isolated', tab: -1 };
  if (flow.workflow_id === SCHEDULED) return { kind: 'scheduled', tab: -1 };
  if (store.workflow?.id === flow.workflow_id) return { kind: 'here', tab: activeIndex() };
  const tab = tabStates().findIndex((t) => t.state?.workflow?.id === flow.workflow_id);
  return tab >= 0 ? { kind: 'tab', tab } : { kind: 'closed', tab: -1 };
}

/** O fluxo de uma aba, para achar o nome das caixas como estão agora (mesmo sem salvar). */
const workflowOfTab = (i) => (i === activeIndex() ? store.workflow : tabStates()[i]?.state?.workflow) || null;

function nameOf(flow, origin) {
  if (origin.kind === 'isolated') return 'executando em processo separado';
  if (origin.kind === 'scheduled') return 'outro processo: o Limpar não apaga';
  if (origin.tab >= 0) return tabInfo(origin.tab).name;
  return flow.name || 'fluxo não salvo';
}

function nodeLabel(flow, origin, nodeId) {
  const wf = origin.tab >= 0 ? workflowOfTab(origin.tab) : null;
  const node = wf?.nodes.find((n) => n.id === nodeId);
  if (node) return node.label || toolOf(node)?.name || node.type;
  return flow.node_names?.[nodeId] || 'caixa que não existe mais';
}

/** Clicar numa caixa: deste fluxo, mostra; de outra aba, troca de aba e mostra; de um fluxo fechado salvo, abre. */
function reveal(flow, origin, nodeId) {
  if (origin.kind === 'here') { goToNode(nodeId); return; }
  if (origin.kind === 'tab') { switchTab(origin.tab); requestAnimationFrame(() => goToNode(nodeId)); return; }
  if (flow.name) emit('open:flow', { workflowId: flow.workflow_id, nodeId });
}

function sizes(ram, disk) {
  return [ram ? `${fmt.bytes(ram)} RAM` : null, disk ? `${fmt.bytes(disk)} disco` : null].filter(Boolean).join(' · ') || '—';
}

function flowRow(flow, refresh) {
  const origin = originOf(flow);
  const nodes = flow.nodes.slice(0, SHOWN);
  const fixed = origin.kind === 'isolated' || origin.kind === 'scheduled'; // não são deste programa aberto
  const canOpen = !fixed && (origin.kind !== 'closed' || Boolean(flow.name));
  return h('details', { class: ['pp-mem-flow', `origin-${origin.kind}`], dataset: { workflow: flow.workflow_id, origin: origin.kind } },
    h('summary', {},
      h('span', { class: 'pp-mem-origin' }, ORIGIN[origin.kind]),
      h('b', { class: 'pp-mem-name', title: nameOf(flow, origin) }, nameOf(flow, origin)),
      h('span', { class: 'pp-mem-size' }, sizes(flow.ram, flow.disk)),
      flow.frozen_ram || flow.frozen_disk ? h('span', { class: 'pp-mem-frozen', title: 'Pontos de cache: ficam guardados de propósito' },
        icon('database', 11), sizes(flow.frozen_ram, flow.frozen_disk)) : null),
    h('ol', { class: 'pp-mem-nodes' }, nodes.map((n) => h('li', {},
      h('button', {
        type: 'button', class: 'pp-link', disabled: !canOpen,
        title: origin.kind === 'here' ? 'Mostrar a caixa no canvas' : origin.kind === 'tab' ? 'Ir para a aba e mostrar a caixa'
          : flow.name ? 'Abrir o fluxo e mostrar a caixa' : 'O fluxo não está salvo: não dá para abrir',
        onclick: () => reveal(flow, origin, n.node_id),
      }, nodeLabel(flow, origin, n.node_id)),
      n.frozen ? h('span', { class: 'pp-mem-tag' }, 'ponto de cache') : null,
      h('span', { class: 'pp-mem-size' }, sizes(n.ram, n.disk))))),
    flow.nodes.length > SHOWN ? h('p', { class: 'pp-muted' }, `e mais ${flow.nodes.length - SHOWN} caixa(s)`) : null,
    fixed ? null : h('div', { class: 'pp-mem-actions' },
      origin.kind === 'closed' && flow.name ? button({ icon: 'folder', label: 'Abrir o fluxo', size: 'sm', variant: 'ghost',
        onClick: () => emit('open:flow', { workflowId: flow.workflow_id }) }) : null,
      button({ icon: 'trash', label: 'Apagar os resultados deste fluxo', size: 'sm', variant: 'ghost', disabled: store.running,
        title: store.running ? 'Espere a execução terminar' : '', onClick: () => clearFlow(flow, origin, refresh) })));
}

/** A seção Onde está a memória (RF-6121): um item por fluxo, do que mais ocupa ao que menos. */
export function memorySection() {
  const host = h('div', { class: 'pp-mem' }, h('h3', { class: 'pp-h' }, 'Onde está a memória'), h('p', { class: 'pp-muted' }, 'Lendo…'));
  const open = new Set();
  const refresh = async () => {
    let data;
    try { data = await api.memoryBreakdown(); } catch { return; }
    for (const el of host.querySelectorAll('details[open]')) open.add(el.dataset.workflow);
    const flows = data.fluxos || [];
    host.replaceChildren(
      h('h3', { class: 'pp-h' }, 'Onde está a memória', h('span', { class: 'pp-muted' }, 'resultados guardados, por fluxo')),
      flows.length ? h('div', { class: 'pp-mem-list' }, flows.map((f) => flowRow(f, refresh)))
        : h('p', { class: 'pp-muted' }, 'Nenhum resultado guardado: a memória dos resultados está livre.'));
    for (const el of host.querySelectorAll('details')) if (open.has(el.dataset.workflow)) el.open = true;
  };
  host.refresh = refresh;
  refresh();
  return host;
}

async function clearFlow(flow, origin, refresh) {
  const ok = await confirmClear({
    title: `Apagar os resultados de ${nameOf(flow, origin)}?`,
    what: `Apaga ${sizes(flow.ram, flow.disk)} deste fluxo. As caixas dele executam de novo na próxima vez.`,
    frozen: 0,
    resume: resumable(flow.workflow_id),
  });
  if (!ok) return;
  try {
    await api.clearCache(flow.workflow_id);
  } catch (err) { toastError(err, 'Não foi possível apagar os resultados'); return; }
  if (origin.kind === 'here') forgetExecution(); else forgetTabExecutions(flow.workflow_id);
  toast('Resultados apagados', { kind: 'success', detail: 'A próxima execução deste fluxo recalcula todas as caixas.' });
  emit('memory:cleared');
  refresh?.();
}

/** A confirmação do Limpar: quanto libera e, se há pontos de cache, a caixa para apagá-los também (desmarcada). */
/** Os fluxos abertos que pararam no meio e têm Continuar de onde parou (o mesmo critério do botão Executar). */
function resumable(workflowId = null) {
  return tabStates().filter((t) => {
    const ex = t.state?.execution;
    if (!ex || (workflowId && t.state.workflow?.id !== workflowId)) return false;
    const results = Object.values(ex.node_results || {});
    return results.some((r) => r.status === 'executed' || r.status === 'cached') && results.some((r) => r.status === 'error' || r.extra?.stopped);
  }).map((t) => t.state.workflow?.name || 'Sem nome');
}

function confirmClear({ title, what, frozen, resume = [] }) {
  return new Promise((resolve) => {
    let answer = null;
    const also = h('input', { type: 'checkbox', class: 'pp-clear-frozen' });
    const { close } = openDialog({
      title, size: 'sm',
      body: h('div', { class: 'stack-sm' }, h('p', {}, what),
        resume.length ? h('p', { class: 'pp-warn pp-clear-resume' }, icon('alert', 13),
          ` ${resume.length === 1 ? `${resume[0]} parou no meio` : `${resume.join(', ')} pararam no meio`}: "Continuar de onde parou" deixa de existir, e ${resume.length === 1 ? 'ele executa' : 'eles executam'} do começo.`) : null,
        h('p', { class: 'field-help pp-clear-safe' }, icon('shield', 12), ` ${UNTOUCHED}`),
        frozen ? h('label', { class: 'pp-clear-check' }, also, ` Apagar também os pontos de cache (${fmt.bytes(frozen)})`) : null,
        frozen ? h('p', { class: 'field-help' }, 'Os pontos de cache ficam guardados de propósito: evitam reler fontes lentas.') : null),
      actions: [button({ label: 'Cancelar', variant: 'ghost', onClick: () => close() }),
        button({ icon: 'trash', label: 'Limpar', variant: 'danger', onClick: () => { answer = { keepFrozen: !also.checked }; close(); } })],
      onClose: () => resolve(answer),
    });
  });
}

/** Limpar (RF-6131..6133): apaga os resultados de todos os fluxos e diz quanto liberou. */
export async function clearAll() {
  if (store.running) { toast('Espere a execução terminar para limpar a memória', { kind: 'warn' }); return false; }
  let flows = [];
  try { flows = (await api.memoryBreakdown()).fluxos || []; } catch { /* sem a conta: a confirmação não diz quanto */ }
  const mine = flows.filter((f) => f.workflow_id !== SCHEDULED && f.workflow_id !== ISOLATED); // o que o Limpar apaga
  const ram = mine.reduce((s, f) => s + f.ram, 0);
  const disk = mine.reduce((s, f) => s + f.disk, 0);
  const frozen = mine.reduce((s, f) => s + f.frozen_ram + f.frozen_disk, 0);
  if (!mine.some((f) => total(f))) { toast('Não há resultados guardados para limpar', { detail: 'A memória dos resultados já está livre.' }); return false; }
  const answer = await confirmClear({
    title: 'Limpar a memória?',
    what: `Apaga os resultados guardados de ${mine.length === 1 ? '1 fluxo' : `${mine.length} fluxos`}: ${sizes(ram, disk)}. As caixas executam de novo na próxima vez.`,
    frozen,
    resume: resumable(),
  });
  if (!answer) return false;
  let res;
  try {
    res = await api.clearMemory(answer.keepFrozen);
  } catch (err) { toastError(err, 'Não foi possível limpar a memória'); return false; }
  forgetExecution();
  forgetTabExecutions();
  const dropped = res.programa_antes - res.programa_depois;
  toast(`Liberados ${fmt.bytes(res.resultados_ram_liberados)} da RAM e ${fmt.bytes(res.disco_liberado)} do disco`, {
    kind: 'success',
    detail: dropped > 0 ? `O programa passou de ${fmt.bytes(res.programa_antes)} para ${fmt.bytes(res.programa_depois)} na memória do computador.`
      : 'A memória já está livre para o programa usar; o Windows pode levar um tempo para mostrar isso.',
  });
  emit('memory:cleared');
  return true;
}
