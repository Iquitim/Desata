// Excluir várias fontes de uma vez (spec 061, RF-6101..6103, RF-6112, RF-6113): a vista Dados usa para as marcadas e
// para "Excluir pasta" com as fontes. O que acontece com cada tipo fica numa tabela só, e a janela diz antes: o
// arquivo enviado é apagado, o vinculado só perde o vínculo, a credencial do cofre sai junto, os fluxos que param.

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { usesOf } from './data_sources.js';
import { forgetSources } from './organization.js';
import { store } from './store.js';
import { openDialog, toast } from './ui.js';

const NAMES_SHOWN = 4;

/**
 * Cada grupo da janela, na ordem em que é excluído: as consultas antes das conexões delas. `test` diz se a fonte é do
 * grupo; `run` exclui; `what` diz o que acontece; `vault` diz se a credencial do cofre sai junto.
 */
export const GROUPS = [
  { id: 'uploaded', icon: 'file', one: 'arquivo enviado', many: 'arquivos enviados', test: (s) => s.kind === 'file' && !s.raw.linked_path,
    what: 'apagados da biblioteca do programa', run: (s) => api.deleteDataset(s.id) },
  { id: 'linked', icon: 'link', one: 'arquivo vinculado', many: 'arquivos vinculados', test: (s) => s.kind === 'file' && Boolean(s.raw.linked_path),
    what: 'só perdem o vínculo: os arquivos continuam no computador', run: (s) => api.deleteDataset(s.id), unlink: true },
  { id: 'folder', icon: 'directory', one: 'pasta de arquivos', many: 'pastas de arquivos', test: (s) => s.kind === 'folder',
    what: 'saem da vista Dados: as pastas e os arquivos continuam onde estão', run: (s) => api.deleteFolderSource(s.id), unlink: true },
  { id: 'pdf', icon: 'file-plus', one: 'leitor de PDF', many: 'leitores de PDF', test: (s) => s.kind === 'pdf',
    what: 'excluídos com a extração; a cópia enviada do PDF é apagada, o PDF vinculado continua onde está', run: (s) => api.deletePdf(s.id) },
  { id: 'const', icon: 'hash', one: 'constante', many: 'constantes', test: (s) => s.kind === 'const',
    what: 'excluídas', run: (s) => api.deleteConstant(s.id) },
  { id: 'api', icon: 'globe', one: 'API', many: 'APIs', test: (s) => s.kind === 'api',
    what: 'excluídas', vault: (s) => Boolean(s.raw.set_secrets?.length), run: (s) => api.deleteApi(s.id) },
  { id: 'query', icon: 'server', one: 'consulta de banco', many: 'consultas de banco', test: (s) => s.kind === 'query',
    what: 'excluídas', run: (s) => api.deleteQuery(s.id) },
  { id: 'jira', icon: 'list', one: 'consulta do Jira', many: 'consultas do Jira', test: (s) => s.kind === 'jira',
    what: 'excluídas, com os dados já carregados', run: (s) => api.deleteJiraQuery(s.id) },
  { id: 'conn', icon: 'database', one: 'conexão com banco', many: 'conexões com bancos', test: (s) => s.kind === 'conn',
    what: 'excluídas', vault: (s) => Boolean(s.raw.has_password), run: (s) => api.deleteConnection(s.id) },
  { id: 'jiraconn', icon: 'link', one: 'conexão com o Jira', many: 'conexões com o Jira', test: (s) => s.kind === 'jiraconn',
    what: 'excluídas', vault: (s) => Boolean(s.raw.has_token), run: (s) => api.deleteJiraConnection(s.id) },
];

const groupOf = (source) => GROUPS.find((g) => g.test(source)) || null;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const names = (list) => (list.length > NAMES_SHOWN
  ? `${list.slice(0, NAMES_SHOWN).join(', ')} e mais ${list.length - NAMES_SHOWN}` : list.join(', '));

/** O que entra na exclusão: só as fontes desta vista. As do espaço da equipe e os dados públicos ficam de fora. */
export function splitRemovable(sources) {
  const own = [];
  const others = [];
  for (const s of sources) (groupOf(s) && !s.parentKey ? own : others).push(s);
  return { own, others };
}

/** Os fluxos que deixam de funcionar, com as fontes de cada um. */
export function affectedFlows(sources) {
  const flows = new Map();
  for (const s of sources) {
    for (const use of usesOf(s)) {
      const seen = flows.get(use.workflow_id) || { id: use.workflow_id, name: use.workflow, sources: [] };
      if (!seen.sources.includes(s.title)) seen.sources.push(s.title);
      flows.set(use.workflow_id, seen);
    }
  }
  return [...flows.values()].sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'));
}

