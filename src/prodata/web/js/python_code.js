// Editor de código Python da caixa Python (spec 065, RF-6503): cores do Python, número das linhas, recuo automático,
// Tab para recuar (e Shift+Tab para desfazer o recuo), Ctrl+/ para comentar, busca com Ctrl+F e a linha do erro
// marcada. É um <textarea> com o texto colorido por baixo, como o editor de fórmulas.

import { button, h } from './dom.js';
import { icon } from './icons.js';

const KEYWORDS = new Set(('False None True and as assert async await break case class continue def del elif else except '
  + 'finally for from global if import in is lambda match nonlocal not or pass raise return try while with yield').split(' '));
const BUILTINS = new Set(('abs all any bool dict enumerate filter float int isinstance len list map max min open print '
  + 'range reversed round set sorted str sum tuple zip').split(' '));
export const HELPERS = new Set(['entrada', 'saida', 'constantes', 'arquivos', 'arquivo_atual', 'ler_texto', 'ler_linhas', 'ler_bytes', 'pl', 'pd']);
const TOKEN = /(#[^\n]*)|((?:[rRbBfFuU]{1,2})?(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?))|(\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)/g;
const INDENT = '    ';
const LINE_PX = 20; // a altura da linha vem do CSS (--py-line); a marca do erro usa a mesma

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/** O código com as cores (HTML). */
export function highlightPython(text) {
  let out = '';
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    out += esc(text.slice(last, m.index));
    const [whole, comment, string, number, word] = m;
    const cls = comment ? 'py-com' : string ? 'py-str' : number ? 'py-num'
      : KEYWORDS.has(word) ? 'py-kw' : HELPERS.has(word) ? 'py-help' : BUILTINS.has(word) ? 'py-bi' : '';
    out += cls ? `<span class="${cls}">${esc(whole)}</span>` : esc(whole);
    last = m.index + whole.length;
  }
  return `${out + esc(text.slice(last))}\n`; // a linha final vazia também ocupa altura
}

function lineBounds(text, start, end) {
  const from = text.lastIndexOf('\n', start - 1) + 1;
  const nl = text.indexOf('\n', Math.max(end - (end > start && text[end - 1] === '\n' ? 1 : 0), start));
  return [from, nl < 0 ? text.length : nl];
}

/** Recuo, desfazer o recuo e comentar as linhas selecionadas. */
function editLines(area, change) {
  const { value } = area;
  const [from, to] = lineBounds(value, area.selectionStart, area.selectionEnd);
  const lines = value.slice(from, to).split('\n');
  const next = change(lines).join('\n');
  area.setRangeText(next, from, to, 'select');
  if (lines.length === 1 && area.selectionStart === from) area.selectionStart = area.selectionEnd = from + next.length;
}

function keys(area, changed, openSearch) {
  area.addEventListener('keydown', (e) => {
    if (e.key === 'Tab') {
      e.preventDefault();
      const multi = area.value.slice(area.selectionStart, area.selectionEnd).includes('\n');
      if (e.shiftKey) editLines(area, (ls) => ls.map((l) => l.replace(/^( {1,4}|\t)/, '')));
      else if (multi) editLines(area, (ls) => ls.map((l) => INDENT + l));
      else area.setRangeText(INDENT, area.selectionStart, area.selectionEnd, 'end');
      changed();
    } else if (e.key === 'Enter' && !e.ctrlKey && !e.altKey) {
      e.preventDefault();
      const before = area.value.slice(0, area.selectionStart);
      const line = before.slice(before.lastIndexOf('\n') + 1);
      const indent = (/^\s*/.exec(line)?.[0] || '') + (/:\s*(#.*)?$/.test(line) ? INDENT : '');
      area.setRangeText(`\n${indent}`, area.selectionStart, area.selectionEnd, 'end');
      changed();
    } else if (e.key === '/' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      editLines(area, (ls) => (ls.every((l) => !l.trim() || /^\s*#/.test(l))
        ? ls.map((l) => l.replace(/^(\s*)# ?/, '$1'))
        : ls.map((l) => (l.trim() ? l.replace(/^(\s*)/, '$1# ') : l))));
      changed();
    } else if (e.key.toLowerCase() === 'f' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      openSearch(area.value.slice(area.selectionStart, area.selectionEnd));
    }
  });
}

function searchBar(area, scrollToCaret) {
  const input = h('input', { class: 'input py-find-input', placeholder: 'Buscar no código', 'aria-label': 'Buscar no código' });
  const count = h('small', { class: 'muted', 'aria-live': 'polite' });
  const find = (backward = false) => {
    const q = input.value.toLowerCase();
    if (!q) { count.textContent = ''; return; }
    const text = area.value.toLowerCase();
    const total = text.split(q).length - 1;
    let at = backward ? text.lastIndexOf(q, area.selectionStart - 1) : text.indexOf(q, area.selectionEnd);
    if (at < 0) at = backward ? text.lastIndexOf(q) : text.indexOf(q);
    count.textContent = total ? `${total} ${total === 1 ? 'vez' : 'vezes'}` : 'não achou';
    if (at < 0) return;
    area.setSelectionRange(at, at + q.length);
    scrollToCaret();
  };
  const bar = h('div', { class: 'py-find', hidden: true },
    icon('search', 13), input, count,
    button({ icon: 'chevron-up', title: 'Anterior (Shift+Enter)', size: 'sm', variant: 'ghost', onClick: () => find(true) }),
    button({ icon: 'chevron-down', title: 'Próxima (Enter)', size: 'sm', variant: 'ghost', onClick: () => find() }),
    button({ icon: 'x', title: 'Fechar (Esc)', size: 'sm', variant: 'ghost', onClick: () => { bar.hidden = true; area.focus(); } }));
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); find(e.shiftKey); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); bar.hidden = true; area.focus(); }
  });
  input.addEventListener('input', () => find());
  return {
    bar,
    open: (text) => { bar.hidden = false; if (text && !text.includes('\n')) input.value = text; input.focus(); input.select(); find(); },
  };
}

