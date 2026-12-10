// O campo de expressão (spec 010) e o nome da coluna nova, com o encadeamento das fórmulas (spec 063).
//
// Numa lista encadeada (Formula e Multi-Row), o `ctx` de cada item traz `columns()` com as colunas criadas em cima,
// `later()` com as que só os de baixo criam, `item()` com o item atual e `renamed(de, para)`.

import { api } from './api.js';
import { debounce, h } from './dom.js';
import { icon } from './icons.js';
import { formulaEditor } from './formula_editor.js';
import { openLargeFormula } from './formula_large.js';
import { laterError, rememberType } from './formula_chain.js';
import { loopVariables } from './loops.js';
import { store } from './store.js';

const TYPES_EVENT = 'prodata:formula-types';
const PREVIEW_EVENT = 'prodata:formula-preview';
const PREVIEW_WAIT = 450;

const shown = (v) => (v === null || v === undefined ? '—' : typeof v === 'number' ? v.toLocaleString('pt-BR') : String(v));

/**
 * Prévia da fórmula (RF-6305): até 5 linhas da entrada real, com o efeito das fórmulas de cima. Qualquer mudança na
 * caixa refaz todas as prévias dela (a fórmula 1 muda a 2).
 */
export function formulaPreview(ctx) {
  const root = h('div', { class: 'fx-preview', 'aria-live': 'polite' });
  let ticket = 0;
  const draw = debounce(async () => {
    if (!root.isConnected) return;
    const mine = ++ticket;
    let got;
    try { got = await api.formulaPreview(store.workflow, ctx.nodeId, ctx.index); } catch { got = { ready: true, error: '' }; }
    if (mine !== ticket) return;
    if (!got.ready) {
      root.replaceChildren(h('p', { class: 'field-help' }, icon('info', 12), ' Execute a caixa de cima para ver a prévia com os seus dados.'));
    } else if (got.empty || got.error !== undefined) {
      root.replaceChildren();
    } else {
      root.replaceChildren(
        h('span', { class: 'field-label' }, 'Prévia com os seus dados'),
        // Com muitas colunas, a tabela rola de lado dentro do item em vez de vazar do painel.
        h('div', { class: 'fx-preview-scroll' }, h('table', { class: 'fx-preview-table' },
          h('thead', {}, h('tr', {}, got.columns.map((c) => h('th', { class: c === got.target ? 'fx-preview-to' : null, title: c }, c)))),
          h('tbody', {}, got.rows.map((row) => h('tr', {}, got.columns.map((c) => h('td', { class: c === got.target ? 'fx-preview-to' : null }, shown(row[c])))))))));
    }
  }, PREVIEW_WAIT);
  const again = (e) => {
    if (!root.isConnected) { document.removeEventListener(PREVIEW_EVENT, again); return; }
    if (e.detail === ctx.nodeId) draw();
  };
  document.addEventListener(PREVIEW_EVENT, again);
  requestAnimationFrame(draw);
  return root;
}

/** Avisa as prévias da caixa que algo mudou (chamado a cada mudança da configuração). */
export const refreshPreviews = (nodeId) => document.dispatchEvent(new CustomEvent(PREVIEW_EVENT, { detail: nodeId }));

function showStatus(status, ok, text) {
  status.className = `expr-status ${ok ? 'ok' : 'err'}`;
  status.replaceChildren(icon(ok ? 'check' : 'alert', 13), text);
}

/** Confere a fórmula (a ordem das fórmulas aqui, o resto no servidor) e escreve o resultado em `status`. */
function formulaValidator(field, colsOf, status, ctx = {}) {
  return debounce(async (expr) => {
    if (!expr.trim()) {
      status.className = 'expr-status muted';
      status.textContent = ' ';
      return;
    }
    const cols = colsOf();
    const ahead = laterError(expr, ctx.later?.() || {}, cols.map((c) => c.name)); // RF-6302
    if (ahead) {
      showStatus(status, false, ahead);
      return;
    }
    try {
      // Dentro de um laço, [#valor], [#volta] e [#total] valem como constantes (spec 041).
      const loopVars = loopVariables().map((v) => ({ name: v.name, type: v.type, value: v.sample }));
      const res = await api.validateFormula(expr, cols.map(({ name, type }) => ({ name, type })), Boolean(field.multirow),
        [...(store.workflow?.constants || []), ...loopVars]);
      showStatus(status, res.valid, res.valid ? 'Expressão válida' : res.error);
      // O tipo da coluna criada vale para as fórmulas de baixo (RF-6301): elas revalidam quando ele muda.
      const item = ctx.item?.();
      if (res.valid && item && rememberType(ctx.nodeId, { ...item, expression: expr }, res.type)) {
        document.dispatchEvent(new CustomEvent(TYPES_EVENT, { detail: ctx.nodeId }));
      }
    } catch {
      status.textContent = '';
    }
  }, 250);
}

