// Vista Dados (spec 028, RF-2801..2810): todas as fontes num lugar só, com detalhe, cadastro e onde são usadas.
// Gerenciar acontece só aqui; o painel lateral do Designer fica com busca e arrasto.

import { apiEditor, refreshApis } from './apis.js';
import { jiraQueryEditor } from './jira_query.js';
import { jiraConnectionEditor, refreshJira } from './jira_ui.js';
import { refreshFabric } from './fabric_ui.js';
import { connectionEditor, queryEditor, refreshConnections, refreshQueries } from './connections.js';
import { refreshConstants } from './constants.js';
import { constantEditor } from './constants_ui.js';
import { folderEditor, refreshFolderSources } from './folder_sources.js';
import { pdfSourceForm, refreshPdfSources } from './pdf_sources.js';
import { downloadsSection } from './cnpj_ui.js';
import { openPublicData } from './public_data.js';
import { addPublicNode } from './public_data_box.js';
import { refreshSaved } from './public_news.js';
import { PUBLIC_PREFIX, publicSavedDetail, publicSection, savePublic } from './public_saved.js';
import { sourceDetail } from './data_detail.js';
import { refreshCatalog, scanCatalog } from './data_catalog.js';
import { markOpened, organizedList } from './data_folders.js';
import { prefs, savePrefs } from './data_prefs.js';
import { refreshTabUsage } from './flow_usage.js';
import { switchTab } from './tabs.js';
import { allSources, findSource, KINDS, refreshUsage, usesOf } from './data_sources.js';
import { accept, linkFile, refreshDatasets, uploadFiles } from './datasets.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { forgetSources } from './organization.js';
import { initPortable, missingSection } from './portable.js';
import { refreshTeamDefinitions, teamDetail, teamSection } from './team_definitions.js';
import { on, store } from './store.js';
import { confirmDialog, showMenu, toast, toastError } from './ui.js';

// `wide`: a Lista ampliada (spec 066, RF-6603): 'auto' amplia sem fonte aberta e com 20 fontes ou mais; 'on' e 'off'
// são a escolha da pessoa, até ela abrir outra fonte.
const ui = { key: null, tab: 'overview', search: '', creating: null, rename: false, pdfDoc: null, wide: 'auto' };
const WIDE_FROM = 20;
const MIN_LIST = 260;
const MIN_MAIN = 420;
let root = null;
let handlers = { openFlow: async () => {}, showDesigner: () => {} };
const fileInput = h('input', { type: 'file', multiple: true, hidden: true,
  onchange: (e) => { uploadFiles([...e.target.files]).then(afterChange); e.target.value = ''; } });

const sourceByKey = (key) => findSource(key); // inclusive uma aba do Excel (spec 056)

async function afterChange() {
  await Promise.all([refreshDatasets(), refreshQueries(), refreshApis(), refreshJira(), refreshFabric(), refreshConnections(), refreshConstants(), refreshFolderSources(), refreshPdfSources(), refreshUsage(), refreshTeamDefinitions()]).catch(() => {});
  renderDataView();
}

/** Abre a vista numa fonte: o atalho "Abrir em Dados" do painel lateral. */
export function openInData(key, tab = 'overview') {
  ui.key = key;
  ui.tab = tab;
  ui.creating = null;
}

function newSource(kind, opts = {}) {
  ui.creating = { kind, opts };
  ui.key = null;
  renderDataView();
}

/** Uma pasta solta na vista Dados (spec 060, RF-6001): Nova pasta de arquivos já com a pasta. */
export function newFolderFrom(folder) {
  newSource('folder', { initial: { folder } });
}

/** O catálogo Dados públicos do Brasil, com Adicionar ao fluxo e À vista Dados (spec 049). */
function openCatalog() {
  openPublicData({
    onUse: (entry, choices, _target, info) => { if (addPublicNode(entry, choices, info)) handlers.showDesigner(); },
    onUseData: async (entry, choices, info) => { // À vista Dados: a pasta Dados públicos (RF-4915)
      const key = await savePublic(entry, choices, info);
      if (key) { ui.key = key; ui.creating = null; renderDataView(); }
    },
  });
}

