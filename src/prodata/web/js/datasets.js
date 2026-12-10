// Arquivos: envio, vínculo, exclusão e o diálogo de pré-visualização com opções de leitura. A lista fica na vista Dados.

import { typeLabel, typeName } from './types.js';
import { formatValue } from './col_format.js';
import { hasSeconds, temporalText, temporalTitle } from './time_format.js';
import { addNode } from './actions.js';
import { api, ApiError } from './api.js';
import { DND_DATASET, toWorld, viewportCenter } from './canvas.js';
import { button, debounce, fmt, h } from './dom.js';
import { renderFields } from './fields.js';
import { FORMAT_ICONS, icon } from './icons.js';
import { emit, mutate, on, sourceLabel, store } from './store.js';
import { chooseDataFile } from './desktop.js';
import { confirmDialog, openDialog, toast, toastError } from './ui.js';
import { brand } from './brand.js';
import { askSheetsAfterUpload, dropSource } from './excel_sheets.js';
import { headerBanner, withHeaderHint } from './header_hint.js';
import { droppedFiles, isFlowName, splitFlowFiles } from './flow_files.js';
import './fixed_ruler.js'; // régua da largura fixa e árvore do XML no Como ler (spec 065)

const FORMAT_LABELS = {
  csv: 'CSV', excel: 'Excel', parquet: 'Parquet', json: 'JSON', ndjson: 'JSON Lines', arrow: 'Arrow',
  lines: 'Uma linha por registro', fixed: 'Largura fixa', blocks: 'Blocos de linhas', xml: 'XML', raw: 'Texto bruto',
};
const ENCODING_LABELS = { 'utf-8': 'UTF-8', 'utf-8-sig': 'UTF-8 (BOM)', cp1252: 'Windows-1252', 'latin-1': 'ISO-8859-1' };
const DELIMITER_LABELS = { ',': 'vírgula', ';': 'ponto e vírgula', '\t': 'tabulação', '|': 'barra vertical' };

export async function refreshDatasets() {
  store.datasets = await api.datasets();
  emit('datasets');
}

export const accept = () => Object.keys(store.catalog.file_formats).join(',');

/** Lê as opções de leitura do catálogo (mesmos campos do nó Input Data). */
function readOptionFields() {
  return store.tools['io.input_data'].config_fields.filter((f) => f.group && f.group !== 'Avançado');
}

export function formatOf(name, options = {}) {
  if (options.format && options.format !== 'auto') return options.format;
  const ext = (name || '').toLowerCase().match(/\.[^.]+$/)?.[0];
  return store.catalog.file_formats[ext] || 'csv';
}

// ------------------------------------------------------------------ upload

export async function uploadFiles(files, { onUploaded, overwrite = false } = {}) {
  const sent = [];
  for (const file of files) {
    const progress = h('progress', { max: 1, value: 0 });
    const dismiss = toast(`Enviando ${file.name}`, { timeout: 0, detail: fmt.bytes(file.size) });
    document.querySelector('#toasts .toast:last-child .toast-body')?.append(progress);
    try {
      let info;
      try {
        info = await api.uploadDataset(file, { overwrite, onProgress: (p) => { progress.value = p; } });
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 409)) throw err;
        const ok = await confirmDialog({
          title: 'Arquivo já existe',
          message: `Já existe um dataset chamado "${file.name}". Substituir pelo novo arquivo?`,
          confirm: 'Substituir',
        });
        if (!ok) continue;
        info = await api.uploadDataset(file, { overwrite: true, onProgress: (p) => { progress.value = p; } });
      }
      await refreshDatasets();
      toast(`${info.name} enviado`, { kind: 'success', detail: `${FORMAT_LABELS[info.format]} · ${fmt.bytes(info.size_bytes)}` });
      sent.push(info);
    } catch (err) {
      toastError(err, `Falha ao enviar ${file.name}`);
    } finally {
      dismiss();
    }
  }
  // Excel com várias abas: pergunta quais usar, um arquivo de cada vez (spec 056, RF-5602, RF-5604).
  const asked = await askSheetsAfterUpload(sent.map((i) => i.name));
  for (const info of sent) {
    if (onUploaded) onUploaded(store.datasets.find((d) => d.name === info.name) || info);
    // Planilha de uma aba: abre a prévia para ver onde a tabela começa (spec 011).
    else if (info.format === 'excel' && sent.length === 1) { // spec 057, RF-5731: a prévia na primeira aba escolhida
      const first = store.datasets.find((d) => d.name === info.name)?.chosen?.[0];
      openPreview(info.name, first && asked ? { options: { sheet: first } } : {});
    }
  }
}

