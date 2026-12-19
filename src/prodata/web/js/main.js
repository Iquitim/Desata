// Ponto de entrada: carrega catálogo e fluxo, liga os módulos e os atalhos globais.

import { refreshConnected } from './fabric_ui.js';
import { duplicateNode, removeContainer, removeEdge, removeNodes } from './actions.js';
import { api } from './api.js';
import { addContainerAtCenter, canvasTool, currentZoom, fitView, heldBy, initCanvas, NODE_W, pointerWorld, render as renderCanvas, revealNode, setCanvasTool, showProgress, zoomBy } from './canvas.js';
import { copySelection, cutSelection, paste } from './clipboard.js';
import { handleDashboardKey, initDashboard, render as renderDashboard } from './dashboard.js';
import { askExports } from './exports_ask.js';
import { refreshApis } from './apis.js';
import { refreshConnections, refreshQueries } from './connections.js';
import { refreshConstants } from './constants.js';
import { refreshOrganization } from './organization.js';
import { refreshFolderSources } from './folder_sources.js';
import { refreshPdfSources } from './pdf_sources.js';
import { openFlowConstants } from './constants_ui.js';
import { renderSourcesPanel } from './data_panel.js';
import { initDataView, openInData, showDataView } from './data_view.js';
import { enableFileDropOnCanvas, refreshDatasets } from './datasets.js';
import { initFolderDrop } from './folder_drop.js';
import { basename, chooseOpenFile, dirname } from './desktop.js';
import {
  activeIndex, anyDirty, dirtyTabs, findTab, openTab, persistTabs, removeTab, savedTabs, setTabExecution, switchTab, tabCount, tabInfo,
} from './tabs.js';
import { $, button, debounce, fmt, h, isTyping, persist, storage } from './dom.js';
import { icon } from './icons.js';
import { initInsights } from './insights.js';
import { initInspector } from './inspector.js';
import { initCommandPalette, togglePalette } from './command_palette.js';
import { initManual, manualEntries, toggleManual } from './manual.js';
import { initSelectPicker } from './select_picker.js';
import { commandList, slowestNote, topMenus } from './top_menus.js';
import { runButton } from './run_settings.js';
import {
  beginRun, endRun, isWorkflowQueued, isWorkflowRunning, statusRunText, tabRunBadge, updateRunProgress,
} from './run_queue_ui.js';
import { RECENT_FILES, rememberRecent, saveAs, saveButton, saveFlow as save } from './save_flow.js';
import { enterFocus, inFocus, initLayout, leaveFocus, panelControls } from './layout.js';
import { renderPalette } from './palette.js';
import { initResults, inTableFocus, showLog, toggleTableFocus } from './results.js';
import { handleSqlKey, initSqlView, renderSqlView } from './sql_view.js';
import { blockedByTrust, initTrustBanner, refreshTrust, resetTrustBanner } from './trust_banner.js';
import {
  canRedo, canUndo, emit, inspect, mutate, on, redo, select, selectedIds, selectMany, setExecution, store, undo,
} from './store.js';
import { confirmDialog, openDialog, toast, toastError } from './ui.js';
import { brand } from './brand.js';
import { showRunNotice } from './run_notice.js';
import { offerRemoveSchedules, watchScheduleFailures } from './schedules_list.js';
import { startPills } from './segmented_pill.js';
import { libraryTabs, moveButton, refreshTeam } from './team_spaces.js';
import { initCleaning } from './cleaning_ui.js';
import { initPublicNews } from './public_news.js';
import { askMemory } from './memory_ask.js';
import { initCnpj } from './cnpj_ui.js';
import { initTeamComments } from './team_comments.js';
import { ensureSecrets } from './team_definitions.js';
import { initTeamEditing, openSpaceFlow } from './team_editing.js';
import { dropSessionCopies } from './recovery.js';
import { startSession } from './session_start.js';
import { flipToolbarButton } from './canvas_flip.js';
import { flipAll, flipOn } from './perf_state.js';
import { mountStatusSummary } from './perf_status.js';
import { flushWritten } from './python_state.js';

const LAST_WORKFLOW = 'prodata.lastWorkflow'; // versões anteriores (antes das abas)

// ------------------------------------------------------------------ execução

/**
 * Exportações em "Perguntar ao executar" com arquivo existente (spec 017): pergunta e devolve o fluxo a
 * executar (com a escolha só desta execução, ou gravada nas caixas), ou null se o usuário cancelar.
 */
async function resolveExports(targetNodeId) {
  const pending = await api.pendingExports(store.workflow, targetNodeId);
  if (!pending.length) return store.workflow;
  const answer = await askExports(pending);
  if (!answer) return null;
  if (answer.remember) {
    mutate((wf) => {
      for (const n of wf.nodes) if (answer.choices[n.id]) n.config.if_exists = answer.choices[n.id];
    });
    return store.workflow;
  }
  const once = structuredClone(store.workflow);
  for (const n of once.nodes) if (answer.choices[n.id]) n.config.if_exists = answer.choices[n.id];
  return once;
}

/**
 * Executa o fluxo. `auto`: execução que o usuário não pediu (abrir o programa ou um fluxo, trocar de aba):
 * exportações que precisariam perguntar ficam esperando o próximo "Executar".
 */
