// Várias fontes no fluxo de uma vez (spec 060, RF-6023..6026): "Como colocar no fluxo?" com o desenho de cada forma.
// Caixas separadas numa etapa, um Union com todas no mesmo ponto, ou um Join (duas) / Multiple Join (três ou mais) com
// a chave sugerida. Tudo entra num passo só do desfazer.

import { addNode, connect, nodesInside, updateContainer, wrapInContainer } from './actions.js';
import { api } from './api.js';
import { viewportCenter } from './canvas_state.js';
import { allSources, sheetChildren } from './data_sources.js';
import { button, h } from './dom.js';
import { sheetLabel } from './excel_sheets.js';
import { withHeaderHint } from './header_hint.js';
import { icon } from './icons.js';
import { suggestKey } from './join_multi_ui.js';
import { mutate, node, oneStep, select, sourceLabel, store } from './store.js';
import { openDialog } from './ui.js';

const NODE_W = 188;
const ROW = 100; // distância entre as caixas das fontes, uma embaixo da outra
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** Fontes que viram caixa sozinhas: o API Loop precisa de entrada e o arquivo com várias abas pede a aba (RF-6022). */
export const markable = (source) => Boolean(source?.draggable) && !source.loop && !source.multiSheet && source.state?.tone !== 'err';

/** As fontes do painel pela chave, na ordem pedida (as abas do Excel têm chave própria). */
export function sourcesByKey(keys) {
  const all = allSources().flatMap((s) => [s, ...sheetChildren(s)]);
  return keys.map((k) => all.find((s) => s.key === k)).filter(markable);
}

const labelOf = (s) => (s.sheet ? sheetLabel(s.dragValue, s.sheet) : sourceLabel(s.dragValue));

function configOf(s) {
  const base = { dataset: s.dragValue, __label: labelOf(s) };
  if (s.kind !== 'file') return base;
  return withHeaderHint(s.dragValue, s.sheet || '', s.sheet ? { ...base, sheet: s.sheet } : base);
}

/** As colunas de cada fonte, quando dá para saber sem ir ao banco ou à API: arquivos e pastas (RF-6024, RF-6025). */
async function columnsOf(s) {
  try {
    if (s.kind === 'file') return (await api.previewDataset(s.dragValue, s.sheet ? { sheet: s.sheet } : {}, 1)).columns || null;
    if (s.kind === 'folder') return (await api.previewFolder(s.raw, 1)).columns || null;
  } catch { /* sem colunas: a tela diz que a chave fica para escolher na caixa */ }
  return null;
}

/** A caixa de onde a janela Escolher a fonte foi aberta fica com a fonte #1, como na troca de uma só (RF-6027). */
function adopt(base, s) {
  const automatic = !base.label || base.label === store.tools[base.type]?.name || base.label === sourceLabel(base.config.dataset);
  mutate((wf) => {
    const x = wf.nodes.find((k) => k.id === base.id);
    x.config.dataset = s.dragValue;
    if (s.sheet) x.config.sheet = s.sheet;
    if (automatic) x.label = labelOf(s);
  }, { affects: [base.id], structural: true });
}

/** Os fios que saem da caixa: no Union e no Join, passam a sair da caixa que junta (RF-6027). */
export const outgoingOf = (id) => (store.workflow?.edges || []).filter((e) => e.source === id);
const inStage = (n) => (store.workflow.containers || []).some((c) => nodesInside(c).some((k) => k.id === n.id));

function moveOutgoing(edges, boxId, handle) {
  if (!edges.length) return;
  const ids = new Set(edges.map((e) => e.id));
  mutate((wf) => {
    for (const e of wf.edges) if (ids.has(e.id)) { e.source = boxId; e.sourceHandle = handle; }
  }, { affects: edges.map((e) => e.target), structural: true });
}

/**
 * Cria as caixas. `mode`: each | union | join. Devolve o id da caixa que junta (ou null).
 * `from`: a caixa Input Data que já existe e fica com a #1; as demais nascem embaixo dela.
 */
export function placeSources(sources, mode, { at = null, key = '', from = null } = {}) {
  const base = from ? node(from) : null;
  const c = base ? null : at || viewportCenter();
  const x = base ? base.x : c.x - NODE_W / 2;
  const top = base ? base.y : c.y - 28 - ((sources.length - 1) * ROW) / 2;
  const middle = base ? base.y + ((sources.length - 1) * ROW) / 2 : c.y - 28;
  return oneStep(() => {
    const outgoing = base ? outgoingOf(base.id) : [];
    const ids = sources.map((s, i) => {
      if (i === 0 && base) { adopt(base, s); return base.id; }
      return addNode('io.input_data', x, top + i * ROW, configOf(s))?.id;
    }).filter(Boolean);
    if (mode === 'each') {
      const stage = ids.length > 1 && !(base && inStage(base)) ? wrapInContainer(ids, { heightOf: () => 56 }) : null;
      if (stage) updateContainer(stage.id, { title: `${ids.length} fontes` });
      if (base) select(base.id);
      return null;
    }
    const type = mode === 'union' ? 'transform.union' : ids.length === 2 ? 'transform.join' : 'transform.join_multi';
    const config = mode === 'union' ? {} : type === 'transform.join'
      ? { keys: [{ left: key, right: key }] }
      : { keys: [{ columns: key ? [key] : [] }] };
    const box = addNode(type, x + NODE_W + 160, middle, config);
    if (!box) return null;
    const outs = store.tools[type]?.outputs || [];
    moveOutgoing(outgoing, box.id, (outs.find((o) => o.id === 'J') || outs[0])?.id || 'out');
    ids.forEach((id, i) => connect(id, 'out', box.id, type === 'transform.join' ? ['L', 'R'][i] : 'in'));
    select(box.id);
    return box.id;
  });
}

