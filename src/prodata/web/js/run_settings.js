// Execução do fluxo… (spec 052, RF-5231..5234): limites de tempo e memória guardados em `workflow.execution`
// (e removidos quando voltam ao padrão), o modo de execução (spec 053, RF-5311) e o perfil (spec 054, RF-5431).

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { profileLabel, profileSection } from './perf_ui.js';
import { modeLabel, modeSection } from './run_mode_ui.js';
import { isWorkflowQueued } from './run_queue_ui.js';
import { isStopping, stopRun } from './run_stop.js';
import { emit, mutate, on, store } from './store.js';
import { openDialog, showMenu, toast, toastError } from './ui.js';

const DEFAULTS = { limit_seconds: 0, limit_memory_mb: 0, mode: 'auto', profile: 'balanced' };

const TIME_PRESETS = [
  { label: 'Sem limite', seconds: 0 },
  { label: '5 min', seconds: 300 },
  { label: '15 min', seconds: 900 },
  { label: '30 min', seconds: 1800 },
  { label: '2 h', seconds: 7200 },
];

const MEMORY_PRESETS = [
  { label: 'Padrão (½ da RAM)', mb: 0 },
  { label: '1 GB', mb: 1024 },
  { label: '2 GB', mb: 2048 },
  { label: '4 GB', mb: 4096 },
  { label: '8 GB', mb: 8192 },
];

export function currentExecution(wf = store.workflow) {
  return { ...DEFAULTS, ...(wf?.execution || {}) };
}

export function isCustomExecution(wf = store.workflow) {
  const e = currentExecution(wf);
  return e.limit_seconds > 0 || e.limit_memory_mb > 0 || e.mode !== 'auto' || e.profile !== 'balanced';
}