async function run(targetNodeId = null, { auto = false, memoryOk = [], resume = false, mode = null } = {}) {
  if (!store.workflow || isWorkflowRunning(store.workflow.id)) return;
  if (await blockedByTrust({ auto })) return; // fluxo de fora, ainda não confirmado: nada executa (spec 028)
  let workflow = store.workflow;
  if (!auto) {
    try { workflow = await resolveExports(targetNodeId); } catch (err) { toastError(err, 'Não foi possível verificar os arquivos de saída'); return; }
    if (!workflow) return;
    if (store.space && !(await ensureSecrets(store.space.id, workflow))) return;
  }
  const wfId = workflow.id;
  const wfName = workflow.name;
  const spaceId = store.space?.id || null;
  const entry = beginRun(wfId, wfName);
  if (store.workflow?.id === wfId) showProgress({ order: [], done: {}, running: null });
  const stop = watchProgress(wfId);
  let report = null;
  try {
    await flushWritten(); // o código Python escrito agora chega antes da conferência (spec 065)
    report = await api.execute(workflow, targetNodeId, auto, spaceId, memoryOk, resume, mode);
    const onActive = store.workflow?.id === wfId;
    if (onActive) setExecution(report, Object.keys(report.node_results));
    else setTabExecution(wfId, report);
    const errors = Object.values(report.node_results).filter((r) => r.status === 'error').length;
    const notice = !auto && showRunNotice(report, wfName, { onLog: showLog, onResume: () => run(null, { resume: true }) });
    if (errors && onActive) {
      if (!notice) toast(`${errors} caixa(s) com erro`, { kind: 'error', detail: 'Veja os detalhes na caixa ou no Log.' });
      showLog();
    }
    const focus = onActive && (targetNodeId || store.inspect.nodeId || store.selection.nodeId);
    if (focus) inspect(focus, store.inspect.nodeId === focus ? store.inspect.anchor : null);
  } catch (err) {
    if (entry.leftQueue || /saiu da fila/i.test(err.message || '')) toast('Saiu da fila', { kind: 'info', detail: wfName });
    else toastError(err, 'Falha ao executar o fluxo');
  } finally {
    stop();
    if (store.workflow?.id === wfId) showProgress(null);
    endRun(wfId);
  }
  // Pergunta de memória (spec 049, 053): Continuar assim mesmo ou Usar o modo grande volume, só na próxima execução
  const answer = !auto && report && store.workflow?.id === wfId ? await askMemory(report) : null;
  if (answer?.mode) await run(targetNodeId, { mode: answer.mode, memoryOk });
  else if (answer?.allowed.length) await run(targetNodeId, { memoryOk: answer.allowed, mode });
}

/** Consulta o andamento enquanto o fluxo executa (spec 018, 052) e acende a caixa da vez. */
function watchProgress(workflowId) {
  let alive = true;
  const tick = async () => {
    if (!alive) return;
    try {
      const p = await api.progress(workflowId);
      if (alive && p.active) {
        updateRunProgress(workflowId, p);
        if (store.workflow?.id === workflowId) showProgress(p.queue ? null : p);
      }
    } catch { /* o resultado final chega pela própria execução */ }
    if (alive) setTimeout(tick, 250);
  };
  setTimeout(tick, 120);
  return () => { alive = false; };
}

/** Ponto de cache (spec 012): descarta o resultado guardado e executa de novo, relendo as entradas. */
async function refreshCache(nodeId) {
  try {
    await api.refreshCache(store.workflow.id, nodeId);
    await run();
  } catch (err) {
    toastError(err, 'Não foi possível atualizar o cache');
  }
}

// ------------------------------------------------------------------ arquivos de fluxo e abas (specs 009 e 010)

/** Fluxo com alterações: Salvar / Não salvar / Cancelar. Devolve 'save' | 'discard' | 'cancel'. */
function askSave(name, { many = 0 } = {}) {
  return new Promise((resolve) => {
    // Responde no clique (não depende do evento "close"); fechar pelo X ou Esc conta como Cancelar.
    const choose = (value) => { resolve(value); close(); };
    const { close } = openDialog({
      title: 'Alterações não salvas',
      size: 'sm',
      body: h('p', { class: 'dialog-text' }, many > 1
        ? `${many} fluxos têm alterações não salvas. O que deseja fazer?`
        : `"${name}" tem alterações não salvas. Deseja salvar antes de fechar?`),
      actions: [
        button({ label: 'Cancelar', onClick: () => choose('cancel') }),
        button({ label: many > 1 ? 'Fechar sem salvar' : 'Não salvar', variant: 'danger', onClick: () => choose('discard') }),
        button({ label: many > 1 ? 'Salvar tudo' : 'Salvar', icon: 'save', variant: 'primary', onClick: () => choose('save') }),
      ],
      onClose: () => resolve('cancel'),
    });
  });
}

/** Abre o fluxo numa aba (ou ativa a aba onde ele já está). */
async function open(workflow, { saved = true, autorun = true, filePath = null, space = null, intro = true } = {}) {
  const existing = saved ? findTab(workflow.id, filePath, space?.id) : -1;
  if (existing >= 0) {
    switchTab(existing);
    return;
  }
  // Completa configs antigas/parciais com os padrões atuais de cada ferramenta.
  for (const n of workflow.nodes) {
    n.config = { ...structuredClone(store.tools[n.type]?.default_config || {}), ...n.config };
  }
  openTab(workflow, { saved, filePath, space, intro });
  if (saved && filePath) rememberRecent(filePath, workflow.name);
  if (autorun && workflow.nodes.length) await run(null, { auto: true });
}

async function openFile(path = null) {
  const chosen = path || await chooseOpenFile(dirname(store.filePath || storage(RECENT_FILES, [])[0]?.path));
  if (!chosen) return;
  try {
    const res = await api.openWorkflowFile(chosen);
    await open(res.workflow, { filePath: res.path });
  } catch (err) {
    toastError(err, 'Não foi possível abrir o arquivo');
  }
}

