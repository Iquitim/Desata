// "Como funciona" das caixas com ponto de várias entradas (spec 060): o Union com N entradas. Usa a configuração e,
// quando as caixas anteriores já executaram, uma amostra dos dados que chegam. Só ilustra: o resultado é o do motor.

import { api } from './api.js';
import { fmt, h } from './dom.js';
import { icon } from './icons.js';
import { groupEdges, inspect, node, nodeResult, store, toolOf } from './store.js';

const show = (v) => (v === null || v === undefined ? '—' : typeof v === 'number' ? fmt.number(v) : String(v));
const short = (text, n = 26) => (String(text).length > n ? `${String(text).slice(0, n - 1)}…` : String(text));
const SHOWN = 4; // entradas desenhadas; as outras viram "+ N"

/** As entradas do grupo, na ordem, com o nome da caixa ligada e (se ela já executou) as primeiras linhas. */
export async function groupSamples(n, group, limit = 2) {
  const edges = groupEdges(n.id, group);
  return Promise.all(edges.map(async (e, i) => {
    const from = node(e.source);
    const label = from?.label || toolOf(from)?.name || e.source;
    const anchor = nodeResult(e.source)?.anchors?.[e.sourceHandle];
    let rows = null;
    if (anchor) rows = await api.results(store.workflow.id, e.source, e.sourceHandle, { limit }).then((p) => p.rows).catch(() => null);
    return { k: i + 1, port: e.targetHandle, label, rows, count: anchor?.row_count ?? null, columns: anchor?.columns?.map((c) => c.name) || null };
  }));
}

const UNION_EXAMPLE = [
  { label: 'Vendas SP', rows: [{ uf: 'SP', valor: 10, meta: 12 }, { uf: 'SP', valor: 7, meta: 9 }] },
  { label: 'Vendas MG', rows: [{ uf: 'MG', valor: 5, canal: 'Loja' }] },
  { label: 'Vendas BA', rows: [{ uf: 'BA', valor: 3 }, { uf: 'BA', valor: 8 }] },
];

async function union(n, cfg, { mini, arrow }) {
  const real = await groupSamples(n, 'in');
  const live = real.length >= 2 && real.every((e) => e.rows?.length);
  const entries = (live ? real : UNION_EXAMPLE.map((e, i) => ({ ...e, k: i + 1 }))).map((e) => ({ ...e, cols: Object.keys(e.rows[0] || {}) }));
  const shown = entries.slice(0, SHOWN);
  const byName = cfg.mode !== 'by_position';
  const everyCol = [...new Set(shown.flatMap((e) => e.cols))];
  const shared = everyCol.filter((c) => shown.every((e) => e.cols.includes(c)));
  const alone = everyCol.filter((c) => !shared.includes(c));
  // Poucas colunas, para caber no painel: as comuns primeiro, depois as que faltam em alguma entrada.
  const outCols = byName ? [...shared.slice(0, 2), ...alone.slice(0, 2)] : shown[0].cols.slice(0, 3);
  const source = (cfg.source_column || '').trim();
  const origin = (e) => (cfg.source_values === 'label' ? e.label : String(e.k));
  const at = (e, c) => (byName ? c : e.cols[outCols.indexOf(c)]);
  const cell = (e, r, c, i) => {
    const col = at(e, c);
    return col !== undefined && col in r ? { text: short(show(r[col]), 9), link: `u${e.k}-${i}` } : { text: 'vazio', kind: 'alone', link: `u${e.k}-${i}` };
  };
  const tables = shown.map((e) => mini(`#${e.k} · ${short(e.label, 16)}`,
    (byName ? outCols.filter((c) => e.cols.includes(c)) : e.cols.slice(0, 3)).map((c) => ({ text: short(c, 10), kind: byName && !shared.includes(c) ? 'alone' : 'match' })),
    e.rows.slice(0, 2).map((r, i) => (byName ? outCols.filter((c) => e.cols.includes(c)) : e.cols.slice(0, 3)).map((c) => ({ text: short(show(r[c]), 9), link: `u${e.k}-${i}` })))));
  const result = mini('Depois: uma tabela só', [...(source ? [{ text: source, kind: 'to' }] : []), ...outCols.map((c) => ({ text: short(c, 10) }))],
    shown.flatMap((e) => e.rows.slice(0, 2).map((r, i) => [
      ...(source ? [{ text: short(origin(e), 12), kind: 'from', link: `u${e.k}-${i}` }] : []),
      ...outCols.map((c) => cell(e, r, c, i))])));
  // Quais colunas cada entrada tem (pelo nome): o que falta numa entrada fica vazio nas linhas dela (RF-6044).
  const presence = byName && alone.length ? mini('Colunas por entrada', [{ text: 'coluna' }, ...shown.map((e) => ({ text: `#${e.k}` }))],
    everyCol.slice(0, 6).map((c) => [{ text: short(c, 12) }, ...shown.map((e) => (e.cols.includes(c) ? { text: '✓', kind: 'match' } : { text: 'vazio', kind: 'alone' }))])) : null;
  const more = entries.length > SHOWN ? h('span', { class: 'x-more' }, `+ ${entries.length - SHOWN} entrada(s)`) : null;
  const missing = byName ? alone.find((c) => shown.some((e) => !e.cols.includes(c))) : null;
  const lacking = missing ? shown.filter((e) => !e.cols.includes(missing)).map((e) => `#${e.k}`) : [];
  const caption = byName
    ? `As ${entries.length} entradas vão uma embaixo da outra, na ordem dos fios (#1, #2…). Colunas com o mesmo nome ficam juntas; a que falta numa entrada fica vazia nas linhas dela${missing ? `: [${missing}] nas linhas da ${lacking.join(', ')}` : ''}.`
    : `As ${entries.length} entradas vão uma embaixo da outra, na ordem dos fios. A 1ª coluna de cada uma vai para baixo da 1ª da #1, e assim por diante, com os nomes da #1: todas precisam ter o mesmo número de colunas.`;
  return {
    body: [h('div', { class: 'x-pair x-many' }, tables, more), presence, arrow(byName ? 'empilha pelo nome' : 'empilha pela posição'), result].filter(Boolean),
    caption: `${caption}${source ? ` [${source}] diz de qual entrada veio cada linha${cfg.source_values === 'label' ? ', pelo nome da caixa' : ''}.` : ''} Passe o mouse numa linha para ver onde ela foi parar.`,
    sample: live,
  };
}

