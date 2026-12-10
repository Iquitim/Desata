// Caixa Python (spec 065): o Testar com uma amostra (RF-6505, RF-6534), as Mensagens do script (RF-6506) e o painel
// Texto do arquivo (RF-6533), com Copiar como exemplo e Criar expressão regular a partir do trecho marcado.

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { flushWritten, refreshPending } from './python_state.js';
import { infer, patternOf, sayPiece } from './regex_builder.js';
import { nodeResult, store } from './store.js';
import { typeLabel } from './types.js';
import { openDialog, toast, toastError } from './ui.js';

const SHOWN_ROWS = 50;
const fmtInt = (n) => Number(n || 0).toLocaleString('pt-BR');
const cell = (v) => (v === null || v === undefined ? h('span', { class: 'muted' }, 'nulo') : typeof v === 'object' ? JSON.stringify(v) : String(v));

function messagesList(list) {
  if (!list?.length) return h('p', { class: 'field-help' }, 'O script não escreveu nada. Use print(...) para mostrar valores aqui.');
  return h('ol', { class: 'py-msgs' }, list.map((m) => h('li', { class: m.erro ? 'py-msg-err' : null },
    h('time', {}, m.hora || ''), h('span', {}, m.texto))));
}

function outputTable(out) {
  const cols = out.colunas;
  return h('div', { class: ['py-out', out.destaque && 'py-out-left'] },
    h('div', { class: 'py-out-head' },
      h('b', {}, out.nome || `Saída ${out.porta.slice(3)}`),
      h('small', { class: 'muted' }, `${fmtInt(out.linhas)} ${out.linhas === 1 ? 'linha' : 'linhas'} · ${cols.length} ${cols.length === 1 ? 'coluna' : 'colunas'}`),
      out.destaque ? h('span', { class: 'py-tag' }, icon('alert', 11), 'confira o que o script não reconheceu') : null),
    cols.length
      ? h('div', { class: 'py-out-scroll' }, h('table', { class: 'py-table' },
        h('thead', {}, h('tr', {}, cols.map((c) => h('th', {}, c.nome, h('small', {}, typeLabel(c.tipo) || c.tipo))))),
        h('tbody', {}, out.amostra.slice(0, SHOWN_ROWS).map((row) => h('tr', {}, cols.map((c) => h('td', {}, cell(row[c.nome]))))))))
      : h('p', { class: 'field-help' }, 'Tabela vazia.'),
    out.linhas > SHOWN_ROWS ? h('p', { class: 'field-help' }, `Mostrando ${SHOWN_ROWS} de ${fmtInt(out.linhas)} linhas.`) : null);
}

function textStats(t) {
  const left = Math.max(0, t.linhas_arquivo - t.registros - t.nao_entendidas);
  return h('p', { class: 'py-stats' }, icon('file', 13),
    ` ${fmtInt(t.linhas_arquivo)} linhas no arquivo · `, h('b', {}, `${fmtInt(t.registros)} viraram registro`),
    ` · ${fmtInt(t.nao_entendidas)} em nao_entendidas`, left ? ` · ${fmtInt(left)} deixadas de lado (cabeçalhos, linhas em branco…)` : '');
}

function answerView(answer, nodeId, markLine) {
  if (!answer.ready) return h('p', { class: 'banner banner-muted' }, icon('info', 14), ' Execute o fluxo até a caixa de cima: o Testar usa as tabelas que chegaram nela.');
  if (answer.parado) return h('p', { class: 'field-help' }, 'Teste parado.');
  if (answer.aprovacao === false) {
    return h('div', { class: 'banner banner-warn' }, icon('shield', 14), h('div', { class: 'banner-body' }, answer.erro,
      h('div', { class: 'banner-action' }, button({ label: 'Revisar e aprovar', size: 'sm', variant: 'primary', onClick: () => import('./python_approve.js').then((m) => m.openApproval(nodeId)) }))));
  }
  if (answer.erro) {
    const line = answer.detalhe?.linha;
    if (line) markLine(line);
    return h('div', { class: 'banner banner-error', role: 'alert' }, icon('alert', 14), h('div', { class: 'banner-body' },
      h('div', {}, answer.erro),
      line ? h('div', { class: 'banner-detail' }, `A linha ${line} está marcada no código.`) : null,
      answer.detalhe?.detalhes ? h('details', { class: 'py-trace' }, h('summary', {}, 'Detalhes'), h('pre', {}, answer.detalhe.detalhes)) : null));
  }
  markLine(0);
  return h('div', { class: 'py-result' },
    answer.texto ? textStats(answer.texto) : null,
    answer.notas?.length ? h('ul', { class: 'py-notes' }, answer.notas.map((n) => h('li', {}, icon('info', 12), ` ${n}`))) : null,
    answer.saidas.map(outputTable),
    h('details', { class: 'py-block', open: Boolean(answer.mensagens?.length) }, h('summary', {}, `Mensagens do teste (${answer.mensagens?.length || 0})`), messagesList(answer.mensagens)));
}

