// Caixas no canvas: o cartão de cada uma, com situação, portas e selos, desenhado só quando algo muda.

import { whenStamp } from './date_style.js';
import { removeNodes } from './actions.js';
import { h } from './dom.js';
import { icon } from './icons.js';
import { sourceProblem } from './portable_state.js';
import { timingBadge, timingOf } from './node_timing.js';
import { emit, groupEdges, inspect, isSelected, nodeResult, select, store, toolOf, visibleInputs, visibleOutputs } from './store.js';
import { els, nodeEls, state } from './canvas_state.js';
import { nodeHeight, nodeWidth } from './canvas_geometry.js';
import { hiddenNodes } from './canvas_collapse.js';
import { loopProblems } from './loops.js';
import { driftBadge, driftHit, schemaChange } from './schema_notice.js';
import { MAX_ANIMATED_NEW, setFlowTarget } from './canvas_edges.js';
import { commentCount, openComments } from './team_comments.js';
import { cleaningCount } from './cleaning_ui.js';
import { newsOf } from './public_news.js';
import { flipButton, flipKey, nodeBack } from './canvas_flip.js';
import { isFlipped } from './perf_state.js';
import { heatOf, heatTitle, refreshHeat } from './canvas_heat.js';
import { isWaiting } from './python_state.js';

const ANNOT_CHARS = 19; // o que cabe na caixa, em letras: não depende de a fonte já ter carregado
const ANNOT_TAIL = 8;

/** Nome de arquivo longo corta no meio e guarda o fim, que é o que identifica (RF-2931). Frases seguem cortando no fim. */
export function fitAnnotation(text) {
  if (!text || text.length <= ANNOT_CHARS || /\s/.test(text) || !/\.[a-z0-9]{2,5}$/i.test(text)) return text;
  return `${text.slice(0, ANNOT_CHARS - ANNOT_TAIL - 2)}…${text.slice(-ANNOT_TAIL)}`;
}

function statusOf(n) {
  if (n.disabled) return 'disabled';
  const res = nodeResult(n.id);
  if (store.pending.has(n.id) && res?.status !== 'error') return 'pending';
  if (res?.extra?.held) return 'held'; // antes de um ponto de cache: não precisou executar
  return res?.status || 'pending';
}

/**
 * Caixas puladas por pontos de cache (spec 016): id da caixa → o ponto de cache que a dispensou.
 * Só o resultado do ponto de cache é guardado; as caixas antes dele não executam enquanto nada mudar.
 */
export function heldBy() {
  const out = new Map();
  const parents = new Map();
  for (const e of store.workflow?.edges || []) {
    if (!parents.has(e.target)) parents.set(e.target, []);
    parents.get(e.target).push(e.source);
  }
  for (const cp of (store.workflow?.nodes || []).filter((n) => n.cache_point && nodeResult(n.id)?.extra?.cache_point === 'frozen')) {
    const stack = [...(parents.get(cp.id) || [])];
    while (stack.length) {
      const id = stack.pop();
      if (out.has(id) || !nodeResult(id)?.extra?.held) continue;
      out.set(id, cp);
      stack.push(...(parents.get(id) || []));
    }
  }
  return out;
}

const STATUS_TITLES = {
  executed: 'Executado', cached: 'Executado (cache)', error: 'Erro', skipped: 'Não executado',
  disabled: 'Desabilitado', pending: 'Alterado desde a última execução',
  held: 'Pulada: o ponto de cache adiante já tem o resultado, então esta caixa não precisou executar',
};

function portEl(n, port, output, count) {
  if (port.group) return groupPortEl(n, port, count);
  const labelled = count > 1 || port.kind === 'model' || !['in', 'out'].includes(port.id);
  const top = (nodeHeight(n) * (port.index + 1)) / (count + 1);
  return h('div', {
    class: ['port', output ? 'out' : 'in', port.kind === 'model' && 'model',
      (output ? !store.inspect.via && store.inspect.nodeId === n.id && store.inspect.anchor === port.id
        : store.inspect.via?.nodeId === n.id && store.inspect.via?.port === port.id) && 'inspected'],
    style: { top: `${top}px` },
    dataset: { port: port.id, node: n.id },
    title: `${output ? 'Saída' : 'Entrada'} [${port.label}] · ${port.title}\n${output
      ? 'Clique para ver os dados que saem · arraste para conectar' : 'Clique para ver os dados que chegam'}`,
  }, labelled ? port.label : '');
}

