// Como ler um texto fora do comum (spec 065, RF-6543 e RF-6545): a régua da largura fixa e a árvore do XML.
// A régua mostra as primeiras linhas do arquivo com as posições; clicar põe ou tira um corte, arrastar move, e cada
// faixa vira uma coluna com nome e tipo. Sem colunas escolhidas, a leitura usa os cortes sugeridos pelo programa.

import { api } from './api.js';
import { button, h } from './dom.js';
import { registerWidget } from './fields.js';
import { icon } from './icons.js';
import { openDialog, toastError } from './ui.js';

const SHOWN = 30;
const TYPES = { texto: 'Texto', numero: 'Número', data: 'Data' };

let charWidth = 0;
function measure(host) {
  if (charWidth) return charWidth;
  const probe = h('span', { class: 'fr-probe' }, '0'.repeat(50));
  host.append(probe);
  charWidth = probe.getBoundingClientRect().width / 50 || 7.2;
  probe.remove();
  return charWidth;
}

/** Colunas a partir dos inícios (1 = primeira posição), guardando o nome e o tipo de quem começa no mesmo lugar. */
function columnsFrom(starts, width, before) {
  const sorted = [...new Set(starts)].filter((p) => p >= 1).sort((a, b) => a - b);
  const kept = sorted.map((start) => before.find((c) => c.inicio === start));
  const used = new Set(kept.filter(Boolean).map((c) => c.nome));
  let n = 0;
  const fresh = () => { do n += 1; while (used.has(`coluna_${n}`)); used.add(`coluna_${n}`); return `coluna_${n}`; };
  return sorted.map((start, i) => {
    const end = i + 1 < sorted.length ? sorted[i + 1] - 1 : Math.max(start, width);
    return { nome: kept[i]?.nome || fresh(), inicio: start, tamanho: end - start + 1, tipo: kept[i]?.tipo || 'texto' };
  });
}

function pasteLayout(onDone) {
  const area = h('textarea', { class: 'input mono', rows: 10, spellcheck: false, placeholder: 'cpf, 1, 11\nnome, 12, 20\nvalor, 32, 10\ndata, 42, 8', 'aria-label': 'Leiaute' });
  const error = h('p', { class: 'field-warn', hidden: true });
  const { close } = openDialog({
    title: 'Colar leiaute',
    size: 'sm',
    body: h('div', { class: 'stack-sm' },
      h('p', { class: 'field-help' }, 'Da documentação do sistema: uma coluna por linha, com o nome, a posição em que começa e o tamanho. Tabulação, vírgula ou ponto e vírgula separam. O início pode contar do 0 ou do 1.'),
      area, error),
    actions: [
      button({ label: 'Cancelar', onClick: () => close() }),
      button({
        label: 'Usar este leiaute', variant: 'primary',
        onClick: async () => {
          try {
            onDone(await api.fixedLayout(area.value));
            close();
          } catch (err) {
            error.hidden = false;
            error.textContent = err.message;
          }
        },
      }),
    ],
  });
  area.focus();
}

