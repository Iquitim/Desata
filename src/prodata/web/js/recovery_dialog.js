// Tela "Recuperar o que você estava fazendo" (spec 055, RF-5535..5537). Abre ao iniciar quando há cópias de uma
// sessão anterior, e a qualquer momento por Arquivo → Recuperar trabalho…. Recuperar abre a cópia numa aba marcada
// como não salva; o arquivo original só muda quando a pessoa salva. Se a origem mudou depois da cópia, a cópia abre
// como fluxo novo, para nada ser sobrescrito sem a pessoa ver.

import { api } from './api.js';
import { button, h } from './dom.js';
import { overviewSvg } from './flow_overview.js';
import { icon } from './icons.js';
import { flushRecovery, forgetCopy, recoveryOn, toggleRecovery } from './recovery.js';
import { mutate, store } from './store.js';
import { tabStates } from './tabs.js';
import { openSpaceFlow } from './team_editing.js';
import { openDialog, toast, toastError } from './ui.js';

let openFn = null; // o `open` do main.js: abre um fluxo numa aba (ou ativa a aba onde ele já está)

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function ago(date) {
  const min = Math.round((Date.now() - date.getTime()) / 60000);
  if (min < 1) return 'agora há pouco';
  if (min < 60) return `há ${plural(min, 'minuto', 'minutos')}`;
  const hours = Math.round(min / 60);
  if (hours < 24) return `há ${plural(hours, 'hora', 'horas')}`;
  return `há ${plural(Math.round(hours / 24), 'dia', 'dias')}`;
}

const fullDate = (date) => date.toLocaleString('pt-BR', { dateStyle: 'long', timeStyle: 'short' });

/** Mesmas configurações completas que a aba ganha ao abrir (main.js, `open`): a comparação fica justa. */
function complete(workflow) {
  const wf = structuredClone(workflow);
  for (const n of wf.nodes || []) n.config = { ...structuredClone(store.tools[n.type]?.default_config || {}), ...n.config };
  return wf;
}

function originText(origin) {
  if (origin.kind === 'file') return { icon: 'file', text: origin.path.split(/[\\/]/).pop(), title: origin.path };
  if (origin.kind === 'space') return { icon: 'folder', text: `Espaço ${origin.space_name || ''}`.trim(), title: 'Fluxo do espaço da equipe' };
  if (origin.kind === 'library') return { icon: 'workflow', text: 'Biblioteca', title: 'Fluxo da biblioteca' };
  return { icon: 'file-plus', text: 'Nunca salvo', title: 'Fluxo novo, que ainda não tinha sido salvo' };
}

/** Conteúdo salvo agora na origem (null: fluxo novo; erro: origem sumiu). */
async function currentOf(origin) {
  if (origin.kind === 'library') return api.workflow(origin.id);
  if (origin.kind === 'file') return (await api.openWorkflowFile(origin.path)).workflow;
  if (origin.kind === 'space') return (await api.spaceFlow(origin.space, origin.id)).fluxo;
  return null;
}

function changesText(c) {
  if (!c) return '';
  const bits = [];
  if (c.added) bits.push(`${plural(c.added, 'caixa', 'caixas')} a mais`);
  if (c.removed) bits.push(`${plural(c.removed, 'caixa', 'caixas')} a menos`);
  if (c.changed) bits.push(plural(c.changed, 'alterada', 'alteradas'));
  if (c.moved) bits.push(plural(c.moved, 'movida', 'movidas'));
  if (c.wires_added) bits.push(`${plural(c.wires_added, 'fio', 'fios')} a mais`);
  if (c.wires_removed) bits.push(`${plural(c.wires_removed, 'fio', 'fios')} a menos`);
  if (c.renamed) bits.push('nome trocado');
  return bits.length ? bits.join(' · ') : 'mudanças de arrumação';
}

/** Confere a origem da cópia: o que mudou e se a origem foi salva depois (RF-5535, RF-5537). */
async function inspect(copy) {
  if (copy.origin.kind === 'new') return { fresh: true, text: `${plural(copy.nodes, 'caixa', 'caixas')} · ${plural(copy.edges, 'fio', 'fios')}`, current: null };
  let current;
  try {
    current = await currentOf(copy.origin);
  } catch {
    return { fresh: true, missing: true, text: copy.origin.kind === 'file' ? 'O arquivo não foi encontrado' : 'A origem não existe mais', current: null };
  }
  const normal = complete(current);
  const [{ digest }, changes] = await Promise.all([api.recoveryDigest(normal), api.recoveryChanges(copy.key, normal)]);
  const later = Boolean(copy.base) && digest !== copy.base;
  return { fresh: later, later, text: changesText(changes), current };
}

