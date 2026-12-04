// Desenho do fluxo inteiro em miniatura (spec 055): o minimapa do canvas e a miniatura da tela de recuperar.
// Só contas e texto SVG: recebe o fluxo por parâmetro, não depende do canvas nem do fluxo aberto.

import { NODE_W, boxPort, nodeBox } from './canvas_geometry.js';
import { toolOf } from './store.js';

const CARD_W = 260; // cartão da etapa recolhida (canvas_collapse.js)
const CARD_H = 92;

const esc = (text) => String(text).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/** Caixas escondidas por etapa recolhida (centro dentro da etapa), para um fluxo qualquer. */
export function hiddenIn(workflow) {
  const out = new Map();
  for (const c of workflow.containers || []) {
    if (!c.collapsed) continue;
    for (const n of workflow.nodes) {
      const cx = n.x + NODE_W / 2;
      const cy = n.y + 28;
      if (!out.has(n.id) && cx >= c.x && cx <= c.x + c.width && cy >= c.y && cy <= c.y + c.height) out.set(n.id, c);
    }
  }
  return out;
}

/** Retângulos do fluxo no mundo: caixas visíveis, etapas (recolhidas pelo cartão) e os limites de tudo. */
export function overviewShapes(workflow) {
  const hidden = hiddenIn(workflow);
  const boxes = new Map(workflow.nodes.map((n) => [n.id, nodeBox(n)])); // uma conta por caixa, não por fio
  const nodes = workflow.nodes.filter((n) => !hidden.has(n.id)).map((n) => ({
    id: n.id, x: n.x, y: n.y, w: boxes.get(n.id).w, h: boxes.get(n.id).h, category: toolOf(n)?.category || 'prep', disabled: Boolean(n.disabled),
  }));
  const areas = (workflow.containers || []).map((c) => ({
    id: c.id, x: c.x, y: c.y, w: c.collapsed ? CARD_W : c.width, h: c.collapsed ? CARD_H : c.height, color: c.color || '#64748b', card: Boolean(c.collapsed),
  }));
  const byId = new Map(workflow.nodes.map((n) => [n.id, n]));
  const wires = [];
  for (const e of workflow.edges) {
    const s = byId.get(e.source);
    const t = byId.get(e.target);
    if (!s || !t) continue;
    const cs = hidden.get(s.id);
    const ct = hidden.get(t.id);
    if (cs && cs === ct) continue;
    const a = cs ? { x: cs.x + CARD_W, y: cs.y + CARD_H / 2 } : boxPort(s, boxes.get(s.id), e.sourceHandle, true);
    const b = ct ? { x: ct.x, y: ct.y + CARD_H / 2 } : boxPort(t, boxes.get(t.id), e.targetHandle, false);
    wires.push([a, b, e.id]); // o id: o minimapa acha a rota do canvas (spec 055)
  }
  const all = [...nodes, ...areas];
  const bounds = all.length
    ? { x1: Math.min(...all.map((r) => r.x)), y1: Math.min(...all.map((r) => r.y)), x2: Math.max(...all.map((r) => r.x + r.w)), y2: Math.max(...all.map((r) => r.y + r.h)) }
    : { x1: 0, y1: 0, x2: 1, y2: 1 };
  return { nodes, areas, wires, bounds };
}

/** Escala e deslocamento que encaixam `b` (retângulo do mundo) em `width` × `height`: px = ox + x * scale. */
export function fitTransform(b, width, height, pad = 8) {
  const w = Math.max(1, b.x2 - b.x1);
  const hgt = Math.max(1, b.y2 - b.y1);
  const scale = Math.min((width - pad * 2) / w, (height - pad * 2) / hgt);
  return { scale, ox: (width - w * scale) / 2 - b.x1 * scale, oy: (height - hgt * scale) / 2 - b.y1 * scale };
}

/**
 * Texto SVG da miniatura, ajustado em `width` × `height` com margem. Devolve também a transformação
 * (`scale`, `ox`, `oy`) para converter entre o mundo e o desenho: px = ox + x * scale.
 */
export function overviewSvg(workflow, { width, height, pad = 8, selected = new Set(), shapes = overviewShapes(workflow), extra = null } = {}) {
  const b = extra ? {
    x1: Math.min(shapes.bounds.x1, extra.x1), y1: Math.min(shapes.bounds.y1, extra.y1),
    x2: Math.max(shapes.bounds.x2, extra.x2), y2: Math.max(shapes.bounds.y2, extra.y2),
  } : shapes.bounds;
  const { scale, ox, oy } = fitTransform(b, width, height, pad);
  const X = (x) => (ox + x * scale).toFixed(1);
  const Y = (y) => (oy + y * scale).toFixed(1);
  const S = (v) => Math.max(1.5, v * scale).toFixed(1);
  const parts = [];
  for (const a of shapes.areas) {
    parts.push(`<rect class="ov-area${a.card ? ' card' : ''}" x="${X(a.x)}" y="${Y(a.y)}" width="${S(a.w)}" height="${S(a.h)}" rx="2" style="--mc:${esc(a.color)}"/>`);
  }
  if (shapes.wires.length) {
    parts.push(`<path class="ov-wires" d="${shapes.wires.map(([p, q]) => `M${X(p.x)} ${Y(p.y)}L${X(q.x)} ${Y(q.y)}`).join('')}"/>`);
  }
  for (const n of shapes.nodes) {
    parts.push(`<rect class="ov-node${selected.has(n.id) ? ' sel' : ''}${n.disabled ? ' off' : ''}" data-node="${esc(n.id)}" x="${X(n.x)}" y="${Y(n.y)}" width="${S(n.w)}" height="${S(n.h)}" rx="1.5" style="--cat:var(--cat-${esc(n.category)})"/>`);
  }
  return { svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" aria-hidden="true">${parts.join('')}</svg>`, scale, ox, oy };
}
