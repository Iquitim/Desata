// Abas do Excel (spec 056): a janela "Quais abas usar" (RF-5602..5606), ao subir ou vincular um Excel com várias
// abas e por "Escolher abas…" no cartão do arquivo. As marcadas viram tabelas na vista Dados; as outras continuam
// no arquivo e voltam com um clique. Aba usada em fluxo fica marcada e travada, para nada quebrar sem aviso.

import { addNode, updateContainer, wrapInContainer } from './actions.js';
import { api } from './api.js';
import { viewportCenter } from './canvas_state.js';
import { withHeaderHint } from './header_hint.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { emit, mutate, sourceLabel, store } from './store.js';
import { openDialog, toast, toastError } from './ui.js';

const plural = (n, one, many) => `${fmt.int(n)} ${n === 1 ? one : many}`;

/** "123 linhas · 5 colunas", ou "vazia". */
export const sheetMeta = (s) => (s.empty ? 'vazia' : `${plural(s.rows, 'linha', 'linhas')} · ${plural(s.columns, 'coluna', 'colunas')}`);

export async function refreshAfterSheets() {
  store.datasets = await api.datasets();
  emit('datasets');
}

/** Tabela pequena com as primeiras linhas da aba (prévia ao passar o mouse). */
function headTable(sheet) {
  if (sheet.empty || !sheet.head?.length) {
    return h('div', { class: 'xs-empty' }, icon('table', 20), sheet.empty ? 'Esta aba não tem dados.' : 'Sem prévia para esta aba.');
  }
  const cols = Object.keys(sheet.head[0]);
  return h('table', { class: 'xs-table' },
    h('thead', {}, h('tr', {}, cols.map((c) => h('th', { title: c }, c)))),
    h('tbody', {}, sheet.head.map((row) => h('tr', {}, cols.map((c) => h('td', { title: String(row[c] ?? '') }, row[c] == null ? '' : String(row[c])))))));
}

/**
 * Abre a janela. `step`: { index, total } quando vários arquivos foram enviados juntos (RF-5604).
 * Resolve com as abas escolhidas, ou null se a pessoa fechou sem escolher (ficam as visíveis com dados, RF-5603).
 */