/** O widget do campo ``fixed_cuts``. */
function fixedRuler(_field, value, set, ctx) {
  const root = h('div', { class: 'fr' }, h('p', { class: 'field-help' }, 'Lendo as primeiras linhas…'));
  let cols = Array.isArray(value) ? value.map((c) => ({ ...c })) : [];
  let sample = null;
  let width = 1;
  const commit = (next) => { cols = next; set(next.map(({ nome, inicio, tamanho, tipo }) => ({ nome, inicio, tamanho, tipo }))); draw(); };
  const shown = () => (cols.length ? cols : sample?.cortes || []);

  const draw = () => {
    const lines = (sample?.linhas || []).slice(0, SHOWN);
    width = Math.max(1, ...lines.map((l) => l.length), ...shown().map((c) => c.inicio + c.tamanho - 1));
    const cw = measure(root);
    const ruler = Array.from({ length: Math.ceil(width / 10) + 1 }, (_, k) => String(k * 10 + 1).padEnd(10)).join('').slice(0, width + 10);
    const ticks = Array.from({ length: width }, (_, i) => ((i + 1) % 10 === 1 ? '|' : (i + 1) % 5 === 0 ? '+' : '·')).join('');
    const stage = h('div', { class: 'fr-stage', style: { width: `${(width + 2) * cw + 16}px` } });
    const bands = shown().map((c, i) => h('div', {
      class: ['fr-band', i % 2 && 'fr-band-alt'], style: { left: `${(c.inicio - 1) * cw + 8}px`, width: `${c.tamanho * cw}px` }, title: c.nome,
    }));
    const marks = shown().slice(1).map((c) => {
      const mark = h('div', { class: 'fr-cut', style: { left: `${(c.inicio - 1) * cw + 8}px` }, title: `Corte na posição ${c.inicio}: arraste para mover, clique para tirar`, role: 'separator', 'aria-label': `Corte na posição ${c.inicio}` });
      mark.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        e.stopPropagation();
        mark.setPointerCapture(e.pointerId);
        const x0 = e.clientX;
        let moved = false;
        mark.onpointermove = (ev) => {
          const pos = Math.max(2, Math.min(width, c.inicio + Math.round((ev.clientX - x0) / cw)));
          moved = moved || pos !== c.inicio;
          mark.style.left = `${(pos - 1) * cw + 8}px`;
          mark.dataset.pos = String(pos);
        };
        mark.onpointerup = () => {
          mark.onpointermove = null;
          mark.onpointerup = null;
          const starts = shown().map((x) => x.inicio).filter((p) => p !== c.inicio);
          if (moved) starts.push(Number(mark.dataset.pos));
          commit(columnsFrom(starts, width, shown().map((x) => (x === c && moved ? { ...x, inicio: Number(mark.dataset.pos) } : x))));
        };
      });
      return mark;
    });
    stage.append(...bands,
      h('pre', { class: 'fr-ruler', 'aria-hidden': 'true' }, `${ruler}\n${ticks}`),
      h('pre', { class: 'fr-lines' }, lines.join('\n') || ' '),
      ...marks);
    stage.addEventListener('click', (e) => {
      if (e.target.closest('.fr-cut')) return;
      const box = stage.getBoundingClientRect();
      const pos = Math.round((e.clientX - box.left - 8) / cw) + 1; // o corte fica antes deste caractere
      if (pos < 2 || pos > width) return;
      const starts = shown().map((c) => c.inicio);
      const next = starts.includes(pos) ? starts.filter((p) => p !== pos) : [...starts, pos];
      if (!next.includes(1) && !cols.length) next.push(1);
      commit(columnsFrom(next.length ? next : [1], width, shown()));
    });

    const table = h('div', { class: 'fr-cols', role: 'list', 'aria-label': 'Colunas' }, shown().map((c, i) => h('div', { class: 'fr-col', role: 'listitem' },
      h('span', { class: ['fr-swatch', i % 2 && 'fr-band-alt'] }),
      h('input', {
        class: 'input', value: c.nome, 'aria-label': `Nome da coluna ${i + 1}`,
        onchange: (e) => commit(shown().map((x, j) => (j === i ? { ...x, nome: e.target.value.trim() || x.nome } : x))),
      }),
      h('small', { class: 'muted' }, `${c.inicio}–${c.inicio + c.tamanho - 1}`),
      h('select', {
        class: 'input', 'aria-label': `Tipo da coluna ${i + 1}`,
        onchange: (e) => commit(shown().map((x, j) => (j === i ? { ...x, tipo: e.target.value } : x))),
      }, Object.entries(TYPES).map(([k, label]) => h('option', { value: k, selected: c.tipo === k }, label))))));

    root.replaceChildren(...[
      h('div', { class: 'fr-tools' },
        button({ icon: 'wand', label: 'Sugerir cortes', size: 'sm', title: 'Pelas colunas de espaço que se repetem em todas as linhas', onClick: () => commit([]) }),
        button({ icon: 'clipboard', label: 'Colar leiaute…', size: 'sm', onClick: () => pasteLayout((got) => commit(got)) })),
      !cols.length && shown().length ? h('p', { class: 'field-help' }, icon('sparkles', 12), ' Cortes sugeridos pelo programa. Confira: clique na régua para pôr ou tirar um corte, arraste para mover.') : null,
      !shown().length ? h('p', { class: 'field-help' }, 'Clique na régua, entre dois caracteres, para pôr o primeiro corte.') : null,
      h('div', { class: 'fr-scroll' }, stage),
      lines.length < (sample?.linhas || []).length ? h('p', { class: 'field-help' }, `Mostrando as primeiras ${SHOWN} linhas.`) : null,
      table].filter(Boolean));
  };

  Promise.resolve(ctx.textSample?.()).then((got) => {
    sample = got || { linhas: [], cortes: [] };
    if (!sample.linhas.length) {
      root.replaceChildren(h('p', { class: 'field-help' }, 'Escolha o arquivo para ver a régua com as primeiras linhas.'));
      return;
    }
    draw();
  }).catch((err) => toastError(err, 'Não deu para ler as primeiras linhas'));
  return root;
}

/** O widget do campo ``xml_element``: a árvore dos 3 primeiros níveis, para escolher o elemento que se repete. */
function xmlTree(_field, value, set, ctx) {
  const root = h('div', { class: 'xt' }, h('p', { class: 'field-help' }, 'Lendo a estrutura do XML…'));
  Promise.resolve(ctx.xmlTree?.()).then((tree) => {
    if (!tree?.niveis?.length) {
      root.replaceChildren(h('p', { class: 'field-help' }, 'Escolha o arquivo para ver a árvore do XML.'));
      return;
    }
    const chosen = value || tree.sugerido;
    const draw = (current) => root.replaceChildren(
      h('p', { class: 'field-help' }, 'Escolha o elemento que se repete: cada ocorrência vira uma linha, com os atributos e os filhos simples como colunas.'),
      h('div', { class: 'xt-tree', role: 'radiogroup', 'aria-label': 'Elemento que se repete' }, tree.niveis.map((n) => {
        const pick = n.vezes > 1 && n.nivel > 1;
        const on = pick && n.elemento === current;
        return h(pick ? 'button' : 'div', {
          type: pick ? 'button' : null, class: ['xt-node', on && 'on', !pick && 'xt-fixed'], style: { paddingLeft: `${(n.nivel - 1) * 16 + 6}px` },
          role: pick ? 'radio' : null, 'aria-checked': pick ? String(on) : null,
          onclick: pick ? () => { set(n.elemento === tree.sugerido ? '' : n.elemento); draw(n.elemento); } : null,
        }, icon(on ? 'check' : 'chevron-right', 12), h('code', {}, `<${n.elemento}>`),
          h('small', { class: 'muted' }, n.vezes > 1 ? `${n.vezes.toLocaleString('pt-BR')} vezes` : ''),
          n.elemento === tree.sugerido && pick ? h('span', { class: 'xt-tag' }, 'sugerido') : null);
      })));
    draw(chosen);
  }).catch((err) => toastError(err, 'Não deu para ler o XML'));
  return root;
}

registerWidget('fixed_ruler', fixedRuler);
registerWidget('xml_tree', xmlTree);