const emptyWorkflow = () => ({
  id: `fluxo_${Date.now().toString(36)}`, name: 'Novo fluxo', description: '', containers: [], nodes: [], edges: [],
});

document.addEventListener('prodata:novo-fluxo', () => newWorkflow()); // o Novo fluxo da janela do exemplo (spec 074)
function newWorkflow() {
  open(emptyWorkflow(), { saved: false, autorun: false });
}

/** Fecha a aba perguntando o que fazer com as alterações (RF-1012). */
async function closeTab(i) {
  const info = tabInfo(i);
  if (isWorkflowRunning(info.id)) {
    toast('Aguarde a execução terminar ou clique em Parar', { kind: 'info' });
    return false;
  }
  if (info.dirty) {
    switchTab(i);
    const answer = await askSave(info.name);
    if (answer === 'cancel') return false;
    if (answer === 'save' && !(await save())) return false;
  }
  if (tabCount() > 1) removeTab(i);
  else openTab(emptyWorkflow(), { saved: false }); // a última aba vira um fluxo novo
  // A aba fechada não deve voltar ao reabrir: a lista salva acompanha as abas que restaram.
  persistTabs();
  return true;
}

/** Fechar a janela do desktop com alterações (RF-1013): chamado pelo Python. */
window.prodataConfirmClose = async () => {
  const dirty = dirtyTabs();
  if (!dirty.length) { window.pywebview?.api?.close_app(); return true; } // true: vai fechar (spec 075)
  const answer = await askSave(tabInfo(dirty[0]).name, { many: dirty.length });
  if (answer === 'cancel') return false;
  if (answer === 'discard') await dropSessionCopies(); // fechar sem salvar é de propósito (spec 055)
  if (answer === 'save') {
    for (const i of dirty) {
      switchTab(i);
      if (!(await save())) return false; // falhou: mantém o programa aberto para o usuário resolver
    }
  }
  window.pywebview?.api?.close_app(); return true;
};

/** O desktop precisa saber se há algo não salvo antes de fechar a janela. */
function reportDirty() {
  try { window.pywebview?.api?.set_dirty(anyDirty()); } catch { /* ponte ainda não pronta */ }
}

function buildTabs() {
  const bar = $('#wfTabs');
  const draw = () => {
    bar.replaceChildren(
      ...Array.from({ length: tabCount() }, (_, i) => {
        const info = tabInfo(i);
        const badge = tabRunBadge(info.id);
        return h('div', {
          class: ['wf-tab', i === activeIndex() && 'active', info.dirty && 'dirty'], role: 'tab',
          'aria-selected': String(i === activeIndex()), title: info.filePath || (info.space ? `${info.name} · espaço ${info.space.nome}` : `${info.name} · biblioteca do ${brand.nome}`),
          onclick: () => {
            switchTab(i);
            showProgress(store.progress && !store.progress.queue ? store.progress : null);
            if (!store.execution && !store.running && store.workflow.nodes.length) run(null, { auto: true });
          },
          onauxclick: (e) => { if (e.button === 1) closeTab(i); },
        },
        icon(info.filePath ? 'file' : info.space ? 'folder' : 'workflow', 13),
        h('span', { class: 'wf-tab-name' }, info.name),
        badge ? h('span', { class: ['wf-tab-badge', badge.kind], title: badge.title }, badge.label) : null,
        h('span', { class: 'wf-tab-dot', title: 'Alterações não salvas' }),
        h('button', {
          type: 'button', class: 'wf-tab-close', title: 'Fechar aba', 'aria-label': `Fechar ${info.name}`,
          onclick: (e) => { e.stopPropagation(); closeTab(i); },
        }, icon('x', 12)));
      }),
      button({ icon: 'plus', title: 'Novo fluxo em outra aba', size: 'sm', variant: 'ghost', class: 'btn btn-ghost btn-sm btn-icon wf-tab-new', onClick: newWorkflow }));
    reportDirty();
  };
  on('tabs', draw);
  on('dirty', draw);
  on('running', draw);
  on('workflow:changed', draw);
  window.addEventListener('pywebviewready', reportDirty);
}