/** Ponto de várias entradas (spec 060, RF-6041): um ponto só, mais alto, que recebe quantos fios a caixa aceitar. */
function groupPortEl(n, port, count) {
  const wired = groupEdges(n.id, port.id).length;
  const top = (nodeHeight(n) * (port.index + 1)) / (count + 1);
  return h('div', {
    class: ['port', 'in', 'port-group', store.inspect.via?.nodeId === n.id && store.inspect.via?.port === port.id && 'inspected'],
    style: { top: `${top}px` },
    dataset: { port: port.id, node: n.id, wired: String(wired) },
    title: `Entradas · ${wired ? `${wired} ligada${wired === 1 ? '' : 's'}` : 'nenhuma ligada'}
Ligue quantos fios quiser neste ponto: a ordem dos fios (#1, #2…) é a ordem das entradas.`,
  });
}

function buildNode(n, hidden) {
  const spec = toolOf(n);
  const res = nodeResult(n.id);
  const status = statusOf(n);
  const inputs = visibleInputs(n).map((p, index) => ({ ...p, index }));
  const outputs = visibleOutputs(n).map((p, index) => ({ ...p, index }));
  const cp = state.held.get(n.id);
  const annotation = status === 'error' ? 'Erro — veja a configuração'
    : cp && status === 'held' ? 'Pulada pelo cache'
      : res?.annotation || spec?.name || '';
  return h('div', {
    class: ['node', `status-${status}`, cp && store.selection.nodeId === cp.id && 'held-focus', n.collapsed && 'compact', hidden && 'node-hidden',
      isFlipped(n.id) && 'flipped', // desempenho nas caixas (spec 051)
      isSelected(n.id) && 'selected',
      n.cache_point && 'cache-point',
      sourceProblem(n.id) && (sourceProblem(n.id).state === 'sample' ? 'source-sample' : 'source-missing'),
      driftHit(n.id) && 'drift-hit',
      !store.inspect.via && store.inspect.nodeId === n.id && 'inspected'],
    dataset: { id: n.id, category: spec?.category || 'prep', ...(driftHit(n.id) ? { drift: driftHit(n.id).join(', ') } : {}),
      ...(heatOf(n.id) ? { heat: String(heatOf(n.id).level) } : {}) }, // mapa de calor (spec 051)
    style: { transform: `translate(${n.x}px, ${n.y}px)`, width: `${nodeWidth(n)}px`, height: `${nodeHeight(n)}px` },
  },
  h('div', {
    class: 'node-card',
    title: [n.label || spec?.name, res?.annotation, res?.extra?.disk_note, res?.error,
      cp && status === 'held' ? `Não executou: o ponto de cache “${cp.label || toolOf(cp)?.name}” já tem o resultado.` : null,
      heatTitle(n.id),
    ].filter(Boolean).join('\n'),
  },
  h('span', { class: 'node-icon' }, icon(spec?.icon || 'info', 16)),
  h('span', { class: 'node-text' },
    h('span', { class: 'node-label' }, n.label || spec?.name || n.type),
    h('span', { class: 'node-annot' }, fitAnnotation(annotation))),
  h('span', { class: 'node-status', title: STATUS_TITLES[status] })),
  nodeBack(n),
  flipButton(n),
  heatOf(n.id) ? h('span', { class: 'node-heat', 'aria-hidden': 'true' }) : null,
  res?.extra?.dq_failed ? h('span', { class: 'node-alert', title: 'Linhas que falharam nas regras: saem por [F]' },
    `${res.extra.dq_failed} falharam`) : null,
  missingBadge(n),
  driftBadge(n),
  loopBadge(n),
  planBadge(n),
  timingBadge(n.id),
  commentBadge(n),
  cleaningBadge(n),
  newsBadge(n),
  approvalBadge(n),
  n.cache_point ? h('span', {
    class: 'node-cache', title: res?.extra?.frozen_at
      ? `Ponto de cache · resultado guardado em ${whenStamp(res.extra.frozen_at)}`
      : 'Ponto de cache · execute para guardar o resultado',
  }, icon('database', 11), 'cache') : null,
  h('button', {
    type: 'button', class: 'node-delete', title: 'Excluir caixa (Delete)', 'aria-label': `Excluir ${n.label || spec?.name}`,
    onclick: (ev) => { ev.stopPropagation(); removeNodes([n.id]); },
  }, icon('trash', 13)),
  inputs.map((p) => portEl(n, p, false, inputs.length)),
  outputs.map((p) => portEl(n, p, true, outputs.length)));
}

