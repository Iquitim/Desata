// As mudanças de uma versão, das notas da release no GitHub, em cartões por assunto (spec 075, RF-7524).
// O texto vem da internet: vira sempre nó de texto, nunca HTML, e um link só abre no navegador se for http(s).

import { openLink } from './desktop.js';
import { h } from './dom.js';
import { icon } from './icons.js';

const SKIP = /^(arquivos|downloads|assets)$/i; // a lista de arquivos da página não interessa aqui
const SIGNATURE = /generated with|gerado com/i;
const ICONS = [
  [/banco|consulta|sql|segur/i, 'shield'], [/python|bibliotec/i, 'terminal'], [/data|hora|calend/i, 'calendar'],
  [/corre[çc]|conserto|erro|atualiza[çc]/i, 'check-circle'], [/guia|manual/i, 'book'], [/dashboard|gr[áa]fico/i, 'dashboard'],
  [/desempenho|mem[óo]ria/i, 'gauge'], [/equipe/i, 'group'], [/pdf|arquivo|fonte/i, 'file'],
];

/** As notas em assuntos: `{ lead: [texto], sections: [{ title, items: [{ text, sub }], text: [texto] }] }`. */
export function parseNotes(markdown) {
  const out = { lead: [], sections: [] };
  let section = null;
  let item = null;
  let skipping = false;
  for (const raw of String(markdown || '').replace(/<!--[\s\S]*?-->/g, '').split(/\r?\n/)) {
    const line = raw.trim();
    const heading = /^(#{1,6})\s+(.+?)\s*#*$/.exec(line);
    if (heading) {
      item = null;
      skipping = SKIP.test(heading[2]);
      // O título da release ("## Nome 1.0.1") já está no alto do cartão da versão.
      section = skipping || heading[1].length < 3 && /\d+\.\d+\.\d+/.test(heading[2]) ? null : { title: heading[2], items: [], text: [] };
      if (section) out.sections.push(section);
      continue;
    }
    if (!line) { item = null; continue; }
    if (skipping || SIGNATURE.test(line) || /^([-*_])\1{2,}$/.test(line)) continue;
    const bullet = /^(?:[-*+]|\d+\.)\s+(.+)$/.exec(line);
    if (bullet) {
      item = { text: bullet[1], sub: /^\s{2,}/.test(raw) };
      if (!section) { section = { title: '', items: [], text: [] }; out.sections.push(section); }
      section.items.push(item);
    } else if (item) item.text += ` ${line}`; // continuação do item na linha de baixo
    else (section ? section.text : out.lead).push(line);
  }
  out.sections = out.sections.filter((s) => s.items.length || s.text.length);
  return out;
}

/** Negrito, código e links de uma linha, como nós. O resto é texto puro. */
export function inline(text) {
  const nodes = [];
  const re = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let at = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > at) nodes.push(text.slice(at, m.index));
    if (m[1] !== undefined) nodes.push(h('strong', {}, m[1]));
    else if (m[2] !== undefined) nodes.push(h('code', {}, m[2]));
    else if (/^https?:\/\//i.test(m[4])) {
      const url = m[4];
      nodes.push(h('a', { href: url, rel: 'noopener', onclick: (e) => { e.preventDefault(); openLink(url); } }, m[3]));
    } else nodes.push(m[3]);
    at = re.lastIndex;
  }
  if (at < text.length) nodes.push(text.slice(at));
  return nodes;
}

const iconFor = (title) => (ICONS.find(([re]) => re.test(title)) || [null, 'star'])[1];

export function notesView(markdown) {
  const notes = parseNotes(markdown);
  if (!notes.lead.length && !notes.sections.length) return h('p', { class: 'up-empty' }, 'Esta versão foi publicada sem notas.');
  return h('div', { class: 'up-notes' },
    ...notes.lead.map((t) => h('p', { class: 'up-lead' }, ...inline(t))),
    h('div', { class: 'up-cards' }, notes.sections.map((s) => h('section', { class: 'up-card' },
      s.title ? h('h4', {}, h('span', { class: 'up-card-icon' }, icon(iconFor(s.title), 14)), s.title) : null,
      ...s.text.map((t) => h('p', {}, ...inline(t))),
      s.items.length ? h('ul', {}, s.items.map((i) => h('li', { class: i.sub && 'sub' }, ...inline(i.text)))) : null))));
}