async function openDialogList() {
  let items;
  try {
    [items] = await Promise.all([api.workflows(), refreshTeam()]);
  } catch (err) {
    toastError(err, 'Não foi possível listar os fluxos');
    return;
  }
  const list = h('div', { class: 'wf-list' });
  const draw = () => list.replaceChildren(...(items.length ? items.map((w) => h('div', { class: ['wf-item', w.id === store.workflow?.id && 'current'] },
    h('button', {
      type: 'button', class: 'wf-main',
      onclick: async () => {
        dlg.close();
        try { await open(await api.workflow(w.id)); } catch (err) { toastError(err, 'Não foi possível abrir'); }
      },
    }, icon('workflow', 16), h('span', { class: 'grow' }, h('strong', {}, w.name), h('small', { class: 'muted' }, ` · ${w.node_count === 1 ? '1 caixa' : `${w.node_count} caixas`} · ${fmt.date(w.modified_at)}`),
      w.description ? h('span', { class: 'wf-desc' }, w.description) : null)),
    moveButton(w, () => { items = items.filter((x) => x.id !== w.id); draw(); }),
    button({
      icon: 'trash', title: 'Excluir fluxo', size: 'sm', variant: 'ghost',
      onClick: async () => {
        if (!(await confirmDialog({ title: 'Excluir fluxo', message: `Excluir "${w.name}"?`, confirm: 'Excluir', danger: true }))) return;
        try {
          await api.deleteWorkflow(w.id);
          items = items.filter((x) => x.id !== w.id);
          draw();
          await offerRemoveSchedules(w.id, w.name);
        } catch (err) { toastError(err, 'Não foi possível excluir'); }
      },
    }))) : [h('p', { class: 'muted' }, 'Nenhum fluxo salvo.')]));
  draw();
  const recents = storage(RECENT_FILES, []);
  const recentList = recents.length ? h('div', { class: 'stack-xs' },
    h('div', { class: 'panel-subtitle' }, 'Arquivos recentes (fora da biblioteca)'),
    h('div', { class: 'wf-list' }, recents.map((r) => h('div', { class: ['wf-item', r.path === store.filePath && 'current'] },
      h('button', { type: 'button', class: 'wf-main', title: r.path, onclick: () => { dlg.close(); openFile(r.path); } },
        icon('file', 16), h('span', { class: 'grow' }, h('strong', {}, r.name || basename(r.path)),
          h('span', { class: 'wf-desc mono' }, r.path))),
      button({
        icon: 'x', title: 'Remover da lista (não apaga o arquivo)', size: 'sm', variant: 'ghost',
        onClick: (e) => { persist(RECENT_FILES, storage(RECENT_FILES, []).filter((x) => x.path !== r.path)); e.currentTarget.closest('.wf-item').remove(); },
      }))))) : null;
  const dlg = openDialog({
    title: 'Abrir fluxo',
    body: h('div', { class: 'stack-sm' }, h('p', { class: 'muted small' }, 'O fluxo abre numa nova aba.'),
      libraryTabs(h('div', { class: 'stack-sm' }, h('div', { class: 'panel-subtitle' }, `Biblioteca do ${brand.nome}`), list, recentList), {
        onOpen: async (space, f) => {
          dlg.close();
          try { await openSpaceFlow(space, f.id, open); } catch (err) { toastError(err, 'Não foi possível abrir'); }
        },
        onCopied: (copy) => { items = [{ ...copy, node_count: copy.nodes.length, modified_at: new Date().toISOString() }, ...items]; draw(); },
      })),
    actions: [
      button({ label: 'Abrir arquivo…', icon: 'folder', onClick: () => { dlg.close(); openFile(); } }),
      button({ label: 'Fluxo de demonstração', icon: 'refresh', onClick: async () => {
        dlg.close();
        await open(await api.demoWorkflow(), { saved: false });
      } }),
      button({ label: 'Novo fluxo', icon: 'file-plus', variant: 'primary', onClick: () => { dlg.close(); newWorkflow(); } }),
    ],
  });
}

const SHORTCUTS = [
  ['Ctrl + Enter', 'Executar o fluxo'], ['Ctrl + Shift + Enter', 'Executar até a caixa selecionada'],
  ['Ctrl + S', 'Salvar'], ['Ctrl + Shift + S', 'Salvar como (escolher pasta)'], ['Ctrl + O', 'Abrir fluxo'],
  ['Ctrl + Z / Ctrl + Shift + Z', 'Desfazer / refazer'],
  ['Ctrl + C / Ctrl + X / Ctrl + V', 'Copiar / recortar / colar caixa ou etapa'],
  ['Ctrl + D', 'Duplicar caixa'], ['Delete', 'Excluir caixa, ligação ou etapa selecionada'], ['G', 'Nova etapa'], ['Ctrl + K', 'Buscar ferramenta, ação, caixa, fonte ou capítulo'], ['F1', 'Abrir e fechar o Manual'], ['F', 'Ajustar à tela'], ['F11 / Esc', 'Modo foco: só o fluxo na tela / voltar os painéis'],
  ['Shift + clique / Ctrl + clique', 'Adicionar ou tirar caixa da seleção'],
  ['Shift + arrastar no vazio', 'Selecionar várias caixas com um retângulo'], ['Ctrl + A', 'Selecionar todas'],
  ['H / V', 'Arrastar no vazio: navegar / selecionar'],
  ['Shift + F11', 'Tabela de resultados em tela cheia'],
  ['+ / −', 'Zoom'], ['Duplo clique no canvas', 'Adicionar ferramenta'],
  ['Esc', 'Limpar seleção'],
];

function shortcutsDialog() {
  openDialog({
    title: 'Atalhos de teclado',
    size: 'sm',
    body: h('dl', { class: 'shortcuts' }, SHORTCUTS.map(([k, v]) => h('div', {}, h('dt', {}, k.split(' / ').map((part, i) => [i ? ' / ' : '',
      part.split(' + ').map((key, j) => [j ? '+' : '', h('kbd', {}, key)])])), h('dd', {}, v)))),
  });
}

// ------------------------------------------------------------------ chrome

function applyTheme(theme) {
  if (theme) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}

function resolvedTheme() {
  return document.documentElement.dataset.theme
    || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}

function setView(view, { sqlNode = null } = {}) {
  store.view = view;
  document.body.dataset.view = view;
  for (const b of document.querySelectorAll('#viewSwitch .segment')) b.setAttribute('aria-selected', String(b.dataset.view === view));
  if (view === 'dashboard') renderDashboard();
  else if (view === 'sql') renderSqlView(sqlNode);
  else if (view === 'data') showDataView();
  else renderCanvas();
}

