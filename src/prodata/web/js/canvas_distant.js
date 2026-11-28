// Caixa distante (spec 055, RF-5511..5517): caixa (ou grupo de caixas próximas entre si) que ficou longe do resto do
// fluxo, quase sempre por um arraste sem querer. O canvas mostra um selo na borda apontando para ela, avisa ao soltar
// e oferece Trazer para perto; Ajustar à tela enquadra o resto sem encolher tudo até virar um ponto.

import { CARD_H, CARD_W, hiddenNodes } from './canvas_collapse.js';
import { nodeHeight, nodeWidth } from './canvas_geometry.js';
import { els, view } from './canvas_state.js';
import { h, persist, storage } from './dom.js';
import { icon } from './icons.js';
import { mutate, on, store } from './store.js';
import { toast } from './ui.js';

export const MIN_GAP = 2400; // px do mundo
const SCREENS = 3; // larguras de tela no zoom 100%
const GRID = 20;
const ROOM = 60; // folga ao colocar perto

let badges = null;
let frame = 0;
let cache = { key: '', groups: [] };
let actions = { revealRect: () => {} };

/** Limite do critério, em px do mundo: 3 larguras de tela no zoom 100%, nunca menos de 2.400 px (RF-5511). */
export function distantGap() {
  const width = els.viewport?.getBoundingClientRect().width || 1200;
  return Math.max(MIN_GAP, SCREENS * width);
}

/** Itens do canvas: caixas visíveis e cartões de etapas recolhidas (que levam as caixas de dentro). */
function items(workflow) {
  const hidden = hiddenNodes();
  const out = workflow.nodes.filter((n) => !hidden.has(n.id)).map((n) => ({
    nodes: [n.id], containers: [], x1: n.x, y1: n.y, x2: n.x + nodeWidth(n), y2: n.y + nodeHeight(n),
  }));
  for (const c of workflow.containers || []) {
    if (!c.collapsed) continue;
    const inside = [...hidden].filter(([, owner]) => owner === c).map(([id]) => id);
    out.push({ nodes: inside, containers: [c.id], x1: c.x, y1: c.y, x2: c.x + CARD_W, y2: c.y + CARD_H });
  }
  return out;
}

const gapBetween = (a, b) => Math.hypot(Math.max(0, a.x1 - b.x2, b.x1 - a.x2), Math.max(0, a.y1 - b.y2, b.y1 - a.y2));

const boundsOf = (list) => ({
  x1: Math.min(...list.map((r) => r.x1)), y1: Math.min(...list.map((r) => r.y1)),
  x2: Math.max(...list.map((r) => r.x2)), y2: Math.max(...list.map((r) => r.y2)),
});

/**
 * Grupos distantes: itens agrupados por proximidade (distância menor que o limite); o maior grupo é o fluxo; os
 * outros, com menos da metade das caixas e longe dele, são distantes. Cada um: { nodes, containers, items, rect, gap }.
 */
export function distantGroups(workflow = store.workflow) {
  if (!workflow?.nodes.length) return [];
  const limit = distantGap();
  const key = `${limit}|${JSON.stringify(workflow.nodes.map((n) => [n.x, n.y, n.collapsed]))}|${JSON.stringify((workflow.containers || []).map((c) => [c.x, c.y, c.width, c.height, c.collapsed]))}`;
  if (key === cache.key) return cache.groups;
  const list = items(workflow);
  const parent = list.map((_, i) => i);
  const find = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  for (let i = 0; i < list.length; i += 1) {
    for (let j = i + 1; j < list.length; j += 1) if (gapBetween(list[i], list[j]) < limit) parent[find(i)] = find(j);
  }
  const groups = new Map();
  list.forEach((it, i) => { const r = find(i); groups.set(r, [...(groups.get(r) || []), it]); });
  const all = [...groups.values()].map((its) => ({
    items: its, nodes: its.flatMap((it) => it.nodes), containers: its.flatMap((it) => it.containers), rect: boundsOf(its),
  }));
  const count = (g) => g.nodes.length + g.containers.length;
  all.sort((a, b) => count(b) - count(a));
  const total = workflow.nodes.length;
  const [main, ...rest] = all;
  const out = main ? rest.filter((g) => g.nodes.length * 2 < total).map((g) => ({
    ...g, gap: Math.min(...g.items.flatMap((a) => main.items.map((b) => gapBetween(a, b)))), main,
  })) : [];
  cache = { key, groups: out };
  return out;
}

