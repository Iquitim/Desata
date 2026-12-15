// Segurança das consultas de banco (spec 070): o selo ao vivo do editor, a janela de conferência e os limites da
// conexão. Conferir nunca acessa o banco: o servidor só lê o texto da consulta.

import { api } from './api.js';
import { button, debounce, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { store } from './store.js';
import { openDialog } from './ui.js';

export const SEALS = {
  ok: { label: 'Segura', icon: 'check-circle', text: 'Só lê, sem nada pesado à vista.' },
  warn: { label: 'Atenção', icon: 'alert', text: 'Só lê, mas pode pesar no banco.' },
  block: { label: 'Barrada', icon: 'x', text: 'Não roda: mexeria no banco.' },
};
const LEVEL_WORDS = { block: 'Barra', warn: 'Atenção', tip: 'Dica' };
export const DIALECTS = { postgres: 'PostgreSQL', mssql: 'SQL Server', fabric: 'Microsoft Fabric', odbc: 'Qualquer banco (ODBC)' };
const HONEST = 'A análise e os limites ajudam; a proteção definitiva são as permissões de leitura e os controles do banco.';

export function sealBadge(level, extra = '') {
  const seal = SEALS[level] || SEALS.ok;
  return h('span', { class: `qg-seal qg-${level}`, title: seal.text }, icon(seal.icon, 13), seal.label, extra ? h('small', {}, extra) : null);
}

/** Leva o cursor do texto até a linha e a coluna do achado. */
export function selectLine(textarea, line, column) {
  const lines = textarea.value.split('\n');
  let start = 0;
  for (let i = 0; i < Math.max(0, line - 1) && i < lines.length; i += 1) start += lines[i].length + 1;
  const row = lines[Math.max(0, line - 1)] || '';
  const from = start + Math.max(0, Math.min(row.length, column - 1));
  textarea.focus();
  textarea.setSelectionRange(from, start + row.length);
  const height = textarea.scrollHeight / Math.max(1, lines.length);
  textarea.scrollTop = Math.max(0, (line - 3) * height);
}

/** Cada achado: o que é, por que importa, como resolver e onde está. `onPick(f)` leva até a linha. */
export function findingList(findings, onPick) {
  return h('ul', { class: 'qg-findings' }, findings.map((f) => {
    const where = f.line ? `linha ${f.line}` : '';
    const body = [
      h('span', { class: 'qg-kind' }, LEVEL_WORDS[f.level] || f.level),
      h('span', { class: 'qg-text' },
        h('b', {}, f.title),
        f.detail ? h('span', {}, f.detail) : null,
        f.fix ? h('span', { class: 'qg-fix' }, icon('wand', 12), f.fix) : null,
        f.reading ? h('span', { class: 'qg-reading' }, `Lida como ${f.reading}: no ODBC a consulta precisa ser segura em todo banco.`) : null),
      where ? h('span', { class: 'qg-where' }, where) : null,
    ];
    return h('li', { class: `qg-finding qg-${f.level}` }, onPick && f.line
      ? h('button', { type: 'button', class: 'qg-pick', title: 'Ir até a linha', onclick: () => onPick(f) }, body)
      : h('div', { class: 'qg-pick' }, body));
  }));
}

function summary(res) {
  if (res.level === 'block') return 'Esta consulta não roda: ela mexeria no banco.';
  const warns = res.findings.filter((f) => f.level === 'warn').length;
  const tips = res.findings.length - warns;
  if (!res.findings.length) return 'Só lê, sem nada pesado à vista.';
  return [warns ? `${warns} ${warns === 1 ? 'aviso' : 'avisos'}` : '', tips ? `${tips} ${tips === 1 ? 'dica' : 'dicas'}` : ''].filter(Boolean).join(' e ');
}

/**
 * O selo ao vivo de uma consulta escrita (RF-7021). `target()`: { connection } ou { kind }. `onLevel(level)` a cada
 * conferência, para quem desliga a prévia e o salvar quando a consulta é barrada.
 */
export function liveSeal(textarea, { target, onLevel } = {}) {
  const head = h('div', { class: 'qg-head' });
  const list = h('div', { class: 'qg-list' });
  const el = h('div', { class: 'qg-live', 'aria-live': 'polite' }, head, list);
  let asked = 0;
  const pick = (f) => selectLine(textarea, f.line, f.column);
  const check = async () => {
    const query = textarea.value;
    const mine = ++asked;
    if (!query.trim()) {
      head.replaceChildren(h('span', { class: 'muted' }, icon('shield', 13), ' A consulta é conferida enquanto você escreve, sem acessar o banco.'));
      list.replaceChildren();
      onLevel?.('ok');
      return;
    }
    try {
      const res = await api.checkQuery({ query, ...target() });
      if (mine !== asked) return;
      head.replaceChildren(sealBadge(res.level), h('span', { class: 'qg-summary' }, summary(res)),
        h('span', { class: 'qg-dialect muted' }, `lida como ${res.dialect}`));
      const required = res.required
        ? h('p', { class: 'qg-required' }, icon('lock', 12), ` ${target().kind === 'fabric' ? 'O Fabric' : 'Esta conexão'} exige filtro ou limite: ao executar, a consulta seria barrada. A prévia funciona porque já limita as linhas.`)
        : null;
      list.replaceChildren(...[required, res.findings.length ? findingList(res.findings, pick) : null].filter(Boolean));
      onLevel?.(res.level);
    } catch (err) {
      if (mine === asked) head.replaceChildren(h('span', { class: 'text-error' }, icon('alert', 13), err.message));
    }
  };
  const later = debounce(check, 250);
  textarea.addEventListener('input', later);
  check();
  return { el, refresh: check };
}

// ------------------------------------------------------------------ limites da conexão (RF-7012..7016)

const TIMEOUTS = [[0, 'Sem limite'], [60, '1 minuto'], [300, '5 minutos'], [600, '10 minutos'], [1800, '30 minutos'], [3600, '1 hora'], [7200, '2 horas']];
const ROWS = [[0, 'Sem limite'], [100_000, '100 mil'], [1_000_000, '1 milhão'], [10_000_000, '10 milhões'], [50_000_000, '50 milhões']];
const PARALLEL = [[1, '1 por vez'], [2, '2 ao mesmo tempo'], [3, '3 ao mesmo tempo'], [4, '4 ao mesmo tempo'], [8, '8 ao mesmo tempo']];
export const KIND_NOTES = {
  postgres: 'No PostgreSQL o tempo máximo é encerrado no próprio servidor, e Parar cancela a consulta lá: ela para de rodar no banco.',
  mssql: 'No SQL Server o tempo máximo vale no servidor pelo driver, e Parar cancela a consulta lá: ela para de rodar no banco.',
  fabric: 'No SQL endpoint do Fabric o tempo máximo vale no servidor, e Parar cancela a consulta lá. As tabelas lidas direto do OneLake não passam pelo SQL endpoint.',
  odbc: 'No ODBC o tempo máximo e o Parar dependem do driver do banco. Se ele não aceitar, a leitura segue até o fim (fica registrado no log).',
};

/** As opções da lista, mais o valor salvo quando ele não é uma delas (escrito à mão no arquivo, por exemplo). */
function choices(list, value, unit) {
  return list.some(([v]) => v === value) ? list : [...list, [value, `${fmt.int(value)} ${unit}`]];
}

/** A seção Limites de segurança do cadastro da conexão. `setKind(kind)` troca a nota do banco. */
export function limitsSection(conn) {
  conn.max_parallel = conn.max_parallel || 2;
  const unlimited = h('p', { class: 'qg-unlimited', role: 'status' }, icon('alert', 12),
    ' Sem tempo máximo, uma consulta pesada pode ocupar o banco por horas. Só o Parar a interrompe.');
  const showUnlimited = () => { unlimited.hidden = Boolean(conn.timeout_seconds); };
  const select = (key, list, label, unit) => h('select', {
    class: 'input', 'aria-label': label,
    onchange: (e) => { conn[key] = Number(e.target.value); showUnlimited(); },
  }, choices(list, conn[key] || 0, unit).map(([v, l]) => h('option', { value: v, selected: (conn[key] || 0) === v }, l)));
  showUnlimited();
  const note = h('p', { class: 'qg-kind-note' });
  const setKind = (kind) => note.replaceChildren(icon('info', 12), ' ', KIND_NOTES[kind] || '');
  setKind(conn.kind);
  const el = h('fieldset', { class: 'qg-limits' },
    h('legend', {}, icon('shield', 14), 'Limites de segurança'),
    h('div', { class: 'conn-grid' },
      h('div', { class: 'field' }, h('label', { class: 'field-label' }, 'Tempo máximo'), select('timeout_seconds', TIMEOUTS, 'Tempo máximo', 'segundos'),
        h('p', { class: 'field-help' }, 'A prévia nunca espera mais de 1 minuto.')),
      h('div', { class: 'field' }, h('label', { class: 'field-label' }, 'Máximo de linhas'), select('max_rows', ROWS, 'Máximo de linhas', 'linhas'),
        h('p', { class: 'field-help' }, 'Passou do máximo: a leitura para e dá erro. Nunca corta em silêncio.')),
      h('div', { class: 'field' }, h('label', { class: 'field-label' }, 'Consultas ao mesmo tempo'), select('max_parallel', PARALLEL, 'Consultas ao mesmo tempo', 'ao mesmo tempo'),
        h('p', { class: 'field-help' }, 'As outras caixas esperam a vez, e o andamento mostra isso.'))),
    unlimited,
    h('label', { class: 'switch' },
      h('input', { type: 'checkbox', checked: Boolean(conn.require_filter), onchange: (e) => { conn.require_filter = e.target.checked; } }),
      h('span', { class: 'switch-track' }),
      h('span', {}, 'Exigir filtro ou limite', h('small', { class: 'qg-switch-help' }, 'Barra ler a tabela inteira (sem WHERE nem limite) e cruzar tabelas sem condição.'))),
    note,
    h('p', { class: 'qg-honest' }, icon('lock', 12),
      ' Só consultas de leitura (SELECT/WITH), com análise preventiva antes de ir ao banco. ', HONEST));
  return { el, setKind, conn };
}

/**
 * O aviso, uma vez, de que as conexões antigas ganharam o tempo máximo de 10 minutos (RF-7031). Fechar o aviso de
 * qualquer jeito conta como visto.
 */
let noticeShown = false;
export async function showLimitsNotice() {
  if (noticeShown) return;
  const { names } = await api.limitsNotice().catch(() => ({ names: [] }));
  if (!names.length || noticeShown) return;
  noticeShown = true;
  const list = names.length === 1 ? `A conexão ${names[0]}` : `As conexões ${names.slice(0, -1).join(', ')} e ${names.at(-1)}`;
  const dialog = openDialog({
    title: 'Limites de segurança nas conexões',
    size: 'md',
    onClose: () => api.ackLimitsNotice().catch(() => {}),
    body: h('div', { class: 'stack-sm qg-notice' },
      h('p', {}, icon('shield', 14), ` ${list} ${names.length === 1 ? 'ganhou' : 'ganharam'} o tempo máximo de 10 minutos por consulta, para nenhuma leitura ocupar o banco sem fim.`),
      h('p', { class: 'muted' }, 'Também valem: no máximo 2 consultas ao mesmo tempo em cada banco, e Parar cancela a consulta no servidor. Para mudar, abra a conexão em Dados › Conexões › Limites de segurança.')),
    actions: [button({ label: 'Entendi', variant: 'primary', onClick: () => dialog.close() })],
  });
}

// ------------------------------------------------------------------ a janela (RF-7022)

/** A consulta escrita no Fabric abre no mesmo cadastro da vista Dados, numa janela. */
async function editFabric(id) {
  const { fabricEditor } = await import('./fabric_ui.js');
  const source = store.fabricSources.find((s) => s.id === id);
  if (!source) return;
  let dialog = null;
  const host = { close: () => dialog?.close() };
  const editor = fabricEditor(source, { onSaved: () => dialog?.close() }, host);
  dialog = openDialog({ title: editor.title, body: editor.body, size: 'lg', actions: editor.actions });
}

function savedRow(item) {
  const open = h('div', { class: 'qg-row-body', hidden: true },
    item.error ? h('p', { class: 'text-error' }, icon('alert', 13), ' ', item.error) : null,
    item.findings?.length ? findingList(item.findings) : h('p', { class: 'muted' }, 'Nenhum problema encontrado.'),
    h('pre', { class: 'qg-sql' }, item.query || ''),
    h('div', { class: 'row' }, button({
      label: 'Editar a consulta', icon: 'edit', size: 'sm',
      onClick: () => (item.mode === 'fabric' ? editFabric(item.id) : import('./connections.js').then(({ openQueryEditor }) => {
        const query = store.queries.find((q) => q.id === item.id);
        if (query) openQueryEditor({ query, onSaved: () => {} });
      })),
    })));
  const first = item.error || item.findings?.find((f) => f.level !== 'tip')?.title || (item.findings?.length ? item.findings[0].title : 'Nenhum problema encontrado.');
  const head = h('button', {
    type: 'button', class: 'qg-row-head', 'aria-expanded': 'false',
    onclick: () => { open.hidden = !open.hidden; head.setAttribute('aria-expanded', String(!open.hidden)); },
  }, sealBadge(item.level), h('b', { class: 'ellipsis' }, item.name),
  h('span', { class: 'muted ellipsis' }, `${item.connection_name || item.connection}${item.mode === 'table' ? ' · tabela inteira' : ''}`),
  h('span', { class: 'qg-first ellipsis' }, first), icon('chevron-down', 14));
  return h('li', { class: `qg-row qg-${item.level}` }, head, open);
}

async function savedPane() {
  const pane = h('div', { class: 'qg-pane' }, h('p', { class: 'muted' }, 'Conferindo…'));
  try {
    const items = await api.checkSavedQueries();
    const order = { block: 0, warn: 1, ok: 2 };
    items.sort((a, b) => order[a.level] - order[b.level] || a.name.localeCompare(b.name));
    const count = (lvl) => items.filter((i) => i.level === lvl).length;
    pane.replaceChildren(items.length
      ? h('div', { class: 'stack-sm' },
        h('div', { class: 'qg-totals' }, ['block', 'warn', 'ok'].map((lvl) => sealBadge(lvl, String(count(lvl))))),
        h('ul', { class: 'qg-rows' }, items.map(savedRow)))
      : h('p', { class: 'muted pad' }, 'Nenhuma consulta de banco salva. Crie uma em Dados › Adicionar › Nova consulta de banco, ou escreva uma no Microsoft Fabric.'));
  } catch (err) {
    pane.replaceChildren(h('p', { class: 'text-error' }, icon('alert', 13), ' ', err.message));
  }
  return pane;
}

function pastePane() {
  let kind = store.connections[0]?.kind || 'odbc';
  const area = h('textarea', {
    class: 'input code qg-area', rows: 10, spellcheck: false, 'aria-label': 'Consulta para conferir',
    placeholder: 'Cole aqui uma consulta para conferir. Ex.: SELECT * FROM vendas',
  });
  const seal = liveSeal(area, { target: () => ({ kind }) });
  const dialect = h('select', {
    class: 'input', 'aria-label': 'Banco',
    onchange: (e) => { kind = e.target.value; seal.refresh(); },
  }, Object.entries(DIALECTS).map(([v, l]) => h('option', { value: v, selected: v === kind }, l)));
  return h('div', { class: 'qg-pane stack-sm' },
    h('div', { class: 'row qg-paste-head' }, h('label', { class: 'field-label' }, 'Banco'), dialect,
      h('span', { class: 'field-help' }, 'Cada banco lê textos e comentários de um jeito. O ODBC confere em todos.')),
    area, seal.el);
}

/** A janela Segurança das consultas: as salvas com o selo, e uma área para colar e conferir. Nunca acessa o banco. */
export async function openQueryGuard() {
  const body = h('div', { class: 'qg-window stack-sm' });
  const tabs = h('div', { class: 'segmented small', role: 'tablist' });
  const content = h('div', {});
  const show = async (which) => {
    for (const b of tabs.children) b.setAttribute('aria-selected', String(b.dataset.m === which));
    content.replaceChildren(which === 'saved' ? await savedPane() : pastePane());
  };
  tabs.append(...[['saved', 'Consultas salvas'], ['paste', 'Conferir uma consulta']].map(([m, l]) => h('button', {
    type: 'button', class: 'segment', role: 'tab', dataset: { m }, onclick: () => show(m),
  }, l)));
  body.append(
    h('p', { class: 'qg-intro' }, icon('shield', 14),
      ' Análise preventiva, sem acessar o banco: o que ela reconhece como escrita é barrado, e o que pesa ganha um aviso com o jeito de resolver. ', HONEST),
    tabs, content);
  openDialog({ title: 'Segurança das consultas', size: 'xl', body });
  await show(store.queries.length || store.fabricSources.some((s) => s.tipo === 'consulta') ? 'saved' : 'paste');
}