function buildTopbar() {
  const name = $('#wfName');
  name.addEventListener('input', () => mutate((wf) => { wf.name = name.value; }, { key: 'wf:name' }));
  on('workflow:loaded', () => { name.value = store.workflow.name; });
  const showFile = () => {
    const space = store.space;
    name.title = store.filePath ? `Arquivo: ${store.filePath}` : space ? `Espaço da equipe: ${space.nome}` : `Biblioteca do ${brand.nome}`;
    $('#fileBadge').hidden = !store.filePath && !space;
    $('#fileBadge').textContent = store.filePath ? basename(store.filePath) : space ? `Espaço · ${space.nome}` : '';
    $('#fileBadge').title = store.filePath || (space ? `Este fluxo está no espaço da equipe "${space.nome}"` : '');
  };
  on('workflow:loaded', showFile);
  on('file', showFile);
  on('workflow:changed', () => { if (document.activeElement !== name) name.value = store.workflow.name; });
  on('dirty', (dirty) => { $('#dirtyBadge').hidden = !dirty; });

  $('#viewSwitch').addEventListener('click', (e) => {
    const b = e.target.closest('.segment');
    if (b) setView(b.dataset.view);
  });

  const themeBtn = button({ icon: resolvedTheme() === 'dark' ? 'sun' : 'moon', title: 'Alternar tema claro e escuro', variant: 'ghost', onClick: () => toggleTheme() });
  function toggleTheme() {
    const next = resolvedTheme() === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    persist('prodata.theme', next);
    themeBtn.replaceChildren(icon(next === 'dark' ? 'sun' : 'moon', 16));
    if (store.view === 'dashboard') renderDashboard();
  }
  const actions = {
    newWorkflow, openLibrary: openDialogList, openFile, save, saveAs, setView, inFocus, toggleFocus, toggleTheme,
    run: () => run(),
    shortcuts: shortcutsDialog,
    manual: toggleManual,
    newStage: () => { setView('designer'); addContainerAtCenter(); },
    focusFromAnywhere: () => { setView('designer'); if (!inFocus()) toggleFocus(); },
  };
  initCommandPalette({ setView, commands: () => commandList(actions), manualEntries });
  initManual({ setView, openExample: async (workflow) => { setView('designer'); await open(workflow, { saved: false }); } });
  const helpBtn = button({ label: '?', title: 'Manual (F1)', variant: 'ghost', onClick: toggleManual });
  helpBtn.classList.add('top-help');
  $('#topActions').replaceChildren(...topMenus(actions), themeBtn, helpBtn, saveButton(), runButton(() => run()));
  on('run:resume', () => run(null, { resume: true }));
}

function buildStatusbar() {
  const left = h('div', { class: 'status-left' });
  const zoom = h('span', {});
  const right = h('div', { class: 'status-right' }, zoom, h('span', {}, `v${store.catalog.version}`));
  $('#statusbar').replaceChildren(left, right);
  mountStatusSummary(right); // o resumo do desempenho (spec 061, RF-6141)
  const draw = () => {
    const ex = store.execution;
    const results = Object.values(ex?.node_results || {});
    const errors = results.filter((r) => r.status === 'error').length;
    const stale = store.pending.size > 0 && ex && !store.running;
    const skipped = ex ? heldBy().size : 0;
    const queued = store.running && isWorkflowQueued();
    const runText = store.running ? statusRunText(store.progress) : null;
    left.replaceChildren(...[
      h('span', { class: ['status-dot', queued ? 'queued' : store.running ? 'busy' : errors ? 'error' : ex ? 'ok' : ''] }),
      store.running ? (store.progress?.cancelling && store.progress?.detail ? h('span', { class: 'status-stop-msg' }, runText) : runText)
        : ex ? `${results.length === 1 ? '1 caixa' : `${results.length} caixas`} · ${fmt.ms(ex.total_elapsed_ms)}${errors ? ` · ${errors} com erro` : ''}` : 'Pronto',
      stale ? h('span', { class: 'muted' }, `· ${store.pending.size} alterado(s) desde a execução`) : null,
      skipped && !store.running ? h('span', { class: 'status-held', title: 'Caixas antes de um ponto de cache: não precisaram executar' },
        `· ${skipped} pulada(s) pelo cache`) : null, slowestNote((id) => { select(id); revealNode(id); }),
    ].filter(Boolean));
  };
  on('running', draw);
  on('execution', draw); on('timing', draw);
  on('workflow:changed', draw);
  on('workflow:loaded', draw);
  on('zoom', (z) => { zoom.textContent = `${Math.round(z * 100)}%`; });
  zoom.textContent = `${Math.round(currentZoom() * 100)}%`;
  draw();
}