// ------------------------------------------------------------------ painel

/** Data e hora da última modificação do arquivo (vinculado ou cópia). */
const modifiedText = (d) => (d.modified_at ? `modificado em ${new Date(d.modified_at).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}` : '');

/** Vincular (spec 017): em vez de copiar, lê o arquivo onde está — pasta da rede, OneDrive — sempre atualizado. */
export async function linkFile() {
  const path = await chooseDataFile();
  if (!path) return;
  try {
    let info;
    try {
      info = await api.linkDataset(path);
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 409) throw err;
      const base = path.split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
      info = await api.linkDataset(path, `${base}_vinculado${path.match(/\.[^.\\/]+$/)?.[0] || ''}`);
    }
    await refreshDatasets();
    toast(`${info.name} vinculado`, { kind: 'success', detail: `O ${brand.nome} lê sempre a versão atual do arquivo, sem cópia.` });
    await askSheetsAfterUpload([info.name]); // Excel com várias abas (spec 056)
  } catch (err) {
    toastError(err, 'Não foi possível vincular o arquivo');
  }
}

export function addInputNode(name, options = {}) {
  const c = viewportCenter();
  addNode('io.input_data', c.x - 80, c.y - 28, { ...withHeaderHint(name, options.sheet, options), dataset: name, __label: sourceLabel(name) });
}

export async function removeDataset(d) {
  const { name } = d;
  const used = store.workflow?.nodes.some((n) => n.config?.dataset === name);
  const warn = used ? ' Este fluxo usa a fonte e deixará de funcionar.' : '';
  const ok = await confirmDialog(d.linked_path ? {
    title: 'Remover vínculo',
    message: `Remover o vínculo com "${d.linked_path}"? O arquivo continua onde está.${warn}`,
    confirm: 'Remover vínculo',
  } : {
    title: 'Excluir arquivo',
    message: `Excluir "${name}" de storage/datasets?${warn}`,
    confirm: 'Excluir',
    danger: true,
  });
  if (!ok) return;
  try {
    await api.deleteDataset(name);
    await refreshDatasets();
    toast(d.linked_path ? `Vínculo com ${name} removido` : `${name} excluído`, { kind: 'success' });
  } catch (err) {
    toastError(err, 'Não foi possível excluir');
  }
}

/** Soltar arquivos do sistema direto no canvas: envia e cria o nó Input Data no ponto. */
export function enableFileDropOnCanvas(viewport) {
  viewport.addEventListener('dragover', (e) => {
    if (e.dataTransfer.types.includes('Files')) {
      e.preventDefault();
      viewport.classList.add('file-over');
    }
  });
  viewport.addEventListener('dragleave', () => viewport.classList.remove('file-over'));
  viewport.addEventListener('drop', async (e) => {
    const dropped = droppedFiles(e.dataTransfer); // sem as pastas (spec 060): o desktop cuida delas
    if (!dropped.length || dropped.every((f) => isFlowName(f.name))) return; // fluxo abre numa aba (spec 057)
    e.preventDefault();
    viewport.classList.remove('file-over');
    const at = toWorld(e.clientX, e.clientY);
    // um .json pode ser fluxo (o desktop abre numa aba, RF-5752) ou dado (vira Input Data)
    const { data: files, jsonFlows } = await splitFlowFiles(dropped);
    if (jsonFlows && !window.pywebview) toast('Para abrir um fluxo, use Arquivo → Abrir arquivo…', { detail: 'No navegador, o arquivo arrastado não diz onde está.' });
    if (!files.length) return;
    let offset = 0;
    uploadFiles(files, {
      onUploaded: (info) => {
        if (dropSource(info.name, null, at.x - 94, at.y - 28 + offset)) { offset += 110; return; } // várias abas (spec 056)
        const created = addNode('io.input_data', at.x - 80, at.y - 28 + offset, { dataset: info.name, __label: sourceLabel(info.name) });
        offset += 110;
        if (created && info.format === 'excel') {
          openPreview(info.name, {
            applyLabel: 'Usar estas opções',
            onApply: (opts) => mutate((wf) => Object.assign(wf.nodes.find((n) => n.id === created.id).config, opts),
              { affects: [created.id], structural: true }),
          });
        }
      },
    });
  });
}

// ------------------------------------------------------------------ pré-visualização

