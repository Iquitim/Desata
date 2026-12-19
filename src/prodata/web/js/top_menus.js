// Menus do topo (spec 029, RF-2981): Arquivo e Exibir, com texto, e os comandos que a busca (Ctrl+K) também usa.
// O botão de tema fica fora dos menus, à vista no topo.

import { shareDialog } from './portable.js';
import { openScheduleDialog } from './schedule_dialog.js';
import { openSchedulesList } from './schedules_list.js';
import { NUMBER_STYLES, button, getNumberStyle, setNumberStyle } from './dom.js';
import { DATE_NAMES, DATE_STYLES, getDateStyle, setDateStyle } from './date_style.js';
import { icon } from './icons.js';
import { densityMenuItem, panelMenuItems, resetLayout } from './layout.js';
import { emit, store } from './store.js';
import { showMenu, toast } from './ui.js';
export { isStopping, stopRun } from './run_stop.js'; // o Executar vira Parar enquanto roda (spec 041)
import { setTiming, timingOn } from './node_timing.js';
import { setSummary, summaryShown } from './table_tools.js';
import { allContainers, collapseDisabled, setContainersCollapsed } from './canvas_collapse.js';
import { setWireMode, wireMode } from './canvas_wires.js';
import { organizeFlow } from './canvas_layout.js';
import { fitView } from './canvas.js';
import { minimapOn, setMinimap } from './canvas_minimap.js';
import { gatherDistant, gatherReason } from './canvas_distant.js';
import { recoveryOn, toggleRecovery } from './recovery.js';
import { openRecoveryDialog } from './recovery_dialog.js';
import { associationItems } from './session_start.js';
import { autoBlockedReason, autosaveActive, setAutosave } from './save_flow.js';
import { runNoticeOn, setRunNotice } from './run_notice.js';
import { openVersionsDialog, versionsBlockedReason } from './versions_dialog.js';
import { openSpacesDialog } from './team_spaces.js';
import { openProgramPerformance } from './perf_ui.js';
import { openRunSettings } from './run_settings.js';
import { updateButton, updateCommands, updateMenuItems } from './update.js';
import { HEAT_METRICS, flipAll, flipOn, heatMetric, setFlipOn, setHeatMetric } from './perf_state.js';
import { panelOpen, togglePanel } from './perf_panel.js';
import { showStatusSummary, statusSummaryOn } from './perf_status.js';

export { slowestNote } from './node_timing.js';

function menuButton(label, iconName, items) {
  // o ícone só aparece em janela estreita, quando o texto sai (o nome continua no título e no leitor de tela)
  const el = button({
    icon: iconName, label, title: label, 'aria-label': label, variant: 'ghost', 'aria-haspopup': 'menu',
    onClick: (e) => {
      const r = e.currentTarget.getBoundingClientRect();
      showMenu(r.left, r.bottom + 4, items());
    },
  });
  el.classList.add('top-menu');
  el.append(icon('chevron-down', 13));
  return el;
}

const fileItems = (a) => [
  { label: 'Novo fluxo', icon: 'file-plus', onSelect: a.newWorkflow },
  'separator',
  { label: 'Abrir da biblioteca…', icon: 'folder', shortcut: 'Ctrl+O', onSelect: a.openLibrary },
  { label: 'Abrir arquivo…', icon: 'file', onSelect: () => a.openFile() },
  { label: 'Versões anteriores…', icon: 'undo', disabled: Boolean(versionsBlockedReason()), title: versionsBlockedReason() ? `Indisponível: ${versionsBlockedReason()}.` : 'O que foi guardado a cada Salvar, com prévia e Restaurar', onSelect: () => openVersionsDialog() },
  { label: 'Recuperar trabalho…', icon: 'shield', title: 'Cópias de mudanças não salvas de sessões anteriores (spec 055)', onSelect: () => openRecoveryDialog() },
  ...associationItems(), // portátil (spec 057)
  { label: 'Recuperação automática', checked: recoveryOn(), title: 'Guarda uma cópia das mudanças não salvas, para voltar depois de fechar sem querer ou de uma queda de energia', onSelect: toggleRecovery },
  'separator',
  { label: 'Execução do fluxo…', icon: 'gauge', disabled: !store.workflow, title: 'Tempo máximo e memória por caixa deste fluxo', onSelect: () => openRunSettings() },
  { label: 'Agendar este fluxo…', icon: 'clock', disabled: !store.workflow, onSelect: () => openScheduleDialog() },
  { label: 'Agendamentos…', icon: 'list', onSelect: openSchedulesList },
  { label: 'Microsoft Fabric…', icon: 'warehouse', title: 'A conta da Microsoft e o aplicativo da organização para os agendamentos', onSelect: () => import('./fabric_window.js').then((m) => m.openFabricWindow()) },
  { label: 'Python: bibliotecas e códigos aprovados…', icon: 'terminal', title: 'Instalar e remover bibliotecas da caixa Python, e os códigos aprovados neste computador', onSelect: () => import('./python_window.js').then((m) => m.openPythonWindow()) },
  'separator',
  ...updateMenuItems(), // spec 075: só na marca com atualização
  // Espaço da equipe (spec 047): o único item de equipe que aparece para quem usa só no computador (RF-4702).
  { label: 'Espaços da equipe…', icon: 'folder', title: 'Trabalhar junto numa pasta compartilhada (opcional)', onSelect: () => openSpacesDialog() },
];

