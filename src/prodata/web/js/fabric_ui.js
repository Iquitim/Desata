// Microsoft Fabric na tela (spec 064): as fontes, o cadastro na vista Dados e o painel da caixa Input Data.
// O navegador (workspaces, tabelas, prévia) fica em fabric_browser.js; a conta e o aplicativo, em fabric_window.js.

import { addNode } from './actions.js';
import { api } from './api.js';
import { viewportCenter } from './canvas.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { refreshJira } from './jira_ui.js';
import { liveSeal } from './query_guard.js';
import { emit, FABRIC_PREFIX, store } from './store.js';
import { toast, toastError } from './ui.js';

export const READ_PATHS = [['auto', 'Automático'], ['onelake', 'OneLake (direto do Delta)'], ['sql', 'SQL endpoint']];
const KIND_TEXT = { tabela: 'Tabela', arquivo: 'Arquivo', pasta: 'Pasta', consulta: 'Consulta escrita' };

export async function refreshFabric() {
  store.fabricSources = await api.fabricSources();
  emit('fabric');
}

/** O Jira e o Fabric na abertura do programa, cada um com o próprio aviso de erro. */
export function refreshConnected() {
  return Promise.all([
    refreshJira().catch((err) => toastError(err, 'Não foi possível listar as consultas do Jira')),
    refreshFabric().catch((err) => toastError(err, 'Não foi possível listar as fontes do Microsoft Fabric')),
  ]);
}

export function addFabricNode(source) {
  const c = viewportCenter();
  addNode('io.input_data', c.x - 94, c.y - 28, { dataset: `${FABRIC_PREFIX}${source.id}`, __label: source.nome });
}

export async function removeFabricSource(source) {
  await api.deleteFabricSource(source.id);
  await refreshFabric();
}

export async function readAgain(id) {
  try {
    await api.fabricReadAgain(id);
    toast('A próxima execução lê de novo do Fabric', { kind: 'success' });
  } catch (err) {
    toastError(err, 'Não foi possível esquecer o que já foi lido');
  }
}

export const slugOf = (text) => (text || 'fabric').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 40) || 'fabric';

const row = (label, value) => h('div', { class: 'fab-def' }, h('dt', {}, label), h('dd', {}, value));

/**
 * Cadastro da fonte na vista Dados: onde lê, o caminho de leitura (RF-6422), a consulta escrita (RF-6426) e Ler de
 * novo. O workspace, o item e a tabela não se editam aqui: a fonte nasce no navegador do Fabric.
 */
export function fabricEditor(source, { onSaved }, host) {
  const state = { ...structuredClone(source) };
  const info = h('div', { class: 'fab-info', 'aria-live': 'polite' });
  const where = `${source.workspace.nome || source.workspace.id} › ${source.item.nome || source.item.id}`;
  const showInfo = () => {
    if (source.tipo !== 'tabela') return;
    info.replaceChildren(h('p', { class: 'muted' }, icon('hourglass', 13), ' Lendo os metadados da tabela…'));
    api.fabricTableInfo(state).then((r) => info.replaceChildren(h('dl', { class: 'fab-defs' },
      row('Caminho', `${r.caminho === 'sql' ? 'SQL endpoint' : 'OneLake'} · ${r.motivo}`),
      r.linhas !== null && r.linhas !== undefined ? row('Linhas', fmt.int(r.linhas)) : null,
      r.colunas ? row('Colunas', String(r.colunas.length)) : null,
      r.atualizado_ms ? row('Atualizada em', fmt.date(new Date(r.atualizado_ms).toISOString())) : null,
      r.versao !== undefined ? row('Versão do Delta', String(r.versao)) : null)))
      .catch((err) => info.replaceChildren(h('p', { class: 'text-error' }, icon('alert', 13), ` ${err.message}`)));
  };
  showInfo();
  const pathSelect = h('select', { class: 'input', 'aria-label': 'Caminho de leitura',
    onchange: (e) => { state.caminho_leitura = e.target.value; showInfo(); } },
  READ_PATHS.map(([v, l]) => h('option', { value: v, selected: state.caminho_leitura === v }, l)));
  const query = source.tipo === 'consulta' ? h('textarea', { class: 'input mono fab-sql', rows: 8, spellcheck: false,
    'aria-label': 'Consulta', oninput: (e) => { state.consulta = e.target.value; } }, state.consulta) : null;
  const saveBtn = button({ label: 'Salvar', variant: 'primary', onClick: () => save() });
  const seal = query ? liveSeal(query, { // spec 070 (RF-7044): barrada não se salva
    target: () => ({ kind: 'fabric' }), onLevel: (level) => { saveBtn.disabled = level === 'block'; },
  }) : null;
  const save = async () => {
    try {
      const saved = await api.saveFabricSource(state);
      await refreshFabric();
      toast(`Fonte ${saved.nome} salva`, { kind: 'success' });
      onSaved?.(saved);
    } catch (err) {
      toastError(err, 'Não foi possível salvar a fonte');
    }
  };
  const body = h('div', { class: 'stack-md fab-form' },
    h('dl', { class: 'fab-defs' },
      row('Onde', h('span', { class: 'mono' }, where)),
      row('O que', source.tipo === 'tabela' ? `${KIND_TEXT.tabela} ${source.esquema}.${source.tabela}`
        : source.tipo === 'consulta' ? KIND_TEXT.consulta : `${KIND_TEXT[source.tipo]} Files/${source.caminho}`)),
    source.tipo === 'tabela' ? h('div', { class: 'field' }, h('label', { class: 'field-label' }, 'Caminho de leitura'), pathSelect,
      h('p', { class: 'field-help' }, 'Automático: tabela de Lakehouse direto do OneLake, que é mais rápido e não espera a sincronização; Warehouse pelo SQL endpoint.')) : null,
    query ? h('div', { class: 'field' }, h('label', { class: 'field-label' }, 'Consulta (só SELECT e WITH)'), query, seal.el) : null,
    info,
    h('p', { class: 'field-help' }, icon('lock', 12), ' Nada de token aqui: cada pessoa lê com a própria conta da Microsoft.'));
  return {
    title: source.nome,
    body,
    actions: [
      button({ icon: 'refresh', label: 'Ler de novo', variant: 'ghost', title: 'A próxima execução lê tudo do Fabric de novo', onClick: () => readAgain(source.id) }),
      button({ label: 'Cancelar', onClick: () => host.close() }),
      saveBtn,
    ],
  };
}

