// Marcar arrastando o mouse (spec 060, RF-6021 e RF-6027): segurar e arrastar desenha um retângulo, como no Explorer
// do Windows, e marca o que ele toca. Com Ctrl, soma às já marcadas. Um clique sem arrastar continua sendo clique.

const START = 6; // pixels de movimento até virar arrasto: antes disso, é clique
const EDGE = 24; // perto da borda, a lista rola sozinha
const STEP = 14;

function scrollerOf(el) {
  for (let x = el; x && x !== document.body; x = x.parentElement) {
    const { overflowY } = getComputedStyle(x);
    if ((overflowY === 'auto' || overflowY === 'scroll') && x.scrollHeight > x.clientHeight) return x;
  }
  return el;
}

/**
 * `items()`: os elementos que podem ser marcados, com o valor em `dataset[field]`, na ordem da tela.
 * `get()` / `set(valores)`: as marcadas, na ordem. `canStart(e)`: onde o arrasto pode começar. `stopNative`: onde o
 * arrasto começa, o arrastar do navegador (levar a fonte ao canvas) não começa.
 * `hits(rect)`: quando devolve uma lista, ela vale no lugar de `items()` (uma lista que só desenha as linhas visíveis
 * conta pela posição, spec 066); null volta a `items()`.
 * `add`: o arrasto sempre soma às já marcadas, sem precisar do Ctrl (onde a caixinha fica à vista, spec 075).
 * Devolve `pending()`: há um botão apertado que ainda pode virar retângulo (para cancelar o arrastar nativo).
 */
export function attachLasso(box, { items, field = 'value', get, set, hits = () => null, canStart = () => true, stopNative = false, add = false }) {
  const band = document.createElement('div');
  band.className = 'lasso';
  let drag = null;
  let swallowClick = false;

  const at = (e) => {
    const r = box.getBoundingClientRect();
    return { x: e.clientX - r.left + box.scrollLeft, y: e.clientY - r.top + box.scrollTop };
  };

  const paint = () => {
    const p = at(drag.last);
    const rect = { l: Math.min(p.x, drag.x), t: Math.min(p.y, drag.y), r: Math.max(p.x, drag.x), b: Math.max(p.y, drag.y) };
    if (!band.isConnected) box.append(band); // a lista pode ter sido desenhada de novo
    Object.assign(band.style, { left: `${rect.l}px`, top: `${rect.t}px`, width: `${rect.r - rect.l}px`, height: `${rect.b - rect.t}px` });
    const r = box.getBoundingClientRect();
    const hit = hits(rect) || items().filter((el) => {
      const e = el.getBoundingClientRect();
      const l = e.left - r.left + box.scrollLeft;
      const t = e.top - r.top + box.scrollTop;
      return l < rect.r && l + e.width > rect.l && t < rect.b && t + e.height > rect.t;
    }).map((el) => el.dataset[field]);
    set([...drag.base, ...hit.filter((v) => !drag.base.includes(v))]);
    if (!band.isConnected) box.append(band);
  };

  const scroll = () => {
    if (!drag?.on) return;
    const r = drag.scroller.getBoundingClientRect();
    const y = drag.last.clientY;
    const dy = y < r.top + EDGE ? -STEP : y > r.bottom - EDGE ? STEP : 0;
    if (dy) {
      const before = drag.scroller.scrollTop;
      drag.scroller.scrollTop += dy;
      if (drag.scroller.scrollTop !== before) paint();
    }
    drag.timer = requestAnimationFrame(scroll);
  };

  box.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || !canStart(e)) return;
    if (stopNative) e.preventDefault(); // sem o mousedown, o navegador não começa a arrastar a fonte nem a selecionar texto
    drag = { ...at(e), id: e.pointerId, add: add || e.ctrlKey || e.metaKey, on: false, last: e, base: [] };
  });
  box.addEventListener('pointermove', (e) => {
    if (!drag) return;
    if (!(e.buttons & 1)) { end(); return; } // soltou fora da janela, antes da captura: acabou (RF-7504)
    drag.last = e;
    if (!drag.on) {
      const p = at(e);
      if (Math.hypot(p.x - drag.x, p.y - drag.y) < START) return;
      drag.on = true;
      drag.base = drag.add ? [...get()] : [];
      drag.scroller = scrollerOf(box);
      try { box.setPointerCapture(drag.id); } catch { /* o ponteiro já saiu */ }
      box.classList.add('lassoing');
      window.getSelection?.()?.removeAllRanges();
      drag.timer = requestAnimationFrame(scroll);
    }
    e.preventDefault();
    paint();
  });
  const end = () => {
    if (drag?.on) {
      cancelAnimationFrame(drag.timer);
      swallowClick = true; // o clique que o navegador manda ao soltar não abre nem escolhe nada
      setTimeout(() => { swallowClick = false; }, 0);
    }
    band.remove();
    box.classList.remove('lassoing');
    drag = null;
  };
  // Sem isto, os primeiros pixels do arrasto selecionam o texto das linhas (RF-7504).
  box.addEventListener('selectstart', (e) => { if (drag) e.preventDefault(); });
  box.addEventListener('pointerup', end);
  box.addEventListener('pointercancel', end);
  box.addEventListener('click', (e) => { if (swallowClick) { e.stopPropagation(); e.preventDefault(); swallowClick = false; } }, true);
  return { pending: () => Boolean(drag) };
}

/**
 * Shift+↓ / Shift+↑ (spec 060): marca do ponto de partida até onde o foco chegou, como no Explorer. `keys`: os valores
 * na ordem da tela que podem ser marcados; `state`: guarda o ponto de partida e o que já estava marcado antes.
 */
export function rangeFrom(state, keys, from, to, marked) {
  if (!keys.includes(to)) return marked; // passou por uma que não pode ser marcada: fica como está
  if (!state.anchor || !keys.includes(state.anchor)) {
    state.anchor = keys.includes(from) ? from : to;
    state.base = marked.filter((k) => k !== state.anchor);
  }
  const [a, b] = [keys.indexOf(state.anchor), keys.indexOf(to)].sort((x, y) => x - y);
  const range = a < 0 || b < 0 ? [to] : keys.slice(a, b + 1);
  return [...state.base, ...range.filter((k) => !state.base.includes(k))];
}