/** O navegador do Microsoft Fabric (spec 064): a fonte adicionada abre aqui. */
function openFabric() {
  import('./fabric_browser.js').then(({ openFabricBrowser }) => openFabricBrowser({
    onAdded: (saved) => { ui.key = `fabric:${saved.id}`; ui.creating = null; afterChange(); },
  }));
}

function addMenu(e) {
  const r = e.currentTarget.getBoundingClientRect();
  showMenu(r.left, r.bottom + 4, [
    { label: 'Enviar arquivo', icon: 'upload', onSelect: () => { fileInput.accept = accept(); fileInput.click(); } },
    { label: 'Vincular arquivo (lido onde está)', icon: 'link', onSelect: () => linkFile().then(afterChange) },
    { label: 'Pasta de arquivos (vários de uma vez)', icon: 'directory', onSelect: () => newSource('folder') },
    { label: 'PDF (extrair campos e tabelas)', icon: 'file-plus', onSelect: () => newSource('pdf') },
    'separator',
    { label: 'Dados públicos do Brasil', icon: 'landmark', onSelect: openCatalog },
    'separator',
    { label: 'Nova conexão com banco', icon: 'database', onSelect: () => newSource('conn') },
    { label: 'Nova consulta de banco', icon: 'server', disabled: !store.connections.length, onSelect: () => newSource('query') },
    { label: 'Nova API', icon: 'globe', onSelect: () => newSource('api') },
    { label: 'Conectar ao Jira', icon: 'link', onSelect: () => newSource('jiraconn') },
    { label: 'Nova consulta do Jira', icon: 'list', disabled: !store.jiraConnections.length, onSelect: () => newSource('jira') },
    { label: 'Segurança das consultas…', icon: 'shield', title: 'Confere as consultas de banco sem acessar o banco', onSelect: () => import('./query_guard.js').then((m) => m.openQueryGuard()) },
    { label: 'Microsoft Fabric', icon: 'warehouse', title: 'Tabelas e arquivos de Lakehouses e Warehouses, só leitura', onSelect: openFabric },
    'separator',
    { label: 'Nova constante compartilhada', icon: 'hash', onSelect: () => newSource('const') },
  ]);
}

/** Abrir pela lista: lembra para "Mais recentes" e, se pedido, já põe o título em edição. */
function openFromList(key, opts = {}) {
  markOpened(key);
  ui.wide = 'auto';
  openInData(key, ui.key === key ? ui.tab : 'overview');
  ui.rename = Boolean(opts.rename);
  renderDataView();
}

/** A Lista ampliada está valendo agora? */
function isWide() {
  if (ui.wide !== 'auto') return ui.wide === 'on';
  return !ui.key && !ui.creating && allSources().length >= WIDE_FROM;
}

function setWide(on) {
  ui.wide = on ? 'on' : 'off';
  renderDataView();
}

function listPane() {
  const wide = isWide();
  const list = organizedList({
    selectedKey: ui.key, onOpen: openFromList, refresh: afterChange,
    openFlow: (workflowId) => handlers.openFlow(workflowId), // Por fluxo (spec 061)
    goToTab: (i) => { switchTab(i); handlers.showDesigner(); },
    showDesigner: () => handlers.showDesigner(),
    search: ui.search, onSearch: (text) => { ui.search = text; },
    wide, setWide,
  });
  const aside = h('aside', { class: ['dv-list', !wide && prefs.width && 'sized'], style: !wide && prefs.width ? { '--dv-list-w': `${prefs.width}px` } : null },
    h('div', { class: 'dv-list-head' },
      h('div', { title: 'Valem para todos os fluxos deste computador' }, h('h1', {}, 'Seus dados'), h('p', {}, 'Valem para todos os fluxos deste computador')),
      h('div', { class: 'row' },
        button({ icon: wide ? 'minimize' : 'maximize', title: wide ? 'Voltar a lista para o lado (Esc)' : 'Ampliar a lista: todas as colunas na tela',
          variant: 'ghost', dataset: { action: 'wide' }, 'aria-pressed': String(wide), onClick: () => setWide(!wide) }),
        button({ icon: 'plus', label: 'Adicionar', variant: 'primary', onClick: addMenu }))),
    missingSection(), downloadsSection(), list.el); // downloads do CNPJ (spec 049)
  list.draw();
  aside.append(...[
    // fontes do catálogo Dados públicos guardadas com as escolhas (spec 049)
    publicSection({ selectedKey: ui.key, onOpen: (key) => { ui.key = key; ui.creating = null; renderDataView(); } }),
    // espaço da equipe (spec 048): as definições compartilhadas, numa pasta por espaço
    teamSection({ selectedKey: ui.key, onOpen: (key) => { ui.key = key; ui.creating = null; renderDataView(); } }), fileInput].filter(Boolean));
  return aside;
}