/** Retângulo do fluxo sem os grupos distantes (Ajustar à tela, RF-5517). */
export function mainRect() {
  const groups = distantGroups();
  return groups.length ? groups[0].main.rect : null;
}

const screens = (gap) => Math.max(1, Math.round(gap / ((els.viewport?.getBoundingClientRect().width || 1200) / view.zoom || 1200)));

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const label = (g) => plural(g.nodes.length || g.containers.length, g.nodes.length ? 'caixa' : 'etapa', g.nodes.length ? 'caixas' : 'etapas');

/** Ponto livre perto do fluxo para o grupo inteiro: à direita da caixa mais próxima, sem cobrir caixas nem etapas. */
export function nearSpot(group, workflow = store.workflow) {
  const target = group.main.items.reduce((best, it) => {
    const d = Math.min(...group.items.map((g) => gapBetween(g, it)));
    return !best || d < best.d ? { it, d } : best;
  }, null).it;
  const w = group.rect.x2 - group.rect.x1;
  const hgt = group.rect.y2 - group.rect.y1;
  const moving = new Set(group.nodes);
  const blocks = [
    ...workflow.nodes.filter((n) => !moving.has(n.id)).map((n) => ({ x1: n.x, y1: n.y, x2: n.x + nodeWidth(n), y2: n.y + nodeHeight(n) })),
    ...(workflow.containers || []).filter((c) => !group.containers.includes(c.id))
      .map((c) => ({ x1: c.x, y1: c.y, x2: c.x + (c.collapsed ? CARD_W : c.width), y2: c.y + (c.collapsed ? CARD_H : c.height) })),
  ];
  const free = (x, y) => blocks.every((b) => x + w + ROOM / 2 <= b.x1 || x - ROOM / 2 >= b.x2 || y + hgt + ROOM / 2 <= b.y1 || y - ROOM / 2 >= b.y2);
  const snap = (v) => Math.round(v / GRID) * GRID;
  const x0 = snap(target.x2 + ROOM);
  const y0 = snap(target.y1);
  // Procura em anéis: à direita primeiro, depois abaixo e acima, cada vez um pouco mais longe.
  for (let ring = 0; ring < 60; ring += 1) {
    const d = ring * GRID * 3;
    for (const [x, y] of [[x0 + d, y0], [x0, y0 + d], [x0, y0 - d], [x0 + d, y0 + d], [x0 + d, y0 - d]]) {
      if (free(x, y)) return { x, y };
    }
  }
  return { x: snap(group.main.rect.x2 + ROOM), y: snap(group.main.rect.y1) };
}

/** Desloca o grupo (caixas e etapas recolhidas, mantendo o desenho entre elas) até o ponto. */
function moveGroup(wf, group, spot) {
  const dx = spot.x - group.rect.x1;
  const dy = spot.y - group.rect.y1;
  const ids = new Set(group.nodes);
  for (const n of wf.nodes) if (ids.has(n.id)) { n.x += dx; n.y += dy; }
  for (const c of wf.containers || []) if (group.containers.includes(c.id)) { c.x += dx; c.y += dy; }
  return { x1: spot.x, y1: spot.y, x2: spot.x + group.rect.x2 - group.rect.x1, y2: spot.y + group.rect.y2 - group.rect.y1 };
}

function flash(ids) {
  requestAnimationFrame(() => {
    for (const id of ids) {
      const el = els.nodes?.querySelector(`.node[data-id="${CSS.escape(id)}"]`);
      if (!el) continue;
      el.classList.remove('distant-flash');
      void el.offsetWidth;
      el.classList.add('distant-flash');
      setTimeout(() => el.classList.remove('distant-flash'), 1400);
    }
  });
}

/** Trazer para perto (RF-5515): um Ctrl+Z desfaz; a tela vai até lá e as caixas piscam uma vez. */
export function bringNear(group) {
  const spot = nearSpot(group);
  let placed = null;
  mutate((wf) => { placed = moveGroup(wf, group, spot); }, { structural: true });
  cache.key = '';
  if (placed) actions.revealRect(placed);
  flash(group.nodes);
}