// ---------------------------------------------------------------- painel da caixa Input Data (RF-6422..6425)

/** O que a última leitura do Fabric fez, para o painel: caminho, colunas, filtro, sem mudanças, Ler de novo. */
export function fabricBanner(n, result, { banner, setPath }) {
  const id = n.config.dataset.slice(FABRIC_PREFIX.length);
  const source = store.fabricSources.find((s) => s.id === id);
  const info = result?.extra?.fabric;
  const select = source?.tipo === 'tabela' ? h('label', { class: 'fab-path' }, h('span', {}, 'Caminho'),
    h('select', { class: 'input input-sm', 'aria-label': 'Caminho de leitura', onchange: (e) => setPath(source, e.target.value) },
      READ_PATHS.map(([v, l]) => h('option', { value: v, selected: (source.caminho_leitura || 'auto') === v }, l)))) : null;
  const again = button({ icon: 'refresh', label: 'Ler de novo', size: 'sm', title: 'A próxima execução lê tudo do Fabric de novo', onClick: () => readAgain(id) });
  if (!info) {
    return banner('muted', 'warehouse', 'Microsoft Fabric', 'Execute para ler. A caixa mostra aqui o caminho usado, as colunas lidas e se o filtro foi aplicado no Fabric.',
      h('div', { class: 'row wrap' }, select));
  }
  const total = result.anchors?.out?.columns?.length;
  const facts = [
    info.colunas_lidas !== null && info.colunas_lidas !== undefined ? `${fmt.int(info.colunas_lidas)} coluna${info.colunas_lidas === 1 ? '' : 's'} lida${info.colunas_lidas === 1 ? '' : 's'} (só as usadas)` : total ? `todas as ${fmt.int(total)} colunas` : null,
    info.filtro_na_leitura ? 'filtro aplicado no Fabric' : null,
    info.arquivos_pulados ? `${fmt.int(info.arquivos_pulados)} de ${fmt.int(info.arquivos)} arquivos pulados` : null,
    info.baixados !== undefined ? `${fmt.int(info.baixados)} de ${fmt.int(info.arquivos)} arquivo${info.arquivos === 1 ? '' : 's'} baixado${info.baixados === 1 ? '' : 's'}` : null,
  ].filter(Boolean);
  const unchanged = info.sem_mudancas === true || (info.baixados === 0);
  const title = `${info.caminho === 'sql' ? 'SQL endpoint' : 'OneLake'} · ${info.motivo}`;
  return banner(unchanged ? 'cache' : 'muted', 'warehouse', title,
    h('div', { class: 'stack-xs' },
      facts.length ? h('p', {}, facts.join(' · ')) : null,
      unchanged ? h('p', { class: 'fab-same' }, icon('check', 12), info.lido_em ? ` Sem mudanças desde ${fmt.date(info.lido_em)}: usou o que já tinha lido.`
        : ' Sem mudanças no Fabric: usou a cópia que já estava neste computador.') : null,
      info.filtro_nota ? h('p', { class: 'field-help' }, info.filtro_nota) : null),
    h('div', { class: 'row wrap' }, select, again));
}
