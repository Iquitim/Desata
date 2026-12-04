// Minimapa do canvas (spec 055, RF-5501..5505): o fluxo inteiro em miniatura no canto, com o retângulo da área
// visível. Clicar leva até o ponto, arrastar o retângulo anda pela tela, a roda dá zoom e o teclado também navega.
// Por padrão só aparece quando há caixa longe do fluxo (RF-5503, revisado: "polui muito"); Exibir → Minimapa liga o
// modo sempre, em que ele aparece sempre que o fluxo não cabe na tela.

import { distantGroups } from './canvas_distant.js';
import { edgeBend } from './canvas_geometry.js';
import { els, view } from './canvas_state.js';
import { cachedRoutes } from './canvas_wires.js';
import { h, persist, storage } from './dom.js';
import { fitTransform, overviewShapes } from './flow_overview.js';
import { icon } from './icons.js';
import { emit, on, store } from './store.js';

const KEY = 'prodata.view.minimap.sempre';
const W = 200;
const H = 140;
const STEP = 80; // px de tela por toque de seta

let always = storage(KEY, false) === true; // modo sempre: vem desligado (RF-5503)
let dismissed = ''; // caixas longe que a pessoa já dispensou com o ×
let distantKey = '';
let distantVersion = -1;
let host = null;
let mapEl = null;
let rect = null;
let shapes = null;
let wires = null; // Path2D dos fios, no mundo, refeito junto com as formas
let wireCount = { routed: 0, curved: 0 };
let tf = null; // { scale, ox, oy } do último desenho
let drawnKey = '';
let frame = 0;
let shapesDirty = true;
let shapesVersion = 0;
let blink = false;
let blinkTimer = 0;
const colors = new Map(); // cor do tema (ou da etapa) → rgb, refeito a cada troca de tema
let running = null;
let actions = { panBy: () => {}, zoomAt: () => {} };

/** Modo sempre ligado (Exibir → Minimapa). Sem ele, o minimapa só aparece com caixa longe. */
export const minimapOn = () => always;

export function setMinimap(on_) {
  always = Boolean(on_);
  dismissed = '';
  persist(KEY, always);
  emit('minimap');
  schedule();
}

/** Área do mundo que a tela mostra agora. */
function visibleWorld() {
  const r = els.viewport.getBoundingClientRect();
  return { x1: -view.x / view.zoom, y1: -view.y / view.zoom, x2: (r.width - view.x) / view.zoom, y2: (r.height - view.y) / view.zoom };
}

function selectedIds() {
  const s = store.selection || {};
  return new Set([...(s.nodeIds || []), s.nodeId].filter(Boolean));
}

/** O fluxo não cabe na tela (ou há caixa fora dela): o minimapa tem o que mostrar. */
export function flowOverflows() {
  const wf = store.workflow;
  if (!wf || !els.viewport) return false;
  if (shapesDirty || !shapes) { shapes = overviewShapes(wf); wires = wirePath(shapes); shapesDirty = false; shapesVersion += 1; }
  if (!shapes.nodes.length && !shapes.areas.length) return false;
  const v = visibleWorld();
  const b = shapes.bounds;
  return b.x1 < v.x1 || b.y1 < v.y1 || b.x2 > v.x2 || b.y2 > v.y2;
}

const near = (p, q) => Math.abs(p.x - q.x) < 1 && Math.abs(p.y - q.y) < 1;

/** Os fios no estilo de Exibir → Fios (RF-5501, revisado): as mesmas rotas do canvas, que ele já calculou, ou a mesma
 * curva. Rota cujas pontas não batem com as de agora (caixa no meio do arrasto) fica curva até soltar, como no canvas.
 * As pontas vêm das formas (as mesmas portas do canvas, já calculadas); um Path2D só, montado direto (sem texto de SVG
 * para interpretar) e desenhado de uma vez. Os cantos arredondados da rota não aparecem nesta escala. */
function wirePath(sh) {
  const routes = cachedRoutes();
  const path = new Path2D();
  wireCount = { routed: 0, curved: 0 };
  for (const [a, b, id] of sh.wires) {
    let route = routes.get(id);
    if (route && !(near(route[0], a) && near(route[route.length - 1], b))) route = null;
    if (route) {
      path.moveTo(route[0].x, route[0].y);
      for (let i = 1; i < route.length; i++) path.lineTo(route[i].x, route[i].y);
    } else { // a mesma curva do canvas (curve, em canvas_geometry.js)
      const dx = edgeBend(a, b);
      path.moveTo(a.x, a.y);
      path.bezierCurveTo(a.x + dx, a.y, b.x - dx, b.y, b.x, b.y);
    }
    wireCount[route ? 'routed' : 'curved'] += 1;
  }
  return wireCount.routed + wireCount.curved ? path : null;
}

