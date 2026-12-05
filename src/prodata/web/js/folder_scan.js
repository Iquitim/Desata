// "Na pasta" (spec 060, RF-6011..6013): o que existe na pasta escolhida, para escolher o padrão com um clique.
// Só nomes: a leitura nunca abre os arquivos.

import { api } from './api.js';
import { fmt, h } from './dom.js';
import { icon } from './icons.js';

const same = (a, b) => String(a || '').trim().toLowerCase() === String(b || '').trim().toLowerCase();
const plural = (n, one, many) => `${fmt.int(n)} ${n === 1 ? one : many}`;

function chip(label, count, pattern, current, apply, title) {
  const on = same(pattern, current);
  return h('button', {
    type: 'button', class: ['chip', 'clickable', 'fs-chip', on && 'on'], 'aria-pressed': String(on),
    dataset: { pattern }, title: title || `Usar o padrão ${pattern}`, onclick: () => apply(pattern),
  }, h('span', { class: 'mono' }, label), h('span', { class: 'fs-count' }, fmt.int(count)));
}

/** O bloco Na pasta. `scan`: a resposta de /api/folders/scan; `current`: o padrão em uso; `apply(pattern)`;
 * `matching`: quantos casam com ele (da prévia, mais nova que a leitura da pasta). */
export function folderContents(scan, current, apply, { adjusted = '', matching = null } = {}) {
  if (!scan) return h('div', { class: 'fs-box', hidden: true });
  if (scan.error) return h('div', { class: 'fs-box' }, h('p', { class: 'api-warn' }, icon('alert', 14), ` ${scan.error}`));
  const others = scan.others || [];
  const head = h('div', { class: 'row space-between fs-head' },
    h('span', { class: 'org-preview-label' }, 'Na pasta'),
    h('span', { class: 'fs-total' }, scan.total
      ? plural(scan.total, 'arquivo que o programa lê', 'arquivos que o programa lê')
      : 'nenhum arquivo que o programa lê'));
  const parts = [head];
  if (!scan.total) {
    parts.push(h('p', { class: 'field-help' }, icon('info', 12),
      scan.others_total || scan.subfolders
        ? ' A pasta não tem CSV, Excel, Parquet, JSON nem Arrow. Os arquivos estão numa subpasta? Escolha ela.'
        : ' A pasta está vazia. Confira se é a pasta certa.'));
  } else {
    parts.push(h('div', { class: 'fs-row' }, h('span', { class: 'fs-row-label' }, 'Por tipo'),
      h('div', { class: 'chips' }, (scan.types || []).map((t) => chip(t.pattern, t.count, t.pattern, current, apply, `${t.label}: usar ${t.pattern}`)))));
    if (scan.groups?.length) {
      parts.push(h('div', { class: 'fs-row' }, h('span', { class: 'fs-row-label' }, 'Nomes parecidos'),
        h('div', { class: 'chips' }, scan.groups.map((g) => chip(g.pattern, g.count, g.pattern, current, apply,
          `${g.sample.join(', ')}${g.count > g.sample.length ? '…' : ''}`)))));
    }
    if (adjusted) {
      parts.push(h('p', { class: 'fs-note' }, icon('wand', 12), ` Padrão ajustado para ${adjusted}, o tipo que mais aparece na pasta.`));
    } else if (current && (matching ?? scan.matching) === 0) {
      parts.push(h('p', { class: 'fs-note warn' }, icon('alert', 12), ` ${current} não casa com nenhum arquivo daqui: escolha um padrão acima.`));
    }
  }
  if (scan.others_total || scan.subfolders) {
    const summary = [
      scan.others_total ? plural(scan.others_total, 'arquivo não entra', 'arquivos não entram') : '',
      scan.subfolders ? `${plural(scan.subfolders, 'subpasta', 'subpastas')}: não entra${scan.subfolders === 1 ? '' : 'm'}` : '',
    ].filter(Boolean).join(' · ');
    parts.push(h('details', { class: 'fs-others' },
      h('summary', {}, summary),
      h('ul', { class: 'fs-other-list' },
        others.map((o) => h('li', { class: 'fs-other' }, icon('file', 12), h('span', { class: 'mono ellipsis' }, o.name), h('small', {}, o.reason))),
        scan.others_total > others.length ? h('li', { class: 'fs-other' }, h('small', {}, `e mais ${fmt.int(scan.others_total - others.length)}`)) : null,
        scan.subfolders ? h('li', { class: 'fs-other' }, icon('directory', 12), h('small', {}, 'Só esta pasta é lida, sem as subpastas.')) : null)));
  }
  if (scan.truncated) parts.push(h('p', { class: 'field-help' }, icon('alert', 12), ' A pasta tem mais de 2.000 itens: a conta mostra só os primeiros.'));
  return h('div', { class: 'fs-box' }, parts);
}

/** Lê a pasta só quando ela muda; o padrão muda só a marcação dos chips (sem ir ao disco). */
export function folderScanner(onScan) {
  let folder = null;
  let scan = null;
  let ticket = 0;
  return {
    get scan() { return scan; },
    async update(path, pattern) {
      const clean = String(path || '').trim();
      if (!clean) { folder = null; scan = null; onScan(null, false); return; }
      if (clean === folder && scan) { onScan(scan, false); return; }
      folder = clean;
      const mine = ++ticket;
      try {
        const out = await api.scanFolder(clean, pattern);
        if (mine !== ticket) return;
        scan = out;
      } catch (err) {
        if (mine !== ticket) return;
        scan = { total: 0, error: err.message };
      }
      onScan(scan, true);
    },
  };
}