/** Abre a cópia: pela origem (substituindo o conteúdo, com Ctrl+Z) ou como fluxo novo. */
async function recover(copy, check) {
  const full = await api.recoveryGet(copy.key);
  const wf = full.workflow;
  if (check.fresh) {
    if (copy.origin.kind !== 'new') {
      // A origem mudou ou sumiu: fluxo novo, sem origem, com o nome dizendo de onde veio (RF-5537).
      wf.id = `${wf.id.slice(0, 40)}_recuperado_${Date.now().toString(36)}`;
      wf.name = `${wf.name} (cópia recuperada)`;
    }
    await openFn(wf, { saved: false, autorun: false });
  } else {
    const o = copy.origin;
    if (o.kind === 'library') await openFn(check.current, { autorun: false });
    else if (o.kind === 'file') await openFn(check.current, { filePath: o.path, autorun: false });
    else if (!(await openSpaceFlow({ id: o.space, nome: o.space_name }, o.id, openFn, { quiet: true, autorun: false }))) throw new Error('O fluxo do espaço não abriu.');
    if (store.readonly) {
      // Outra pessoa está editando no espaço: a cópia abre como fluxo novo, para nada se perder.
      wf.id = `${wf.id.slice(0, 40)}_recuperado_${Date.now().toString(36)}`;
      wf.name = `${wf.name} (cópia recuperada)`;
      await openFn(wf, { saved: false, autorun: false });
    } else {
      const ids = wf.nodes.map((n) => n.id);
      mutate((cur) => {
        for (const k of Object.keys(cur)) delete cur[k];
        Object.assign(cur, wf);
      }, { affects: ids, structural: true });
    }
  }
  await flushRecovery(); // a aba recuperada ganha a própria cópia antes de a antiga sair
  await forgetCopy(copy.key);
}

function card(copy, full, actions) {
  const when = new Date(copy.saved_at);
  const origin = originText(copy.origin);
  const thumb = h('div', { class: 'rec-thumb' });
  const { svg } = overviewSvg(full.workflow, { width: 220, height: 118 });
  thumb.append(new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement);
  const status = h('div', { class: 'rec-status' }, h('span', { class: 'rec-wait' }, icon('refresh', 12), 'Conferindo a origem…'));
  const recoverBtn = button({ label: 'Recuperar', icon: 'undo', variant: 'primary', size: 'sm', disabled: true, onClick: () => actions.recover() });
  const discardBtn = button({ label: 'Descartar', icon: 'trash', variant: 'ghost', size: 'sm', onClick: () => actions.discard() });
  const el = h('article', { class: 'rec-card', 'aria-label': copy.name },
    thumb,
    h('div', { class: 'rec-info' },
      h('h3', { class: 'rec-name ellipsis', title: copy.name }, copy.name),
      h('div', { class: 'rec-meta' },
        h('span', { class: 'rec-origin', title: origin.title }, icon(origin.icon, 12), origin.text),
        h('span', { title: fullDate(when) }, ago(when))),
      status),
    h('div', { class: 'rec-actions' }, discardBtn, recoverBtn));
  return {
    el,
    ready(check) {
      recoverBtn.disabled = false;
      const lines = [h('span', { class: 'rec-changes' }, check.text)];
      if (check.later) lines.push(h('span', { class: 'rec-note warn' }, icon('alert', 12), 'A origem foi salva depois desta cópia: ela abre como fluxo novo, sem sobrescrever nada.'));
      else if (check.missing) lines.push(h('span', { class: 'rec-note warn' }, icon('alert', 12), 'A cópia abre como fluxo novo.'));
      status.replaceChildren(...lines);
    },
    busy(on) { recoverBtn.disabled = on; discardBtn.disabled = on; },
  };
}