/** A divisória entre a lista e o detalhe (RF-6602): arrastar muda a largura, que fica lembrada; duplo clique volta. */
function splitter() {
  const clamp = (w) => Math.round(Math.max(MIN_LIST, Math.min(w, (root?.clientWidth || 1200) - MIN_MAIN)));
  const apply = (w) => {
    const aside = root.querySelector('.dv-list');
    aside.classList.toggle('sized', Boolean(w));
    if (w) aside.style.setProperty('--dv-list-w', `${w}px`);
    else aside.style.removeProperty('--dv-list-w');
  };
  const save = (w) => { prefs.width = w; savePrefs(); apply(w); };
  const el = h('div', {
    class: 'dv-divider', role: 'separator', tabindex: '0', 'aria-orientation': 'vertical', 'aria-label': 'Largura da lista',
    title: 'Arraste para alargar a lista e ver mais colunas. Duplo clique volta ao tamanho de sempre',
    ondblclick: () => save(0),
    onkeydown: (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault();
      const now = root.querySelector('.dv-list').getBoundingClientRect().width;
      save(clamp(now + (e.key === 'ArrowRight' ? 32 : -32)));
    },
    onpointerdown: (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const left = root.getBoundingClientRect().left;
      el.setPointerCapture(e.pointerId);
      el.classList.add('dragging');
      const move = (ev) => apply(clamp(ev.clientX - left));
      const up = (ev) => {
        el.removeEventListener('pointermove', move);
        el.removeEventListener('pointerup', up);
        el.classList.remove('dragging');
        save(clamp(ev.clientX - left));
      };
      el.addEventListener('pointermove', move);
      el.addEventListener('pointerup', up);
    },
  });
  return el;
}