/** Consultas que ficam e perdem a conexão (a conexão sai, a consulta não). */
function orphanQueries(sources) {
  const leaving = new Set(sources.map((s) => s.key));
  const out = [];
  for (const s of sources) {
    if (s.kind === 'conn') out.push(...store.queries.filter((q) => q.connection === s.id && !leaving.has(`query:${q.id}`)).map((q) => q.name));
    if (s.kind === 'jiraconn') out.push(...store.jiraQueries.filter((q) => q.connection === s.id && !leaving.has(`jira:${q.id}`)).map((q) => q.name));
  }
  return out;
}

/** O resumo da exclusão: por tipo, o que acontece, os fluxos afetados, o cofre e o que fica de fora. */
export function removalSummary(sources, others = []) {
  const rows = GROUPS.map((g) => ({ g, items: sources.filter((s) => groupOf(s) === g) })).filter((r) => r.items.length);
  const vault = sources.filter((s) => groupOf(s)?.vault?.(s));
  const flows = affectedFlows(sources);
  const orphans = orphanQueries(sources);
  return h('div', { class: 'rm-summary' },
    h('ul', { class: 'rm-kinds' }, rows.map(({ g, items }) => h('li', { class: 'rm-kind', dataset: { group: g.id } },
      h('span', { class: 'rm-kind-icon' }, icon(g.icon, 14)),
      h('div', {}, h('strong', {}, plural(items.length, g.one, g.many)), h('span', { class: 'rm-what' }, `: ${g.what}.`),
        h('small', { class: 'rm-names' }, names(items.map((s) => s.title))))))),
    vault.length ? h('p', { class: 'rm-note rm-vault' }, icon('lock', 13),
      ` A credencial guardada no cofre do Windows sai junto (${names(vault.map((s) => s.title))}).`) : null,
    orphans.length ? h('p', { class: 'rm-note rm-warn' }, icon('alert', 13),
      ` ${plural(orphans.length, 'consulta fica', 'consultas ficam')} sem a conexão e ${orphans.length === 1 ? 'deixa' : 'deixam'} de funcionar: ${names(orphans)}.`) : null,
    flows.length ? h('div', { class: 'rm-flows rm-warn' },
      h('p', {}, icon('alert', 13), h('strong', {}, ` ${plural(flows.length, 'fluxo deixa', 'fluxos deixam')} de funcionar:`)),
      h('ul', {}, flows.slice(0, 8).map((f) => h('li', {}, h('b', {}, f.name), ` (${names(f.sources)})`))),
      flows.length > 8 ? h('p', { class: 'field-help' }, `e mais ${flows.length - 8} fluxo(s)`) : null)
      : h('p', { class: 'rm-note' }, icon('check', 13), ' Nenhum fluxo da biblioteca usa estas fontes.'),
    others.length ? h('p', { class: 'rm-note' }, icon('info', 13),
      ` Ficam de fora (não são excluídas daqui): ${names(others.map((s) => s.title))}.`) : null);
}

/** O nome do botão: "Excluir 7 fontes", "Remover vínculo de 2 arquivos", "Excluir / remover vínculo de 5 fontes". */
export function removeLabel(sources) {
  const unlink = sources.filter((s) => groupOf(s)?.unlink).length;
  const n = sources.length;
  if (unlink === n) return n === 1 ? 'Remover vínculo' : `Remover vínculo de ${n} fontes`;
  if (unlink) return `Excluir / remover vínculo de ${n} fontes`;
  return n === 1 ? 'Excluir 1 fonte' : `Excluir ${n} fontes`;
}

/**
 * Exclui uma por uma, na ordem dos grupos, e segue se uma falhar (RF-6103). `onProgress(feitas, total, fonte)`.
 * Devolve as que saíram e as que não, com o motivo.
 */
export async function runRemoval(sources, onProgress = () => {}) {
  const ordered = [...sources].sort((a, b) => GROUPS.indexOf(groupOf(a)) - GROUPS.indexOf(groupOf(b)));
  const done = [];
  const failed = [];
  for (const [i, s] of ordered.entries()) {
    onProgress(i, ordered.length, s);
    try {
      await groupOf(s).run(s);
      done.push(s);
    } catch (err) {
      failed.push({ source: s, reason: err?.message || String(err) });
    }
  }
  onProgress(ordered.length, ordered.length, null);
  if (done.length) await forgetSources(done.map((s) => s.key));
  return { done, failed };
}

/**
 * A janela da exclusão em grupo. `folder`: excluir a pasta também, com a escolha Só a pasta / A pasta e as fontes
 * (RF-6101). `deleteFolder()` exclui a pasta; `refresh()` atualiza as listas. `subfolders`: quantas subpastas saem
 * junto (spec 066); as fontes contadas são as de todos os níveis. Devolve true se algo mudou.
 */
