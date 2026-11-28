// Recuperação depois de fechar ou de uma queda (spec 055, RF-5531..5540): cada aba com mudança não salva ganha uma
// cópia na pasta de dados deste computador, uns 2 s depois da última mudança. A cópia some quando a aba é salva ou
// fechada com Não salvar; fechar o programa (ou faltar energia) mantém a cópia para a próxima abertura.
// A cópia nunca toca o arquivo da pessoa: quem decide gravar é ela.

import { api } from './api.js';
import { button, debounce, h, persist, storage } from './dom.js';
import { emit, on } from './store.js';
import { tabStates } from './tabs.js';
import { isProtected } from './trust_banner.js';
import { openDialog, toast } from './ui.js';

const KEY = 'prodata.recovery';
const DELAY = 2000; // depois da última mudança
const MIN_GAP = 2000; // entre duas gravações da mesma aba
const MAX_BYTES = 10 * 1024 * 1024;
const EXAMPLES = new Set(['demo_pipeline_360']);

let enabled = storage(KEY, true) !== false; // vem ligada (RF-5538)
const written = new Map(); // chave da aba → { json, at }: cópias gravadas nesta sessão
const protectedTabs = new Set(); // abas vistas em abertura protegida: nunca ganham cópia
const warnedBig = new Set();
let lastAt = null; // hora da última cópia gravada
let failed = false; // falha avisada uma vez; volta a avisar depois de uma gravação boa
let busy = false;

export const recoveryOn = () => enabled;
export const lastCopyAt = () => lastAt;

const digests = new Map(); // conteúdo salvo (texto) → impressão; poucas entradas, uma por Salvar

/** Impressão do conteúdo salvo, calculada pelo motor (a mesma ordem de chaves sempre). Vazio: nunca salvo. */
export async function savedDigest(text) {
  if (!text) return '';
  if (!digests.has(text)) {
    if (digests.size > 40) digests.clear();
    digests.set(text, (await api.recoveryDigest(JSON.parse(text))).digest);
  }
  return digests.get(text);
}

/** De onde a aba veio: a tela de recuperar reabre por aqui. */
export function originOf(st) {
  const wf = st.workflow;
  if (st.filePath) return { kind: 'file', path: st.filePath };
  if (st.space) return { kind: 'space', space: st.space.id, space_name: st.space.nome, id: wf.id };
  if (st.savedSnapshot) return { kind: 'library', id: wf.id };
  return { kind: 'new' };
}

/** Só leitura, lição, exemplo e abertura protegida não ganham cópia (RF-5532). */
function eligible({ key, active, state: st }) {
  const wf = st.workflow;
  if (!wf || st.readonly) return false;
  if (EXAMPLES.has(wf.id) || wf.id.startsWith('licao_')) return false;
  if (active && isProtected()) protectedTabs.add(key);
  return !protectedTabs.has(key);
}

async function writeCopy(tab, json) {
  const st = tab.state;
  if (json.length > MAX_BYTES) {
    if (!warnedBig.has(tab.key)) {
      warnedBig.add(tab.key);
      toast('Este fluxo é grande demais para a cópia de recuperação', { kind: 'warn', detail: 'Fluxos acima de 10 MB não ganham cópia. Salve com frequência (Ctrl+S).' });
    }
    return;
  }
  await api.recoverySave(tab.key, { name: st.workflow.name || 'Sem nome', origin: originOf(st), base: await savedDigest(st.savedSnapshot), workflow: st.workflow });
  written.set(tab.key, { json, at: Date.now() });
  lastAt = new Date();
  failed = false;
  emit('recovery');
}

/** Grava as abas alteradas e apaga as cópias das abas salvas ou fechadas. */
export async function flushRecovery() {
  if (!enabled) return;
  if (busy) { schedule(); return; }
  busy = true;
  try {
    const tabs = tabStates();
    const alive = new Set(tabs.map((t) => t.key));
    for (const [key] of written) {
      if (alive.has(key)) continue;
      written.delete(key); // aba fechada com Não salvar (RF-5534)
      await api.recoveryDelete(key);
    }
    let again = false;
    for (const tab of tabs) {
      if (!tab.dirty || !eligible(tab)) {
        if (written.has(tab.key)) { written.delete(tab.key); await api.recoveryDelete(tab.key); emit('recovery'); }
        continue;
      }
      const json = JSON.stringify(tab.state.workflow);
      const last = written.get(tab.key);
      if (last?.json === json) continue;
      if (last && Date.now() - last.at < MIN_GAP) { again = true; continue; }
      await writeCopy(tab, json);
    }
    if (again) schedule();
  } catch (err) {
    if (!failed) {
      failed = true;
      toast('Não foi possível guardar a cópia de recuperação', { kind: 'warn', detail: `${err.message || err}. O programa tenta de novo na próxima mudança.` });
    }
  } finally {
    busy = false;
  }
}

const schedule = debounce(flushRecovery, DELAY);

/** Fechar o programa escolhendo Fechar sem salvar: as cópias desta sessão saem (é de propósito). */
export async function dropSessionCopies() {
  const keys = [...written.keys()];
  written.clear();
  await Promise.all(keys.map((k) => api.recoveryDelete(k).catch(() => {})));
}

/** Esquece a cópia de uma chave (cópia recuperada: a aba nova ganha a dela). */
export const forgetCopy = (key) => api.recoveryDelete(key).catch(() => {});

/** Ligar e desligar (RF-5538). Desligar avisa o risco e apaga as cópias. */
export function toggleRecovery() {
  if (!enabled) {
    enabled = true;
    persist(KEY, true);
    emit('recovery');
    toast('Recuperação automática ligada', { kind: 'success', detail: 'As mudanças não salvas ganham uma cópia neste computador.' });
    flushRecovery();
    return;
  }
  const { close } = openDialog({
    title: 'Desligar a recuperação automática?',
    size: 'sm',
    body: h('div', { class: 'recovery-warn' },
      h('p', { class: 'dialog-text' }, 'Se o programa fechar sem querer ou faltar energia, as mudanças que ainda não foram salvas se perdem.'),
      h('p', { class: 'dialog-text muted' }, 'As cópias de recuperação guardadas neste computador serão apagadas agora.')),
    actions: [
      button({ label: 'Manter ligada', variant: 'primary', onClick: () => close() }),
      button({
        label: 'Desligar', variant: 'danger', onClick: async () => {
          close();
          enabled = false;
          persist(KEY, false);
          written.clear();
          lastAt = null;
          try { await api.recoveryDeleteAll(); } catch (err) { toast('Não foi possível apagar as cópias', { kind: 'warn', detail: err.message }); }
          emit('recovery');
          toast('Recuperação automática desligada', { detail: 'Arquivo → Recuperação automática liga de novo.' });
        },
      }),
    ],
  });
}

const hhmm = (d) => d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });

/** Dica do selo "não salvo" (RF-5539). */
export function recoveryHint() {
  if (!enabled) return 'Recuperação automática desligada';
  return lastAt ? `Cópia de recuperação guardada às ${hhmm(lastAt)}` : 'Recuperação automática ligada';
}

export function initRecovery() {
  on('dirty', schedule);
  on('workflow:changed', schedule);
  on('tabs', schedule);
  const badge = () => {
    const el = document.getElementById('dirtyBadge');
    if (el) el.title = `Alterações não salvas · ${recoveryHint()}`;
  };
  on('recovery', badge);
  on('dirty', badge);
  badge();
}