function nodeKey(n, hidden) {
  const res = nodeResult(n.id);
  return JSON.stringify([n.collapsed, hidden, n.type, n.label, n.disabled, n.cache_point, statusOf(n), res?.annotation, res?.error, visibleInputs(n).map((p) => (p.group ? `${p.id}:${groupEdges(n.id, p.id).length}` : p.id)),
    res?.extra?.frozen_at, res?.extra?.disk_note, res?.extra?.dq_failed, isSelected(n.id), !store.inspect.via && store.inspect.nodeId === n.id && store.inspect.anchor,
    state.held.get(n.id)?.id, state.held.get(n.id) && store.selection.nodeId === state.held.get(n.id).id,
    store.inspect.via?.nodeId === n.id && store.inspect.via.port, sourceProblem(n.id)?.state || null, // fonte que falta ou amostra (spec 040)
    timingOf(n.id)?.text || null, timingOf(n.id)?.level || null, // tempo nas caixas (spec 041)
    loopProblems().get(n.id) || null, // erro de desenho do laço (spec 041)
    Boolean(schemaChange(n.id)), driftHit(n.id)?.join(',') || null, // formato da fonte mudou (spec 046)
    commentCount(n.id), cleaningCount(n.id), newsOf(n.id)?.novo ? newsOf(n.id).texto : null, // comentários abertos e recomendações de limpeza (spec 048)
    Boolean(res?.extra?.plano), // parte do mesmo plano (spec 053)
    flipKey(n.id), // o verso da caixa (spec 051): a opção e os números, não o lado virado
    heatOf(n.id)?.level || null, heatTitle(n.id), // mapa de calor (spec 051)
    isWaiting(n.id)]); // caixa Python aguardando aprovação (spec 065)
}

/**
 * Andamento da execução nas caixas (spec 018): a da vez brilha, as concluídas ganham um sinal e as que
 * ainda vão rodar ficam esmaecidas. `null` limpa tudo ao terminar.
 */
export function showProgress(progress) {
  const order = new Set(progress?.order || []);
  const plan = new Set(progress?.plan_nodes || []); // spec 053: as caixas do plano que vai ao disco agora
  const fraction = progress?.andamento?.fraction ?? null;
  // spec 054: várias caixas ao mesmo tempo (sem a lista, a resposta antiga com uma só)
  const waitingMemory = new Set(progress?.waiting_memory || []); // spec 054, RF-5402
  const runningNow = new Set(progress?.running_all || (progress?.running ? [progress.running] : []));
  for (const [id, { el }] of nodeEls) {
    const done = progress?.done?.[id];
    const now = !!progress && runningNow.has(id) && !done;
    const inPlan = !!progress && plan.has(id);
    el.classList.toggle('run-now', now);
    el.classList.toggle('run-done', !!done && !inPlan);
    el.classList.toggle('run-wait', !!progress && order.has(id) && !done && !runningNow.has(id));
    el.classList.toggle('run-plan', inPlan);
    planChip(el, inPlan);
    memoryChip(el, waitingMemory.has(id) && !done);
    progressBar(el, now || inPlan ? fraction : null);
  }
  els.viewport.classList.toggle('is-running', !!progress);
  const running = progress?.running || null;
  setFlowTarget(running);
  emit('canvas:running', running); // o minimapa marca a caixa da vez (spec 055)
}