/** Reunir caixas distantes (RF-5516): todas de uma vez, num único Ctrl+Z. */
export function gatherDistant() {
  const groups = distantGroups();
  if (!groups.length) return 0;
  const moved = [];
  mutate((wf) => {
    for (const g of groups) {
      const fresh = distantGroups(wf).find((x) => x.nodes[0] === g.nodes[0] || x.containers[0] === g.containers[0]) || g;
      moveGroup(wf, fresh, nearSpot(fresh, wf));
      cache.key = '';
      moved.push(...g.nodes);
    }
  }, { structural: true });
  cache.key = '';
  const main = mainRect() || distantGroups()[0]?.rect;
  if (main) actions.revealRect(main);
  flash(moved);
  toast(`${plural(groups.length, 'grupo reunido', 'grupos reunidos')} ao fluxo`, { kind: 'success', detail: 'Ctrl+Z desfaz.' });
  return groups.length;
}

export const gatherReason = () => (distantGroups().length ? '' : 'nenhuma caixa está longe do fluxo');

/** Leva a tela até as caixas (e etapas) indicadas, onde quer que estejam agora. */
function revealIds(ids) {
  const set = new Set(ids);
  const wf = store.workflow;
  const rects = [
    ...wf.nodes.filter((n) => set.has(n.id)).map((n) => ({ x1: n.x, y1: n.y, x2: n.x + nodeWidth(n), y2: n.y + nodeHeight(n) })),
    ...(wf.containers || []).filter((c) => set.has(c.id)).map((c) => ({ x1: c.x, y1: c.y, x2: c.x + (c.collapsed ? CARD_W : c.width), y2: c.y + (c.collapsed ? CARD_H : c.height) })),
  ];
  if (rects.length) actions.revealRect(boundsOf(rects));
}

/** Depois de soltar um arraste (RF-5513): se o que foi solto ficou distante, avisa com Desfazer e Trazer para perto. */
export function afterDrop(ids, undo) {
  cache.key = '';
  const set = new Set(ids);
  const group = distantGroups().find((g) => g.nodes.some((id) => set.has(id)) || g.containers.some((id) => set.has(id)));
  if (!group) return;
  toast(`${label(group)[0].toUpperCase()}${label(group).slice(1)} ficou longe do resto do fluxo`, {
    kind: 'warn',
    detail: `Está a ${plural(screens(group.gap), 'tela', 'telas')} de distância. Se foi sem querer, traga de volta.`,
    timeout: 9000,
    actions: [
      { label: 'Desfazer', icon: 'undo', onClick: () => { undo(); revealIds(ids); } },
      { label: 'Trazer para perto', icon: 'target', primary: true, onClick: () => bringNear(group) },
    ],
  });
}

/** Limite do arrastar até a borda (RF-5514): a tela anda até 1 tela além do fim do fluxo e desacelera. */
export function panLimit(vx, vy, r, movingIds) {
  const wf = store.workflow;
  const moving = new Set(movingIds);
  const rest = wf.nodes.filter((n) => !moving.has(n.id));
  if (!rest.length) return [vx, vy, false];
  const left = Math.min(...rest.map((n) => n.x)) * view.zoom + view.x + r.left;
  const top = Math.min(...rest.map((n) => n.y)) * view.zoom + view.y + r.top;
  const right = Math.max(...rest.map((n) => n.x + nodeWidth(n))) * view.zoom + view.x + r.left;
  const bottom = Math.max(...rest.map((n) => n.y + nodeHeight(n))) * view.zoom + view.y + r.top;
  // Quanto ainda dá para andar em cada sentido (px de tela): o fluxo pode sair da tela por até 1 tela.
  const room = { right: r.right + r.width - left, left: right - (r.left - r.width), down: r.bottom + r.height - top, up: bottom - (r.top - r.height) };
  // Desacelera perto do limite; abaixo de meio pixel por quadro, para de vez (e a dica pode aparecer).
  const ease = (speed, space, size) => { const v = space <= 0 ? 0 : speed * Math.min(1, space / (size * 0.35)); return v < 0.5 ? 0 : v; };
  const nx = vx > 0 ? ease(vx, room.right - r.width, r.width) : vx < 0 ? -ease(-vx, room.left - r.width, r.width) : 0;
  const ny = vy > 0 ? ease(vy, room.down - r.height, r.height) : vy < 0 ? -ease(-vy, room.up - r.height, r.height) : 0;
  const hit = (vx && !nx) || (vy && !ny);
  return [nx, ny, hit];
}

