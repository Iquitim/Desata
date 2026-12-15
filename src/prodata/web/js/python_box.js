// Painel da caixa Python (spec 065, RF-6503..6506, RF-6531..6534, RF-6556): o editor com as colunas das entradas ao
// lado, os modelos, as saídas e os nomes, os arquivos, o Testar, as mensagens do script e o selo da aprovação.
// O painel cuida de si: digitar não redesenha o inspetor, e as mudanças vão para a configuração da caixa.

import { api } from './api.js';
import { button, h } from './dom.js';
import { chooseDataFile, chooseFolder } from './desktop.js';
import { registerWidget } from './fields.js';
import { icon } from './icons.js';
import { pythonEditor } from './python_code.js';
import { librariesSection, openLibraries } from './python_libs_panel.js';
import { isWaiting, noteWritten, startEditing } from './python_state.js';
import { messagesBlock, textPanel, tryBlock } from './python_try.js';
import { nodeResult, on, store, upstreamColumns } from './store.js';
import { typeLabel } from './types.js';
import { confirmDialog, openDialog, showMenu, toastError } from './ui.js';

const MAX = 5;
const PORTS = ['in1', 'in2', 'in3', 'in4', 'in5'];
const DEFAULTS = { codigo: '', saidas: 1, nomes: [], formato: 'polars', arquivos: [], por_arquivo: false, bibliotecas: [], amostra: 1000 };
const baseName = (path) => String(path).split(/[\\/]/).pop();

/** As entradas ligadas, na ordem das portas: o nome da caixa de cima e as colunas. */
function inputsOf(nodeId) {
  const wf = store.workflow;
  return PORTS.flatMap((port, i) => {
    const edge = wf.edges.find((e) => e.target === nodeId && e.targetHandle === port);
    if (!edge) return [];
    const from = wf.nodes.find((n) => n.id === edge.source);
    const name = from?.label || store.tools[from?.type]?.name || edge.source;
    return [{ index: i + 1, port, name, columns: upstreamColumns(nodeId, port) }];
  });
}

function columnsSide(nodeId, insert) {
  const ins = inputsOf(nodeId);
  if (!ins.length) {
    return h('div', { class: 'py-side' }, h('p', { class: 'field-help' },
      'Sem tabela ligada: o código pode ler só os arquivos escolhidos abaixo, com ler_texto("nome") ou ler_linhas("nome").'));
  }
  return h('div', { class: 'py-side', role: 'list', 'aria-label': 'Colunas das entradas' }, ins.map((inp) => h('div', { class: 'py-side-group' },
    h('button', { type: 'button', class: 'py-side-title', title: `Inserir entrada[${inp.index}]`, onclick: () => insert(`entrada[${inp.index}]`) },
      h('code', {}, `entrada[${inp.index}]`), h('span', { class: 'ellipsis' }, inp.name)),
    inp.columns.length
      ? inp.columns.map((c) => h('button', {
        type: 'button', class: 'py-side-col', role: 'listitem', title: `Inserir "${c.name}"`, onclick: () => insert(`"${c.name}"`),
      }, h('span', { class: 'ellipsis' }, c.name), h('small', {}, typeLabel(c.type))))
      : h('p', { class: 'field-help' }, 'Execute a caixa de cima para ver as colunas.'))));
}

function outputsBlock(cfg, update) {
  const names = h('div', { class: 'py-names' });
  const draw = () => names.replaceChildren(...Array.from({ length: cfg.saidas }, (_, i) => h('label', { class: 'py-name' },
    h('span', { class: 'py-port' }, String(i + 1)),
    h('input', {
      class: 'input', value: cfg.nomes[i] || '', placeholder: i === 0 ? 'nome (opcional)' : `saida[${i + 1}]`,
      'aria-label': `Nome da saída ${i + 1}`,
      onchange: (e) => {
        const next = Array.from({ length: cfg.saidas }, (_, j) => cfg.nomes[j] || '');
        next[i] = e.target.value.trim().replace(/\s+/g, '_');
        update('nomes', next);
      },
    }))));
  draw();
  const count = h('select', {
    class: 'input py-count', 'aria-label': 'Quantas saídas',
    onchange: (e) => { update('saidas', Number(e.target.value)); draw(); },
  }, Array.from({ length: MAX }, (_, i) => h('option', { value: i + 1, selected: cfg.saidas === i + 1 }, String(i + 1))));
  const format = h('select', { class: 'input', 'aria-label': 'Tabelas em', onchange: (e) => update('formato', e.target.value) },
    h('option', { value: 'polars', selected: cfg.formato !== 'pandas' }, 'polars (mais rápido)'),
    h('option', { value: 'pandas', selected: cfg.formato === 'pandas' }, 'pandas'));
  return h('div', { class: 'py-block' },
    h('div', { class: 'py-row' },
      h('label', { class: 'field-label' }, 'Saídas', count),
      h('label', { class: 'field-label' }, 'Tabelas em', format)),
    h('p', { class: 'field-help' }, 'Devolva com saida[1] = tabela, ou pelo nome: saida["nome"] = tabela.'),
    names);
}