function buildCanvasToolbar() {
  const undoBtn = button({ icon: 'undo', title: 'Desfazer (Ctrl+Z)', variant: 'ghost', onClick: undo });
  const redoBtn = button({ icon: 'redo', title: 'Refazer (Ctrl+Shift+Z)', variant: 'ghost', onClick: redo });
  const sync = () => { undoBtn.disabled = !canUndo(); redoBtn.disabled = !canRedo(); };
  on('workflow:changed', sync);
  on('workflow:loaded', sync);
  sync();
  const zoomButton = h('button', {
    type: 'button', class: 'btn btn-ghost btn-sm canvas-zoom', title: 'Voltar a 100%', onclick: () => zoomBy(1 / currentZoom()),
  }, `${Math.round(currentZoom() * 100)}%`);
  on('zoom', (z) => { zoomButton.textContent = `${Math.round(z * 100)}%`; });
  const focusButton = h('button', { type: 'button', class: 'btn btn-ghost canvas-focus', onclick: toggleFocus });
  const drawFocus = () => {
    const active = inFocus();
    focusButton.title = active ? 'Voltar os painéis (F11 ou Esc)' : 'Esconder os painéis e deixar só o fluxo (F11)';
    focusButton.setAttribute('aria-pressed', String(active));
    focusButton.replaceChildren(icon(active ? 'minimize' : 'maximize', 16), h('span', {}, active ? 'Sair do foco' : 'Foco'), h('kbd', {}, 'F11'));
  };
  on('focus', (active) => { placeCanvasToolbar(active); drawFocus(); showFocusHint(active); });
  drawFocus();
  const toolButton = (name, iconName, title) => {
    const el = button({ icon: iconName, title, variant: 'ghost', onClick: () => setCanvasTool(name) });
    const draw = () => el.setAttribute('aria-pressed', String(canvasTool() === name));
    on('canvas:tool', draw);
    draw();
    return el;
  };
  $('#canvasToolbar').replaceChildren(
    h('div', { class: 'canvas-tools', role: 'group', 'aria-label': 'O que o arraste faz' },
      toolButton('pan', 'hand', 'Navegar: arrastar anda pela tela (H)'),
      toolButton('select', 'pointer', 'Selecionar: arrastar marca várias caixas (V)'), flipToolbarButton()),
    h('div', { class: 'divider-v' }),
    undoBtn, redoBtn, h('div', { class: 'divider-v' }),
    button({ icon: 'zoom-out', title: 'Diminuir zoom (−)', variant: 'ghost', onClick: () => zoomBy(1 / 1.2) }),
    button({ icon: 'zoom-in', title: 'Aumentar zoom (+)', variant: 'ghost', onClick: () => zoomBy(1.2) }),
    button({ icon: 'fit', title: 'Ajustar à tela (F)', variant: 'ghost', onClick: fitView }),
    h('div', { class: 'divider-v' }),
    button({ icon: 'group', label: 'Etapa', title: 'Nova etapa (G)', variant: 'ghost', onClick: addContainerAtCenter }),
    button({
      icon: 'hash', label: 'Constantes', title: 'Constantes do fluxo: valores com nome, como o mês de referência', variant: 'ghost',
      onClick: () => openFlowConstants({ openData: (key) => { if (key) openInData(key); setView('data'); } }),
    }),
    h('div', { class: 'canvas-toolbar-end' }, zoomButton, focusButton),
  );
}

/** A barra flutua sobre o canvas; no modo foco fica fixa acima dele, sem cobrir nenhuma caixa (RF-2903). */
function placeCanvasToolbar(docked) {
  const bar = $('#canvasToolbar');
  document.body.classList.toggle('focus-mode', docked);
  bar.classList.toggle('floating', !docked);
  bar.classList.toggle('docked', docked);
  if (docked) $('.center').prepend(bar);
  else $('#canvas').append(bar);
}

/** Modo foco (spec 029, RF-2901): só o canvas, com o fluxo inteiro à vista. */
function toggleFocus() {
  if (leaveFocus()) return;
  enterFocus();
  requestAnimationFrame(() => fitView());
}

function showFocusHint(active) {
  $('#canvas').querySelector('.focus-hint')?.remove();
  if (!active) return;
  const hint = h('div', { class: 'focus-hint', role: 'status' }, h('b', {}, 'Modo foco'), ' · ', h('kbd', {}, 'F11'), ' ou ', h('kbd', {}, 'Esc'), ' volta os painéis');
  $('#canvas').append(hint);
  setTimeout(() => hint.classList.add('leaving'), 4000);
  setTimeout(() => hint.remove(), 4400);
}

/** Painel esquerdo: Ferramentas, Dados e Configurar (abre sozinho ao selecionar um nó). */
function buildLeftPanel() {
  const panes = {
    tools: h('div', { class: 'panel-pane', role: 'tabpanel' }),
    data: h('div', { class: 'panel-pane', role: 'tabpanel', hidden: true }),
    config: h('div', { class: 'panel-pane', role: 'tabpanel', hidden: true }),
  };
  const show = (id) => {
    for (const t of tabs.querySelectorAll('.tab')) t.setAttribute('aria-selected', String(t.dataset.tab === id));
    for (const [key, pane] of Object.entries(panes)) pane.hidden = key !== id;
  };
  const tabs = h('div', { class: 'tabs full', role: 'tablist' },
    [['tools', 'Ferramentas'], ['data', 'Fontes'], ['config', 'Configurar']].map(([id, label]) => h('button', {
      type: 'button', role: 'tab', class: 'tab', dataset: { tab: id }, 'aria-selected': String(id === 'tools'),
      onclick: () => show(id),
    }, label)));
  tabs.append(panelControls('explorer'));
  $('#leftPanel').replaceChildren(tabs, ...Object.values(panes));
  initSelectPicker($('#leftPanel'));
  renderPalette(panes.tools);
  renderSourcesPanel(panes.data, { openInData: (key) => { if (key) openInData(key); setView('data'); } });
  initInspector(panes.config, { runTo: (id) => run(id), run: () => run(), refreshCache });
  on('selection', () => { if (store.selection.nodeId || store.selection.containerId || selectedIds().length > 1) show('config'); });
}

