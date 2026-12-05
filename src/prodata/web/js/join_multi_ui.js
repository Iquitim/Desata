// Multiple Join na tela (spec 060, RF-6052..6054): a chave por entrada, os prefixos e as colunas do resultado.
// `planNames` repete a conta do servidor (nodes/join_multi.py, plan_names) para mostrar, antes de executar, como a
// chave vai aparecer e o que vai ser renomeado. O resultado de verdade é o do motor.

import { columnOptions, registerWidget } from './fields.js';
import { api } from './api.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { groupEdges, inspect, node, nodeResult, store, toolOf, upstreamColumns } from './store.js';

const ID_LIKE = /^(id|cod|codigo|código|cpf|cnpj|chave|key|matricula|matrícula)$|^(id|cod)_|_(id|cod|codigo)$/i;

/** `Metas do mês` → `metas_do_mes_`, como o `short_prefix` do servidor. */
export function shortPrefix(label, k) {
  const plain = String(label || '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase();
  const slug = plain.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 12).replace(/^_+|_+$/g, '');
  return `${slug || `t${k}`}_`;
}

/** O plano dos nomes: chave de cada entrada, nomes no resultado e as colunas renomeadas. Igual ao `plan_names`. */
export function planNames(columns, labels, cfg) {
  const parts = (cfg?.keys || []).filter((k) => (k.columns || []).some((c) => String(c || '').trim()));
  if (!parts.length) return { error: 'Escolha a chave: a coluna que liga as tabelas.' };
  const canonical = parts.map((k) => String(k.columns?.[0] || '').trim());
  if (canonical.some((c) => !c)) return { error: 'Escolha a coluna da chave na entrada #1, a base.' };
  const keys = [];
  for (let i = 0; i < columns.length; i += 1) {
    const mine = parts.map((k, j) => String(k.columns?.[i] || '').trim() || canonical[j]);
    const missing = mine.find((c) => !columns[i].includes(c));
    if (missing) return { error: `A chave [${missing}] não existe na entrada #${i + 1} (${labels[i]}). Escolha a coluna dela na chave.` };
    keys.push(mine);
  }
  const seen = new Map();
  columns.forEach((cols, i) => new Set(cols.filter((c) => !(i && keys[i].includes(c)))).forEach((c) => seen.set(c, (seen.get(c) || 0) + 1)));
  const used = new Set();
  const taken = new Set();
  const renames = columns.map((cols, i) => {
    const custom = String(cfg?.prefixes?.[i] || '').trim();
    let prefix = custom || (i === 0 ? '' : shortPrefix(labels[i], i + 1));
    if (prefix && used.has(prefix)) prefix = `${prefix.replace(/_+$/, '')}${i + 1}_`;
    used.add(prefix);
    const mapping = {};
    for (const c of cols) {
      if (i && keys[i].includes(c)) { mapping[c] = canonical[keys[i].indexOf(c)]; continue; }
      let name = prefix && seen.get(c) > 1 ? `${prefix}${c}` : c;
      while (taken.has(name)) name = `${name}_${i + 1}`;
      mapping[c] = name;
      taken.add(name);
    }
    return mapping;
  });
  const output = columns.flatMap((cols, i) => cols.filter((c) => !(i && keys[i].includes(c))).map((c) => ({ name: renames[i][c], from: c, k: i + 1 })));
  return { keys, renames, canonical, output };
}

/** As entradas ligadas, na ordem, com o nome da caixa e as colunas que chegam (vazias antes de executar). */
export function multiEntries(nodeId) {
  return groupEdges(nodeId, 'in').map((e, i) => {
    const from = node(e.source);
    return { k: i + 1, port: e.targetHandle, label: from?.label || toolOf(from)?.name || e.source, columns: upstreamColumns(nodeId, e.targetHandle) };
  });
}

/** A coluna que parece o identificador, entre as que estão em todas as entradas (RF-6025, RF-6052). */
export function suggestKey(entries) {
  if (entries.length < 2 || entries.some((e) => !e.columns.length)) return null;
  const common = entries[0].columns.map((c) => c.name).filter((name) => entries.every((e) => e.columns.some((c) => c.name === name)));
  return common.find((c) => ID_LIKE.test(c)) || common[0] || null;
}

const family = (type) => (/Int|Float|Decimal|UInt/.test(type || '') ? 'número' : /Date|Time/.test(type || '') ? 'data' : type === 'Boolean' ? 'verdadeiro/falso' : 'texto');

