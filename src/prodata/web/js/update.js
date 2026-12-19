// Atualização do programa (spec 075). Só na marca com repositório ([atualizacao] no marca.toml): nas outras, nada
// daqui aparece. O programa só consulta o GitHub quando a pessoa abre esta janela.

import { api } from './api.js';
import { brand } from './brand.js';
import { whenDay } from './date_style.js';
import { openLink } from './desktop.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { openDialog, toastError } from './ui.js';
import { notesView } from './update_notes.js';

export const canUpdate = () => brand.atualiza;

const POLL = 400;

/** Os itens do menu Arquivo e do Ctrl+K; lista vazia na marca sem atualização. */
export const updateMenuItems = () => (canUpdate()
  ? [{ label: 'Buscar atualização…', icon: 'refresh', title: `Confere no GitHub se há uma versão nova do ${brand.nome} e mostra o que mudou`, onSelect: () => openUpdate() }, 'separator'] : []);
export const updateCommands = () => (canUpdate()
  ? [{ name: 'Buscar atualização…', detail: `versão nova do ${brand.nome} e o que mudou`, icon: 'refresh', keywords: 'atualizar atualizacao update versao nova release github novidades mudancas', run: () => openUpdate() }] : []);

/** O botão do topo. */
export function updateButton() {
  if (!canUpdate()) return null;
  const el = button({ icon: 'refresh', title: 'Buscar atualização', variant: 'ghost', onClick: () => openUpdate() });
  el.classList.add('top-update');
  return el;
}

function head(info) {
  const latest = info.versoes[0];
  if (!info.nova) {
    return h('div', { class: 'up-head ok' }, h('span', { class: 'up-badge' }, icon('check-circle', 22)),
      h('div', {}, h('b', {}, `O ${brand.nome} está em dia`), h('small', {}, `Versão ${info.instalada}, a mais nova publicada.`)));
  }
  const detail = [latest?.data && `publicada em ${whenDay(latest.data)}`, info.tamanho && `${fmt.bytes(info.tamanho)} para baixar`].filter(Boolean).join(' · ');
  return h('div', { class: 'up-head new' }, h('span', { class: 'up-badge' }, icon('download', 22)),
    h('div', {},
      h('div', { class: 'up-versions' }, h('span', { class: 'up-from' }, info.instalada), icon('chevron-right', 14), h('b', {}, info.nova)),
      h('small', {}, detail)));
}

/** Cada versão num bloco; a mais nova aberta, as outras recolhidas. */
const history = (info) => h('div', { class: 'up-history' }, info.versoes.map((v, i) => h('details', { class: 'up-version', open: i === 0 },
  h('summary', {}, icon('chevron-right', 13), h('b', {}, `O que mudou na ${v.versao}`), h('small', {}, whenDay(v.data))),
  notesView(v.notas))));

function why(info) {
  if (!info.nova || info.pode_instalar) return null;
  const text = info.tipo === 'portatil' ? `Esta é a versão portátil: baixe o arquivo novo, feche o ${brand.nome} e extraia no lugar do antigo. Os seus dados ficam em outra pasta e não mudam.`
    : info.tipo === 'instalado' ? 'O GitHub não publicou a conferência (SHA-256) deste instalador, e o programa não instala sem conferir. Baixe pela página da versão.'
      : 'Aberto pelo navegador, o programa não se atualiza sozinho. Baixe pela página da versão.';
  return h('p', { class: 'up-why' }, icon('info', 14), h('span', {}, text));
}