/** Primeira vez, ou nenhuma fonte escolhida: explica os tipos de fonte e leva a cada um (RF-2809). */
function welcome() {
  // Cada origem: tipo (cor e ícone), título, quando usar, o mini-esquema, o que faz e os botões.
  const kinds = [
    ['file', 'Arquivo ou pasta', 'Excel, CSV, Parquet ou JSON; uma pasta com vários de uma vez', [['vendas_*.xlsx', '12 arquivos'], ['Tabela', '1.800 linhas']],
      'Envie uma cópia, vincule onde está (lê sempre a versão mais nova) ou junte todos os arquivos de uma pasta.',
      button({ icon: 'upload', label: 'Enviar arquivo', variant: 'primary', onClick: () => { fileInput.accept = accept(); fileInput.click(); } }),
      button({ icon: 'directory', label: 'Pasta de arquivos', variant: 'ghost', onClick: () => newSource('folder') })],
    ['public', 'Dados públicos do Brasil', 'Banco Central, IBGE, Ipea, Tesouro, CNPJ, feriados e portais', [['Selic, IPCA…', 'catálogo'], ['Tabela', 'direto do órgão']],
      'Escolha no catálogo, confira a prévia e use no fluxo: sem configurar API, com a citação da fonte pronta.',
      button({ icon: 'landmark', label: 'Abrir o catálogo', variant: 'primary', onClick: openCatalog }), null],
    ['conn', 'Banco de dados', 'PostgreSQL e SQL Server, só para leitura', [['ERP', 'conexão'], ['Consulta', 'SELECT …'], ['Tabela', '512 linhas']],
      'Cadastre a conexão uma vez, com a senha no cofre do Windows, e depois as consultas que os fluxos usam.',
      button({ icon: 'database', label: 'Conectar a um banco', variant: 'primary', onClick: () => newSource('conn') }), null],
    ['api', 'API', 'Serviços na internet e sistemas da empresa', [['Pedido', 'GET /estados'], ['Resposta', '[{"sigla"…'], ['Tabela', '27 linhas']],
      'Cole o endereço e teste na hora. APIs públicas funcionam sem configuração; as internas, com a lista da TI.',
      button({ icon: 'globe', label: 'Cadastrar API', variant: 'primary', onClick: () => newSource('api') }), null],
    ['pdf', 'PDF', 'Campos e tabelas de relatórios, notas e extratos', [['relatorio.pdf', '3 páginas'], ['Campos', 'valor, data…'], ['Tabela', '1 por PDF']],
      'Marque no próprio PDF o que extrair; vale para todos os PDFs com o mesmo leiaute, de uma pasta inteira.',
      button({ icon: 'file-plus', label: 'Ler um PDF', variant: 'primary', onClick: () => newSource('pdf') }), null],
    ['jira', 'Jira', 'Demandas, histórico e comentários, só leitura', [['Jira', 'conexão'], ['Filtro', 'project = …'], ['Tabela', 'demandas']],
      'Conecte uma vez, com o token no cofre do Windows, e monte as consultas sem escrever JQL se preferir.',
      button({ icon: 'link', label: 'Conectar ao Jira', variant: 'primary', onClick: () => newSource('jiraconn') }), null],
    ['fabric', 'Microsoft Fabric', 'Lakehouses e Warehouses, com a conta da empresa', [['Conta', 'Microsoft'], ['Tabela', 'dbo.pedidos'], ['Fluxo', 'só o que mudou']],
      'Entre com a conta da Microsoft, escolha a tabela ou cole o endereço. O Lakehouse é lido direto do OneLake.',
      button({ icon: 'warehouse', label: 'Conectar ao Fabric', variant: 'primary', onClick: openFabric }), null],
  ];
  return h('div', { class: 'dv-welcome' },
    h('span', { class: 'dv-eyebrow' }, 'Comece por aqui'),
    h('h2', {}, 'De onde vêm os seus dados?'),
    h('p', { class: 'dv-lead' }, 'Tudo o que um fluxo lê fica nesta vista: você cadastra uma vez e usa em quantos fluxos quiser.'),
    h('div', { class: 'dv-kinds' }, kinds.map(([kind, title, when, steps, text, main, extra]) => h('section', { class: 'dv-card dv-kind', style: { '--kind': KINDS[kind].color } },
      h('div', { class: 'dv-kind-head' }, h('span', { class: 'dv-head-icon' }, icon(KINDS[kind].icon, 20)),
        h('div', {}, h('h3', {}, title), h('p', {}, when))),
      h('div', { class: 'dv-how', role: 'img', 'aria-label': steps.map(([a]) => a).join(', depois ') }, steps.map(([a, b], i) => h('span', { class: 'dv-step-wrap' },
        i ? h('span', { class: 'dv-link', 'aria-hidden': 'true' }) : null, h('span', { class: 'dv-how-box' }, h('b', {}, a), h('small', { class: 'mono' }, b))))),
      h('p', { class: 'dv-how-text' }, text),
      h('div', { class: 'row' }, main, extra)))),
    h('section', { class: 'dv-card dv-const-hint', style: { '--kind': KINDS.const.color } },
      h('span', { class: 'dv-head-icon' }, icon('hash', 18)),
      h('div', {}, h('strong', {}, 'Um valor que se repete em vários fluxos?'),
        h('p', {}, 'Como o mês de referência ou a meta do trimestre: cadastre uma constante e troque num lugar só.')),
      button({ icon: 'plus', label: 'Nova constante', onClick: () => newSource('const') })),
    h('p', { class: 'field-help' }, icon('upload', 12), ' Já está no Designer? Arraste um arquivo direto para o canvas: ele entra aqui sozinho.'));
}