/** O Testar: roda o código com as primeiras linhas de cada entrada, sem executar o fluxo inteiro. */
export function tryBlock(nodeId, cfg, update, markLine) {
  const out = h('div', { class: 'py-try-out', 'aria-live': 'polite' });
  let token = '';
  const sample = h('input', {
    class: 'input py-sample', type: 'number', min: 10, max: 1000000, step: 100, value: cfg.amostra || 1000, 'aria-label': 'Linhas da amostra',
    onchange: (e) => update('amostra', Math.min(1000000, Math.max(10, Number(e.target.value) || 1000))),
  });
  const stop = button({ icon: 'x', label: 'Parar', size: 'sm', hidden: true, onClick: () => token && api.pythonStopTry(token) });
  const run = button({
    icon: 'play', label: 'Testar', size: 'sm', variant: 'primary',
    onClick: async () => {
      run.disabled = true;
      stop.hidden = false;
      token = Math.random().toString(36).slice(2, 12);
      out.replaceChildren(h('p', { class: 'field-help' }, icon('hourglass', 13), ' Rodando o código com a amostra…'));
      try {
        await flushWritten();
        out.replaceChildren(answerView(await api.pythonTry(store.workflow, nodeId, token), nodeId, markLine));
        refreshPending();
      } catch (err) {
        out.replaceChildren();
        toastError(err, 'Não deu para testar');
      } finally {
        run.disabled = false;
        stop.hidden = true;
        token = '';
      }
    },
  });
  return h('div', { class: 'py-block py-try' },
    h('div', { class: 'py-row' }, run, stop, h('label', { class: 'py-row field-help' }, 'com as primeiras', sample, 'linhas de cada entrada')),
    out);
}

/** As mensagens do script na última execução da caixa, com a hora. */
export function messagesBlock(nodeId) {
  const list = nodeResult(nodeId)?.extra?.python?.mensagens;
  if (!list) return null;
  return h('details', { class: 'py-block' }, h('summary', {}, `Mensagens do script (${list.length})`), messagesList(list));
}

// ---------------------------------------------------------------------- texto do arquivo

const visibleSpaces = (line) => line.replace(/\t/g, '→\t').replace(/ /g, '·');

function regexDialog(snippet, lines, insert) {
  const field = store.tools['prep.regex']?.config_fields?.find((f) => f.widget === 'regex_builder');
  const cat = field?.catalog || {};
  const pieces = infer(snippet, cat);
  const pattern = patternOf(pieces, cat);
  let re = null;
  try { re = new RegExp(pattern, 'u'); } catch { /* sem contagem */ }
  const hits = re ? lines.filter((l) => re.test(l)).length : 0;
  const code = `re.compile(r"${pattern.replace(/"/g, '\\"')}")`;
  const { close } = openDialog({
    title: 'Expressão regular a partir do trecho',
    size: 'md',
    body: h('div', { class: 'stack-sm' },
      h('p', {}, 'O trecho marcado: ', h('code', {}, snippet)),
      h('p', {}, 'Vira: ', pieces.map((p) => sayPiece(p, cat)).join(', '), '.'),
      h('pre', { class: 'py-regex' }, pattern),
      h('p', { class: 'field-help' }, `${fmtInt(hits)} das ${fmtInt(lines.length)} linhas mostradas casam com ela.`),
      h('p', { class: 'field-help' }, 'Para montar por peças com prévia, use a caixa RegEx no fluxo; aqui ela vai para o código.')),
    actions: [
      button({ icon: 'copy', label: 'Copiar', onClick: () => navigator.clipboard.writeText(pattern).then(() => toast('Expressão copiada')) }),
      button({ icon: 'terminal', label: 'Inserir no código', variant: 'primary', onClick: () => { insert(code); close(); } }),
    ],
  });
}

/** O painel Texto do arquivo: o texto bruto com o número das linhas, os espaços visíveis e o trecho marcado. */
export function textPanel(nodeId, files, insert) {
  const el = h('div', { class: 'py-block py-text', hidden: true });
  let lines = [];
  let shown = false;
  const open = async (path) => {
    el.hidden = false;
    el.replaceChildren(h('p', { class: 'field-help' }, 'Lendo o arquivo…'));
    let answer;
    try {
      answer = await api.pythonText(store.workflow, nodeId, path);
    } catch (err) {
      el.replaceChildren(h('p', { class: 'field-warn' }, icon('alert', 13), ` ${err.message}`));
      return;
    }
    lines = answer.linhas;
    const body = h('pre', { class: 'py-text-body', tabindex: 0, 'aria-label': `Texto de ${path}` });
    const paint = () => body.replaceChildren(...lines.map((l, i) => h('span', { class: 'py-text-line' }, h('i', {}, String(i + 1)), shown ? visibleSpaces(l) : l, '\n')));
    paint();
    const picked = () => {
      const text = window.getSelection()?.toString() || '';
      return shown ? text.replace(/·/g, ' ').replace(/→\t/g, '\t') : text;
    };
    const needs = (fn) => () => {
      const text = picked();
      if (!text.trim()) { toast('Marque um trecho do texto primeiro'); return; }
      fn(text);
    };
    el.replaceChildren(
      h('div', { class: 'py-row space-between' },
        h('span', { class: 'field-label' }, icon('file', 13), ` ${path.split(/[\\/]/).pop()}`,
          h('small', { class: 'muted' }, ` · ${answer.codificacao} · ${fmtInt(answer.tamanho)} bytes${answer.cortado ? ` · primeiras ${fmtInt(lines.length)} linhas` : ''}`)),
        button({ icon: 'x', title: 'Fechar o texto', size: 'sm', variant: 'ghost', onClick: () => { el.hidden = true; } })),
      h('div', { class: 'py-row' },
        h('label', { class: 'py-check' }, h('input', { type: 'checkbox', checked: shown, onchange: (e) => { shown = e.target.checked; paint(); } }), ' Espaços e tabulações visíveis'),
        button({ icon: 'copy', label: 'Copiar como exemplo', size: 'sm', onClick: needs((t) => { insert(`exemplo = """${t}"""\n`); toast('Trecho inserido no código como exemplo'); }) }),
        button({ icon: 'wand', label: 'Criar expressão regular a partir disto', size: 'sm', onClick: needs((t) => regexDialog(t.split('\n')[0], lines, insert)) })),
      body);
  };
  return { el, open, files };
}