/** Nunca cobre a barra do canvas (RF-5504): se ela chega no canto direito, o minimapa sobe acima dela. */
function place() {
  const bar = document.getElementById('canvasToolbar');
  const r = els.viewport.getBoundingClientRect();
  let bottom = 12;
  if (bar?.classList.contains('floating') && bar.offsetParent) {
    const b = bar.getBoundingClientRect();
    if (b.right > r.right - 12 - W - 10 && b.bottom > r.bottom - 12 - H - 10) bottom = Math.round(r.bottom - b.top + 8);
  }
  host.style.bottom = `${bottom}px`;
}

/** Cor resolvida (variável do tema, nome ou hex) para o canvas 2D, que não entende var(). */
function color(value) {
  if (!colors.has(value)) {
    mapEl.style.color = value;
    colors.set(value, getComputedStyle(mapEl).color);
  }
  return colors.get(value);
}

/** Desenha no canvas 2D: 300 caixas em bem menos de 2 ms (RF-5505), o que o SVG não alcançava. */
function paint(sel) {
  const dpr = window.devicePixelRatio || 1;
  if (mapEl.width !== W * dpr) { mapEl.width = W * dpr; mapEl.height = H * dpr; }
  const ctx = mapEl.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const { scale, ox, oy } = tf;
  const X = (x) => ox + x * scale;
  const Y = (y) => oy + y * scale;
  const S = (v) => Math.max(1.5, v * scale);
  for (const a of shapes.areas) {
    ctx.fillStyle = color(a.color);
    ctx.globalAlpha = a.card ? 0.28 : 0.1;
    ctx.fillRect(X(a.x), Y(a.y), S(a.w), S(a.h));
    ctx.globalAlpha = a.card ? 1 : 0.45;
    ctx.strokeStyle = ctx.fillStyle;
    ctx.lineWidth = 1;
    ctx.strokeRect(X(a.x) + 0.5, Y(a.y) + 0.5, S(a.w) - 1, S(a.h) - 1);
  }
  if (wires) { // no mundo, com a escala do minimapa: o traço continua com 1 px na tela
    ctx.save();
    ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * ox, dpr * oy);
    ctx.globalAlpha = 0.75;
    ctx.strokeStyle = color('var(--border-strong)');
    ctx.lineWidth = 1 / scale;
    ctx.stroke(wires);
    ctx.restore();
  }
  const accent = color('var(--accent)');
  for (const n of shapes.nodes) {
    const now = n.id === running;
    ctx.globalAlpha = n.disabled ? 0.4 : now && blink ? 0.35 : 0.9;
    ctx.fillStyle = sel.has(n.id) || now ? accent : color(`var(--cat-${n.category})`);
    ctx.fillRect(X(n.x), Y(n.y), S(n.w), S(n.h));
  }
  ctx.globalAlpha = 1;
}

/** Contagem do que está desenhado (conferência de tela). */
export const minimapStats = () => ({ nodes: shapes?.nodes.length || 0, areas: shapes?.areas.length || 0, wires: { ...wireCount }, visible: Boolean(host && !host.hidden) });

function draw() {
  frame = 0;
  if (!host || !store.workflow) return;
  const overflow = flowOverflows();
  if (distantVersion !== shapesVersion) {
    distantVersion = shapesVersion;
    distantKey = distantGroups().map((g) => [...g.nodes, ...g.containers].join(',')).join('|');
  }
  // Automático: só com caixa longe que a pessoa não dispensou. Modo sempre: sempre que o fluxo não cabe.
  const show = overflow && (always || (Boolean(distantKey) && distantKey !== dismissed));
  host.hidden = !show;
  if (!show) return;
  place();
  const v = visibleWorld();
  // A área visível entra na conta: quem andou para longe do fluxo ainda vê onde está.
  const b = shapes.bounds;
  const union = { x1: Math.min(b.x1, v.x1), y1: Math.min(b.y1, v.y1), x2: Math.max(b.x2, v.x2), y2: Math.max(b.y2, v.y2) };
  const sel = selectedIds();
  const key = [Math.round(union.x1), Math.round(union.y1), Math.round(union.x2), Math.round(union.y2), [...sel].join(','), running, blink, shapesVersion, document.documentElement.dataset.theme || ''].join('|');
  if (key !== drawnKey) {
    tf = fitTransform(union, W, H, 6);
    paint(sel);
    drawnKey = key;
  }
  const x = tf.ox + v.x1 * tf.scale;
  const y = tf.oy + v.y1 * tf.scale;
  Object.assign(rect.style, {
    left: `${x}px`, top: `${y}px`, width: `${Math.max(6, (v.x2 - v.x1) * tf.scale)}px`, height: `${Math.max(6, (v.y2 - v.y1) * tf.scale)}px`,
  });
}

function schedule() {
  if (!frame) frame = requestAnimationFrame(draw);
}

/** Desenha agora (conferência de desempenho, RF-5505). */
export function drawMinimapNow() {
  shapesDirty = true;
  drawnKey = '';
  draw();
}