// Exibir (spec 044): o que é escolha entre opções vira submenu, com o valor atual à direita; o que liga e desliga
// fica à vista, com a marca de ligado.
const NUMBER_NAMES = { virgula: 'vírgula decimal', ponto: 'ponto decimal' };
const viewItems = (a) => {
  const containers = allContainers().length;
  return [
    { label: 'Painéis', icon: 'panel', submenu: () => [...panelMenuItems(), 'separator', { label: 'Restaurar layout padrão', icon: 'refresh', onSelect: resetLayout }] },
    densityMenuItem(),
    { label: a.inFocus() ? 'Sair do modo foco' : 'Modo foco', icon: 'maximize', shortcut: 'F11', disabled: store.view !== 'designer', onSelect: a.toggleFocus },
    { heading: 'Canvas' },
    { label: 'Organizar o fluxo', icon: 'columns', disabled: store.view !== 'designer' || !store.workflow?.nodes.length, onSelect: () => { organizeFlow(); requestAnimationFrame(() => fitView()); } },
    { label: 'Fios', icon: 'workflow', value: wireMode() === 'routed' ? 'organizados' : 'curvos', submenu: () => [
      { label: 'Organizados (desviam das caixas)', checked: wireMode() === 'routed', radio: true, onSelect: () => setWireMode('routed') },
      { label: 'Curvos', checked: wireMode() === 'curved', radio: true, onSelect: () => setWireMode('curved') },
    ] },
    { label: 'Etapas e caixas', icon: 'group', submenu: () => [
      { label: 'Recolher todas as etapas', icon: 'minimize', disabled: !containers, onSelect: () => setContainersCollapsed(allContainers(), true) },
      { label: 'Expandir todas as etapas', icon: 'maximize', disabled: !containers, onSelect: () => setContainersCollapsed(allContainers(), false) },
      'separator',
      { label: 'Recolher as caixas desativadas', icon: 'power', disabled: !store.workflow?.nodes.some((n) => n.disabled), onSelect: collapseDisabled },
      'separator',
      // Spec 055: caixas que ficaram longe do fluxo voltam para perto, num único Ctrl+Z.
      { label: 'Reunir caixas distantes', icon: 'target', disabled: Boolean(gatherReason()), title: gatherReason() ? `Indisponível: ${gatherReason()}.` : 'Traz para perto do fluxo as caixas que ficaram longe', onSelect: gatherDistant },
    ] },
    { label: 'Minimapa sempre à vista', checked: minimapOn(), title: 'Mostra o fluxo inteiro no canto sempre que ele não cabe na tela. Desligado, o minimapa só aparece quando uma caixa fica longe do fluxo.', onSelect: () => setMinimap(!minimapOn()) },
    { label: 'Tempo nas caixas', checked: timingOn(), onSelect: () => setTiming(!timingOn()) },
    { label: 'Mapa de calor', icon: 'flame', value: heatMetric() ? HEAT_METRICS[heatMetric()].toLowerCase() : 'desligado', title: 'Pinta as caixas pelo tempo, pela memória ou pelas linhas: a de maior valor no tom mais forte', submenu: () => [
      { label: 'Desligado', checked: !heatMetric(), radio: true, onSelect: () => setHeatMetric(null) },
      ...Object.entries(HEAT_METRICS).map(([key, label]) => ({ label, checked: heatMetric() === key, radio: true, onSelect: () => setHeatMetric(key) })),
    ] },
    { label: 'Desempenho nas caixas', checked: flipOn(), title: 'Um botão em cada caixa vira o cartão e mostra o tempo, a memória (RAM e disco), as linhas e o pico; Virar todas na barra do canvas (P)', onSelect: () => setFlipOn(!flipOn()) },
    { heading: 'Tabela e avisos' },
    { label: 'Resumo das colunas na tabela', checked: summaryShown(), onSelect: () => setSummary(!summaryShown()) },
    { label: 'Aviso ao terminar a execução', checked: runNoticeOn(), onSelect: () => setRunNotice(!runNoticeOn()) },
    { label: 'Números', icon: 'hash', value: NUMBER_STYLES[getNumberStyle()], submenu: () => Object.entries(NUMBER_STYLES).map(([style, sample]) => ({
      label: `${sample} · ${NUMBER_NAMES[style] || style}`, checked: getNumberStyle() === style, radio: true,
      onSelect: () => { setNumberStyle(style); emit('numbers'); },
    })) },
    // Spec 072: as datas no modelo escolhido; só a exibição muda, como em Números.
    { label: 'Datas', icon: 'calendar', value: DATE_NAMES[getDateStyle()], title: 'Como a tela mostra datas e horas. Os dados e os arquivos não mudam.', submenu: () => Object.entries(DATE_STYLES).map(([style, sample]) => ({
      label: `${sample} · ${DATE_NAMES[style]}`, checked: getDateStyle() === style, radio: true,
      onSelect: () => { setDateStyle(style); emit('numbers'); },
    })) },
    'separator',
    { label: 'Painel de desempenho', icon: 'gauge', checked: panelOpen(), shortcut: 'Ctrl+Shift+P', title: 'Janela flutuante com a memória do programa (RAM e disco), o tempo de cada caixa, a linha do tempo, os avisos e o histórico', onSelect: togglePanel },
    { label: 'Resumo do desempenho na barra de status', checked: statusSummaryOn(), title: 'No rodapé da janela: a RAM do programa, os resultados em relação ao limite e o botão Limpar', onSelect: () => showStatusSummary(!statusSummaryOn()) },
    { label: 'Desempenho do programa…', icon: 'gauge', title: 'O perfil do programa e a memória para os resultados', onSelect: () => openProgramPerformance() },
    { label: 'Atalhos do teclado', icon: 'keyboard', shortcut: '?', onSelect: a.shortcuts },
  ];
};