export async function openSheetChooser(name, { step = null } = {}) {
  let data;
  try {
    data = await api.datasetSheets(name);
  } catch (err) {
    toastError(err, 'Não foi possível ler as abas do arquivo');
    return null;
  }
  const chosen = new Set(data.chosen);
  for (const s of data.sheets) if (s.used_by.length) chosen.add(s.name);
  // Ordem: visíveis na ordem do arquivo, ocultas por último (RF-5602).
  const sheets = [...data.sheets.filter((s) => !s.hidden), ...data.sheets.filter((s) => s.hidden)];
  return new Promise((resolve) => {
    let done = false;
    const finish = (value) => { if (!done) { done = true; resolve(value); } };
    const preview = h('div', { class: 'xs-preview' });
    const showPreview = (s) => {
      preview.replaceChildren(
        h('div', { class: 'xs-preview-head' }, icon('table', 14), h('b', {}, s.name), h('span', {}, sheetMeta(s))),
        headTable(s));
    };
    const count = h('span', { class: 'xs-count' });
    const useBtn = button({ label: 'Usar as marcadas', icon: 'check', variant: 'primary', onClick: () => save() });
    const refresh = () => {
      count.textContent = `${chosen.size} de ${sheets.length} abas marcadas`;
      useBtn.disabled = !chosen.size;
      useBtn.title = chosen.size ? '' : 'Marque ao menos uma aba';
      for (const row of list.children) {
        const box = row.querySelector('input');
        box.checked = chosen.has(row.dataset.sheet);
        row.classList.toggle('on', box.checked);
      }
    };
    const list = h('div', { class: 'xs-list', role: 'group', 'aria-label': 'Abas do arquivo' }, sheets.map((s) => {
      const locked = s.used_by.length > 0;
      const tags = [
        s.empty && h('span', { class: 'xs-tag' }, 'vazia'),
        s.hidden && h('span', { class: 'xs-tag' }, icon('eye', 11), 'oculta no Excel'),
        locked && h('span', { class: 'xs-tag used', title: `Usada em: ${s.used_by.join(', ')}` }, icon('lock', 11), `usada em ${plural(s.used_by.length, 'fluxo', 'fluxos')}`),
      ].filter(Boolean);
      const row = h('label', {
        class: ['xs-row', locked && 'locked'], dataset: { sheet: s.name },
        onmouseenter: () => showPreview(s),
        title: locked ? `Usada em ${s.used_by.join(', ')}: continua na lista para o fluxo não quebrar.` : '',
      },
      h('input', {
        type: 'checkbox', checked: chosen.has(s.name), disabled: locked,
        onfocus: () => showPreview(s),
        onchange: (e) => { if (e.target.checked) chosen.add(s.name); else chosen.delete(s.name); refresh(); },
      }),
      h('span', { class: 'xs-icon' }, icon('table', 15)),
      h('span', { class: 'xs-text' }, h('b', { class: 'ellipsis' }, s.name), h('span', { class: 'xs-meta' }, sheetMeta(s))),
      h('span', { class: 'xs-tags' }, tags));
      return row;
    }));
    const scheme = h('div', { class: 'xs-scheme', 'aria-hidden': 'true' },
      h('span', { class: 'xs-file' }, icon('file', 14), name),
      icon('chevron-right', 14),
      h('span', { class: 'xs-tables' }, icon('table', 13), 'uma tabela por aba marcada'),
      h('span', { class: 'xs-scheme-note' }, 'As outras continuam no arquivo e voltam por Escolher abas…'));
    const save = async () => {
      const keep = sheets.map((s) => s.name).filter((n) => chosen.has(n));
      try {
        await api.chooseSheets(name, keep);
        await refreshAfterSheets();
        toast(`${plural(keep.length, 'aba', 'abas')} de ${name} na vista Dados`, { kind: 'success', detail: keep.join(', ') });
        finish(keep);
        close();
      } catch (err) {
        toastError(err, 'Não foi possível guardar as abas');
      }
    };
    showPreview(sheets.find((s) => chosen.has(s.name)) || sheets[0]);
    const title = `Este arquivo tem ${sheets.length} abas. Quais você quer usar?`;
    const { close } = openDialog({
      title: step && step.total > 1 ? `${title} (arquivo ${step.index} de ${step.total})` : title,
      size: 'lg',
      body: h('div', { class: 'xs-body' },
        scheme,
        h('div', { class: 'xs-grid' }, h('div', { class: 'xs-left' }, list, count), preview)),
      actions: [
        button({ label: 'Marcar todas', variant: 'ghost', class: 'btn btn-ghost xs-all', onClick: () => { for (const s of sheets) chosen.add(s.name); refresh(); } }),
        button({ label: 'Desmarcar todas', variant: 'ghost', onClick: () => { for (const s of sheets) if (!s.used_by.length) chosen.delete(s.name); refresh(); } }),
        useBtn,
      ],
      onClose: () => finish(null),
    });
    refresh();
  });
}

/** Depois de enviar ou vincular: pergunta só para Excel com várias abas e sem escolha feita (RF-5601, RF-5602). */
export async function askSheetsAfterUpload(names) {
  const pending = names.map((n) => store.datasets.find((d) => d.name === n))
    .filter((d) => d?.format === 'excel' && (d.sheets?.length || 0) > 1 && !d.decided);
  let index = 0;
  for (const d of pending) {
    index += 1;
    await openSheetChooser(d.name, { step: { index, total: pending.length } });
  }
  return pending.length;
}

// ---------------------------------------------------------------- do arquivo ao Input Data (RF-5621..5624, RF-5633)

const GENERIC = /^(planilha|plan|sheet|folha|hoja)\s*\d*$/i;

/** Rótulo da caixa: a aba; com nome genérico (Planilha1), o arquivo e a aba (RF-5621). */
export const sheetLabel = (dataset, sheet) => (GENERIC.test(sheet.trim()) ? `${sourceLabel(dataset)} · ${sheet}` : sheet);

export function addSheetNode(dataset, sheet, x = null, y = null) {
  const c = x === null ? viewportCenter() : { x: x + 94, y: y + 28 };
  return addNode('io.input_data', c.x - 94, c.y - 28, withHeaderHint(dataset, sheet, { dataset, sheet, __label: sheetLabel(dataset, sheet) }));
}

const datasetInfo = (name) => store.datasets.find((d) => d.name === name);

/**
 * Soltar uma fonte no canvas (ou clicar no +). Aba: a caixa já lê a aba. Arquivo com uma aba escolhida: aquela aba.
 * Arquivo com várias: pergunta como trazer. Devolve true quando tratou; false para o canvas seguir como sempre.
 */
