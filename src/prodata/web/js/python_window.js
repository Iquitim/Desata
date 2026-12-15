// Janela Python… do menu Arquivo (spec 065): a aba Bibliotecas (RF-6551..6556) e a aba Códigos aprovados (RF-6515).
// Instalar é sempre em dois passos: Ver o que vem (o plano, com as dependências e o tamanho) e Instalar (só a lista
// conferida). A rede só é usada nesses dois passos, e a senha do índice interno fica no cofre.

import { whenStamp } from './date_style.js';
import { api } from './api.js';
import { button, h } from './dom.js';
import { chooseWheelFile, openLink } from './desktop.js';
import { icon } from './icons.js';
import { refreshPending } from './python_state.js';
import { emit } from './store.js';
import { confirmDialog, openDialog, toast, toastError } from './ui.js';

const LIB_WARNING = 'Uma biblioteca baixada roda com as mesmas permissões que você. Instale só bibliotecas que você conhece.';
const TABS = [
  { id: 'libs', label: 'Bibliotecas', icon: 'stack' },
  { id: 'approved', label: 'Códigos aprovados', icon: 'shield' },
];

const size = (bytes) => {
  if (!bytes) return '';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`;
};
const when = (iso) => (iso ? whenStamp(iso) : '');
const field = (label, input, help = '') => h('label', { class: 'field' }, h('span', { class: 'field-label' }, label), input,
  help ? h('span', { class: 'field-help' }, help) : null);

/** Acompanha uma tarefa do pip até terminar; ``onLog`` recebe as últimas linhas. Devolve o estado final. */
async function follow(taskId, onLog, alive) {
  for (;;) {
    const t = await api.pythonLibTask(taskId);
    onLog(t.andamento || []);
    if (t.estado !== 'rodando' || !alive()) return t;
    await new Promise((r) => setTimeout(r, 700));
  }
}

// ------------------------------------------------------------------ aba Bibliotecas

function libsTab(root, start) {
  const state = { task: null };
  const box = h('div', { class: 'py-libs' });
  const alive = () => box.isConnected;
  const progress = h('div', { class: 'py-progress', hidden: true });
  const logView = h('pre', { class: 'py-log', 'aria-live': 'polite' });
  const stop = button({ icon: 'x', label: 'Parar', size: 'sm', onClick: () => state.task && api.pythonLibStop(state.task) });
  progress.append(h('div', { class: 'py-progress-head' }, icon('hourglass', 14), h('span', { class: 'py-progress-what' }), stop), logView);
  const planBox = h('div', { class: 'py-plan' });
  const nameInput = h('input', { class: 'input mono', placeholder: 'rapidfuzz  ou  rapidfuzz==3.10.1', spellcheck: false, 'aria-label': 'Nome da biblioteca' });

  const run = async (what, call) => {
    if (state.task) return null;
    planBox.replaceChildren();
    progress.hidden = false;
    progress.querySelector('.py-progress-what').textContent = what;
    logView.textContent = '';
    try {
      const { tarefa } = await call();
      state.task = tarefa;
      const t = await follow(tarefa, (lines) => { logView.textContent = lines.join('\n'); logView.scrollTop = logView.scrollHeight; }, alive);
      if (!alive()) return null; // a janela fechou no meio: não há onde mostrar
      if (t.estado === 'erro') throw new Error(t.erro || 'Não deu para terminar.');
      if (t.estado === 'parado') { toast('Parado. Nada foi instalado.'); return null; }
      return t.resultado;
    } catch (err) {
      planBox.replaceChildren(h('div', { class: 'banner banner-error', role: 'alert' }, icon('alert', 15), h('div', { class: 'banner-body' }, err.message || String(err))));
      return null;
    } finally {
      state.task = null;
      progress.hidden = true;
    }
  };

  const showPlan = (plan, name, wheel) => {
    const items = plan.itens.filter((i) => !i.do_pacote);
    if (!items.length) {
      planBox.replaceChildren(h('p', { class: 'field-help' }, `${plan.pedida} já está instalada nesta versão.`));
      return;
    }
    const total = items.reduce((s, i) => s + (i.tamanho || 0), 0);
    const install = button({
      icon: 'download', label: items.length === 1 ? 'Instalar' : `Instalar estas ${items.length}`, variant: 'primary',
      onClick: async () => {
        const done = await run('Instalando…', () => api.pythonLibInstall(name, wheel, items.map(({ nome, versao }) => ({ nome, versao }))));
        if (!done) return;
        toast(`Instalada: ${done.instaladas.join(', ')}.`, { kind: 'success' });
        emit('python');
        refresh();
      },
    });
    planBox.replaceChildren(
      h('h3', {}, `O que vem com ${plan.pedida}`),
      h('table', { class: 'py-plan-table' },
        h('thead', {}, h('tr', {}, h('th', {}, 'Biblioteca'), h('th', {}, 'Versão'), h('th', {}, 'Tamanho'))),
        h('tbody', {}, items.map((i) => h('tr', {},
          h('td', {}, i.nome, i.pedida ? h('small', { class: 'muted' }, ' (pedida)') : h('small', { class: 'muted' }, ' (dependência)')),
          h('td', {}, i.versao), h('td', {}, size(i.tamanho) || '—'))))),
      h('p', { class: 'field-help' }, total ? `Total a baixar: ${size(total)}. ` : '', `Para o Python ${plan.python}. As bibliotecas do programa ficam como estão.`),
      plan.pagina && !wheel ? h('p', {}, button({ icon: 'link', label: 'Ver a página da biblioteca', size: 'sm', variant: 'ghost', onClick: () => openLink(plan.pagina) })) : '',
      h('div', { class: 'banner banner-warn', role: 'note' }, icon('shield', 15), h('div', { class: 'banner-body' }, LIB_WARNING)),
      h('div', { class: 'py-plan-actions' }, button({ label: 'Cancelar', onClick: () => planBox.replaceChildren() }), install));
  };

  const askPlan = async (name, wheel = '') => {
    const plan = await run(wheel ? 'Lendo o arquivo…' : `Procurando ${name}…`, () => api.pythonLibPlan(name, wheel));
    if (plan) showPlan(plan, name, wheel);
  };

  const installedList = h('div', { class: 'py-installed' });
  const packageList = h('p', { class: 'field-help' });
  const indexBox = h('div');

  const drawIndex = (idx) => {
    const url = h('input', { class: 'input', value: idx.interno ? idx.url : '', placeholder: 'https://pypi.empresa.local/simple', spellcheck: false });
    const user = h('input', { class: 'input', value: idx.usuario, autocomplete: 'off' });
    const pass = h('input', { class: 'input', type: 'password', autocomplete: 'new-password', placeholder: idx.tem_senha ? 'guardada no cofre (deixe vazio para manter)' : '' });
    indexBox.replaceChildren(h('details', { class: 'py-index', open: idx.interno },
      h('summary', {}, 'De onde baixar: ', h('b', {}, idx.interno ? 'índice interno da empresa' : 'PyPI (pypi.org)')),
      h('p', { class: 'field-help' }, 'Deixe o endereço vazio para usar o PyPI. A senha vai para o cofre do Windows e nunca para o fluxo ou para os registros.'),
      field('Endereço do índice', url), field('Usuário', user), field('Senha', pass),
      h('div', { class: 'py-plan-actions' }, button({
        label: 'Salvar', size: 'sm', variant: 'primary',
        onClick: async () => {
          try {
            drawIndex(await api.pythonIndex(url.value.trim(), user.value.trim(), pass.value ? pass.value : null));
            toast('Índice salvo.', { kind: 'success' });
          } catch (err) {
            toastError(err, 'Não deu para salvar o índice');
          }
        },
      }))));
  };

  const refresh = async () => {
    let data;
    try {
      data = await api.pythonLibs();
    } catch (err) {
      toastError(err, 'Não deu para ler as bibliotecas');
      return;
    }
    packageList.textContent = `Python ${data.python}. Vêm com o programa e não podem ser trocadas: ${data.pacote.map((p) => `${p.nome} ${p.versao}`).join(', ')}.`;
    installedList.replaceChildren(data.instaladas.length
      ? h('ul', { class: 'py-lib-list' }, data.instaladas.map((lib) => h('li', {},
        h('div', { class: 'py-lib-name' }, h('b', {}, lib.nome), ` ${lib.versao}`, lib.resumo ? h('small', { class: 'muted' }, ` · ${lib.resumo}`) : null),
        h('div', { class: 'py-lib-actions' },
          button({ icon: 'refresh', label: 'Atualizar', size: 'sm', title: 'Ver se há versão nova e o que vem junto', onClick: () => askPlan(lib.nome) }),
          button({
            icon: 'trash', label: 'Remover', size: 'sm', variant: 'ghost',
            onClick: async () => {
              if (!(await confirmDialog({ title: 'Remover a biblioteca?', message: `${lib.nome} sai deste computador. Caixas Python que a usam vão pedir para instalar de novo.`, confirm: 'Remover', danger: true }))) return;
              try {
                await api.pythonLibRemove(lib.nome);
                toast(`${lib.nome} removida.`);
                refresh();
              } catch (err) {
                toastError(err, 'Não deu para remover');
              }
            },
          })))))
      : h('p', { class: 'field-help' }, 'Nenhuma biblioteca extra instalada. As do programa já cobrem tabelas, datas, texto, números e Excel.'));
    drawIndex(data.indice);
  };

  box.append(
    h('section', { class: 'py-review-sec' }, h('h3', {}, 'Instalar uma biblioteca'),
      h('div', { class: 'py-install-row' }, nameInput,
        button({ icon: 'search', label: 'Ver o que vem', variant: 'primary', onClick: () => { const name = nameInput.value.trim(); if (name) askPlan(name); else nameInput.focus(); } }),
        button({ icon: 'file', label: 'De um arquivo .whl…', onClick: async () => { const path = await chooseWheelFile(); if (path) askPlan('', path); } })),
      progress, planBox),
    h('section', { class: 'py-review-sec' }, h('h3', {}, 'Instaladas neste computador'), installedList, packageList),
    indexBox);
  nameInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); box.querySelector('.py-install-row .btn-primary')?.click(); } });
  root.replaceChildren(box);
  refresh();
  if (start) { nameInput.value = start; askPlan(start); }
}

// ------------------------------------------------------------------ aba Códigos aprovados

async function approvedTab(root) {
  let items;
  try {
    items = await api.pythonApprovals();
  } catch (err) {
    toastError(err, 'Não deu para ler os códigos aprovados');
    return;
  }
  const filter = h('input', { class: 'input', type: 'search', placeholder: 'Procurar por fluxo, caixa ou código', 'aria-label': 'Procurar' });
  const list = h('ul', { class: 'py-approved' });
  const draw = () => {
    const q = filter.value.trim().toLowerCase();
    const shown = items.filter((i) => !q || `${i.nome_fluxo} ${i.fluxo} ${i.caixa} ${i.trecho}`.toLowerCase().includes(q));
    list.replaceChildren(...(shown.length ? shown.map((i) => h('li', {},
      h('div', { class: 'py-approved-head' },
        h('b', { title: `Fluxo ${i.fluxo}` }, i.nome_fluxo || 'Fluxo fora da biblioteca'), h('span', { class: 'muted' }, ` · caixa ${i.caixa} · ${when(i.quando)} · ${i.origem === 'escrito' ? 'escrito aqui' : 'aprovado na revisão'}`)),
      h('code', { class: 'py-approved-code' }, i.trecho || '(vazio)'),
      button({
        icon: 'x', label: 'Revogar', size: 'sm', variant: 'ghost',
        onClick: async () => {
          if (!(await confirmDialog({ title: 'Revogar a aprovação?', message: 'A caixa volta a Aguardando aprovação e não roda até alguém conferir o código de novo.', confirm: 'Revogar', danger: true }))) return;
          try {
            await api.pythonRevoke(i.fluxo, i.caixa, i.resumo);
            items = items.filter((x) => x !== i);
            draw();
            refreshPending();
          } catch (err) {
            toastError(err, 'Não deu para revogar');
          }
        },
      }))) : [h('li', { class: 'field-help' }, items.length ? 'Nada encontrado.' : 'Nenhum código aprovado neste computador.')]));
  };
  filter.addEventListener('input', draw);
  root.replaceChildren(h('div', { class: 'py-approved-wrap' },
    h('p', { class: 'field-help' }, 'A aprovação vale para aquele código exato, naquela caixa e neste computador. Ela nunca vai no arquivo do fluxo nem na pasta da equipe.'),
    filter, list));
  draw();
}

/** Abre a janela; ``tab`` 'libs' ou 'approved'; ``install`` já pede o plano daquela biblioteca. */
export function openPythonWindow({ tab = 'libs', install = '' } = {}) {
  const content = h('div', { class: 'py-window-body' });
  const segment = h('div', { class: 'segmented', role: 'tablist', 'aria-label': 'Python' });
  const show = (id, start = '') => {
    segment.replaceChildren(...TABS.map((t) => h('button', {
      type: 'button', class: 'segment', role: 'tab', 'aria-selected': String(t.id === id), onclick: () => show(t.id),
    }, icon(t.icon, 14), t.label)));
    if (id === 'libs') libsTab(content, start); else approvedTab(content);
  };
  const { close } = openDialog({
    title: 'Python',
    size: 'lg',
    body: h('div', { class: 'py-window' }, segment, content),
    actions: [button({ label: 'Fechar', onClick: () => close() })],
  });
  show(tab, install);
}