function filesBlock(cfg, update, openText) {
  const list = h('ul', { class: 'py-files' });
  const draw = () => list.replaceChildren(...(cfg.arquivos.length ? cfg.arquivos.map((path, i) => h('li', {},
    icon('file', 13), h('span', { class: 'ellipsis', title: path }, baseName(path)),
    button({ icon: 'eye', title: 'Ver o texto do arquivo', size: 'sm', variant: 'ghost', onClick: () => openText(path) }),
    button({
      icon: 'x', title: 'Tirar da lista', size: 'sm', variant: 'ghost',
      onClick: () => { update('arquivos', cfg.arquivos.filter((_, j) => j !== i)); draw(); },
    }))) : [h('li', { class: 'muted' }, 'Nenhum arquivo. O código pode ler só as tabelas que chegam.')]));
  const add = async (pick) => {
    const path = await pick();
    if (!path || cfg.arquivos.includes(path)) return;
    update('arquivos', [...cfg.arquivos, path]);
    draw();
  };
  draw();
  return h('div', { class: 'py-block' },
    h('div', { class: 'py-row space-between' },
      h('span', { class: 'field-label' }, 'Arquivos'),
      h('span', { class: 'py-row' },
        button({ icon: 'file-plus', label: 'Arquivo…', size: 'sm', onClick: () => add(() => chooseDataFile()) }),
        button({ icon: 'folder', label: 'Pasta…', size: 'sm', onClick: () => add(() => chooseFolder('', 'Pasta com os arquivos', 'D:\\Ponto\\2026-12')) }))),
    list,
    h('label', { class: 'py-check' },
      h('input', { type: 'checkbox', checked: cfg.por_arquivo, onchange: (e) => update('por_arquivo', e.target.checked) }),
      ' Rodar o código uma vez por arquivo, empilhando as saídas com a coluna do nome do arquivo'),
    h('p', { class: 'field-help' }, 'Qualquer arquivo de texto: TXT, LOG, DAT, PRN, XML, o cartão de ponto do relógio. No código: ler_texto("nome"), ler_linhas("nome"), arquivos["nome"].'));
}

function sealBanner(nodeId, cfg) {
  const host = h('div', { class: 'py-seal-host' });
  const draw = () => {
    const blocks = [];
    if (isWaiting(nodeId)) {
      blocks.push(h('div', { class: 'banner banner-warn py-seal', role: 'status' }, icon('shield', 15),
        h('div', { class: 'banner-body' },
          h('div', {}, h('b', {}, 'Aguardando aprovação.'), ' Este código chegou de outro lugar e não roda até você conferir e aprovar.'),
          h('div', { class: 'banner-action' }, button({
            icon: 'eye', label: 'Revisar e aprovar', size: 'sm', variant: 'primary',
            onClick: () => import('./python_approve.js').then((m) => m.openApproval(nodeId)),
          })))));
    }
    const need = nodeResult(nodeId)?.extra?.python_precisa || [];
    if (need.length) {
      blocks.push(h('div', { class: 'banner banner-warn', role: 'status' }, icon('alert', 15),
        h('div', { class: 'banner-body' },
          h('div', {}, h('b', {}, 'Precisa de: '), need.map((n) => `${n.nome} ${n.versao || ''}`.trim()).join(', ')),
          h('div', { class: 'banner-action' }, need.map((n) => button({
            icon: 'download', label: `Instalar ${n.nome}`, size: 'sm',
            onClick: () => import('./python_window.js').then((m) => m.openPythonWindow({ tab: 'libs', install: n.versao ? `${n.nome}==${n.versao}` : n.nome })),
          }))))));
    }
    host.replaceChildren(...blocks);
  };
  draw();
  const off = on('python', () => (host.isConnected ? draw() : off?.()));
  return host;
}

