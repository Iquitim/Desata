// Onde abrir um painel ao lado de um botão (spec 069, RF-6901): com o tamanho medido, nunca um número de cabeça.
// Embaixo, se couber; senão, em cima; senão, encostado na borda, rolando por dentro.

const EDGE = 8;

/** A conta, sem tela: `anchor` é o retângulo do botão; `size`, o do painel; `view`, o da janela. */
export function popoverSpot(anchor, size, view, gap = 4) {
  const left = Math.max(EDGE, Math.min(anchor.left, view.width - size.width - EDGE));
  const room = view.height - 2 * EDGE;
  const below = anchor.bottom + gap;
  const above = anchor.top - gap - size.height;
  if (below + size.height <= view.height - EDGE) return { left, top: below, maxHeight: room };
  if (above >= EDGE) return { left, top: above, maxHeight: room };
  return { left, top: Math.max(EDGE, view.height - EDGE - size.height), maxHeight: room };
}

/** Põe `el` (position: fixed, já na página) ao lado de `anchor`. Chame de novo quando o conteúdo mudar de altura. */
export function placeBeside(el, anchor) {
  el.style.maxHeight = '';
  const size = { width: el.offsetWidth, height: el.offsetHeight };
  const spot = popoverSpot(anchor.getBoundingClientRect(), size, { width: innerWidth, height: innerHeight });
  Object.assign(el.style, { left: `${spot.left}px`, top: `${spot.top}px`, maxHeight: `${spot.maxHeight}px` });
}

/** Onde pendurar o painel: dentro da janela aberta que contém o botão, ou ela o esconderia. */
export const popoverHost = (anchor) => anchor.closest('dialog') || document.body;