/** A barra fina no rodapé do cartão (spec 053, RF-5332): só com a porcentagem de verdade; sem total, nada. */
function progressBar(el, fraction) {
  let bar = el.querySelector(':scope > .node-progress');
  if (fraction == null) { bar?.remove(); return; }
  if (!bar) {
    bar = h('span', { class: 'node-progress', role: 'progressbar', 'aria-label': 'Andamento da leitura', 'aria-valuemin': '0', 'aria-valuemax': '100' },
      h('span', { class: 'node-progress-fill' }));
    el.append(bar);
  }
  const pct = Math.round(fraction * 100);
  bar.setAttribute('aria-valuenow', String(pct));
  bar.firstChild.style.width = `${Math.max(2, fraction * 100)}%`;
}

/** Durante a execução, as caixas que rodam juntas num plano só (spec 053, RF-5332). */
function planChip(el, on) {
  const chip = el.querySelector(':scope > .node-plan-chip');
  if (!on) { chip?.remove(); return; }
  if (!chip) el.append(h('span', { class: 'node-plan-chip', title: 'Estas caixas leem e calculam juntas, em partes, numa leitura só' }, icon('stack', 11), 'parte do mesmo plano'));
}

/** Pronta, mas junto com as que estão rodando não caberia na memória: espera a vez (spec 054, RF-5402). */
function memoryChip(el, on) {
  const chip = el.querySelector(':scope > .node-mem-chip');
  el.classList.toggle('run-mem', on);
  if (!on) { chip?.remove(); return; }
  if (!chip) el.append(h('span', { class: 'node-mem-chip', title: 'Pronta para rodar, mas junto com as caixas em curso não caberia na memória: começa quando uma delas terminar' }, icon('clock', 11), 'esperando memória'));
}

/** Depois de executar no grande volume: a caixa do meio do plano não guarda resultado (spec 053, RF-5312). */
function planBadge(n) {
  if (!nodeResult(n.id)?.extra?.plano) return null;
  return h('span', {
    class: 'node-plan',
    title: 'Parte do mesmo plano: esta caixa leu e calculou junto com as seguintes, em partes, e não guarda resultado próprio. O resultado está na caixa seguinte que foi ao disco.',
  }, icon('stack', 11), 'no plano');
}

export function renderNodes() {
  const wf = store.workflow;
  state.held = heldBy();
  refreshHeat(); // os níveis do mapa de calor, uma vez por desenho
  const alive = new Set();
  // Caixa recém-criada surge com um leve crescimento; abrir um fluxo não anima nada.
  const unseen = nodesWorkflow === wf.id ? wf.nodes.filter((n) => !nodeEls.has(n.id)) : [];
  if (unseen.length <= MAX_ANIMATED_NEW) for (const n of unseen) enteringUntil.set(n.id, performance.now() + ENTER_MS);
  nodesWorkflow = wf.id;
  const hiddenBy = hiddenNodes(); // etapas recolhidas (spec 041)
  for (const n of wf.nodes) {
    alive.add(n.id);
    const hidden = hiddenBy.has(n.id);
    const key = nodeKey(n, hidden);
    const current = nodeEls.get(n.id);
    if (current && current.key === key) {
      current.el.style.transform = `translate(${n.x}px, ${n.y}px)`;
      continue;
    }
    const el = buildNode(n, hidden);
    // A caixa nova costuma ser refeita logo em seguida, ao ser selecionada: a animação continua nela.
    if (enteringUntil.get(n.id) > performance.now()) el.classList.add('node-enter');
    else enteringUntil.delete(n.id);
    if (current) current.el.replaceWith(el);
    else els.nodes.append(el);
    nodeEls.set(n.id, { el, key });
  }
  for (const [id, { el }] of nodeEls) {
    if (!alive.has(id)) {
      el.remove();
      nodeEls.delete(id);
    }
  }
}