/** Alças de redimensionamento persistidas em CSS custom properties. */
function setupResizers() {
  const rootStyle = document.documentElement.style;
  const sizes = storage('prodata.layout.v2', { left: 300, right: 460, dock: 280 });
  // Cada tamanho vale para a janela em que foi escolhido (vw × vh; o padrão foi pensado para 1600 × 900).
  // Numa janela menor, os painéis encolhem na mesma proporção e o canvas não fica espremido (spec 016);
  // a preferência salva não muda e volta inteira numa tela maior.
  const fitted = () => {
    const kw = Math.min(1, innerWidth / (sizes.vw || 1600));
    const kh = Math.min(1, innerHeight / (sizes.vh || 900));
    return {
      left: Math.max(220, Math.round(sizes.left * kw)),
      right: Math.max(260, Math.round(sizes.right * kw)),
      dock: Math.max(130, Math.round(sizes.dock * kh)),
    };
  };
  const apply = () => {
    const s = fitted();
    rootStyle.setProperty('--left-w', `${s.left}px`);
    rootStyle.setProperty('--right-w', `${s.right}px`);
    rootStyle.setProperty('--dock-h', `${s.dock}px`);
  };
  apply();
  window.addEventListener('resize', debounce(apply, 80));
  for (const handle of document.querySelectorAll('[data-resize]')) {
    handle.addEventListener('pointerdown', (e) => {
      const key = handle.dataset.resize;
      // Arrastar parte do tamanho que está na tela e passa a valer para a janela atual.
      Object.assign(sizes, fitted(), { vw: innerWidth, vh: innerHeight });
      const start = { x: e.clientX, y: e.clientY, value: sizes[key] };
      handle.setPointerCapture(e.pointerId);
      document.body.classList.add('resizing');
      const move = (ev) => {
        const limits = { left: [260, 480], right: [320, 900], dock: [140, innerHeight - 260] }[key];
        const delta = key === 'left' ? ev.clientX - start.x : key === 'right' ? start.x - ev.clientX : start.y - ev.clientY;
        sizes[key] = Math.min(limits[1], Math.max(limits[0], start.value + delta));
        apply();
      };
      const up = () => {
        handle.removeEventListener('pointermove', move);
        document.body.classList.remove('resizing');
        persist('prodata.layout.v2', sizes);
      };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', up, { once: true });
    });
  }
}

