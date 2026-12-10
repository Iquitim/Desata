// Janela Aprovar o código (spec 065, RF-6512): o código inteiro com cores, de onde veio, a diferença para o último
// código aprovado desta caixa, os pontos de atenção com a linha, as bibliotecas e os arquivos. Aprovar grava no
// servidor a aprovação daquele código exato, nesta caixa e neste computador.

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { highlightPython } from './python_code.js';
import { refreshPending } from './python_state.js';
import { store } from './store.js';
import { openDialog, toast, toastError } from './ui.js';

const WARNING = 'Aprovar é confiar em quem escreveu: o programa não consegue impedir o que um código Python faz no seu computador.';
const DIFF_LIMIT = 4_000_000; // linhas × linhas: acima disso a diferença fica de fora (código enorme)
const CONTEXT = 2;

const when = (iso) => (iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '');

/** Diferença linha a linha (maior subsequência comum): [{ tipo: ' ' | '+' | '-', texto, linha }]. */
export function lineDiff(before, after) {
  const a = before.replace(/\r\n?/g, '\n').split('\n');
  const b = after.replace(/\r\n?/g, '\n').split('\n');
  if (a.length * b.length > DIFF_LIMIT) return null;
  const rows = a.length + 1;
  const cols = b.length + 1;
  const lcs = new Uint32Array(rows * cols);
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      lcs[i * cols + j] = a[i] === b[j] ? lcs[(i + 1) * cols + j + 1] + 1 : Math.max(lcs[(i + 1) * cols + j], lcs[i * cols + j + 1]);
    }
  }
  const out = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { out.push({ tipo: ' ', texto: b[j], linha: j + 1 }); i++; j++; }
    else if (j < b.length && (i >= a.length || lcs[i * cols + j + 1] >= lcs[(i + 1) * cols + j])) { out.push({ tipo: '+', texto: b[j], linha: j + 1 }); j++; }
    else { out.push({ tipo: '-', texto: a[i], linha: null }); i++; }
  }
  return out;
}

/** Só os trechos que mudaram, com duas linhas iguais de cada lado; o resto vira "… n linhas iguais". */
function diffView(rows) {
  const changed = rows.map((r) => r.tipo !== ' ');
  const keep = rows.map((_, k) => changed.slice(Math.max(0, k - CONTEXT), k + CONTEXT + 1).some(Boolean));
  const out = [];
  let skipped = 0;
  const flush = () => {
    if (skipped) out.push(h('div', { class: 'py-diff-skip' }, `… ${skipped} ${skipped === 1 ? 'linha igual' : 'linhas iguais'}`));
    skipped = 0;
  };
  rows.forEach((r, k) => {
    if (!keep[k]) { skipped++; return; }
    flush();
    const cls = r.tipo === '+' ? 'py-diff-add' : r.tipo === '-' ? 'py-diff-del' : '';
    const line = h('div', { class: `py-diff-line ${cls}` },
      h('span', { class: 'py-diff-num', 'aria-hidden': 'true' }, r.linha ?? ''),
      h('span', { class: 'py-diff-sign', 'aria-hidden': 'true' }, r.tipo),
      h('code', {}));
    line.lastChild.innerHTML = highlightPython(r.texto) || ' ';
    line.setAttribute('aria-label', `${r.tipo === '+' ? 'Entrou' : r.tipo === '-' ? 'Saiu' : 'Igual'}: ${r.texto}`);
    out.push(line);
  });
  flush();
  return out;
}

function codeView(code, points) {
  const marked = new Set(points.map((p) => p.linha));
  const lines = code.replace(/\r\n?/g, '\n').split('\n');
  const pre = h('div', { class: 'py-review-code', role: 'region', 'aria-label': 'Código inteiro', tabindex: '0' });
  lines.forEach((text, k) => {
    const row = h('div', { class: `py-review-line${marked.has(k + 1) ? ' py-review-mark' : ''}`, 'data-linha': String(k + 1) },
      h('span', { class: 'py-diff-num', 'aria-hidden': 'true' }, k + 1), h('code', {}));
    row.lastChild.innerHTML = highlightPython(text) || ' ';
    pre.append(row);
  });
  return pre;
}

function originBlock(data) {
  const o = data.origem || {};
  const parts = [h('div', {}, h('b', {}, 'Fluxo: '), o.fluxo || 'sem nome')];
  if (o.espaco) {
    parts.push(h('div', {}, h('b', {}, 'Pasta da equipe: '), o.salvo_por ? `salvo por ${o.salvo_por}${o.quando ? ` em ${when(o.quando)}` : ''}` : 'sem autor conhecido'));
    parts.push(o.assinatura
      ? h('div', { class: 'py-origin-bad' }, icon('alert', 13), ' ', o.assinatura)
      : h('div', { class: 'py-origin-ok' }, icon('check', 13), ' A assinatura de quem salvou confere.'));
  } else if (o.protegido) {
    parts.push(h('div', {}, icon('shield', 13), ' Fluxo recebido de fora, aberto em modo protegido.'));
  }
  if (data.ultimo) {
    parts.push(h('div', {}, h('b', {}, 'Última aprovação desta caixa: '), when(data.ultimo.quando),
      data.ultimo.origem === 'escrito' ? ' (escrito neste computador)' : ' (aprovado na revisão)'));
  } else {
    parts.push(h('div', {}, h('b', {}, 'Esta caixa nunca teve código aprovado neste computador.')));
  }
  return h('div', { class: 'py-origin' }, parts);
}