let nodesWorkflow = null;
const ENTER_MS = 200;
const enteringUntil = new Map();

/** Spec 041: o laço está ligado de um jeito que não roda; o aviso aparece antes de executar. */
function loopBadge(n) {
  const problem = loopProblems().get(n.id);
  if (!problem) return null;
  return h('span', { class: 'node-missing node-loop-problem', title: problem }, icon('alert', 11), 'laço');
}

/** Spec 040: a fonte desta caixa não está neste computador (vermelho) ou vem da amostra do fluxo (laranja). */
function missingBadge(n) {
  const s = sourceProblem(n.id);
  if (!s) return null;
  const sample = s.state === 'sample';
  return h('span', {
    class: ['node-missing', sample && 'sample'],
    title: sample ? `Lendo a amostra que veio no fluxo: ${s.label} não está neste computador.` : `${s.label} não está neste computador. Veja Dados → Faltam neste computador.`,
  }, icon(sample ? 'database' : 'alert', 11), sample ? 'amostra' : 'fonte ausente');
}

/** Comentários abertos na caixa (spec 048, RF-4812): o selo abre a conversa. Só num fluxo do espaço da equipe. */
function commentBadge(n) {
  const count = commentCount(n.id);
  if (!count) return null;
  return h('button', {
    type: 'button', class: 'node-comments', title: `${count} ${count === 1 ? 'comentário aberto' : 'comentários abertos'}: clique para ver a conversa`,
    'aria-label': `Comentários de ${n.label || n.id}`,
    onclick: (ev) => { ev.stopPropagation(); openComments(n.id); },
    onpointerdown: (ev) => ev.stopPropagation(),
  }, icon('chat', 11), String(count));
}

/** Dados novos (spec 049, RF-4935): o órgão publicou algo mais novo que a última leitura desta caixa. */
function newsBadge(n) {
  const news = n.type === 'io.public_data' ? newsOf(n.id) : null;
  if (!news?.novo) return null;
  return h('button', {
    type: 'button', class: 'node-news', title: `${news.texto} Execute para ler de novo.`,
    'aria-label': `Dados novos em ${n.label || n.id}`,
    onclick: (ev) => { ev.stopPropagation(); select(n.id); },
    onpointerdown: (ev) => ev.stopPropagation(),
  }, 'Dados novos');
}

/** Ponto discreto de recomendação de limpeza (spec 048, RF-4834): na caixa onde o problema surge; abre o Perfil. */
function cleaningBadge(n) {
  const count = cleaningCount(n.id);
  if (!count) return null;
  return h('button', {
    type: 'button', class: 'node-cleaning', title: `${count} ${count === 1 ? 'coisa para limpar' : 'coisas para limpar'} nos dados desta caixa: veja no Perfil`,
    'aria-label': `Recomendações de limpeza de ${n.label || n.id}`,
    onclick: (ev) => { ev.stopPropagation(); select(n.id); inspect(n.id); emit('show:profile'); },
    onpointerdown: (ev) => ev.stopPropagation(),
  }, icon('sparkles', 10));
}

/** Caixa Python aguardando aprovação neste computador (spec 065, RF-6511): o selo abre a janela Aprovar o código. */
function approvalBadge(n) {
  if (!isWaiting(n.id)) return null;
  return h('button', {
    type: 'button', class: 'node-approval', title: 'Este código chegou de outro lugar e não roda até você conferir e aprovar. Clique para revisar.',
    'aria-label': `Revisar e aprovar o código de ${n.label || n.id}`,
    onclick: (ev) => { ev.stopPropagation(); import('./python_approve.js').then((m) => m.openApproval(n.id)); },
    onpointerdown: (ev) => ev.stopPropagation(),
  }, icon('shield', 11), 'Aguardando aprovação');
}