function fmtTime(seconds) {
  if (!seconds) return 'sem limite de tempo na tela';
  if (seconds < 60) return `tempo máximo de ${seconds} s`;
  if (seconds % 3600 === 0) return `tempo máximo de ${seconds / 3600} h`;
  if (seconds % 60 === 0) return `tempo máximo de ${seconds / 60} min`;
  return `tempo máximo de ${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}

function fmtMem(mb) {
  if (!mb) return 'memória padrão (½ da RAM)';
  if (mb >= 1024) {
    const gb = mb % 1024 === 0 ? String(mb / 1024) : (mb / 1024).toFixed(1).replace('.', ',');
    return `memória máxima de ${gb} GB por caixa`;
  }
  return `memória máxima de ${mb} MB por caixa`;
}

function summaryText(state) {
  return `${modeLabel(state.mode)} · ${profileLabel(state.profile)} · ${fmtTime(state.limit_seconds)} · ${fmtMem(state.limit_memory_mb)}`;
}

/** Abre o diálogo Execução do fluxo… (RF-5231). */
export function openRunSettings() {
  if (!store.workflow) return;
  const state = currentExecution();
  const timeInput = h('input', {
    id: 'runCfgTime', class: 'input', type: 'number', min: '0', max: '1440', step: '1',
    value: state.limit_seconds ? String(Math.ceil(state.limit_seconds / 60)) : '0',
    'aria-label': 'Tempo máximo em minutos',
  });
  const memInput = h('input', {
    id: 'runCfgMem', class: 'input', type: 'number', min: '0', max: '1048576', step: '256',
    value: String(state.limit_memory_mb || 0),
    'aria-label': 'Memória máxima por caixa em MB',
  });
  const timePresets = h('div', { class: 'run-cfg-presets' });
  const memPresets = h('div', { class: 'run-cfg-presets' });
  const summary = h('span', {});

  const draw = () => {
    timePresets.replaceChildren(...TIME_PRESETS.map((p) => h('button', {
      type: 'button', class: ['run-cfg-preset', state.limit_seconds === p.seconds && 'active'],
      onclick: () => { state.limit_seconds = p.seconds; timeInput.value = p.seconds ? String(Math.round(p.seconds / 60)) : '0'; draw(); },
    }, p.label)));
    memPresets.replaceChildren(...MEMORY_PRESETS.map((p) => h('button', {
      type: 'button', class: ['run-cfg-preset', state.limit_memory_mb === p.mb && 'active'],
      onclick: () => { state.limit_memory_mb = p.mb; memInput.value = String(p.mb); draw(); },
    }, p.label)));
    summary.textContent = summaryText(state);
  };

  timeInput.addEventListener('input', () => {
    const mins = Math.max(0, Math.min(1440, Math.round(Number(timeInput.value) || 0)));
    state.limit_seconds = mins * 60;
    draw();
  });
  memInput.addEventListener('input', () => {
    state.limit_memory_mb = Math.max(0, Math.min(1048576, Math.round(Number(memInput.value) || 0)));
    draw();
  });
  draw();

  let close = () => {};
  const mode = modeSection(state, { onChange: draw, close: () => close() });
  const profile = profileSection(state, draw);
  const body = h('div', { class: 'run-cfg-form' },
    mode,
    profile,
    h('div', { class: 'run-cfg-section' },
      h('h3', { class: 'run-cfg-heading' }, 'Limites de proteção'),
      h('div', { class: 'field' },
        h('label', { class: 'field-label', for: 'runCfgTime' }, 'Tempo máximo do fluxo'),
        timePresets,
        h('div', { class: 'run-cfg-row' }, timeInput, h('span', { class: 'run-cfg-unit' }, 'minutos (0 = padrão)')),
        h('p', { class: 'field-help' }, 'Na tela, o padrão é sem limite; em execuções agendadas, 2 horas. O limite no Avançado de uma caixa vale mais que este.')),
      h('div', { class: 'field' },
        h('label', { class: 'field-label', for: 'runCfgMem' }, 'Memória máxima por caixa'),
        memPresets,
        h('div', { class: 'run-cfg-row' }, memInput, h('span', { class: 'run-cfg-unit' }, 'MB (0 = padrão, ½ da RAM na isolada)')),
        h('p', { class: 'field-help' }, 'Na caixa isolada o teto é exato; no processo principal a caixa para no próximo ponto seguro quando passa do limite.'))),
    h('div', { class: 'run-cfg-summary' }, icon('gauge', 15), h('div', {}, h('strong', {}, 'Neste fluxo: '), summary)));

  const save = (next) => {
    const custom = next.limit_seconds > 0 || next.limit_memory_mb > 0 || next.mode !== 'auto' || next.profile !== 'balanced';
    mutate((wf) => {
      if (custom) wf.execution = { ...next };
      else delete wf.execution;
    });
    toast(custom ? 'Configurações de execução aplicadas' : 'Execução restaurada para o padrão', {
      kind: 'success', detail: summaryText(next),
    });
  };

  ({ close } = openDialog({
    title: 'Execução do fluxo',
    size: 'md',
    body,
    actions: [
      button({ label: 'Restaurar padrão', variant: 'ghost', onClick: () => {
        Object.assign(state, DEFAULTS); timeInput.value = '0'; memInput.value = '0';
        mode.redraw(); profile.redraw(); draw();
      } }),
      button({ label: 'Cancelar', variant: 'ghost', onClick: () => close() }),
      button({ icon: 'check', label: 'Aplicar', variant: 'primary', onClick: () => { save(state); close(); } }),
    ],
  }));
}

/** Há caixas já concluídas antes de uma falha ou parada (RF-5242): vale oferecer Continuar de onde parou. */
export function canResume(ex = store.execution) {
  const results = Object.values(ex?.node_results || {});
  const hadOk = results.some((r) => r.status === 'executed' || r.status === 'cached');
  const hadStop = results.some((r) => r.status === 'error' || r.extra?.stopped);
  return hadOk && hadStop;
}

async function clearFlowCache() {
  if (!store.workflow) return;
  try {
    await api.clearCache(store.workflow.id);
    toast('Cache deste fluxo limpo', { kind: 'success', detail: 'A próxima execução recalcula todas as caixas.' });
  } catch (err) {
    toastError(err, 'Não foi possível limpar o cache');
  }
}

/** Botão Executar do topo com menu (Continuar de onde parou, Executar, Limpar cache, Execução do fluxo…). */
export function runButton(onRun) {
  const main = button({
    icon: 'play', label: 'Executar', variant: 'primary', title: 'Executar fluxo (Ctrl+Enter)',
    onClick: () => (store.running ? stopRun() : onRun()),
  });
  main.classList.add('run-main');
  const dot = h('span', { class: 'run-custom-dot', 'aria-hidden': 'true' });
  const arrow = button({
    icon: 'chevron-down', variant: 'primary', title: 'Opções de execução do fluxo',
    'aria-label': 'Opções de execução', 'aria-haspopup': 'menu',
    onClick: (e) => {
      const r = e.currentTarget.getBoundingClientRect();
      const resumeItems = canResume() ? [
        { label: 'Continuar de onde parou', icon: 'play', disabled: store.running, onSelect: () => emit('run:resume') },
        { note: 'Reaproveita as caixas já concluídas e roda só a partir da falha ou parada.' },
        'separator',
      ] : [];
      showMenu(Math.max(8, r.right - 260), r.bottom + 4, [
        ...resumeItems,
        { label: 'Executar o fluxo', icon: 'play', shortcut: 'Ctrl+Enter', disabled: store.running, onSelect: () => onRun() },
        { label: 'Limpar o cache deste fluxo', icon: 'trash', disabled: store.running || !store.workflow, onSelect: clearFlowCache },
        'separator',
        { label: 'Execução do fluxo…', icon: 'gauge', disabled: !store.workflow, onSelect: () => openRunSettings() },
        { note: isCustomExecution() ? summaryText(currentExecution()) : 'Modo automático e limites de tempo e memória deste fluxo.' },
      ]);
    },
  });
  arrow.classList.add('run-arrow');
  arrow.append(dot);
  const wrap = h('div', { class: 'run-split' }, main, arrow);
  const draw = () => {
    const queued = store.running && isWorkflowQueued();
    const stopping = store.running && isStopping();
    wrap.classList.toggle('is-running', Boolean(store.running));
    wrap.classList.toggle('has-custom', isCustomExecution());
    main.disabled = stopping; // enquanto executa vira Parar; na fila vira Sair da fila (RF-5201)
    main.classList.toggle('stop', store.running);
    main.classList.toggle('queued', queued);
    const label = !store.running ? 'Executar'
      : queued ? (stopping ? 'Saindo…' : 'Sair da fila')
        : (stopping ? 'Parando…' : 'Parar');
    main.title = !store.running ? 'Executar fluxo (Ctrl+Enter)'
      : queued ? 'Tirar este fluxo da fila de execução' : 'Parar a execução';
    main.replaceChildren(icon(store.running ? 'x' : 'play', 16), h('span', {}, label));
  };
  on('running', draw);
  on('workflow:loaded', draw);
  on('workflow:changed', draw);
  draw();
  return wrap;
}