export function openUpdate() {
  if (!canUpdate()) return null;
  const body = h('div', { class: 'up', 'aria-live': 'polite' });
  const foot = h('div', { class: 'up-foot' });
  let alive = true;
  let timer = 0;
  let info = null;
  const dlg = openDialog({ title: `Atualização do ${brand.nome}`, body, size: 'lg', actions: [foot], onClose: () => { alive = false; clearTimeout(timer); } });
  dlg.el.classList.add('up-dialog');
  const closeBtn = (label = 'Fechar') => button({ label, variant: 'ghost', onClick: () => dlg.close() });
  const pageBtn = (variant = 'ghost') => button({ icon: 'globe', label: 'Página da versão', variant, onClick: () => openLink(info.pagina) });
  const actions = (...items) => foot.replaceChildren(...items);

  const progress = h('div', { class: 'up-progress', role: 'progressbar', 'aria-label': 'Download da atualização', 'aria-valuemin': 0, 'aria-valuemax': 100 },
    h('div', { class: 'up-bar' }), h('small', {}));

  const ready = () => {
    progress.remove();
    actions(closeBtn('Depois'), button({ icon: 'check', label: 'Instalar e reabrir', variant: 'primary', onClick: install }));
    body.querySelector('.up-done')?.remove();
    body.querySelector('.up-head').after(h('p', { class: 'up-done' }, icon('check-circle', 14),
      h('span', {}, `Baixada e conferida com o GitHub (SHA-256). Para instalar, o ${brand.nome} fecha e abre de novo; seus fluxos e dados não mudam.`)));
  };

  const offer = (error = '') => {
    progress.remove();
    body.querySelector('.up-error')?.remove();
    if (error) body.querySelector('.up-head').after(h('p', { class: 'up-error' }, icon('alert', 14), h('span', {}, error)));
    if (!info.nova) actions(pageBtn(), closeBtn());
    else if (info.pode_instalar) actions(pageBtn(), closeBtn('Agora não'), button({ icon: 'download', label: error ? 'Tentar de novo' : 'Atualizar agora', variant: 'primary', onClick: download }));
    else actions(closeBtn('Agora não'), pageBtn('primary'));
  };

  const follow = (state) => {
    if (!alive) return;
    if (state.etapa === 'pronto') { ready(); return; }
    if (state.etapa !== 'baixando') { offer(state.erro); return; }
    const pct = state.total ? Math.min(100, Math.round((state.recebido / state.total) * 100)) : 0;
    progress.setAttribute('aria-valuenow', String(pct));
    progress.querySelector('.up-bar').style.width = `${pct}%`;
    progress.querySelector('small').textContent = `Baixando a ${info.nova}: ${fmt.bytes(state.recebido)} de ${fmt.bytes(state.total)} (${pct}%)`;
    if (!progress.isConnected) {
      body.querySelector('.up-error')?.remove();
      body.querySelector('.up-head').after(progress);
      actions(button({ label: 'Cancelar o download', onClick: () => api.cancelUpdate().then(follow).catch((err) => offer(err.message)) }), closeBtn('Continuar trabalhando'));
    }
    clearTimeout(timer);
    timer = setTimeout(() => api.updateStatus().then(follow).catch((err) => alive && offer(err.message)), POLL);
  };
  const download = () => api.downloadUpdate().then(follow).catch((err) => offer(err.message));

  const install = async () => {
    try {
      await api.installUpdate(true);
      dlg.close();
      // Pergunta pelos fluxos não salvos e fecha a janela; o programa instala depois de fechado (RF-7526).
      if (!(await window.prodataConfirmClose())) await api.installUpdate(false);
    } catch (err) {
      api.installUpdate(false).catch(() => {});
      toastError(err, 'Não foi possível instalar a atualização');
    }
  };

  const check = async () => {
    body.replaceChildren(h('div', { class: 'up-wait' }, h('span', { class: 'spinner' }), h('span', {}, 'Consultando as versões publicadas no GitHub…')));
    actions(closeBtn('Cancelar'));
    try {
      info = await api.checkUpdate();
    } catch (err) {
      if (!alive) return;
      body.replaceChildren(h('div', { class: 'up-fail' }, icon('alert', 22), h('b', {}, 'Não deu para buscar a atualização'), h('p', {}, err.message)));
      actions(closeBtn(), button({ icon: 'refresh', label: 'Tentar de novo', variant: 'primary', onClick: check }));
      return;
    }
    if (!alive) return;
    body.replaceChildren(...[head(info), why(info), history(info)].filter(Boolean));
    if (info.nova && info.pode_instalar && info.download.etapa !== 'parado' && info.download.etapa !== 'cancelado') follow(info.download);
    else offer();
  };
  check();
  return dlg;
}
