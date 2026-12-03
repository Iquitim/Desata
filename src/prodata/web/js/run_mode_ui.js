// O modo do fluxo no diálogo Execução do fluxo… (spec 053, RF-5311, RF-5314): Automático, Memória e Grande volume,
// cada um com um desenho e uma frase do que muda. No Automático e no Grande volume, a lista das caixas que vão
// trabalhar com a tabela inteira, com o motivo; cada uma leva à caixa no desenho.

import { api } from './api.js';
import { h } from './dom.js';
import { icon } from './icons.js';
import { emit, select, store } from './store.js';

const SVG = 'http://www.w3.org/2000/svg';

/** Um elemento SVG com atributos (o `h` de dom.js cria HTML). */
function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
  el.append(...children.flat().filter(Boolean));
  return el;
}

const table = (x, y, w, rows, cls) => s('g', { class: cls },
  s('rect', { x, y, width: w, height: rows * 4 + 2, rx: 1.5 }),
  ...Array.from({ length: rows - 1 }, (_, i) => s('line', { x1: x, x2: x + w, y1: y + 4 * (i + 1) + 1, y2: y + 4 * (i + 1) + 1 })));

const chip = () => s('rect', { class: 'rm-chip', x: 30, y: 4, width: 34, height: 32, rx: 4 });
const arrow = (x1, y1, x2, y2) => s('path', { class: 'rm-arrow', d: `M${x1} ${y1} L${x2} ${y2}` });
const parts = (x, y) => [0, 1, 2].map((i) => s('rect', { class: 'rm-part', x: x + i * 9, y, width: 6, height: 6, rx: 1 }));

/** Os desenhos: a tabela inteira dentro da memória; as partes passando por ela; e o Automático escolhendo. */
const ART = {
  memory: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 },
    table(4, 10, 18, 5, 'rm-src'), arrow(23, 20, 29, 20), chip(), table(35, 9, 24, 6, 'rm-full'), arrow(65, 20, 71, 20), table(72, 14, 16, 3, 'rm-out')),
  large: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 },
    table(4, 10, 18, 5, 'rm-src'), arrow(23, 20, 29, 20), chip(), ...parts(34, 17), arrow(65, 20, 71, 20), table(72, 14, 16, 3, 'rm-out')),
  auto: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 },
    table(4, 10, 18, 5, 'rm-src'), s('path', { class: 'rm-arrow', d: 'M23 20 L30 20 M30 20 L36 11 M30 20 L36 29' }),
    table(40, 4, 16, 3, 'rm-full'), ...parts(39, 26).slice(0, 2), s('path', { class: 'rm-gauge', d: 'M66 26 A9 9 0 0 1 84 26' }),
    s('path', { class: 'rm-needle', d: 'M75 26 L80 19' })),
};

export const MODES = {
  auto: {
    title: 'Automático',
    text: 'Memória enquanto cabe. Quando uma fonte não cabe, o fluxo inteiro roda no grande volume, em partes.',
  },
  memory: {
    title: 'Memória',
    text: 'Cada caixa recebe a tabela inteira na memória. O mais rápido quando as tabelas cabem; se uma leitura não couber, o programa pergunta antes.',
  },
  large: {
    title: 'Grande volume',
    text: 'As caixas compatíveis leem e calculam em partes, só com as colunas e as linhas que o fluxo usa. Para tabelas maiores que a memória.',
  },
};

export const modeLabel = (mode) => `modo ${MODES[mode]?.title.toLowerCase() || 'automático'}`;

function modeCard(key, current, choose) {
  const m = MODES[key];
  return h('button', {
    type: 'button', role: 'radio', class: 'rm-mode', 'aria-checked': String(key === current), dataset: { mode: key },
    onclick: () => choose(key),
    onkeydown: (e) => {  // setas mudam a escolha, como num grupo de opções
      const keys = Object.keys(MODES);
      const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const next = keys[(keys.indexOf(key) + step + keys.length) % keys.length];
      choose(next);
      e.currentTarget.parentElement?.querySelector(`[data-mode="${next}"]`)?.focus();
    },
    tabindex: key === current ? '0' : '-1',
  },
  h('span', { class: 'rm-art', 'aria-hidden': 'true' }, ART[key]()),
  h('span', { class: 'rm-text' }, h('strong', {}, m.title, key === 'auto' ? h('span', { class: 'rm-default' }, 'padrão') : null), h('small', {}, m.text)));
}

/**
 * A seção do modo: os cartões e a lista das caixas que precisam da tabela inteira. `state.mode` muda no clique;
 * `onChange` avisa o diálogo (o resumo embaixo). `close` fecha o diálogo quando a pessoa vai até uma caixa.
 */
export function modeSection(state, { onChange, close }) {
  const cards = h('div', { class: 'rm-modes', role: 'radiogroup', 'aria-label': 'Modo de execução' });
  const whole = h('div', { class: 'rm-whole', 'aria-live': 'polite' });
  let boxes = null;  // null: ainda carregando

  const drawWhole = () => {
    whole.hidden = state.mode === 'memory';
    if (whole.hidden) return;
    if (boxes === null) {
      whole.replaceChildren(h('p', { class: 'field-help' }, 'Conferindo as caixas do fluxo…'));
      return;
    }
    if (!boxes.length) {
      whole.replaceChildren(h('p', { class: 'rm-whole-ok' }, icon('check-circle', 14), ' Todas as caixas deste fluxo leem em partes.'));
      return;
    }
    whole.replaceChildren(
      h('p', { class: 'rm-whole-title' }, icon('alert', 14),
        ` ${boxes.length === 1 ? 'Esta caixa trabalha' : `Estas ${boxes.length} caixas trabalham`} com a tabela inteira na memória:`),
      h('ul', { class: 'rm-whole-list' }, boxes.map((b) => h('li', {},
        h('button', {
          type: 'button', class: 'rm-whole-box', title: 'Mostrar a caixa no desenho',
          onclick: () => { close(); select(b.node_id); emit('reveal:node', { id: b.node_id }); },
        }, h('strong', {}, b.name), h('span', {}, b.reason))))),
      h('p', { class: 'field-help' }, 'Elas recebem a tabela já reduzida pelas caixas anteriores. Se ainda assim não couber, a execução para antes delas: filtre ou resuma antes.'));
  };
  const draw = () => {
    cards.replaceChildren(...Object.keys(MODES).map((k) => modeCard(k, state.mode, choose)));
    drawWhole();
  };
  const choose = (mode) => { state.mode = mode; draw(); onChange(); };

  draw();
  api.largeCheck(store.workflow)
    .then((res) => { boxes = res.boxes || []; drawWhole(); })
    .catch(() => { boxes = []; whole.replaceChildren(h('p', { class: 'field-help' }, 'Não foi possível conferir as caixas agora; a execução confere antes de cada uma.')); });

  const section = h('div', { class: 'run-cfg-section' },
    h('h3', { class: 'run-cfg-heading' }, 'Modo de execução'),
    cards,
    whole);
  section.redraw = draw;  // Restaurar padrão volta ao Automático
  return section;
}