/** Os menus do topo. `a`: as ações do programa, montadas em main.js. */
export const topMenus = (a) => [menuButton('Arquivo', 'file', () => fileItems(a)), menuButton('Exibir', 'eye', () => viewItems(a)), updateButton()].filter(Boolean);

/** O que a busca oferece como "Ações". */
export const commandList = (a) => [
  { name: 'Executar', detail: 'o fluxo inteiro', icon: 'play', end: 'Ctrl+Enter', keywords: 'rodar processar', run: a.run },
  { name: 'Execução do fluxo…', detail: 'limites de tempo e memória', icon: 'gauge', keywords: 'limite memoria tempo isolada', run: () => openRunSettings() },
  { name: 'Salvar', detail: 'o fluxo aberto', icon: 'save', end: 'Ctrl+S', keywords: 'gravar', run: a.save },
  { name: 'Salvar como…', detail: 'escolher a pasta', icon: 'directory', end: 'Ctrl+Shift+S', keywords: 'gravar copia', run: a.saveAs },
  { name: 'Salvar com amostra dos dados…', detail: 'para quem não tem as fontes', icon: 'database', keywords: 'compartilhar enviar amostra mascara', run: () => shareDialog() },
  ...(autoBlockedReason() ? [] : [{ name: autosaveActive() ? 'Desligar o salvamento automático' : 'Salvar automaticamente', detail: 'fluxos já salvos', icon: 'refresh', keywords: 'auto save autosave gravar sozinho', run: () => setAutosave(!autosaveActive()) }]),
  { name: 'Recuperar trabalho…', detail: 'mudanças não salvas de antes', icon: 'shield', keywords: 'recuperacao queda energia fechou perdi', run: () => openRecoveryDialog() },
  { name: recoveryOn() ? 'Desligar a recuperação automática' : 'Ligar a recuperação automática', detail: 'cópia das mudanças não salvas', icon: 'shield', keywords: 'recuperacao queda energia backup', run: toggleRecovery },
  { name: 'Novo fluxo', icon: 'file-plus', keywords: 'criar', run: a.newWorkflow },
  { name: 'Abrir da biblioteca…', icon: 'folder', end: 'Ctrl+O', keywords: 'fluxos', run: a.openLibrary },
  { name: 'Abrir arquivo…', icon: 'file', run: () => a.openFile() },
  { name: 'Bibliotecas do Python…', detail: 'instalar e remover as da caixa Python', icon: 'stack', keywords: 'biblioteca bibliotecas pacote pacotes pip pypi instalar import modulo módulo python requests', run: () => import('./python_window.js').then((m) => m.openPythonWindow({ tab: 'libs' })) },
  { name: 'Códigos Python aprovados…', detail: 'o que pode rodar neste computador', icon: 'shield', keywords: 'python aprovar aprovacao aprovados codigo script revogar', run: () => import('./python_window.js').then((m) => m.openPythonWindow({ tab: 'approved' })) },
  { name: 'Segurança das consultas…', detail: 'conferir consultas de banco sem acessar o banco', icon: 'shield', keywords: 'sql query banco seguranca perigosa travar quebrar delete update drop conferir', run: () => import('./query_guard.js').then((m) => m.openQueryGuard()) },
  { name: 'Ir para Dados', detail: 'fontes e constantes', icon: 'database', keywords: 'vista cadastrar', run: () => a.setView('data') },
  { name: 'Ir para Designer', detail: 'o canvas do fluxo', icon: 'workflow', keywords: 'vista', run: () => a.setView('designer') },
  { name: 'Ir para Dashboard', detail: 'o relatório', icon: 'dashboard', keywords: 'vista painel', run: () => a.setView('dashboard') },
  { name: 'Ir para SQL', detail: 'o código do fluxo', icon: 'terminal', keywords: 'vista', run: () => a.setView('sql') },
  { name: 'Reunir caixas distantes', detail: gatherReason() || 'trazer para perto do fluxo', icon: 'target', keywords: 'longe perdida sumiu caixa trazer minimapa', run: () => (gatherReason() ? toast('Nenhuma caixa está longe do fluxo') : gatherDistant()) },
  { name: 'Nova etapa', detail: 'agrupar caixas', icon: 'group', end: 'G', keywords: 'grupo organizar', run: a.newStage },
  { name: flipOn() ? 'Desligar o desempenho nas caixas' : 'Ligar o desempenho nas caixas', detail: 'o verso de cada caixa', icon: 'gauge', keywords: 'virar memoria tempo ram disco pico desempenho performance', run: () => setFlipOn(!flipOn()) },
  ...(flipOn() ? [{ name: 'Virar todas as caixas', detail: 'ou desvirar', icon: 'gauge', end: 'P', keywords: 'desempenho verso', run: flipAll }] : []),
  ...Object.entries(HEAT_METRICS).map(([key, label]) => ({ name: `Mapa de calor: ${label.toLowerCase()}`, detail: heatMetric() === key ? 'ligado' : 'pintar as caixas', icon: 'flame', keywords: 'calor heatmap desempenho cores lenta pesada', run: () => setHeatMetric(key) })),
  ...(heatMetric() ? [{ name: 'Desligar o mapa de calor', icon: 'flame', keywords: 'calor heatmap', run: () => setHeatMetric(null) }] : []),
  { name: panelOpen() ? 'Fechar o painel de desempenho' : 'Painel de desempenho', detail: 'memória, tempo, linha do tempo, avisos e histórico', icon: 'gauge', end: 'Ctrl+Shift+P', keywords: 'desempenho performance memoria ram disco historico execucoes linha do tempo avisos', run: togglePanel },
  { name: 'Modo foco', detail: 'só o fluxo na tela', icon: 'maximize', end: 'F11', keywords: 'tela cheia esconder paineis', run: a.focusFromAnywhere },
  { name: 'Trocar o tema', detail: 'claro ou escuro', icon: 'moon', keywords: 'dark escuro claro aparencia', run: a.toggleTheme },
  { name: 'Atalhos do teclado', icon: 'keyboard', end: '?', keywords: 'ajuda', run: a.shortcuts },
  { name: 'Abrir o Manual', detail: 'o guia do programa', icon: 'book', end: 'F1', keywords: 'ajuda guia documentacao', run: a.manual },
  ...updateCommands(),
];