function multiKeys(field, value, set, ctx) {
  const entries = ctx.multiEntries?.() || [];
  if (entries.length < 2) return h('p', { class: 'field-help' }, icon('info', 12), ' Ligue ao menos duas tabelas no ponto de entrada da caixa. A #1 é a base.');
  const parts = Array.isArray(value) && value.length ? value : [{ columns: [] }];
  const blank = parts.every((k) => !(k.columns || []).some(Boolean));
  const suggested = blank ? suggestKey(entries) : null;
  if (suggested) queueMicrotask(() => set([{ columns: [suggested] }])); // ao ligar: a coluna comum a todas
  const write = (j, i, column) => set(parts.map((k, x) => {
    if (x !== j) return k;
    const cols = [...(k.columns || [])];
    while (cols.length < entries.length) cols.push('');
    cols[i] = column;
    return { columns: cols };
  }));
  const cards = parts.map((k, j) => h('div', { class: 'mk-part' },
    parts.length > 1 ? h('div', { class: 'row space-between' }, // chave composta: cada parte com o seu título
      h('span', { class: 'mk-part-title' }, `Parte ${j + 1} da chave`),
      button({ icon: 'x', title: 'Tirar esta parte da chave', variant: 'ghost', size: 'sm', onClick: () => set(parts.filter((_, x) => x !== j)) })) : null,
    entries.map((e, i) => {
      const current = k.columns?.[i] || '';
      const base = k.columns?.[0] || '';
      const control = e.columns.length
        ? h('select', { class: 'input input-sm', 'aria-label': `Chave da entrada #${e.k}`, onchange: (ev) => write(j, i, ev.target.value) },
          columnOptions(e.columns, current, i === 0 ? 'Escolha a coluna…' : base ? `${base} (igual à #1)` : 'a mesma da #1'))
        : h('input', { class: 'input input-sm mono', value: current, placeholder: i === 0 ? 'nome_da_coluna' : 'a mesma da #1', oninput: (ev) => write(j, i, ev.target.value) });
      return h('label', { class: 'mk-entry' }, h('span', { class: 'mk-num' }, `#${e.k}`), h('span', { class: 'mk-label ellipsis', title: e.label }, e.label), control);
    })));
  const plan = planNames(entries.map((e) => e.columns.map((c) => c.name)), entries.map((e) => e.label), { ...ctx.currentConfig?.(), keys: parts });
  const known = entries.every((e) => e.columns.length);
  const notes = [];
  if (!known) notes.push(h('p', { class: 'field-help' }, icon('info', 12), ' Execute o fluxo até as entradas para escolher as colunas numa lista e ver o que vai ser renomeado.'));
  else if (plan.error) notes.push(h('p', { class: 'api-warn' }, icon('alert', 13), ` ${plan.error}`));
  else {
    const clash = plan.keys.flatMap((ks, i) => ks.map((c, j) => {
      const mine = entries[i].columns.find((x) => x.name === c)?.type;
      const base = entries[0].columns.find((x) => x.name === plan.keys[0][j])?.type;
      return family(mine) !== family(base) ? `A chave [${plan.canonical[j]}] é ${family(base)} em #1 e [${c}] é ${family(mine)} em #${i + 1}: converta uma delas antes, com o Select (Tipo).` : null;
    })).find(Boolean);
    if (clash) notes.push(h('p', { class: 'api-warn' }, icon('alert', 13), ` ${clash}`));
    // A nota fica enquanto a chave for a sugerida (ela é gravada logo depois de ligar, e o painel redesenha).
    const common = suggestKey(entries);
    const isSuggested = suggested || (parts.length === 1 && common && (parts[0].columns || []).filter(Boolean).every((c) => c === common));
    if (isSuggested) notes.push(h('p', { class: 'mk-note' }, icon('wand', 12), ` Sugerida: [${suggested || common}], a coluna com o mesmo nome em todas as entradas.`));
    notes.push(h('p', { class: 'field-help' }, `A chave aparece uma vez só no resultado, como ${plan.canonical.map((c) => `[${c}]`).join(' e ')}.`));
    const renamed = plan.output.filter((o) => o.name !== o.from);
    if (renamed.length) {
      notes.push(h('div', { class: 'mk-renamed' }, h('span', { class: 'mk-part-title' }, 'Colunas repetidas, com prefixo'),
        h('ul', {}, renamed.slice(0, 8).map((o) => h('li', {}, h('span', { class: 'mk-num' }, `#${o.k}`), ` ${o.from} → `, h('strong', { class: 'mono' }, o.name))),
          renamed.length > 8 ? h('li', {}, `e mais ${renamed.length - 8}`) : null)));
    }
  }
  return h('div', { class: 'stack-sm mk-wrap' }, cards,
    button({ icon: 'plus', label: 'Outra parte da chave', size: 'sm', variant: 'ghost', onClick: () => set([...parts, { columns: [] }]) }),
    notes);
}