function creatingPane() {
  const { kind, opts } = ui.creating;
  const host = { close: () => { ui.creating = null; renderDataView(); }, reopen: (next) => newSource(kind, next) };
  const done = (saved) => afterSave(kind, saved);
  const editor = kind === 'api' ? apiEditor({ ...opts, onSaved: done }, host)
    : kind === 'query' ? queryEditor({ ...opts, onSaved: done }, host)
      : kind === 'const' ? constantEditor(null, { onSaved: done }, host)
        : kind === 'folder' ? folderEditor(null, { onSaved: done, onLinked: afterLinked, initial: opts.initial }, host)
        : kind === 'pdf' ? pdfSourceForm(null, { onSaved: (saved) => afterSave('pdf', saved, 'extract') }, host)
        : kind === 'jiraconn' ? jiraConnectionEditor(null, { onSaved: done }, host)
          : kind === 'jira' ? jiraQueryEditor({ ...opts, onSaved: done }, host)
        : connectionEditor(null, { onSaved: done }, host);
  return h('div', { class: 'dv-detail' },
    h('header', { class: 'dv-head' },
      h('span', { class: 'dv-head-icon', style: { '--kind': KINDS[kind].color } }, icon(KINDS[kind].icon, 22)),
      h('div', { class: 'dv-head-text' }, h('h2', {}, editor.title))),
    h('div', { class: 'dv-body' }, h('div', { class: 'dv-editor' }, editor.body, h('footer', { class: 'dv-editor-actions' }, editor.actions))));
}

/** "Um por arquivo": abre a primeira fonte vinculada, já dentro da pasta da organização. */
async function afterLinked(names) {
  ui.creating = null;
  ui.key = names.length ? `file:${names[0]}` : null;
  await afterChange();
}

async function afterSave(kind, saved, tab = null) {
  ui.creating = null;
  ui.key = `${kind}:${saved.id ?? saved.name}`;
  if (tab) ui.tab = tab;
  await afterChange();
}

/** Excluir também apaga o segredo: a pessoa fica sabendo antes (spec 031). */
function vaultNote(source) {
  if (source.kind === 'jiraconn' && source.raw.has_token) return 'O e-mail e o token guardados no cofre do Windows também serão apagados.';
  if (source.kind === 'conn' && source.raw.has_password) return 'A senha guardada no cofre do Windows também será apagada.';
  if (source.kind === 'api' && source.raw.set_secrets?.length) return 'A credencial guardada no cofre do Windows também será apagada.';
  return '';
}

async function removeSource(source, action) {
  const uses = usesOf(source);
  const vault = vaultNote(source);
  if (uses.length || vault) {
    const ok = await confirmDialog({
      title: uses.length ? `Esta fonte é usada em ${uses.length} fluxo(s)` : `Excluir ${source.name}?`,
      message: [
        uses.length ? `Ao excluir, deixam de funcionar: ${uses.map((u) => `${u.workflow} (${u.readers.map((r) => r.label || r.type).join(', ')})`).join('; ')}.` : '',
        vault,
      ].filter(Boolean).join(' '),
      confirm: uses.length ? 'Continuar' : 'Excluir', danger: true,
    });
    if (!ok) return;
  }
  try {
    await action();
  } catch (err) {
    toastError(err, 'Não foi possível excluir');
    return;
  }
  await forgetSources([source.key]);
  if (vault) toast('Excluída, e a credencial saiu do cofre do Windows', { kind: 'success' });
  ui.key = null;
  await afterChange();
}