function setupShortcuts() {
  window.addEventListener('keydown', (e) => {
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (mod && key === 'enter') { e.preventDefault(); run(e.shiftKey ? store.selection.nodeId : null); return; }
    if (mod && key === 's') { e.preventDefault(); if (e.shiftKey) saveAs(); else save(); return; }
    if (mod && key === 'o') { e.preventDefault(); openDialogList(); return; }
    if (mod && key === 'k') { e.preventDefault(); togglePalette(); return; }
    if (key === 'f1') { e.preventDefault(); if (!document.querySelector('dialog[open]')) toggleManual(); return; }
    if (key === 'f11' && e.shiftKey) { e.preventDefault(); if (store.view === 'designer' && !document.querySelector('dialog[open]')) toggleTableFocus(); return; }
    if (key === 'escape' && inTableFocus() && !document.querySelector('dialog[open], .menu')) { e.preventDefault(); toggleTableFocus(false); return; }
    if (key === 'f11') { e.preventDefault(); if (store.view === 'designer' && !document.querySelector('dialog[open]')) toggleFocus(); return; }
    // Na aba SQL, nada altera o fluxo: Delete, Ctrl+D e Ctrl+Z não mexem nas caixas (spec 020).
    if (store.view === 'sql') {
      if (handleSqlKey(e)) e.stopPropagation();
      return;
    }
    if (isTyping(e.target) || document.querySelector('dialog[open]')) return;
    // No dashboard, as teclas mexem no layout (spec 014); atalhos do fluxo (Delete, Ctrl+D...) não valem.
    if (store.view === 'dashboard') {
      if (handleDashboardKey(e)) { e.preventDefault(); return; }
      if (!(mod && (key === 'z' || key === 'y'))) return;
    }
    if (mod && key === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if (mod && key === 'y') { e.preventDefault(); redo(); return; }
    if (mod && key === 'a' && store.view === 'designer') { e.preventDefault(); selectMany(store.workflow.nodes.map((n) => n.id)); return; }
    if (mod && key === 'd' && store.selection.nodeId) { e.preventDefault(); duplicateNode(store.selection.nodeId); return; }
    // Copiar/colar caixas só no Designer e quando não há texto selecionado (ex.: células da tabela).
    const textSelected = Boolean(window.getSelection()?.toString());
    if (mod && store.view === 'designer' && !textSelected) {
      if (key === 'c' && copySelection({ nodeWidth: NODE_W })) { e.preventDefault(); return; }
      if (key === 'x' && cutSelection({ nodeWidth: NODE_W })) { e.preventDefault(); return; }
      if (key === 'v') { e.preventDefault(); paste(pointerWorld()); return; }
    }
    if (mod) return;
    if (key === 'delete' || key === 'backspace') {
      if (selectedIds().length) removeNodes(selectedIds());
      else if (store.selection.edgeId) removeEdge(store.selection.edgeId);
      else if (store.selection.containerId) removeContainer(store.selection.containerId);
    } else if (key === 'g' && store.view === 'designer') addContainerAtCenter();
    else if (key === 'f' && store.view === 'designer') fitView();
    else if (key === 'h' && store.view === 'designer') setCanvasTool('pan');
    else if (key === 'v' && store.view === 'designer') setCanvasTool('select');
    else if (key === 'p' && store.view === 'designer' && flipOn()) flipAll(); // virar todas (spec 051)
    else if (key === '+' || key === '=') zoomBy(1.2);
    else if (key === '-') zoomBy(1 / 1.2);
    else if (key === '?') shortcutsDialog();
    else if (key === 'escape') { if (!leaveFocus()) select(null); }
  });
  window.addEventListener('beforeunload', (e) => {
    if (anyDirty()) e.preventDefault();
  });
}

// ------------------------------------------------------------------ bootstrap

async function boot() {
  applyTheme(storage('prodata.theme', null));
  try {
    store.catalog = await api.catalog();
  } catch (err) {
    document.body.replaceChildren(h('div', { class: 'empty big' }, icon('alert', 28),
      h('strong', {}, 'Não foi possível conectar ao servidor'), h('span', {}, err.message)));
    return;
  }
  store.tools = Object.fromEntries(store.catalog.tools.map((t) => [t.type, t]));

  setupResizers();
  initLayout();
  buildTopbar();
  buildCanvasToolbar();
  buildStatusbar();
  initTrustBanner($('#canvas'), { confirmed: () => run() });
  initTeamEditing($('#canvas')); // espaço da equipe (spec 047): faixa "Aberto só para ver"
  initTeamComments($('#canvas')); // comentários nas caixas (spec 048)
  initCleaning(); // recomendações de limpeza (spec 048)
  initPublicNews(); // Dados novos nas caixas Dados públicos e a pasta da vista Dados (spec 049)
  initCnpj(); // downloads do CNPJ: a faixa da vista Dados e o mês novo (spec 049)
  watchScheduleFailures(); // execução agendada que falhou: avisa ao abrir e enquanto aberto (spec 044)
  on('workflow:loaded', () => { resetTrustBanner(); refreshTrust(); });
  initCanvas($('#canvas'), { runTo: (id) => run(id), run: () => run(), refreshCache, viewSql: (id) => setView('sql', { sqlNode: id }) });
  startPills(); // spec 046: o destaque dos controles segmentados desliza
  enableFileDropOnCanvas($('#canvas'));
  initFolderDrop(); // pasta solta na janela (spec 060)
  buildLeftPanel();
  initResults($('#results'));
  initInsights($('#insights'), { openDashboard: () => setView('dashboard') });
  initDashboard($('#dashboard'), { run: () => run(), showDesigner: () => setView('designer') });
  initSqlView($('#sqlView'));
  initDataView($('#dataView'), {
    showDesigner: () => setView('designer'),
    openFlow: /* do mapa de uso: o fluxo (ou a aba onde ele já está) com a caixa */ (workflowId, nodeId) => openFlow(workflowId, nodeId),
  });
  // O painel de desempenho e o agrupamento por fluxo também abrem fluxos da biblioteca (spec 061).
  on('open:flow', ({ workflowId, nodeId = null }) => openFlow(workflowId, nodeId));
  async function openFlow(workflowId, nodeId) {
    try {
      if (store.workflow?.id !== workflowId) await open(await api.workflow(workflowId), { autorun: false });
      setView('designer');
      if (nodeId) { select(nodeId); inspect(nodeId); }
    } catch (err) { toastError(err, 'Não foi possível abrir o fluxo'); }
  }

  setupShortcuts();
  setView('designer');

  await Promise.all([
    refreshDatasets().catch((err) => toastError(err, 'Não foi possível listar os datasets')),
    refreshConnections().catch((err) => toastError(err, 'Não foi possível listar as conexões')),
    refreshQueries().catch((err) => toastError(err, 'Não foi possível listar as consultas')),
    refreshApis().catch((err) => toastError(err, 'Não foi possível listar as APIs')),
    refreshConnected(), // Jira e Microsoft Fabric (spec 064)
    refreshConstants().catch((err) => toastError(err, 'Não foi possível listar as constantes')),
    refreshOrganization(),
    refreshFolderSources().catch((err) => toastError(err, 'Não foi possível listar as pastas de arquivos')),
    refreshPdfSources(),
  ]);

  const returning = Boolean(savedTabs());
  await refreshTeam(); // espaço da equipe (spec 047): sem espaço, nada muda na tela
  await restoreTabs();
  buildTabs();
  emit('tabs');
  await startSession({ open, openFile }); // recuperação (spec 055) e o fluxo pedido pelo Windows (spec 057)
  announceRenamedTabs(returning);
  if (store.workflow.nodes.length) await run(null, { auto: true });
  if (!store.inspect.nodeId && store.workflow.nodes.length) inspect(store.workflow.nodes[0].id);
}

/** Uma vez só, para quem já usava o programa: as abas "Dados" ganharam nomes próprios (spec 029, RF-2913). */
function announceRenamedTabs(returning) {
  const key = 'prodata.tips.abas_061';
  if (storage(key, false)) return;
  persist(key, true);
  if (!returning) return;
  toast('Duas abas mudaram de nome', {
    detail: 'À esquerda, "Dados" agora é Fontes. À direita, a tabela da caixa agora é Resultado. O cadastro de fontes continua na vista Dados, no topo.',
    timeout: 12000,
  });
}

/** Reabre as abas da sessão anterior (RF-1004); sem nenhuma, o último fluxo ou a demonstração. */
async function restoreTabs() {
  const saved = savedTabs();
  const items = saved?.items || [{ kind: 'library', id: storage(LAST_WORKFLOW, 'demo_pipeline_360') }];
  let activeTab = 0;
  for (const [i, item] of items.entries()) {
    try {
      if (item.kind === 'file') {
        const res = await api.openWorkflowFile(item.path);
        await open(res.workflow, { filePath: res.path, autorun: false, intro: 'retorno' });
      } else if (item.kind === 'space') {
        await openSpaceFlow({ id: item.space, nome: item.name }, item.id, open, { quiet: true, autorun: false });
      } else {
        await open(await api.workflow(item.id), { autorun: false, intro: saved ? 'retorno' : true });
      }
      if (i === saved?.active) activeTab = tabCount() - 1;
    } catch {
      /* arquivo movido ou fluxo excluído desde a última sessão: a aba não volta */
    }
  }
  if (!tabCount()) await open(await api.demoWorkflow(), { saved: false, autorun: false });
  switchTab(Math.min(activeTab, tabCount() - 1));
  persistTabs();
}

boot();