function detectedSummary(preview) {
  const o = preview.options;
  const parts = [FORMAT_LABELS[o.format] || o.format];
  if (o.format === 'csv') {
    parts.push(ENCODING_LABELS[o.encoding] || o.encoding, `delimitador ${DELIMITER_LABELS[o.delimiter] || o.delimiter}`,
      `decimal "${o.decimal}"`);
  }
  if (o.format === 'excel' && preview.sheets.length) parts.push(`aba ${o.sheet || preview.sheets[0]}`);
  return parts.join(' · ');
}

/** O modo sugerido pelo conteúdo, quando é outro (spec 065, RF-6541): um texto que parece largura fixa, blocos… */
function modeHint(preview, use) {
  const mode = preview.text?.modo;
  if (!mode || mode === preview.options.format || !FORMAT_LABELS[mode]) return null;
  return h('div', { class: 'banner banner-muted mode-hint' }, icon('sparkles', 14),
    h('div', { class: 'banner-body' }, `Este texto parece ${FORMAT_LABELS[mode].toLowerCase()}.`,
      h('div', { class: 'banner-action' }, button({ label: `Ler como ${FORMAT_LABELS[mode].toLowerCase()}`, size: 'sm', onClick: () => use(mode) }))));
}

export function previewTable(columns, rows) {
  // Na prévia, as contagens vêm das linhas mostradas.
  const spaces = (name) => {
    const values = rows.map((r) => r[name]).filter((v) => typeof v === 'string');
    return [values.filter((v) => !v.trim()).length, values.filter((v) => v.trim() && v !== v.trim()).length];
  };
  return h('div', { class: 'table-wrap' }, h('table', { class: 'data-table compact' },
    h('thead', {}, h('tr', {}, columns.map((c) => h('th', {},
      h('div', { class: 'th-name' }, c.name, spacesBadge(...spaces(c.name))), h('div', { class: 'th-type', title: typeName(c.type) }, typeLabel(c.type)))))),
    h('tbody', {}, rows.map((r) => h('tr', {}, columns.map((c) => cell(r[c.name], c.type, null, secondsOf(c, rows))))))));
}

/** Se a coluna mostra os segundos (spec 062): algum valor da página tem segundos. */
export const secondsOf = (column, rows) => hasSeconds(column.type, rows.map((r) => r[column.name]));

/**
 * Célula do resultado. `spec`: formato de exibição da coluna (spec 050); o que não cabe sai como veio, marcado.
 * `seconds`: a coluna de data e hora ou de hora mostra os segundos (spec 062, `secondsOf`).
 */
export function cell(value, type, spec = null, seconds = false) {
  if (value === null || value === undefined) return h('td', { class: 'null' }, 'null');
  const numeric = type === 'Int64' || type === 'Float64';
  const shown = formatValue(spec, value);
  if (shown) {
    return h('td', { class: [numeric && 'num', shown.bad && 'fmt-bad'], title: shown.bad ? `Não cabe no formato: ${shown.bad}. Aparece como veio.` : shown.title ?? null }, shown.text);
  }
  const timed = temporalText(type, value, { seconds });
  if (timed !== null) return h('td', { class: type === 'Duration' ? 'num' : '', title: temporalTitle(type, value) }, timed);
  const text = numeric ? fmt.number(value) : typeof value === 'boolean' ? (value ? 'verdadeiro' : 'falso') : String(value);
  if (typeof value === 'string') {
    // Espaços invisíveis ficam visíveis (spec 018): célula só com espaços e espaço no início/fim.
    if (!value.trim()) return h('td', { class: 'blank', title: value ? `${value.length} espaço(s)` : 'Texto vazio' }, value ? 'vazio (espaços)' : 'vazio');
    const lead = value.length - value.trimStart().length;
    const trail = value.length - value.trimEnd().length;
    if (lead || trail) {
      return h('td', { class: 'padded', title: `Espaço sobrando: ${lead} no início, ${trail} no fim` },
        lead ? h('span', { class: 'ws' }, '␣'.repeat(Math.min(lead, 3))) : null, value.trim(),
        trail ? h('span', { class: 'ws' }, '␣'.repeat(Math.min(trail, 3))) : null);
    }
  }
  return h('td', { class: numeric ? 'num' : '', title: text.length > 40 ? text : null }, text);
}

/** Aviso no cabeçalho de colunas de texto com células vazias ou espaço sobrando. */
export function spacesBadge(blank, padded) {
  if (!blank && !padded) return null;
  const parts = [blank ? `${fmt.int(blank)} vazia(s) ou só com espaços` : null, padded ? `${fmt.int(padded)} com espaço no início ou no fim` : null].filter(Boolean);
  return h('span', { class: 'th-spaces', title: `${parts.join(' · ')}. Use o Data Cleansing para limpar.` }, icon('alert', 11), `␣ ${fmt.int(blank + padded)}`);
}