export function removeSourcesDialog(sources, { folder = null, deleteFolder = async () => {}, refresh = async () => {}, subfolders = 0 } = {}) {
  const { own, others } = splitRemovable(sources);
  return new Promise((resolve) => {
    let changed = false;
    let busy = false;
    let closed = false;
    const setLabel = (btn, text) => { const span = btn.querySelector('span'); span.textContent = text; btn.title = text; btn.setAttribute('aria-label', text); };
    let choice = 'folder';
    const summary = removalSummary(own, others);
    const label = () => (folder ? choice === 'folder' ? 'Excluir só a pasta' : `Excluir a pasta e ${plural(own.length, 'fonte', 'fontes')}` : removeLabel(own));
    const go = button({ icon: 'trash', label: label(), variant: 'danger', disabled: !own.length && !folder, onClick: () => start() });
    const cancel = button({ label: 'Cancelar', variant: 'ghost', onClick: () => close() });
    const option = (value, title, help) => h('label', { class: ['rm-choice', value === choice && 'on'], dataset: { choice: value } },
      h('input', { type: 'radio', name: 'rm-choice', value, checked: value === choice, onchange: () => pick(value) }),
      h('span', {}, h('strong', {}, title), h('small', {}, help)));
    const choices = folder ? h('div', { class: 'rm-choices', role: 'radiogroup', 'aria-label': 'O que excluir' },
      option('folder', subfolders ? `Só a pasta e ${subfolders === 1 ? 'a subpasta' : `as ${subfolders} subpastas`}` : 'Só a pasta',
        `As ${plural(own.length, 'fonte volta', 'fontes voltam')} para "Sem pasta"${subfolders ? ', de todos os níveis' : ''}. Nenhuma fonte é apagada e nenhum fluxo muda.`),
      option('all', `A pasta e ${plural(own.length, 'fonte', 'fontes')}`, 'Cada fonte sai como no detalhe dela: veja abaixo o que acontece com cada tipo.')) : null;
    const details = h('div', { class: 'rm-details', hidden: Boolean(folder) }, summary);
    const progress = h('div', { class: 'rm-progress', hidden: true, role: 'status', 'aria-live': 'polite' });
    const body = h('div', { class: 'stack-sm rm-body' }, choices, details, progress);
    function pick(value) {
      choice = value;
      for (const el of body.querySelectorAll('.rm-choice')) el.classList.toggle('on', el.dataset.choice === value);
      details.hidden = value === 'folder';
      setLabel(go, label());
    }
    const { el, close } = openDialog({
      title: folder ? `Excluir a pasta ${folder.name}?` : `Excluir ${plural(own.length, 'fonte', 'fontes')}?`,
      size: 'md', body, actions: [cancel, go],
      onClose: () => { closed = true; if (!busy) resolve(changed); },
    });
    el.addEventListener('cancel', (e) => { if (busy) e.preventDefault(); }); // Esc no meio da exclusão: espera terminar
    async function start() {
      if (folder && choice === 'folder') {
        await deleteFolder();
        changed = true;
        close();
        return;
      }
      busy = true;
      go.disabled = true;
      cancel.disabled = true;
      choices?.setAttribute('hidden', '');
      details.hidden = true;
      progress.hidden = false;
      const bar = h('progress', { max: String(own.length), value: '0' });
      const text = h('p', {}, 'Começando…');
      progress.replaceChildren(text, bar);
      const result = await runRemoval(own, (i, n, s) => {
        bar.value = i;
        text.textContent = s ? `Excluindo ${i + 1} de ${n}: ${s.title}…` : `Pronto: ${n} de ${n}.`;
      });
      changed = result.done.length > 0;
      const all = !result.failed.length;
      if (folder && all) await deleteFolder();
      await refresh();
      busy = false;
      if (closed) { resolve(changed); return; } // fechada pelo fundo no meio: o resultado vem pela lista atualizada
      if (all) {
        const gone = plural(result.done.length, 'fonte excluída', 'fontes excluídas');
        toast(folder ? `Pasta ${folder.name} e ${gone}` : gone, { kind: 'success',
          detail: own.some((s) => groupOf(s).vault?.(s)) ? 'A credencial guardada no cofre do Windows saiu junto.' : '' });
        close();
        return;
      }
      progress.replaceChildren(
        h('p', { class: 'rm-result' }, icon('alert', 14), h('strong', {},
          ` ${plural(result.done.length, 'fonte saiu', 'fontes saíram')}; ${plural(result.failed.length, 'não saiu', 'não saíram')}:`)),
        h('ul', { class: 'rm-failed' }, result.failed.map((f) => h('li', {}, h('b', {}, f.source.title), ` — ${f.reason}`))),
        ...(folder ? [h('p', { class: 'field-help' }, `A pasta ${folder.name} fica, com as que sobraram.`)] : []));
      cancel.disabled = false;
      setLabel(cancel, 'Fechar');
      go.hidden = true;
    }
  });
}