function shapeArt(kind) {
  const box = (cls = '') => h('span', { class: `xb-art-box ${cls}` });
  const many = (cls) => h('span', { class: 'xb-art-stack' }, box(cls), box(cls), box(cls));
  if (kind === 'each') return h('span', { class: 'xb-art xb-art-stage' }, box(), box(), box());
  if (kind === 'union') return h('span', { class: 'xb-art' }, many('thin'), icon('chevron-right', 12), box('mi-union'));
  return h('span', { class: 'xb-art' }, many('thin'), icon('chevron-right', 12), box('mi-join'));
}

/**
 * Janela "Como colocar no fluxo?". `at`: ponto no canvas (ao arrastar); sem ele, o centro da tela. `from`: a caixa
 * Input Data de onde a janela Escolher a fonte foi aberta, que fica com a #1 (RF-6027).
 */
export function openMultiInsert(start, { at = null, from = null } = {}) {
  const sources = [...start];
  if (!sources.length) return;
  if (sources.length === 1) { placeSources(sources, 'each', { at, from }); return; }
  const joinName = () => (sources.length === 2 ? 'Join' : 'Multiple Join');
  const shapesOf = () => [
    ['each', 'Caixas separadas', 'Uma caixa por fonte, numa etapa'],
    ['union', 'Union', 'Empilha as linhas numa tabela só'],
    ['join', joinName(), sources.length === 2 ? 'Cruza as duas pela chave' : `Cruza as ${sources.length} pela mesma chave`],
  ];
  let mode = 'each';
  let key = '';
  let keyTouched = false;
  const cols = new Map(); // key da fonte → colunas (null: não dá para saber; undefined: lendo)
  const shapes = h('div', { class: 'xb-shapes', role: 'radiogroup', 'aria-label': 'Como colocar no fluxo' });
  const list = h('ol', { class: 'mi-list' });
  const result = h('div', { class: 'xb-result' });
  const createBtn = button({ label: 'Criar', icon: 'plus', variant: 'primary', onClick: () => create() });
  let close = () => {};

  const known = () => sources.every((s) => Array.isArray(cols.get(s.key)));
  const reading = () => sources.some((s) => !cols.has(s.key));
  const names = (s) => (cols.get(s.key) || []).map((c) => c.name);
  const common = () => (known() ? names(sources[0]).filter((n) => sources.every((s) => names(s).includes(n))) : []);

  const move = (from, to) => {
    if (to < 0 || to >= sources.length) return;
    const [one] = sources.splice(from, 1);
    sources.splice(to, 0, one);
    draw();
  };

  const drawShapes = () => shapes.replaceChildren(...shapesOf().map(([k, title, sub]) => h('button', {
    type: 'button', role: 'radio', class: ['xb-shape', mode === k && 'on'], 'aria-checked': String(mode === k), dataset: { mode: k },
    onclick: () => { mode = k; draw(); },
  }, shapeArt(k), h('b', {}, title), h('span', {}, sub))));

  const drawList = () => list.replaceChildren(...sources.map((s, i) => h('li', { class: 'mi-row' },
    h('span', { class: 'gi-num' }, `#${i + 1}`),
    h('span', { class: 'mi-text' }, h('b', { class: 'ellipsis', title: labelOf(s) }, labelOf(s)),
      mode === 'join' && i === 0 ? h('span', { class: 'gi-base' }, sources.length === 2 ? 'base (L)' : 'base') : null,
      mode === 'join' && i === 1 && sources.length === 2 ? h('span', { class: 'gi-base mi-r' }, 'R') : null),
    h('span', { class: 'gi-actions' },
      button({ icon: 'arrow-up', title: 'Subir na ordem', variant: 'ghost', size: 'sm', disabled: i === 0, onClick: () => move(i, i - 1) }),
      button({ icon: 'arrow-down', title: 'Descer na ordem', variant: 'ghost', size: 'sm', disabled: i === sources.length - 1, onClick: () => move(i, i + 1) })))));

  const drawResult = () => {
    createBtn.disabled = false;
    if (mode === 'each') {
      result.replaceChildren(h('p', {}, icon('check', 13), `${plural(sources.length, 'caixa', 'caixas')} numa etapa, uma embaixo da outra`),
        h('div', { class: 'xb-chips' }, sources.map((s) => h('span', { class: 'xb-chip' }, icon('table', 11), labelOf(s)))));
      return;
    }
    if (reading()) { result.replaceChildren(h('p', { class: 'muted' }, 'Lendo as colunas das fontes…')); return; }
    if (mode === 'union') {
      const head = h('p', {}, icon('check', 13), `Uma caixa Union com as ${sources.length} fontes no mesmo ponto, na ordem da lista (#1 em cima).`);
      if (!known()) { result.replaceChildren(head, h('p', { class: 'field-help' }, 'As colunas aparecem depois de executar: banco e API só são lidos na execução.')); return; }
      const all = [...new Set(sources.flatMap(names))];
      const lacking = (c) => sources.map((s, i) => (names(s).includes(c) ? null : `#${i + 1}`)).filter(Boolean);
      const odd = all.filter((c) => lacking(c).length);
      result.replaceChildren(head,
        h('div', { class: 'xb-chips' }, all.map((c) => h('span', { class: ['xb-chip', lacking(c).length && 'warn'], title: lacking(c).length ? `Falta em: ${lacking(c).join(', ')}` : 'Em todas as fontes' }, c))),
        odd.length ? h('p', { class: 'xb-warn' }, icon('alert', 13),
          `${odd.length === 1 ? 'A coluna' : 'As colunas'} ${odd.slice(0, 4).join(', ')}${odd.length > 4 ? '…' : ''} ${odd.length === 1 ? 'falta' : 'faltam'} em alguma fonte: ${odd.length === 1 ? 'fica vazia' : 'ficam vazias'} nas linhas dela. Passe o mouse para ver em qual.`) : null);
      return;
    }
    // Join / Multiple Join: chave sugerida entre as colunas comuns a todas (RF-6025).
    const shared = common();
    const suggested = known() ? suggestKey(sources.map((s) => ({ columns: cols.get(s.key) }))) : null;
    if (!keyTouched || !shared.includes(key)) key = suggested || '';
    const what = sources.length === 2
      ? `Um Join: #1 entra em L e #2 em R.`
      : `Um Multiple Join com as ${sources.length} fontes no mesmo ponto: a #1 é a base.`;
    if (!shared.length) {
      result.replaceChildren(h('p', {}, icon('check', 13), what),
        h('p', { class: 'xb-warn' }, icon('info', 13), known()
          ? ' Nenhuma coluna tem o mesmo nome em todas as fontes. A caixa nasce sem chave e selecionada: escolha a coluna de cada uma nela.'
          : ' As colunas de banco e API só aparecem depois de executar. A caixa nasce sem chave e selecionada: escolha a chave nela depois de executar.'));
      return;
    }
    const picker = h('select', { class: 'input input-sm', 'aria-label': 'Chave', onchange: (e) => { key = e.target.value; keyTouched = true; draw(); } },
      shared.map((c) => h('option', { value: c, selected: c === key }, c === suggested ? `${c} (sugerida)` : c)));
    result.replaceChildren(h('p', {}, icon('check', 13), what),
      h('label', { class: 'mi-key' }, h('span', { class: 'xb-label' }, 'Chave, em todas as fontes'), picker),
      h('p', { class: 'field-help' }, icon('wand', 12), ` Sugerida pela coluna com o mesmo nome em todas${suggested && /^(id|cod|cpf|cnpj)/i.test(suggested) ? ', que parece um identificador' : ''}. Dá para trocar depois, na caixa.`));
  };

  const base = from ? node(from) : null;
  const drawFrom = () => {
    if (!base) return;
    const moved = mode !== 'each' ? outgoingOf(base.id).length : 0;
    const name = mode === 'union' ? 'Union' : joinName();
    result.append(h('p', { class: 'field-help mi-from' }, icon('info', 12),
      ` A caixa ${base.label || 'Input Data'} fica com a #1; as outras nascem embaixo dela.`,
      moved ? ` ${moved === 1 ? 'O fio que saía dela passa' : `Os ${moved} fios que saíam dela passam`} a sair do ${name}.` : ''));
  };
  const draw = () => { drawShapes(); drawList(); drawResult(); drawFrom(); };

  const create = () => {
    placeSources(sources, mode, { at, from, key: mode === 'join' ? key : '' });
    close();
  };

  ({ close } = openDialog({
    title: `Como colocar ${sources.length} fontes no fluxo?`,
    size: 'lg',
    body: h('div', { class: 'xb-body mi-body' }, shapes,
      h('div', { class: 'xb-grid' },
        h('div', { class: 'xb-left' }, h('span', { class: 'xb-label' }, 'Fontes, na ordem'), list,
          h('p', { class: 'field-help' }, 'Use ↑ ↓ para mudar a ordem. No Join, a primeira é a base.')),
        h('div', { class: 'xb-right' }, h('span', { class: 'xb-label' }, 'Vai ficar assim'), result))),
    actions: [button({ label: 'Cancelar', onClick: () => close() }), createBtn],
  }));
  draw();
  for (const s of sources) columnsOf(s).then((c) => { cols.set(s.key, c); draw(); });
}