/**
 * A fórmula que uma receita escreveu (Multi-Row) não passa pelo editor: valida em silêncio só para guardar o tipo
 * da coluna, que as fórmulas de baixo usam (RF-6301).
 */
export async function learnType(ctx) {
  const item = ctx.item?.();
  if (!item?.expression || !ctx.nodeId) return;
  const cols = (ctx.columns?.() || []).map(({ name, type }) => ({ name, type }));
  const self = ctx.selfColumn?.();
  if (self && !cols.some((c) => c.name === self)) cols.push({ name: self, type: 'String' });
  try {
    const res = await api.validateFormula(item.expression, cols, true, store.workflow?.constants || []);
    if (res.valid && rememberType(ctx.nodeId, item, res.type)) document.dispatchEvent(new CustomEvent(TYPES_EVENT, { detail: ctx.nodeId }));
  } catch { /* sem o tipo, a coluna segue como texto */ }
}

export function expression(field, value, set, ctx, id, values) {
  const status = h('div', { class: 'expr-status muted' }, ' ');
  const inputs = () => ctx.columns?.(field.port) || [];
  // A própria coluna nova pode ser citada em [Row-1:...]: para a validação, ela já existe.
  const cols = () => {
    const list = inputs();
    const self = field.multirow ? ctx.selfColumn?.() : null;
    return self && !list.some((c) => c.name === self) ? [...list, { name: self, type: 'String' }] : list;
  };
  const validate = formulaValidator(field, cols, status, ctx);
  const expand = () => {
    const box = store.workflow?.nodes.find((n) => n.id === store.selection.nodeId);
    const item = ctx.item?.() || values;
    openLargeFormula({
      subtitle: [box?.label, item?.target === 'existing' ? item?.existing : item?.column].filter(Boolean).join(' · '),
      value: editor.fx.value(), columns: inputs(), rowRefs: Boolean(field.multirow),
      makeValidate: (el) => formulaValidator(field, cols, el, ctx),
      onChange: editor.fx.set,
    });
  };
  // Editor com cores, autocompletar e assistente (spec 010).
  const editor = formulaEditor({
    id, value: value ?? '', rows: 3, placeholder: field.placeholder || '[coluna] * 2  ·  Ctrl+Espaço sugere',
    columns: inputs,
    rowRefs: Boolean(field.multirow),
    groups: ctx.groups,
    onChange: (text) => { set(text); validate(text); },
    onExpand: expand,
  });
  if (value) validate(value);
  if (ctx.nodeId) {
    const again = (e) => {
      if (!editor.isConnected) { document.removeEventListener(TYPES_EVENT, again); return; }
      if (e.detail === ctx.nodeId && editor.fx.value()) validate(editor.fx.value());
    };
    document.addEventListener(TYPES_EVENT, again);
  }
  const preview = ctx.nodeId && Number.isInteger(ctx.index) ? formulaPreview(ctx) : null;
  return h('div', { class: 'stack-xs' }, editor, status, preview);
}

/** O nome da coluna nova: ao sair do campo com outro nome, as fórmulas de baixo acompanham (RF-6303). */
export function newColumn(field, value, set, ctx, id) {
  let before = String(value ?? '');
  return h('input', {
    id, class: 'input', value: before, placeholder: field.placeholder || '', spellcheck: false,
    oninput: (e) => set(e.target.value),
    onfocus: (e) => { before = e.target.value; },
    onchange: (e) => {
      const from = before.trim();
      const to = e.target.value.trim();
      before = e.target.value;
      if (from && to && from !== to) ctx.renamed?.(from, to);
    },
  });
}