// ------------------------------------------------------------------ Multiple Join

const JOIN_EXAMPLE = [
  { label: 'Clientes', key: 'id', other: 'nome', rows: [{ id: 1, nome: 'Ana' }, { id: 2, nome: 'Bia' }, { id: 3, nome: 'Caio' }] },
  { label: 'Vendas', key: 'id', other: 'valor', rows: [{ id: 1, valor: 10 }, { id: 2, valor: 20 }, { id: 5, valor: 7 }] },
  { label: 'Metas', key: 'id', other: 'meta', rows: [{ id: 1, meta: 100 }, { id: 3, meta: 300 }, { id: 2, meta: 200 }] },
];
const KEEP_TEXT = {
  all: 'Ficam só as chaves que estão em todas as entradas, como Joins internos em corrente.',
  base: 'Ficam todas as linhas da base (#1); as outras entradas completam o que casar, e o que não casar fica vazio.',
  any: 'Ficam as chaves de todas as entradas: o que não casar numa entrada fica vazio nas colunas dela.',
};
const tone = (k) => `g${(k - 1) % 3}`;

async function joinMulti(n, cfg, { mini, arrow }) {
  const keyOf = (i) => {
    const part = (cfg.keys || [])[0]?.columns || [];
    return String(part[i] || '').trim() || String(part[0] || '').trim();
  };
  const real = await groupSamples(n, 'in', 40);
  const live = real.length >= 2 && real.every((e) => e.rows?.length) && real.every((e, i) => keyOf(i) && keyOf(i) in e.rows[0]);
  const entries = live
    ? real.map((e, i) => ({ ...e, key: keyOf(i), other: Object.keys(e.rows[0]).find((c) => c !== keyOf(i)) || keyOf(i) }))
    : JOIN_EXAMPLE.map((e, i) => ({ ...e, k: i + 1 }));
  const shown = entries.slice(0, SHOWN);
  const sets = shown.map((e) => new Set(e.rows.map((r) => show(r[e.key]))));
  const inAll = (v) => sets.every((st) => st.has(v));
  const keep = cfg.keep || 'all';
  const pool = keep === 'base' ? [...sets[0]] : keep === 'any' ? [...new Set(sets.flatMap((st) => [...st]))] : [...sets[0]].filter(inAll);
  const keys = [...pool.filter(inAll), ...pool.filter((v) => !inAll(v))].slice(0, 4);
  // Cada entrada: a chave (verde quando está em todas) e uma coluna dela, na cor da entrada.
  const tables = shown.map((e, i) => mini(`#${e.k} · ${short(e.label, 14)}${i === 0 ? ' (base)' : ''}`,
    [{ text: short(e.key, 10) }, { text: short(e.other, 10), kind: tone(e.k) }],
    e.rows.slice(0, 4).map((r) => {
      const v = show(r[e.key]);
      return [{ text: short(v, 9), link: `k:${v}`, kind: inAll(v) ? 'match' : 'alone' }, { text: short(show(r[e.other]), 9), link: `k:${v}` }];
    })));
  const keyName = shown[0].key;
  // Uma linha por combinação, como o motor: chave repetida numa entrada repete a linha (até 6 linhas no desenho).
  const joined = keys.flatMap((v) => shown.reduce((acc, e) => {
    const found = e.rows.filter((r) => show(r[e.key]) === v);
    return acc.flatMap((combo) => (found.length ? found : [null]).map((row) => [...combo, row]));
  }, [[]]).map((combo) => ({ v, combo }))).slice(0, 6);
  const repeated = [...new Set(joined.map((j) => j.v))].find((v) => joined.filter((j) => j.v === v).length > 1);
  const result = mini('Depois: uma tabela, a chave uma vez só', [{ text: short(keyName, 10) }, ...shown.map((e) => ({ text: short(e.other, 10), kind: tone(e.k) }))],
    joined.map(({ v, combo }) => [{ text: short(v, 9), link: `k:${v}`, kind: inAll(v) ? 'match' : null },
      ...combo.map((row, i) => (row ? { text: short(show(row[shown[i].other]), 9), link: `k:${v}` } : { text: 'vazio', kind: 'alone', link: `k:${v}` }))]));
  // Casaram X de Y linhas, por entrada (da última execução).
  const stats = nodeResult(n.id)?.extra?.multi_join?.entries || null;
  const bars = stats ? h('div', { class: 'x-mj-bars' }, stats.map((e) => {
    const pct = e.rows ? Math.round((e.matched / e.rows) * 100) : 0;
    return h('button', { type: 'button', class: 'x-mj-bar', title: 'Ver os dados que chegam por esta entrada',
      onclick: () => { const edge = groupEdges(n.id, 'in')[e.k - 1]; if (edge) inspect(edge.source, edge.sourceHandle, { nodeId: n.id, port: edge.targetHandle }); } },
    h('span', { class: 'x-mj-name' }, h('b', {}, `#${e.k}`), ` ${short(e.label, 18)}`),
    h('span', { class: 'x-mj-count' }, `casaram ${fmt.int(e.matched)} de ${fmt.int(e.rows)}`),
    h('span', { class: 'x-mj-track' }, h('span', { class: 'x-mj-fill', style: { width: `${pct}%` } })),
    e.null_keys ? h('small', {}, `${fmt.int(e.null_keys)} com a chave vazia`) : null,
    e.multiplied ? h('small', { class: ['x-mj-mult', cfg.allow_multiply && 'expected'] }, icon('alert', 11), ` a chave repete: ${fmt.int(e.multiplied.left_rows)} linhas viraram ${fmt.int(e.multiplied.joined_rows)}`) : null);
  })) : null;
  const more = entries.length > SHOWN ? h('span', { class: 'x-more' }, `+ ${entries.length - SHOWN} entrada(s)`) : null;
  const outside = keys.filter((v) => !inAll(v));
  return {
    body: [bars, h('div', { class: 'x-pair x-many x-mj-pair' }, tables, more), arrow('casa pela chave'), result].filter(Boolean),
    caption: `As ${entries.length} tabelas se juntam pela chave [${keyName}], a partir da #1. ${KEEP_TEXT[keep]}`
      + (outside.length && keep !== 'all' ? ` No exemplo, ${outside.slice(0, 2).map((v) => `[${v}]`).join(' e ')} não está em todas.` : '')
      + (repeated ? ` [${repeated}] aparece mais de uma vez numa entrada, e a linha se repete no resultado.` : '')
      + ' Coluna com o mesmo nome em mais de uma entrada ganha o prefixo da entrada. Passe o mouse numa chave para ver onde ela aparece.',
    sample: live,
  };
}

export const MULTI_EXPLAINERS = { union, join_multi: joinMulti };