export function dropSource(dataset, sheet, x = null, y = null) {
  if (sheet) { addSheetNode(dataset, sheet, x, y); return true; }
  const d = datasetInfo(dataset);
  if (!d || (d.sheets?.length || 0) < 2) return false;
  if (d.chosen?.length === 1) { addSheetNode(dataset, d.chosen[0], x, y); return true; }
  openBringDialog(dataset, { x, y });
  return true;
}

/** Desenho de cada forma de trazer: caixinhas, para a pessoa ver o resultado antes (RF-5622). */
function shapeArt(kind) {
  const box = (cls = '') => h('span', { class: `xb-art-box ${cls}` });
  if (kind === 'each') return h('span', { class: 'xb-art xb-art-stage' }, box(), box(), box());
  if (kind === 'stack') return h('span', { class: 'xb-art' }, h('span', { class: 'xb-art-stack' }, box('thin'), box('thin'), box('thin')), icon('chevron-right', 12), box('wide'));
  return h('span', { class: 'xb-art' }, box('one'));
}

const SHAPES = [
  ['each', 'Uma caixa por aba', 'Lado a lado, numa etapa com o nome do arquivo'],
  ['stack', 'Empilhar numa tabela só', 'Uma caixa, com a coluna aba dizendo de onde veio cada linha'],
  ['single', 'Só uma aba', 'Uma caixa lendo a aba escolhida'],
];

/** Janela "Como trazer as abas" (RF-5622, RF-5633). */
export async function openBringDialog(dataset, { x = null, y = null } = {}) {
  let data;
  try {
    data = await api.datasetSheets(dataset);
  } catch (err) {
    toastError(err, 'Não foi possível ler as abas do arquivo');
    return;
  }
  const usable = data.sheets.filter((s) => data.chosen.includes(s.name));
  const picked = new Set(usable.filter((s) => !s.empty).map((s) => s.name));
  let mode = 'each';
  let single = usable.find((s) => !s.empty)?.name || usable[0]?.name;
  const colsOf = (s) => (s.head?.length ? Object.keys(s.head[0]) : []);

  const list = h('div', { class: 'xb-list' });
  const shapes = h('div', { class: 'xb-shapes', role: 'radiogroup', 'aria-label': 'Como trazer' });
  const result = h('div', { class: 'xb-result' });
  const createBtn = button({ label: 'Criar', icon: 'plus', variant: 'primary', onClick: () => create() });
  let draw = () => {};

  const drawList = () => list.replaceChildren(...usable.map((s) => h('label', { class: ['xs-row', (mode === 'single' ? single === s.name : picked.has(s.name)) && 'on'] },
    mode === 'single'
      ? h('input', { type: 'radio', name: 'xb-single', checked: single === s.name, onchange: () => { single = s.name; draw(); } })
      : h('input', { type: 'checkbox', checked: picked.has(s.name), onchange: (e) => { if (e.target.checked) picked.add(s.name); else picked.delete(s.name); draw(); } }),
    h('span', { class: 'xs-icon' }, icon('table', 15)),
    h('span', { class: 'xs-text' }, h('b', { class: 'ellipsis' }, s.name), h('span', { class: 'xs-meta' }, sheetMeta(s))))));

  const drawShapes = () => shapes.replaceChildren(...SHAPES.map(([key, title, sub]) => h('button', {
    type: 'button', role: 'radio', class: ['xb-shape', mode === key && 'on'], 'aria-checked': String(mode === key),
    onclick: () => { mode = key; draw(); },
  }, shapeArt(key), h('b', {}, title), h('span', {}, sub))));

  const drawResult = () => {
    const chosen = usable.filter((s) => picked.has(s.name));
    if (mode === 'single') {
      const s = usable.find((one) => one.name === single);
      result.replaceChildren(h('p', {}, icon('check', 13), `Uma caixa lendo a aba ${single}`, s ? ` (${sheetMeta(s)})` : ''));
      createBtn.disabled = !s;
      return;
    }
    createBtn.disabled = !chosen.length;
    createBtn.title = chosen.length ? '' : 'Marque ao menos uma aba';
    if (mode === 'each') {
      result.replaceChildren(h('p', {}, icon('check', 13), `${plural(chosen.length, 'caixa', 'caixas')} na etapa ${dataset}`),
        h('div', { class: 'xb-chips' }, chosen.map((s) => h('span', { class: 'xb-chip' }, icon('table', 11), s.name))));
      return;
    }
    // Empilhar: as colunas de todas as abas, com as que faltam em alguma em destaque (RF-5633).
    const all = [...new Set(chosen.flatMap(colsOf))];
    const lacking = (col) => chosen.filter((s) => !colsOf(s).includes(col)).map((s) => s.name);
    const rows = chosen.reduce((sum, s) => sum + s.rows, 0);
    const odd = all.filter((c) => lacking(c).length);
    result.replaceChildren(
      h('p', {}, icon('check', 13), `Uma tabela com ${plural(rows, 'linha', 'linhas')} e ${plural(all.length + 1, 'coluna', 'colunas')}`),
      h('div', { class: 'xb-chips' }, h('span', { class: 'xb-chip new', title: 'Nova coluna com o nome da aba' }, icon('plus', 11), 'aba'),
        all.map((c) => h('span', { class: ['xb-chip', lacking(c).length && 'warn'], title: lacking(c).length ? `Falta em: ${lacking(c).join(', ')}` : 'Em todas as abas' }, c))),
      odd.length ? h('p', { class: 'xb-warn' }, icon('alert', 13),
        `${odd.length === 1 ? 'A coluna' : 'As colunas'} ${odd.join(', ')} ${odd.length === 1 ? 'falta' : 'faltam'} em alguma aba: ${odd.length === 1 ? 'fica vazia' : 'ficam vazias'} nas linhas dela. Passe o mouse para ver em qual.`) : null);
  };
  draw = () => { drawShapes(); drawList(); drawResult(); };

  let close = () => {};
  const create = () => {
    const chosen = usable.filter((s) => picked.has(s.name)).map((s) => s.name);
    const base = x === null ? viewportCenter() : { x: x + 94, y: y + 28 };
    if (mode === 'single') addSheetNode(dataset, single, base.x - 94, base.y - 28);
    else if (mode === 'stack') {
      addNode('io.input_data', base.x - 94, base.y - 28, { dataset, sheets: chosen, __label: `${sourceLabel(dataset)} (${chosen.length} abas)` });
    } else {
      const ids = chosen.map((s, i) => addSheetNode(dataset, s, base.x - 94, base.y - 28 + i * 90)?.id).filter(Boolean);
      const stage = wrapInContainer(ids, { heightOf: () => 56 });
      if (stage) updateContainer(stage.id, { title: dataset });
    }
    close();
  };

  ({ close } = openDialog({
    title: `Como trazer as abas de ${dataset}?`,
    size: 'lg',
    body: h('div', { class: 'xb-body' }, shapes,
      h('div', { class: 'xb-grid' },
        h('div', { class: 'xb-left' }, h('span', { class: 'xb-label' }, 'Abas'), list),
        h('div', { class: 'xb-right' }, h('span', { class: 'xb-label' }, 'Vai ficar assim'), result))),
    actions: [button({ label: 'Cancelar', onClick: () => close() }), createBtn],
  }));
  draw();
}