function pointsBlock(points, jump) {
  if (!points.length) {
    return h('p', { class: 'field-help' }, 'Nenhum ponto de atenção encontrado: o código não abre nem apaga arquivos, não acessa a rede, não roda programas e não usa eval ou exec. Mesmo assim, leia o código antes de aprovar.');
  }
  return h('ul', { class: 'py-points' }, points.map((p) => h('li', {},
    button({ label: p.linha ? `Linha ${p.linha}` : 'Código', size: 'sm', variant: 'ghost', title: 'Mostrar no código', onClick: () => jump(p.linha) }),
    h('span', {}, ` ${p.o_que} `), h('code', {}, p.trecho))));
}

function listBlock(title, items, empty) {
  return h('section', { class: 'py-review-sec' }, h('h3', {}, title),
    items.length ? h('ul', { class: 'py-review-list' }, items.map((t) => h('li', {}, t))) : h('p', { class: 'field-help' }, empty));
}

/** Abre a janela para a caixa ``nodeId`` do fluxo aberto. */
export async function openApproval(nodeId) {
  const wf = store.workflow;
  const node = wf?.nodes.find((n) => n.id === nodeId);
  if (!node) return;
  let data;
  try {
    data = await api.pythonReview(wf, nodeId);
  } catch (err) {
    toastError(err, 'Não deu para abrir a revisão do código');
    return;
  }
  const points = data.pontos || [];
  const code = codeView(data.codigo || '', points);
  const jump = (line) => {
    const row = code.querySelector(`[data-linha="${line}"]`);
    if (!row) return;
    row.scrollIntoView({ block: 'center' });
    row.classList.add('py-review-flash');
    setTimeout(() => row.classList.remove('py-review-flash'), 1200);
  };
  const before = data.ultimo?.codigo;
  let diff = null;
  if (before != null && before !== data.codigo) {
    const rows = lineDiff(before, data.codigo || '');
    diff = h('section', { class: 'py-review-sec' }, h('h3', {}, 'O que mudou desde a última aprovação'),
      rows ? h('div', { class: 'py-diff', role: 'region', 'aria-label': 'Diferença para o último código aprovado', tabindex: '0' }, diffView(rows))
        : h('p', { class: 'field-help' }, 'O código é grande demais para comparar linha a linha. Confira o código inteiro abaixo.'));
  }
  const libs = (data.bibliotecas || []).map((l) => `${l.nome}${l.versao ? ` ${l.versao}` : ''}`);
  const files = (data.arquivos || []).concat(data.por_arquivo ? ['(roda uma vez por arquivo)'] : []);
  const body = h('div', { class: 'py-review' },
    h('div', { class: 'banner banner-warn', role: 'note' }, icon('shield', 15), h('div', { class: 'banner-body' }, h('b', {}, WARNING))),
    originBlock(data),
    h('section', { class: 'py-review-sec' }, h('h3', {}, 'Pontos de atenção'), pointsBlock(points, jump)),
    diff,
    h('section', { class: 'py-review-sec' }, h('h3', {}, data.aprovado ? 'Código (já aprovado)' : 'Código inteiro'), code),
    h('div', { class: 'py-review-cols' },
      listBlock('Bibliotecas usadas', libs, 'Só as que vêm com o programa.'),
      listBlock('Arquivos que o código lê', files, 'Nenhum arquivo escolhido.')));
  let busy = false;
  const approve = button({
    icon: 'check', label: data.aprovado ? 'Já aprovado' : 'Aprovar este código', variant: 'primary', disabled: data.aprovado,
    onClick: async () => {
      if (busy) return;
      busy = true;
      approve.disabled = true;
      try {
        const current = store.workflow?.nodes.find((n) => n.id === nodeId);
        const answer = await api.pythonApprove(store.workflow.id, nodeId, current?.config || node.config);
        await refreshPending();
        if (answer.aprovado) {
          toast('Código aprovado neste computador.', { kind: 'success' });
          close();
        }
      } catch (err) {
        toastError(err, 'Não deu para aprovar');
        approve.disabled = false;
      } finally {
        busy = false;
      }
    },
  });
  const { close } = openDialog({
    title: `Aprovar o código · ${node.label || 'Python'}`,
    size: 'xl',
    body,
    actions: [button({ label: data.aprovado ? 'Fechar' : 'Agora não', onClick: () => close() }), approve],
  });
}