function groupPrefixes(field, value, set, ctx) {
  const entries = ctx.multiEntries?.() || [];
  if (!entries.length) return h('p', { class: 'field-help' }, 'Ligue as tabelas para escolher os prefixos.');
  const list = Array.isArray(value) ? [...value] : [];
  return h('div', { class: 'stack-xs' }, entries.map((e, i) => h('label', { class: 'mk-entry' },
    h('span', { class: 'mk-num' }, `#${e.k}`), h('span', { class: 'mk-label ellipsis', title: e.label }, e.label),
    h('input', {
      class: 'input input-sm mono', value: list[i] || '', placeholder: i === 0 ? 'sem prefixo (base)' : shortPrefix(e.label, i + 1),
      onchange: (ev) => { while (list.length < entries.length) list.push(''); list[i] = ev.target.value.trim(); set([...list]); },
    }))));
}

/** As colunas do resultado antes do Select embutido (para a lista "Colunas do resultado"). */
export function multiJoinColumns(nodeId, values) {
  const entries = multiEntries(nodeId);
  if (entries.length < 2 || entries.some((e) => !e.columns.length)) return [];
  const plan = planNames(entries.map((e) => e.columns.map((c) => c.name)), entries.map((e) => e.label), values);
  if (plan.error) return [];
  return plan.output.map((o) => ({ ...entries[o.k - 1].columns.find((c) => c.name === o.from), name: o.name, side: `#${o.k}` }));
}

registerWidget('multi_keys', multiKeys);
registerWidget('group_prefixes', groupPrefixes);

const WAIT = 'A conta de linhas aparece aqui depois de executar as tabelas ligadas no ponto de entrada.';

/** Quantas linhas vão sair, antes de executar (spec 060, RF-6059): a conta vem do servidor, pela repetição da chave
 * nas entradas já executadas, e aponta a entrada que multiplica. Executada a caixa, quem fala é o resultado. */
export function multiJoinEstimate(n, banner) {
  const host = h('div', { class: 'mj-estimate' });
  let ticket = 0;
  host.refresh = async () => {
    const mine = ++ticket;
    const res = nodeResult(n.id);
    if (res && !store.pending.has(n.id) && res.status !== 'error') { host.replaceChildren(); return; }
    const edges = groupEdges(n.id, 'in');
    const ran = edges.length >= 2 && edges.every((e) => nodeResult(e.source) && !store.pending.has(e.source));
    if (!ran) { host.replaceChildren(banner('muted', 'info', WAIT)); return; }
    let got;
    try { got = await api.joinMultiEstimate(store.workflow, n.id); } catch { got = { ready: false }; }
    if (mine !== ticket) return; // outra conta já foi pedida
    if (!got.ready) { host.replaceChildren(banner('muted', 'info', got.reason ? `Sem a conta de linhas: ${got.reason}` : WAIT)); return; }
    const chain = got.steps.map((v) => fmt.int(v)).join(' → ');
    const sum = `Vai sair: ${fmt.int(got.rows)} linhas`;
    if (!got.multiplied) { host.replaceChildren(banner('muted', 'info', `${sum}.`, `Juntando na ordem #1, #2…: ${chain}.`)); return; }
    const c = got.culprit;
    const entry = c ? multiEntries(n.id)[c.k - 1] : null;
    const edge = c ? edges[c.k - 1] : null;
    const title = c
      ? `${sum}: a #${c.k} (${entry?.label || 'entrada'}) repete a chave e leva de ${fmt.int(c.before)} para ${fmt.int(c.after)} linhas.`
      : `${sum}, mais de 2× a maior entrada (${fmt.int(got.biggest)}).`;
    host.replaceChildren(banner('warn', 'alert', title,
      'Confira a chave dessa entrada, ou tire os repetidos antes, com Unique. Juntando na ordem #1, #2…: ' + chain + '.',
      edge ? button({ icon: 'table', label: `Ver os dados da #${c.k}`, size: 'sm', onClick: () => inspect(edge.source, edge.sourceHandle, { nodeId: n.id, port: edge.targetHandle }) }) : null));
  };
  host.refresh();
  return host;
}