/** Abre a tela. `startup`: chamada ao iniciar (sem cópias, não mostra nada). */
export async function openRecoveryDialog({ startup = false } = {}) {
  let listing;
  try {
    listing = await api.recoveryList();
  } catch (err) {
    if (!startup) toastError(err, 'Não foi possível listar as cópias de recuperação');
    return;
  }
  const mine = new Set(tabStates().map((t) => t.key)); // cópias das abas abertas agora não entram
  const copies = listing.copies.filter((c) => !mine.has(c.key));
  if (startup && !copies.length) return;
  const notes = [];
  if (listing.expired) notes.push(`${plural(listing.expired, 'cópia com mais de 14 dias foi apagada', 'cópias com mais de 14 dias foram apagadas')}.`);
  if (listing.trimmed) notes.push(`${plural(listing.trimmed, 'cópia antiga saiu', 'cópias antigas saíram')} pelo limite de 20 cópias ou 50 MB.`);

  const grid = h('div', { class: 'rec-grid' });
  const pending = new Map(); // chave → { copy, check, view }
  let close = () => {};
  const finish = () => { if (!pending.size) close(); };

  const fulls = await Promise.all(copies.map((c) => api.recoveryGet(c.key).catch(() => null)));
  copies.forEach((copy, i) => {
    if (!fulls[i]) return;
    const entry = { copy, check: null, view: null, recover: null };
    entry.recover = async ({ quiet = false } = {}) => {
      entry.view.busy(true);
      try {
        if (!entry.check) entry.check = await inspect(copy).catch(() => ({ fresh: true, missing: true }));
        await recover(copy, entry.check);
        pending.delete(copy.key);
        entry.view.el.remove();
        if (!quiet) toast(`"${copy.name}" recuperado`, { kind: 'success', detail: 'A aba está marcada como não salva. Salve para gravar.' });
        finish();
        return true;
      } catch (err) {
        entry.view.busy(false);
        toastError(err, 'Não foi possível recuperar');
        return false;
      }
    };
    entry.view = card(copy, fulls[i], {
      recover: () => entry.recover(),
      discard: async () => {
        await forgetCopy(copy.key);
        pending.delete(copy.key);
        entry.view.el.remove();
        finish();
      },
    });
    pending.set(copy.key, entry);
    grid.append(entry.view.el);
    inspect(copy).then((check) => { entry.check = check; entry.view.ready(check); })
      .catch(() => { entry.check = { fresh: true, missing: true, text: 'Não foi possível conferir a origem' }; entry.view.ready(entry.check); });
  });

  const empty = h('div', { class: 'empty rec-empty' }, icon('check', 22),
    h('strong', {}, 'Nenhuma cópia guardada'),
    h('span', {}, recoveryOn() ? 'Quando houver mudanças não salvas, a cópia aparece aqui se o programa fechar.' : 'A recuperação automática está desligada.'));
  const scheme = h('div', { class: 'rec-scheme', 'aria-hidden': 'true' },
    h('span', {}, icon('edit', 13), 'Mudança não salva'), icon('chevron-right', 13),
    h('span', {}, icon('shield', 13), 'Cópia neste computador'), icon('chevron-right', 13),
    h('span', {}, icon('undo', 13), 'Recuperar ou descartar'));
  const body = h('div', { class: 'rec-body' },
    h('p', { class: 'dialog-text' }, startup
      ? 'O programa fechou com mudanças que não tinham sido salvas. As cópias estão guardadas neste computador; os arquivos originais não foram alterados.'
      : 'Cópias de mudanças não salvas de sessões anteriores, guardadas neste computador.'),
    scheme,
    ...notes.map((n) => h('p', { class: 'rec-note' }, icon('info', 12), n)),
    pending.size ? grid : empty);
  // Uma de cada vez: cada cópia abre a própria aba antes da próxima.
  const recoverAll = async () => {
    let done = 0;
    for (const entry of [...pending.values()]) if (await entry.recover({ quiet: true })) done += 1;
    if (done) toast(`${plural(done, 'fluxo recuperado', 'fluxos recuperados')}`, { kind: 'success', detail: 'As abas estão marcadas como não salvas. Salve para gravar.' });
  };
  ({ close } = openDialog({
    title: 'Recuperar o que você estava fazendo',
    size: 'lg',
    body,
    actions: pending.size ? [
      button({ label: recoveryOn() ? 'Desligar a recuperação…' : 'Ligar a recuperação', variant: 'ghost', class: 'btn btn-ghost rec-toggle', onClick: () => { close(); toggleRecovery(); } }),
      button({ label: 'Decidir depois', onClick: () => close() }),
      button({ label: 'Recuperar tudo', icon: 'undo', variant: 'primary', onClick: recoverAll }),
    ] : [button({ label: 'Fechar', variant: 'primary', onClick: () => close() })],
  }));
}

export function initRecoveryDialog(open) {
  openFn = open;
}