export function renderDataView() {
  if (!root || store.view !== 'data') return;
  const team = ui.key?.startsWith('team:') ? ui.key : null;
  const pub = ui.key?.startsWith(PUBLIC_PREFIX) ? ui.key : null;
  const selected = ui.key && !team && !pub ? sourceByKey(ui.key) : null;
  const ctx = {
    tab: ui.tab,
    rename: ui.rename,
    setTab: (tab) => { ui.tab = tab; renderDataView(); },
    pdfDoc: ui.pdfDoc,
    openPdf: (doc = null) => { ui.pdfDoc = doc; ui.tab = 'extract'; renderDataView(); },
    refresh: () => afterChange(),
    mountEditor: (kind, opts) => newSource(kind, opts),
    afterSave,
    remove: removeSource,
    newSource,
    openFlow: (workflowId, nodeId) => handlers.openFlow(workflowId, nodeId),
    showDesigner: () => handlers.showDesigner(),
  };
  const main = ui.creating ? creatingPane()
    : pub ? publicSavedDetail(pub, { showDesigner: () => handlers.showDesigner(), openFlow: (workflowId, nodeId) => handlers.openFlow(workflowId, nodeId),
      refresh: () => renderDataView(), close: () => { ui.key = null; renderDataView(); } })
    : team ? teamDetail(team, { refresh: afterChange, close: () => { ui.key = null; renderDataView(); } })
      : selected ? sourceDetail(selected, ctx) : welcome();
  ui.rename = false;
  ui.pdfDoc = null;
  const wide = isWide();
  root.classList.toggle('dv-wide', wide);
  root.replaceChildren(...[listPane(), wide ? null : splitter(), h('main', { class: 'dv-main', hidden: wide }, main)].filter(Boolean));
  // A pasta Dados públicos fica no fim da lista: a fonte aberta aparece à vista, sem a pessoa procurar.
  if (pub) root.querySelector('.pd-saved .team-def-item.selected')?.scrollIntoView({ block: 'nearest' });
}

/**
 * O editor de PDF salva sozinho e atualiza a lista de fontes. Redesenhar a vista inteira tiraria o editor do lugar
 * (perde o foco do teclado e a rolagem da página): com ele aberto, só a lista da esquerda é redesenhada.
 */
function refreshKeepingEditor() {
  const list = root?.querySelector('.dv-list');
  // Um editor aberto (PDF, cadastro de uma fonte) não perde o que a pessoa está digitando: só a lista é redesenhada.
  if (!list || store.view !== 'data' || !root.querySelector('.dv-detail.pe-active, .dv-detail .dv-editor')) { renderDataView(); return; }
  const scroll = list.querySelector('.org-list')?.scrollTop || list.scrollTop;
  const fresh = listPane();
  root.replaceChild(fresh, list);
  fresh.scrollTop = scroll;
  fresh.querySelector('.dl-body') && fresh.dispatchEvent(new Event('scroll')); // a Lista desenha as linhas da rolagem certa
}

export function initDataView(el, opts) {
  root = el;
  handlers = { ...handlers, ...opts };
  initPortable(); // o que falta neste computador, para o fluxo aberto (spec 040)
  for (const event of ['datasets', 'queries', 'apis', 'connections', 'constants', 'organization', 'folders']) on(event, () => refreshKeepingEditor());
  on('public-saved', () => renderDataView()); // pasta Dados públicos (spec 049)
  // Esc fora da lista também volta da Lista ampliada (dentro dela, a lista trata antes: desmarcar vem primeiro).
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || store.view !== 'data' || e.defaultPrevented || !isWide() || ui.wide === 'off') return;
    if (e.target.closest?.('.menu, dialog, input, textarea, select') || document.querySelector('dialog[open]')) return;
    setWide(false);
  });
  on('data:open', (key) => { openInData(key); renderDataView(); }); // o detalhe de uma aba abre o arquivo, e vice-versa (spec 056)
  on('pdfs', () => refreshKeepingEditor());
  on('catalog', () => refreshKeepingEditor()); // as colunas e as linhas das fontes (spec 066)
  on('datasets', () => { scanCatalog(); }); // um arquivo enviado ou trocado com o programa aberto entra no catálogo
  on('numbers', () => refreshKeepingEditor());
  on('sources', () => refreshKeepingEditor()); // o que falta neste computador (spec 040)
}

/** Ao entrar na vista: dados de uso frescos, porque outro fluxo pode ter sido salvo. */
export async function showDataView() {
  renderDataView();
  await Promise.all([refreshUsage(), refreshTeamDefinitions(), refreshSaved(), refreshTabUsage(), refreshCatalog()]); // as abas: Por fluxo (spec 061)
  scanCatalog(); // os arquivos novos ou que mudaram são lidos em segundo plano (spec 066)
  renderDataView();
}