/** Dica na primeira vez que o limite do arraste é alcançado. */
export function limitTip() {
  const key = 'prodata.tips.arraste_limite';
  if (storage(key, false)) return;
  persist(key, true);
  toast('A tela para aqui para a caixa não se perder', { detail: 'Solte e arraste de novo para levar a caixa mais longe.', timeout: 7000 });
}

// ---------------------------------------------------------------- selo na borda (RF-5512)

function drawBadges() {
  frame = 0;
  if (!badges || !store.workflow) return;
  const groups = distantGroups();
  const r = els.viewport.getBoundingClientRect();
  const vis = { x1: -view.x / view.zoom, y1: -view.y / view.zoom, x2: (r.width - view.x) / view.zoom, y2: (r.height - view.y) / view.zoom };
  const cx = r.width / 2;
  const cy = r.height / 2;
  const out = [];
  for (const g of groups) {
    const g2 = g.rect;
    const onScreen = g2.x2 > vis.x1 && g2.x1 < vis.x2 && g2.y2 > vis.y1 && g2.y1 < vis.y2;
    if (onScreen) continue;
    // Direção do centro da tela até o centro do grupo, cortada na borda (com folga para o selo).
    const gx = ((g2.x1 + g2.x2) / 2) * view.zoom + view.x;
    const gy = ((g2.y1 + g2.y2) / 2) * view.zoom + view.y;
    const dx = gx - cx;
    const dy = gy - cy;
    const k = Math.min(Math.abs((cx - 110) / (dx || 1e-6)), Math.abs((cy - 34) / (dy || 1e-6)));
    const x = cx + dx * k;
    const y = cy + dy * k;
    const angle = (Math.atan2(dy, dx) * 180) / Math.PI;
    out.push(h('div', { class: 'distant-badge', style: { left: `${x}px`, top: `${y}px` }, role: 'group', 'aria-label': `${label(g)} longe do fluxo` },
      h('button', {
        type: 'button', class: 'distant-go', title: `Ir até ${label(g) === '1 caixa' ? 'ela' : 'elas'} (a ${plural(screens(g.gap), 'tela', 'telas')} do fluxo)`,
        onclick: () => actions.revealRect(g.rect),
      }, h('span', { class: 'distant-arrow', style: { transform: `rotate(${angle + 90}deg)` } }, icon('arrow-up', 13)), `${label(g)} longe`),
      h('button', { type: 'button', class: 'distant-bring', title: 'Trazer para perto do fluxo (Ctrl+Z desfaz)', onclick: () => bringNear(g) }, icon('target', 13), 'Trazer')));
  }
  badges.replaceChildren(...out);
  avoidOverlays(r);
}

/** O selo nunca fica embaixo do minimapa nem da barra do canvas: sobe acima deles (ou vai para o lado). */
function avoidOverlays(r) {
  const blockers = [els.viewport.querySelector('.minimap:not([hidden])'), document.getElementById('canvasToolbar')]
    .filter((el) => el?.offsetParent).map((el) => el.getBoundingClientRect());
  for (const badge of badges.children) {
    for (let pass = 0; pass < 3; pass += 1) {
      const b = badge.getBoundingClientRect();
      const hit = blockers.find((o) => b.left < o.right + 6 && b.right > o.left - 6 && b.top < o.bottom + 6 && b.bottom > o.top - 6);
      if (!hit) break;
      const top = parseFloat(badge.style.top);
      const left = parseFloat(badge.style.left);
      // Perto do rodapé: sobe acima do obstáculo; senão, vai para o lado de fora dele.
      if (b.bottom > r.bottom - (r.height / 3)) badge.style.top = `${top - (b.bottom - hit.top) - 10}px`;
      else badge.style.left = `${left - (b.right - hit.left) - 10}px`;
    }
  }
}

function schedule() {
  if (!frame) frame = requestAnimationFrame(drawBadges);
}

/** `opts.revealRect(rect)` leva a tela até um retângulo do mundo. */
export function initDistant(root, opts) {
  actions = opts;
  badges = h('div', { class: 'distant-badges' });
  for (const type of ['pointerdown', 'dblclick', 'wheel']) badges.addEventListener(type, (e) => e.stopPropagation());
  root.append(badges);
  on('zoom', schedule);
  on('workflow:loaded', () => { cache.key = ''; schedule(); });
  on('workflow:changed', schedule);
  window.addEventListener('resize', () => { cache.key = ''; schedule(); });
}