/**
 * Cria o editor. `onChange(texto)` a cada alteração. Devolve o elemento raiz, com `root.py` para ler, trocar o
 * texto, inserir no cursor, marcar a linha do erro e pôr o foco.
 */
export function pythonEditor({ value = '', rows = 14, onChange = () => {}, label = 'Código Python' } = {}) {
  const area = h('textarea', {
    class: 'py-area', rows, spellcheck: false, autocomplete: 'off', autocapitalize: 'off', wrap: 'off', 'aria-label': label,
  }, value);
  const hl = h('pre', { class: 'py-hl', 'aria-hidden': 'true' });
  const gutter = h('div', { class: 'py-gutter', 'aria-hidden': 'true' });
  const mark = h('div', { class: 'py-mark', hidden: true, 'aria-hidden': 'true' });
  let bad = 0;
  const paint = () => {
    hl.innerHTML = highlightPython(area.value);
    const count = area.value.split('\n').length;
    gutter.replaceChildren(...Array.from({ length: count }, (_, i) => h('span', { class: i + 1 === bad ? 'py-bad' : null }, String(i + 1))));
    sync();
  };
  const sync = () => {
    hl.style.transform = `translate(${-area.scrollLeft}px, ${-area.scrollTop}px)`;
    gutter.style.transform = `translateY(${-area.scrollTop}px)`;
    mark.style.transform = `translateY(${(bad - 1) * LINE_PX - area.scrollTop}px)`;
  };
  const scrollToCaret = () => {
    const line = area.value.slice(0, area.selectionStart).split('\n').length;
    const top = (line - 1) * LINE_PX;
    if (top < area.scrollTop || top > area.scrollTop + area.clientHeight - LINE_PX * 2) area.scrollTop = Math.max(0, top - area.clientHeight / 3);
    area.focus();
    sync();
  };
  const changed = () => { paint(); onChange(area.value); };
  const search = searchBar(area, scrollToCaret);
  keys(area, changed, search.open);
  area.addEventListener('input', changed);
  area.addEventListener('scroll', sync);
  const root = h('div', { class: 'py-ed' }, search.bar,
    h('div', { class: 'py-frame' }, h('div', { class: 'py-gutter-wrap' }, gutter), h('div', { class: 'py-box' }, mark, hl, area)));
  root.py = {
    value: () => area.value,
    set: (text) => { area.value = text; paint(); },
    /** Insere no cursor e avisa a mudança. */
    insert: (text) => { area.setRangeText(text, area.selectionStart, area.selectionEnd, 'end'); area.focus(); changed(); },
    /** Marca a linha do erro (ou tira a marca com 0) e mostra a linha. */
    markLine: (line) => {
      bad = Number(line) || 0;
      mark.hidden = !bad;
      paint();
      if (bad) {
        const at = area.value.split('\n').slice(0, bad - 1).join('\n').length + (bad > 1 ? 1 : 0);
        area.setSelectionRange(at, at);
        scrollToCaret();
      }
    },
    focus: () => area.focus(),
    area,
  };
  paint();
  return root;
}