/**
 * Abre o diálogo de preview. Com `onApply`, o botão principal devolve as opções
 * escolhidas (usado pelo Inspector); sem ele, cria um nó Input Data.
 */
export function openPreview(name, { options = {}, onApply, applyLabel = 'Aplicar à caixa' } = {}) {
  const defaults = Object.fromEntries(readOptionFields().map((f) => [f.name, f.default]));
  const chosen = { ...defaults, ...options };
  let preview = null;
  let drawnFor = '';
  const formPane = h('div', { class: 'preview-options' });
  const meta = h('div', { class: 'preview-meta' }, 'Lendo arquivo…');
  const sheetBar = h('div', { class: 'sheet-tabs', role: 'tablist', 'aria-label': 'Abas da planilha', hidden: true });
  const hint = h('div', { class: 'preview-hint' }); // título acima da tabela (spec 057)
  const tablePane = h('div', { class: 'preview-table' });
  const kept = store.datasets.find((d) => d.name === name)?.chosen || null; // abas escolhidas em Dados (spec 056)

  // Abas do Excel como guias, igual ao rodapé do Excel (spec 011).
  const drawSheets = () => {
    const sheets = preview?.sheets || [];
    sheetBar.hidden = sheets.length < 2;
    const current = chosen.sheet || sheets[0];
    sheetBar.replaceChildren(h('span', { class: 'sheet-tabs-label' }, icon('table', 13), `${sheets.length} abas`),
      ...sheets.map((name) => h('button', {
        type: 'button', role: 'tab', class: ['sheet-tab', name === current && 'active', kept && !kept.includes(name) && 'left-out'], 'aria-selected': String(name === current),
        title: kept && !kept.includes(name) ? 'Deixada de fora em Dados (Escolher abas… traz de volta)' : null,
        onclick: () => {
          if (name === current) return;
          chosen.sheet = name;
          drawSheets();
          drawForm();
          load();
        },
      }, name)));
  };

  const drawForm = () => {
    formPane.replaceChildren(renderFields(readOptionFields(), chosen, (path, value) => {
      chosen[path[0]] = value;
      load();
      if (['format', 'has_header'].includes(path[0])) drawForm();
      if (path[0] === 'sheet') drawSheets();
    }, {
      format: preview?.options.format || formatOf(name, chosen), sheets: preview?.sheets || [],
      textSample: async () => preview?.text, xmlTree: async () => preview?.xml_tree, // spec 065
    }));
  };

  const load = debounce(async () => {
    tablePane.classList.add('loading');
    try {
      preview = await api.previewDataset(name, chosen, 100);
      const rows = preview.row_count === null ? '' : ` · ${fmt.int(preview.row_count)} linha${preview.row_count === 1 ? '' : 's'}`;
      meta.replaceChildren(
        h('span', { class: 'badge' }, icon('check', 12), 'Detectado'),
        h('span', {}, detectedSummary(preview)),
        h('span', { class: 'muted' }, `${preview.columns.length} coluna${preview.columns.length === 1 ? '' : 's'}${rows} · ${fmt.bytes(preview.info.size_bytes)}`));
      tablePane.replaceChildren(previewTable(preview.columns, preview.rows));
      hint.replaceChildren(headerBanner(preview.header_guess, {
        dataset: name, sheet: chosen.sheet || '',
        onUse: (skip) => { chosen.skip_rows = skip; drawForm(); load(); },
      }) || '', modeHint(preview, (mode) => { chosen.format = mode; drawnFor = ''; load(); }) || '');
      drawSheets();
      const formKey = `${preview.options.format}|${preview.sheets.join(',')}`;
      if (formKey !== drawnFor) drawForm();
      drawnFor = formKey;
    } catch (err) {
      meta.replaceChildren(h('span', { class: 'text-error' }, icon('alert', 14), err.message));
      tablePane.replaceChildren();
    } finally {
      tablePane.classList.remove('loading');
    }
  }, 250);

  const { close } = openDialog({
    title: name,
    size: 'xl',
    body: h('div', { class: 'preview-layout' }, formPane, h('div', { class: 'preview-main' }, meta, sheetBar, hint, tablePane)),
    actions: [
      button({ label: 'Cancelar', onClick: () => close() }),
      button({
        label: onApply ? applyLabel : 'Adicionar ao fluxo',
        icon: onApply ? 'check' : 'plus',
        variant: 'primary',
        onClick: () => {
          close();
          if (onApply) onApply(chosen);
          else addInputNode(name, chosen);
        },
      }),
    ],
  });
  drawForm();
  load();
}
