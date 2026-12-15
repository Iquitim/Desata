// Navegador do Microsoft Fabric (spec 064, RF-6401, RF-6411..6414, RF-6426): a conta no topo, colar endereço e busca,
// a árvore (workspaces › Lakehouses e Warehouses › Tabelas e Files) e, à direita, a prévia e Adicionar como fonte.
// Tudo só leitura, com a conta da pessoa; nenhuma resposta traz token.

import { api } from './api.js';
import { previewTable } from './datasets.js';
import { button, debounce, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { refreshFabric, slugOf } from './fabric_ui.js';
import { liveSeal } from './query_guard.js';
import { store } from './store.js';
import { openDialog, toast, toastError } from './ui.js';

const KIND_ICON = { Lakehouse: 'warehouse', Warehouse: 'database' };

/**
 * Abre o navegador. `onAdded(fonte)`: a fonte já salva (a vista Dados abre; o Database Input troca a caixa).
 * `start`: 'consulta' abre direto em Escrever a consulta, no primeiro item escolhido.
 */
export function openFabricBrowser({ onAdded = null, title = 'Microsoft Fabric' } = {}) {
  const ui = {
    account: undefined, // undefined: carregando; null: sem conta
    workspaces: null, open: new Set(), items: {}, tables: {}, files: {}, recent: [],
    search: '', found: null, selected: null, error: '',
  };
  const accountBar = h('div', { class: 'fab-account' });
  const tree = h('nav', { class: 'fab-tree', 'aria-label': 'Workspaces do Fabric' });
  const detail = h('section', { class: 'fab-detail', 'aria-live': 'polite' });
  const pasteInput = h('input', { class: 'input', placeholder: 'Cole o link do portal, a cadeia do SQL endpoint ou o caminho do OneLake',
    'aria-label': 'Colar endereço do Fabric', onkeydown: (e) => { if (e.key === 'Enter') goTo(); } });
  const searchInput = h('input', { class: 'input', type: 'search', placeholder: 'Buscar tabela ou arquivo nos workspaces abertos',
    'aria-label': 'Buscar no Fabric', oninput: debounce((e) => { ui.search = e.target.value; runSearch(); }, 250) });
  const body = h('div', { class: 'fab-browser' },
    accountBar,
    h('div', { class: 'fab-bar' },
      h('div', { class: 'fab-paste' }, icon('link', 14), pasteInput, button({ label: 'Ir', size: 'sm', onClick: () => goTo() })),
      h('div', { class: 'fab-search' }, icon('search', 14), searchInput)),
    h('div', { class: 'fab-panes' }, tree, detail));
  const dialog = openDialog({ title, body, size: 'xl' });
  dialog.el.classList.add('fab-dialog');

  const fail = (err) => {
    if (err?.code === 'fabric_login') { ui.account = null; renderAccount(); }
    return err?.message || String(err);
  };

  // ------------------------------------------------------------ conta (RF-6401, RF-6402)

  function renderAccount() {
    const acc = ui.account;
    if (acc === undefined) { accountBar.replaceChildren(h('span', { class: 'muted' }, 'Conferindo a conta…')); return; }
    if (!acc) {
      accountBar.replaceChildren(
        h('span', { class: 'fab-avatar fab-avatar-empty' }, icon('user', 16)),
        h('div', { class: 'fab-who' }, h('b', {}, 'Entre com a conta da Microsoft da empresa'),
          h('small', {}, 'Abre a página da Microsoft no navegador. Depois, você vê aqui o que a sua conta pode ver no Fabric. Só leitura.')),
        button({ icon: 'user', label: 'Entrar com a conta Microsoft', variant: 'primary', onClick: login }));
      tree.replaceChildren(); detail.replaceChildren(emptyDetail());
      return;
    }
    const initials = (acc.nome || acc.email || '?').split(/\s+/).map((p) => p[0]).slice(0, 2).join('').toUpperCase();
    accountBar.replaceChildren(...[ // replaceChildren escreveria "null": o aviso só entra quando existe
      h('span', { class: 'fab-avatar' }, initials),
      h('div', { class: 'fab-who' }, h('b', {}, acc.nome),
        h('small', {}, acc.forma === 'aplicativo' ? `Aplicativo da organização · ${acc.organizacao}` : `${acc.email} · ${acc.organizacao}`)),
      acc.vencendo ? h('span', { class: 'fab-warn' }, icon('alert', 13), ` ${acc.dias_sem_uso} dias sem uso: o acesso cai por volta dos 90`) : null,
      button({ label: 'Sair', variant: 'ghost', size: 'sm', title: 'Apaga o acesso guardado neste computador', onClick: logout })].filter(Boolean));
  }

  async function login() {
    accountBar.replaceChildren(h('span', { class: 'muted' }, icon('hourglass', 14), ' Termine o login na página da Microsoft que abriu no navegador…'));
    try {
      ui.account = await api.fabricLogin();
      renderAccount();
      await loadWorkspaces();
    } catch (err) {
      ui.account = null;
      renderAccount();
      toastError(err, 'Não foi possível entrar');
    }
  }

  async function logout() {
    await api.fabricLogout().catch(() => {});
    Object.assign(ui, { account: null, workspaces: null, items: {}, tables: {}, files: {}, selected: null, found: null });
    renderAccount();
  }

  // ------------------------------------------------------------ árvore (RF-6411)

  async function loadWorkspaces() {
    tree.replaceChildren(h('p', { class: 'muted pad' }, 'Carregando os workspaces…'));
    try {
      [ui.workspaces, ui.recent] = await Promise.all([api.fabricWorkspaces(), api.fabricRecent()]);
    } catch (err) {
      tree.replaceChildren(h('p', { class: 'text-error pad' }, icon('alert', 13), ` ${fail(err)}`));
      return;
    }
    renderTree();
    if (!ui.selected) detail.replaceChildren(emptyDetail());
  }

  const keyOf = (...parts) => parts.join('|');

  async function toggle(key, load) {
    if (ui.open.has(key)) { ui.open.delete(key); renderTree(); return; }
    ui.open.add(key);
    renderTree();
    try { await load(); } catch (err) { ui.error = `${fail(err)}`; toastError(err, 'Não foi possível abrir'); ui.open.delete(key); }
    renderTree();
  }

  const nodeRow = (depth, { iconName, label, meta = '', open = false, selected = false, onClick, expandable = false }) => h('button', {
    type: 'button', class: ['fab-node', selected && 'selected'], style: { '--depth': depth }, 'aria-expanded': expandable ? String(open) : null,
    onclick: onClick, title: label,
  }, expandable ? icon(open ? 'chevron-down' : 'chevron-right', 12) : h('span', { class: 'fab-twisty' }),
  icon(iconName, 14), h('span', { class: 'ellipsis' }, label), meta ? h('small', {}, meta) : null);

  const isSel = (s) => ui.selected && JSON.stringify(ui.selected.key) === JSON.stringify(s);

  function filesRows(ws, it, folder, depth) {
    const key = keyOf('f', ws.id, it.id, folder);
    const entries = ui.files[key];
    if (!entries) return [h('p', { class: 'muted fab-loading', style: { '--depth': depth } }, 'Carregando…')];
    if (!entries.length) return [h('p', { class: 'muted fab-loading', style: { '--depth': depth } }, 'Pasta vazia')];
    return entries.flatMap((e) => {
      const inner = e.caminho.replace(/^Files\/?/, '');
      const sel = ['file', ws.id, it.id, inner];
      if (!e.pasta) {
        return [nodeRow(depth, { iconName: 'file', label: e.nome, meta: fmt.bytes(e.tamanho), selected: isSel(sel),
          onClick: () => choose({ key: sel, tipo: 'arquivo', ws, it, caminho: inner, entry: e }) })];
      }
      const k = keyOf('f', ws.id, it.id, inner);
      const open = ui.open.has(k);
      return [nodeRow(depth, { iconName: 'directory', label: e.nome, expandable: true, open, selected: isSel(sel),
        onClick: () => { choose({ key: sel, tipo: 'pasta', ws, it, caminho: inner }); toggle(k, async () => { ui.files[k] = await api.fabricFiles(ws.id, it.id, inner); }); } }),
      ...(open ? filesRows(ws, it, inner, depth + 1) : [])];
    });
  }

  function itemRows(ws, it) {
    const tk = keyOf('t', ws.id, it.id);
    const fk = keyOf('f', ws.id, it.id, '');
    const rows = [];
    const tablesOpen = ui.open.has(tk);
    const found = ui.tables[tk];
    rows.push(nodeRow(2, { iconName: 'table', label: 'Tabelas', expandable: true, open: tablesOpen,
      meta: found ? fmt.int(found.tabelas.length) : '',
      onClick: () => toggle(tk, async () => { ui.tables[tk] = await api.fabricTables(ws.id, it.id, it.tipo); }) }));
    if (tablesOpen) {
      if (!found) rows.push(h('p', { class: 'muted fab-loading', style: { '--depth': 3 } }, 'Carregando…'));
      else if (!found.tabelas.length) rows.push(h('p', { class: 'muted fab-loading', style: { '--depth': 3 } }, 'Nenhuma tabela'));
      else {
        for (const t of found.tabelas) {
          const sel = ['table', ws.id, it.id, t.esquema, t.nome];
          rows.push(nodeRow(3, { iconName: 'table', label: t.esquema === 'dbo' ? t.nome : `${t.esquema}.${t.nome}`, selected: isSel(sel),
            onClick: () => choose({ key: sel, tipo: 'tabela', ws, it, esquema: t.esquema, tabela: t.nome }) }));
        }
      }
    }
    if (it.tipo === 'Lakehouse') {
      const open = ui.open.has(fk);
      rows.push(nodeRow(2, { iconName: 'directory', label: 'Files', expandable: true, open,
        onClick: () => toggle(fk, async () => { ui.files[fk] = await api.fabricFiles(ws.id, it.id, ''); }) }));
      if (open) rows.push(...filesRows(ws, it, '', 3));
    }
    return rows;
  }

  function renderTree() {
    if (ui.found) { renderFound(); return; }
    const rows = [];
    if (ui.recent.length) {
      rows.push(h('h4', { class: 'fab-group' }, icon('clock', 12), ' Recentes'));
      for (const r of ui.recent.slice(0, 6)) {
        const label = r.tabela ? `${r.esquema}.${r.tabela}` : r.caminho || r.item?.nome;
        rows.push(nodeRow(0, { iconName: r.tipo === 'tabela' ? 'table' : r.tipo === 'arquivo' ? 'file' : r.tipo === 'pasta' ? 'directory' : 'warehouse',
          label, meta: `${r.workspace?.nome || ''} › ${r.item?.nome || ''}`, onClick: () => openRef(r) }));
      }
      rows.push(h('h4', { class: 'fab-group' }, icon('folder', 12), ' Workspaces'));
    }
    for (const ws of ui.workspaces || []) {
      const wk = keyOf('w', ws.id);
      const open = ui.open.has(wk);
      rows.push(nodeRow(0, { iconName: 'folder', label: ws.nome, expandable: true, open,
        onClick: () => toggle(wk, async () => { ui.items[ws.id] = await api.fabricItems(ws.id); }) }));
      if (!open) continue;
      const list = ui.items[ws.id];
      if (!list) { rows.push(h('p', { class: 'muted fab-loading', style: { '--depth': 1 } }, 'Carregando…')); continue; }
      if (!list.length) rows.push(h('p', { class: 'muted fab-loading', style: { '--depth': 1 } }, 'Nenhum Lakehouse ou Warehouse'));
      for (const it of list) {
        const ik = keyOf('i', ws.id, it.id);
        const itOpen = ui.open.has(ik);
        const sel = ['item', ws.id, it.id];
        rows.push(nodeRow(1, { iconName: KIND_ICON[it.tipo] || 'warehouse', label: it.nome, meta: it.tipo, expandable: true, open: itOpen, selected: isSel(sel),
          onClick: () => { choose({ key: sel, tipo: 'item', ws, it }); if (!itOpen) { ui.open.add(ik); renderTree(); } else toggle(ik, async () => {}); } }));
        if (itOpen) rows.push(...itemRows(ws, it));
      }
    }
    if (ui.workspaces && !ui.workspaces.length) rows.push(h('p', { class: 'muted pad' }, 'A sua conta não vê nenhum workspace.'));
    tree.replaceChildren(...rows);
  }

  // ------------------------------------------------------------ busca e endereço (RF-6412, RF-6414)

  async function runSearch() {
    if (!ui.search.trim()) { ui.found = null; renderTree(); return; }
    try { ui.found = await api.fabricSearch(ui.search); } catch (err) { ui.found = []; fail(err); }
    renderTree();
  }

  function renderFound() {
    const rows = [h('h4', { class: 'fab-group' }, icon('search', 12), ` ${ui.found.length} resultado${ui.found.length === 1 ? '' : 's'}`)];
    if (!ui.found.length) rows.push(h('p', { class: 'muted pad' }, 'Nada com esse nome nos workspaces já abertos. Abra um workspace na árvore, ou cole o endereço acima.'));
    for (const r of ui.found) {
      rows.push(nodeRow(0, { iconName: r.tipo === 'tabela' ? 'table' : r.tipo === 'arquivo' ? 'file' : r.tipo === 'pasta' ? 'directory' : 'warehouse',
        label: r.tabela ? `${r.esquema}.${r.tabela}` : r.caminho || r.item.nome, meta: r.caminho_tela, onClick: () => openRef(r) }));
    }
    tree.replaceChildren(...rows);
  }

  async function goTo() {
    const text = pasteInput.value.trim();
    if (!text) return;
    try {
      openRef(await api.fabricAddress(text));
      pasteInput.value = '';
    } catch (err) {
      toastError(err, 'Endereço não reconhecido');
      fail(err);
    }
  }

  /** Vai até o que um recente, uma busca ou um endereço aponta: abre o workspace e o item na árvore e escolhe. */
  async function openRef(r) {
    const ws = { id: r.workspace.id, nome: r.workspace.nome };
    const it = { id: r.item.id, nome: r.item.nome, tipo: r.item.tipo || 'Lakehouse' };
    ui.search = ''; searchInput.value = ''; ui.found = null;
    ui.open.add(keyOf('w', ws.id)); ui.open.add(keyOf('i', ws.id, it.id));
    try { ui.items[ws.id] = ui.items[ws.id] || await api.fabricItems(ws.id); } catch (err) { fail(err); }
    const known = (ui.items[ws.id] || []).find((x) => x.id === it.id);
    if (known) Object.assign(it, known);
    if (r.tipo === 'tabela') {
      choose({ key: ['table', ws.id, it.id, r.esquema, r.tabela], tipo: 'tabela', ws, it, esquema: r.esquema, tabela: r.tabela });
      const tk = keyOf('t', ws.id, it.id);
      ui.open.add(tk);
      api.fabricTables(ws.id, it.id, it.tipo).then((t) => { ui.tables[tk] = t; renderTree(); }).catch(() => {});
    } else if (r.tipo === 'arquivo' || r.tipo === 'pasta') {
      choose({ key: [r.tipo === 'arquivo' ? 'file' : 'pasta', ws.id, it.id, r.caminho], tipo: r.tipo, ws, it, caminho: r.caminho });
    } else {
      choose({ key: ['item', ws.id, it.id], tipo: 'item', ws, it });
    }
    renderTree();
  }

  // ------------------------------------------------------------ à direita: prévia e Adicionar (RF-6413)

  function emptyDetail() {
    return h('div', { class: 'fab-empty' },
      h('span', { class: 'fab-empty-icon' }, icon('warehouse', 28)),
      h('h3', {}, ui.account ? 'Escolha uma tabela ou um arquivo' : 'Tabelas e arquivos do Fabric, só leitura'),
      h('p', {}, ui.account
        ? 'Abra um workspace à esquerda, ou cole o endereço de uma tabela que alguém mandou. A prévia mostra as colunas e as primeiras 100 linhas, sem trazer a tabela inteira.'
        : 'Lakehouse lido direto do OneLake; Warehouse e consultas pelo SQL endpoint. O acesso fica cifrado neste computador e nunca vai para fluxos, arquivos ou registros.'));
  }

  const ref = (sel) => ({
    workspace: { id: sel.ws.id, nome: sel.ws.nome || '', tipo: 'Workspace' },
    item: { id: sel.it.id, nome: sel.it.nome || '', tipo: sel.it.tipo || 'Lakehouse' },
  });

  function definition(sel, extra = {}) {
    const base = { ...ref(sel), tipo: sel.tipo, esquema: sel.esquema || 'dbo', tabela: sel.tabela || '', caminho: sel.caminho || '' };
    return { ...base, ...extra };
  }

  function choose(sel) {
    ui.selected = sel;
    renderTree();
    const path = h('p', { class: 'fab-crumbs' }, `${sel.ws.nome || sel.ws.id} › ${sel.it.nome || sel.it.id}`,
      sel.tabela ? ` › ${sel.esquema}.${sel.tabela}` : sel.caminho ? ` › Files/${sel.caminho}` : '');
    if (sel.tipo === 'item') { detail.replaceChildren(itemDetail(sel, path)); return; }
    if (sel.tipo === 'tabela') { detail.replaceChildren(tableDetail(sel, path)); return; }
    detail.replaceChildren(fileDetail(sel, path));
  }

  function itemDetail(sel, path) {
    return h('div', { class: 'fab-pane stack-md' },
      h('header', {}, h('h3', {}, icon(KIND_ICON[sel.it.tipo] || 'warehouse', 18), ` ${sel.it.nome}`), path),
      h('p', {}, sel.it.tipo === 'Warehouse'
        ? 'Warehouse: as tabelas são lidas pelo SQL endpoint, só com SELECT.'
        : 'Lakehouse: as tabelas são lidas direto do OneLake (Delta), que é mais rápido e não espera a sincronização do SQL endpoint. A área Files guarda arquivos soltos.'),
      h('div', { class: 'row wrap' },
        button({ icon: 'edit', label: 'Escrever a consulta', onClick: () => detail.replaceChildren(queryDetail(sel, path)) })));
  }

  function tableDetail(sel, path) {
    const box = h('div', { class: 'fab-preview' }, h('p', { class: 'muted' }, icon('hourglass', 13), ' Lendo as primeiras 100 linhas…'));
    const facts = h('p', { class: 'fab-facts' });
    const def = definition(sel);
    api.fabricPreview(def).then((p) => {
      facts.replaceChildren(`${p.caminho === 'sql' ? 'SQL endpoint' : 'OneLake'} · ${p.motivo} · ${fmt.int(p.columns.length)} colunas`);
      box.replaceChildren(previewTable(p.columns, p.rows));
    }).catch((err) => box.replaceChildren(h('p', { class: 'text-error' }, icon('alert', 13), ` ${fail(err)}`)));
    api.fabricTableInfo(def).then((info) => {
      const bits = [info.linhas !== null && info.linhas !== undefined ? `${fmt.int(info.linhas)} linhas` : null,
        info.atualizado_ms ? `atualizada em ${fmt.date(new Date(info.atualizado_ms).toISOString())}` : null].filter(Boolean);
      if (bits.length) facts.append(` · ${bits.join(' · ')}`);
    }).catch(() => {});
    return h('div', { class: 'fab-pane stack-sm' },
      h('header', { class: 'fab-pane-head' }, h('div', {}, h('h3', {}, icon('table', 18), ` ${sel.tabela}`), path, facts),
        h('div', { class: 'row wrap' },
          button({ icon: 'edit', label: 'Escrever a consulta', onClick: () => detail.replaceChildren(queryDetail(sel, path, `SELECT TOP 1000 *\nFROM [${sel.esquema}].[${sel.tabela}]`)) }),
          button({ icon: 'plus', label: 'Adicionar como fonte', variant: 'primary', onClick: () => add(def, sel.tabela) }))),
      box);
  }

  function fileDetail(sel, path) {
    const pattern = h('input', { class: 'input input-sm mono', value: '*.csv', 'aria-label': 'Padrão dos arquivos' });
    const e = sel.entry;
    const name = sel.caminho.split('/').pop() || 'Files';
    return h('div', { class: 'fab-pane stack-md' },
      h('header', {}, h('h3', {}, icon(sel.tipo === 'arquivo' ? 'file' : 'directory', 18), ` ${name}`), path),
      sel.tipo === 'arquivo'
        ? h('p', {}, e ? `${fmt.bytes(e.tamanho)} · modificado em ${fmt.date(e.modificado)}. ` : '',
          'O arquivo é baixado para este computador na primeira leitura; depois, só quando mudar no Fabric. A leitura usa as mesmas opções do Input Data (CSV, Excel, Parquet…).')
        : h('div', { class: 'stack-xs' },
          h('p', {}, 'Todos os arquivos da pasta que casam com o padrão entram um embaixo do outro, como no Input Folder. Só o que mudou é baixado de novo.'),
          h('label', { class: 'field' }, h('span', { class: 'field-label' }, 'Padrão dos arquivos'), pattern)),
      h('div', { class: 'row wrap' }, button({ icon: 'plus', label: 'Adicionar como fonte', variant: 'primary',
        onClick: () => add(definition(sel, sel.tipo === 'pasta' ? { opcoes: { pattern: pattern.value.trim() || '*' } } : {}), name) })));
  }

  /** Escrever a consulta (RF-6426): só SELECT e WITH, com a lista das tabelas do item para inserir os nomes. */
  function queryDetail(sel, path, initial = 'SELECT TOP 1000 *\nFROM ') {
    const text = h('textarea', { class: 'input mono fab-sql', rows: 9, spellcheck: false, 'aria-label': 'Consulta em T-SQL' }, initial);
    const out = h('div', { class: 'fab-preview' });
    const tk = keyOf('t', sel.ws.id, sel.it.id);
    const list = h('div', { class: 'fab-table-list' }, h('p', { class: 'muted' }, 'Carregando as tabelas…'));
    const insert = (name) => { const at = text.selectionStart; text.setRangeText(name, at, text.selectionEnd, 'end'); text.focus(); };
    const fill = (t) => list.replaceChildren(h('small', { class: 'field-label' }, 'Tabelas (clique para inserir)'),
      ...t.tabelas.map((x) => h('button', { type: 'button', class: 'fab-chip mono', onclick: () => insert(`[${x.esquema}].[${x.nome}]`) }, `${x.esquema}.${x.nome}`)));
    (ui.tables[tk] ? Promise.resolve(ui.tables[tk]) : api.fabricTables(sel.ws.id, sel.it.id, sel.it.tipo))
      .then((t) => { ui.tables[tk] = t; fill(t); }).catch((err) => list.replaceChildren(h('p', { class: 'text-error' }, fail(err))));
    const def = () => ({ ...ref(sel), tipo: 'consulta', consulta: text.value });
    const preview = () => {
      out.replaceChildren(h('p', { class: 'muted' }, icon('hourglass', 13), ' Rodando no SQL endpoint (até 100 linhas)…'));
      api.fabricPreview(def()).then((p) => out.replaceChildren(previewTable(p.columns, p.rows)))
        .catch((err) => out.replaceChildren(h('p', { class: 'text-error' }, icon('alert', 13), ` ${fail(err)}`)));
    };
    const previewBtn = button({ icon: 'eye', label: 'Prévia', onClick: preview });
    const addBtn = button({ icon: 'plus', label: 'Adicionar como fonte', variant: 'primary', onClick: () => add(def(), `Consulta ${sel.it.nome}`) });
    const seal = liveSeal(text, { // o selo da spec 070 (RF-7044): barrada não vai ao Fabric
      target: () => ({ kind: 'fabric' }),
      onLevel: (level) => { previewBtn.disabled = level === 'block'; addBtn.disabled = level === 'block'; },
    });
    return h('div', { class: 'fab-pane stack-sm' },
      h('header', { class: 'fab-pane-head' }, h('div', {}, h('h3', {}, icon('edit', 18), ' Escrever a consulta'), path,
        h('p', { class: 'field-help' }, icon('lock', 12), ' Só SELECT e WITH: o SQL endpoint é aberto em modo de leitura.')),
      h('div', { class: 'row wrap' }, previewBtn, addBtn)),
      text, seal.el, list, out);
  }

  async function add(def, name) {
    const taken = new Set(store.fabricSources.map((s) => s.id));
    let id = slugOf(name);
    for (let n = 2; taken.has(id); n += 1) id = `${slugOf(name).slice(0, 36)}_${n}`;
    try {
      const saved = await api.saveFabricSource({ ...def, id, nome: name });
      api.fabricAddRecent({ tipo: def.tipo === 'consulta' ? 'item' : def.tipo, workspace: def.workspace, item: def.item,
        esquema: def.esquema || '', tabela: def.tabela || '', caminho: def.caminho || '' }).catch(() => {});
      await refreshFabric();
      toast(`${saved.nome} está na vista Dados`, { kind: 'success', detail: 'Use no fluxo como Input Data.' });
      dialog.close();
      onAdded?.(saved);
    } catch (err) {
      toastError(err, 'Não foi possível adicionar a fonte');
    }
  }

  // ------------------------------------------------------------ início

  renderAccount();
  detail.replaceChildren(emptyDetail());
  api.fabricAccount().then(({ conta }) => {
    ui.account = conta;
    renderAccount();
    if (conta) loadWorkspaces();
  }).catch((err) => { ui.account = null; renderAccount(); toastError(err, 'Não foi possível conferir a conta'); });
  return dialog;
}