async function chooseModel(anchor, cfg, applyModel) {
  let models;
  try {
    models = await api.pythonModels();
  } catch (err) {
    toastError(err, 'Não deu para ler os modelos');
    return;
  }
  const box = anchor.getBoundingClientRect();
  showMenu(box.left, box.bottom + 4, models.map((m) => ({
    label: m.nome,
    title: `${m.descricao} Arquivo de exemplo: ${m.arquivos.join(', ')}.`,
    icon: 'book',
    onSelect: async () => {
      const written = cfg.codigo.trim() && !cfg.codigo.startsWith('# entrada[1] é a tabela');
      if (written && !(await confirmDialog({ title: 'Trocar o código?', message: `O código desta caixa será trocado pelo modelo “${m.nome}”. Dá para desfazer com Ctrl+Z.`, confirm: 'Trocar' }))) return;
      try {
        applyModel(await api.pythonUseModel(m.id));
      } catch (err) {
        toastError(err, 'Não deu para usar o modelo');
      }
    },
  })));
}

function largeEditor(get, set, nodeId) {
  const big = pythonEditor({ value: get(), rows: 30, onChange: set });
  big.classList.add('py-ed-large');
  const { close } = openDialog({
    title: 'Código Python',
    size: 'xl',
    body: h('div', { class: 'py-large' }, big, columnsSide(nodeId, (text) => big.py.insert(text))),
    actions: [button({ label: 'Concluir', variant: 'primary', onClick: () => close() })],
  });
  big.py.focus();
}

/** O widget do campo ``codigo``: a caixa inteira. */
function pythonBoxField(_field, value, set, ctx, _id, values = {}) {
  const nodeId = ctx.nodeId;
  const cfg = { ...DEFAULTS, ...values, codigo: value ?? values.codigo ?? '' };
  startEditing(nodeId, ctx.currentConfig?.() || cfg);
  const changed = () => noteWritten(nodeId, { ...(ctx.currentConfig?.() || {}), ...cfg });
  const update = (name, v) => {
    cfg[name] = v;
    if (name === 'codigo') set(v); else ctx.update(name, v);
    if (['codigo', 'arquivos', 'por_arquivo', 'formato', 'bibliotecas'].includes(name)) changed();
  };
  const libs = librariesSection(); // spec 071, RF-7101
  let libsTimer = 0;
  const checkLibraries = async (code, save = true) => {
    try {
      const res = await api.pythonLibsOfCode(code);
      libs.show(res);
      if (save && JSON.stringify(res.bibliotecas) !== JSON.stringify(cfg.bibliotecas)) update('bibliotecas', res.bibliotecas);
    } catch { /* a lista fica como estava */ }
  };
  const watchLibraries = (code) => {
    clearTimeout(libsTimer);
    libsTimer = setTimeout(() => checkLibraries(code), 900);
  };
  checkLibraries(cfg.codigo, false);
  const editor = pythonEditor({ value: cfg.codigo, onChange: (code) => { update('codigo', code); watchLibraries(code); } });
  const err = nodeResult(nodeId)?.status === 'error' ? nodeResult(nodeId)?.extra?.error_detail : null;
  const line = nodeResult(nodeId)?.extra?.python_linha;
  if (line) requestAnimationFrame(() => editor.py.markLine(line));
  const text = textPanel(nodeId, () => cfg.arquivos, (snippet) => editor.py.insert(snippet));
  const applyModel = (model) => {
    Object.entries(model).forEach(([k, v]) => update(k, v));
    editor.py.set(model.codigo);
    update('codigo', model.codigo);
    watchLibraries(model.codigo);
    ctx.rerender?.();
  };
  const modelButton = button({ icon: 'book', label: 'Modelos', size: 'sm', onClick: (e) => chooseModel(e.currentTarget, cfg, applyModel) });
  return h('div', { class: 'py-panel' },
    sealBanner(nodeId, cfg),
    h('div', { class: 'py-toolbar' },
      modelButton,
      button({ icon: 'stack', label: 'Bibliotecas', size: 'sm', title: 'As bibliotecas do Python: ver, instalar e remover', onClick: () => openLibraries() }),
      button({ icon: 'maximize', label: 'Tela grande', size: 'sm', onClick: () => largeEditor(() => editor.py.value(), (code) => { editor.py.set(code); update('codigo', code); watchLibraries(code); }, nodeId) }),
      h('small', { class: 'muted' }, 'Tab recua · Ctrl+/ comenta · Ctrl+F busca')),
    h('div', { class: 'py-main' }, editor, columnsSide(nodeId, (t) => editor.py.insert(t))),
    err ? h('details', { class: 'py-trace' }, h('summary', {}, 'Detalhes do erro'), h('pre', {}, err)) : null,
    libs.el,
    outputsBlock(cfg, update),
    filesBlock(cfg, update, (path) => text.open(path)),
    text.el,
    tryBlock(nodeId, cfg, update, (n) => editor.py.markLine(n)),
    messagesBlock(nodeId));
}

registerWidget('python_box', pythonBoxField);
