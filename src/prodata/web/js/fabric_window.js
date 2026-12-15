// Janela Microsoft Fabric… do menu Arquivo (spec 064, RF-6401..6403): a conta conectada, o ID de aplicativo próprio
// para o login de pessoa e o aplicativo da organização para os agendamentos. O segredo vai para o cofre e não volta.

import { api } from './api.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { limitsSection } from './query_guard.js';
import { openDialog, toast, toastError } from './ui.js';

const field = (label, input, help = '') => h('label', { class: 'field' }, h('span', { class: 'field-label' }, label), input,
  help ? h('span', { class: 'field-help' }, help) : null);

export async function openFabricWindow() {
  let data;
  let limits;
  try {
    [data, limits] = await Promise.all([api.fabricAccount(), api.fabricLimits()]);
  } catch (err) {
    toastError(err, 'Não foi possível abrir a conta do Fabric');
    return null;
  }
  const s = data.ajustes;
  const state = { forma: s.forma, client_id: s.client_id, app_id: s.app_id, tenant_id: s.tenant_id, segredo: '' };
  const accountBox = h('div', { class: 'fab-window-account' });
  const input = (key, attrs = {}) => h('input', { class: 'input mono', value: state[key] || '', autocomplete: 'off', spellcheck: false,
    oninput: (e) => { state[key] = e.target.value; }, ...attrs });

  const renderAccount = (acc) => accountBox.replaceChildren(acc
    ? h('div', { class: 'fab-account' },
      h('span', { class: 'fab-avatar' }, icon(acc.forma === 'aplicativo' ? 'building' : 'user', 16)),
      h('div', { class: 'fab-who' }, h('b', {}, acc.nome),
        h('small', {}, acc.forma === 'aplicativo' ? `Aplicativo da organização · ${acc.organizacao}`
          : `${acc.email} · ${acc.organizacao}${acc.ultimo_uso ? ` · último uso em ${fmt.date(acc.ultimo_uso)}` : ''}`)),
      acc.vencendo ? h('span', { class: 'fab-warn' }, icon('alert', 13), ` ${acc.dias_sem_uso} dias sem uso`) : null,
      button({ label: 'Sair da conta', variant: 'ghost', size: 'sm', onClick: async () => { await api.fabricLogout(); renderAccount(null); toast('Acesso ao Fabric apagado deste computador'); } }))
    : h('div', { class: 'fab-account' },
      h('span', { class: 'fab-avatar fab-avatar-empty' }, icon('user', 16)),
      h('div', { class: 'fab-who' }, h('b', {}, 'Nenhuma conta conectada'), h('small', {}, 'Entre na vista Dados › Adicionar › Microsoft Fabric.'))));
  renderAccount(data.conta);

  const person = h('div', { class: 'stack-sm' },
    field('ID do aplicativo próprio (opcional)', input('client_id', { placeholder: s.client_id_padrao }),
      'Deixe vazio para usar o aplicativo público da Microsoft. Use um ID próprio quando a organização bloqueia o público e pede que cada programa tenha o seu.'));
  const app = h('div', { class: 'stack-sm' },
    h('p', { class: 'field-help' }, 'Para agendamentos que rodam sem ninguém na frente: não vence a cada 90 dias. A TI cria o aplicativo no Entra ID, dá acesso de leitura aos workspaces e informa estes dados.'),
    field('ID do aplicativo', input('app_id', { placeholder: '00000000-0000-0000-0000-000000000000' })),
    field('ID do tenant ou domínio', input('tenant_id', { placeholder: 'exemplo.com.br' })),
    field('Segredo do aplicativo', input('segredo', { type: 'password', placeholder: s.tem_segredo ? 'Guardado no cofre. Cole outro para trocar.' : '' }),
      'Fica no cofre do Windows e nunca vai para fluxos, arquivos ou registros.'));
  const choice = (value, title, text) => h('label', { class: 'fab-choice' },
    h('input', { type: 'radio', name: 'fab-forma', value, checked: state.forma === value, onchange: () => { state.forma = value; show(); } }),
    h('span', {}, h('b', {}, title), h('small', {}, text)));
  const show = () => { person.hidden = state.forma !== 'pessoa'; app.hidden = state.forma !== 'aplicativo'; };
  show();

  const guard = limitsSection({ ...limits, kind: 'fabric' }); // os limites do SQL endpoint (spec 070, RF-7042)
  const save = async () => {
    try {
      const { kind: _, ...rest } = guard.conn;
      await api.fabricSaveLimits(rest);
      await api.fabricSaveSettings(state);
      const fresh = await api.fabricAccount();
      renderAccount(fresh.conta);
      toast('Ajustes do Fabric salvos', { kind: 'success' });
      dialog.close();
    } catch (err) {
      toastError(err, 'Não foi possível salvar');
    }
  };
  const body = h('div', { class: 'stack-md fab-window' },
    accountBox,
    h('div', { class: 'field' }, h('span', { class: 'field-label' }, 'Como entrar'),
      choice('pessoa', 'Com a conta de cada pessoa', 'Login da Microsoft no navegador. O padrão.'),
      choice('aplicativo', 'Com o aplicativo da organização', 'ID, tenant e segredo informados pela TI.')),
    person, app,
    guard.el,
    h('p', { class: 'field-help' }, icon('lock', 12), ' O programa só lê do Fabric. Trocar a forma de entrar apaga o acesso guardado.'));
  const dialog = openDialog({
    title: 'Microsoft Fabric', body, size: 'lg',
    actions: [button({ label: 'Cancelar', onClick: () => dialog.close() }), button({ label: 'Salvar', variant: 'primary', onClick: save })],
  });
  return dialog;
}