// ---------------------------------------------------------------- trocar a aba pelo menu da caixa (RF-5624)

/** Itens do botão direito de um Input Data de Excel com várias abas: "Trocar a aba", com a atual marcada. */
export function sheetMenuItems(n) {
  if (n?.type !== 'io.input_data' || n.config?.sheets?.length) return [];
  const d = datasetInfo(n.config?.dataset);
  if (!d || (d.sheets?.length || 0) < 2) return [];
  const current = n.config.sheet || d.sheets[0];
  const chosen = d.chosen || d.sheets;
  const item = (s) => ({ label: s, radio: true, checked: s === current, onSelect: () => setNodeSheet(n.id, s) });
  const others = d.sheets.filter((s) => !chosen.includes(s));
  return [{
    label: 'Trocar a aba', icon: 'table', value: current,
    submenu: () => [...chosen.map(item), ...(others.length ? [{ heading: 'Deixadas de fora em Dados' }, ...others.map(item)] : [])],
  }];
}

/** Troca a aba da caixa (um Ctrl+Z); o nome automático acompanha a aba. */
export function setNodeSheet(id, sheet) {
  const n = store.workflow.nodes.find((x) => x.id === id);
  if (!n) return;
  const old = n.config.sheet || datasetInfo(n.config.dataset)?.sheets?.[0] || '';
  const automatic = !n.label || n.label === sheetLabel(n.config.dataset, old) || n.label === sourceLabel(n.config.dataset);
  mutate((wf) => {
    const target = wf.nodes.find((x) => x.id === id);
    target.config.sheet = sheet;
    if (automatic) target.label = sheetLabel(target.config.dataset, sheet);
  }, { affects: [id], structural: true });
}