/** Ponto do minimapa (px dentro dele) → mundo. */
const toWorldPoint = (px, py) => ({ x: (px - tf.ox) / tf.scale, y: (py - tf.oy) / tf.scale });

function centerOn(world) {
  const r = els.viewport.getBoundingClientRect();
  actions.panBy(r.width / 2 - (view.x + world.x * view.zoom), r.height / 2 - (view.y + world.y * view.zoom));
}

function onPointerDown(e) {
  if (e.button !== 0 || !tf) return;
  e.preventDefault();
  e.stopPropagation();
  const box = mapEl.getBoundingClientRect();
  if (e.target !== rect) centerOn(toWorldPoint(e.clientX - box.left, e.clientY - box.top));
  let last = { x: e.clientX, y: e.clientY };
  host.classList.add('dragging');
  host.setPointerCapture(e.pointerId);
  const move = (ev) => {
    const dx = (ev.clientX - last.x) / tf.scale;
    const dy = (ev.clientY - last.y) / tf.scale;
    last = { x: ev.clientX, y: ev.clientY };
    actions.panBy(-dx * view.zoom, -dy * view.zoom);
  };
  const up = () => {
    host.classList.remove('dragging');
    host.removeEventListener('pointermove', move);
    host.removeEventListener('pointerup', up);
    host.removeEventListener('pointercancel', up);
  };
  host.addEventListener('pointermove', move);
  host.addEventListener('pointerup', up);
  host.addEventListener('pointercancel', up);
}

function onWheel(e) {
  if (!tf) return;
  e.preventDefault();
  e.stopPropagation();
  const box = mapEl.getBoundingClientRect();
  actions.zoomAt(toWorldPoint(e.clientX - box.left, e.clientY - box.top), e.deltaY < 0 ? 1.15 : 1 / 1.15);
}

function onKey(e) {
  const moves = { ArrowLeft: [STEP, 0], ArrowRight: [-STEP, 0], ArrowUp: [0, STEP], ArrowDown: [0, -STEP] };
  if (moves[e.key]) {
    e.preventDefault();
    e.stopPropagation();
    actions.panBy(...moves[e.key]);
  } else if (e.key === '+' || e.key === '=' || e.key === '-') {
    e.preventDefault();
    e.stopPropagation();
    const v = visibleWorld();
    actions.zoomAt({ x: (v.x1 + v.x2) / 2, y: (v.y1 + v.y2) / 2 }, e.key === '-' ? 1 / 1.2 : 1.2);
  }
}

/** `opts.panBy(dx, dy)` anda a tela em px; `opts.zoomAt(pontoDoMundo, fator)` dá zoom centrado no ponto. */
export function initMinimap(root, opts) {
  actions = opts;
  mapEl = h('canvas', { class: 'minimap-map', width: W, height: H });
  rect = h('div', { class: 'minimap-view', title: 'Arraste para andar pela tela' });
  const hide = h('button', {
    type: 'button', class: 'minimap-hide', title: 'Esconder o minimapa (volta quando outra caixa ficar longe)', 'aria-label': 'Esconder o minimapa',
    onclick: (e) => {
      e.stopPropagation();
      if (always) setMinimap(false);
      else { dismissed = distantKey; schedule(); }
    },
    onpointerdown: (e) => e.stopPropagation(),
  }, icon('x', 11));
  host = h('div', {
    class: 'minimap', hidden: true, tabindex: '0', role: 'application',
    'aria-label': 'Minimapa do fluxo: clique para ir até um ponto, arraste o retângulo ou use as setas para andar pela tela',
    onpointerdown: (e) => { if (!e.target.closest('button')) onPointerDown(e); },
    onkeydown: onKey,
    ondblclick: (e) => e.stopPropagation(),
  }, h('div', { class: 'minimap-body' }, mapEl, rect, hide));
  host.addEventListener('wheel', onWheel, { passive: false });
  root.append(host);
  const reshape = () => { shapesDirty = true; schedule(); };
  on('zoom', schedule);
  on('workflow:loaded', reshape);
  on('workflow:changed', reshape);
  on('selection', schedule);
  on('wires', reshape);
  on('canvas:moved', reshape); // caixas arrastadas
  on('canvas:running', (id) => {
    running = id;
    clearInterval(blinkTimer);
    blink = false;
    // A caixa da vez pisca suave no minimapa; com "reduzir movimento", só fica destacada.
    if (id && !matchMedia('(prefers-reduced-motion: reduce)').matches) blinkTimer = setInterval(() => { blink = !blink; schedule(); }, 600);
    schedule();
  });
  new MutationObserver(() => { colors.clear(); drawnKey = ''; schedule(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { colors.clear(); drawnKey = ''; schedule(); });
  on('focus', schedule); // a barra muda de lugar no modo foco
  window.addEventListener('resize', schedule);
  new ResizeObserver(schedule).observe(root);
  schedule();
}
