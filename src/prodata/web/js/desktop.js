// Ponte com o aplicativo de desktop (spec 009): diálogos nativos do Windows via window.pywebview.api.
// No navegador (modo servidor) não há diálogo nativo: o usuário digita o caminho.

import { button, h } from './dom.js';
import { openDialog, toastError } from './ui.js';
import { store } from './store.js';

/** Extensão do arquivo do fluxo da marca (spec 057). */
const flowExt = () => store.catalog?.flow_ext || '.prodata.json';

const native = () => window.pywebview?.api || null;

export const isDesktop = () => Boolean(native());

/** Pede um caminho por texto quando não há diálogo nativo. Devolve null se cancelado. */
function askPath({ title, label, value = '', placeholder = '', help = '' }) {
  return new Promise((resolve) => {
    let answer = null;
    const input = h('input', { class: 'input mono', value, placeholder, 'aria-label': label });
    const ok = () => { answer = input.value.trim() || null; resolve(answer); close(); };
    // preventDefault: sem ele, o mesmo Enter "clica" o botão que ganha o foco no diálogo seguinte (spec 047)
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); ok(); } });
    const { close } = openDialog({
      title,
      size: 'sm',
      body: h('div', { class: 'field' }, h('label', { class: 'field-label' }, label), input,
        h('p', { class: 'field-help' }, `Caminho completo.${help ? ` ${help}` : ''} No aplicativo de desktop, aqui abre o seletor do Windows.`)),
      actions: [button({ label: 'Cancelar', onClick: () => close() }), button({ label: 'OK', variant: 'primary', onClick: ok })],
      onClose: () => resolve(answer),
    });
    input.focus();
    input.select();
  });
}

/** Chama a ponte nativa; qualquer falha vira mensagem visível em vez de sumir (spec 010, RF-1001). */
async function call(fn, ...args) {
  try {
    return await native()[fn](...args);
  } catch (err) {
    toastError(err, 'O diálogo do Windows não pôde ser aberto');
    return null;
  }
}

export async function chooseFolder(start = '', title = 'Pasta de destino', placeholder = 'D:\\Relatorios') {
  if (native()) return call('choose_folder', start);
  return askPath({ title, label: 'Pasta', value: start, placeholder });
}

export async function chooseSaveFile(suggested, start = '') {
  if (native()) return call('save_file', suggested, start);
  return askPath({ title: 'Salvar fluxo como', label: 'Arquivo', value: start ? `${start}\\${suggested}` : suggested, placeholder: `D:\\Fluxos\\vendas${flowExt()}`, help: 'Termine com .json para salvar como JSON.' });
}

/** Arquivo de dados para vincular (spec 017). No navegador, o caminho é digitado. */
export async function chooseDataFile(start = '') {
  if (native()) return call('open_data_file', start);
  return askPath({ title: 'Vincular arquivo', label: 'Arquivo', placeholder: 'D:\\Rede\\Comercial\\vendas_diarias.xlsx' });
}

/** PDF para o leitor de PDF (spec 037). No navegador, o caminho é digitado. */
export async function choosePdfFile(start = '') {
  if (native()) return call('open_pdf_file', start);
  return askPath({ title: 'Escolher PDF', label: 'Arquivo PDF', placeholder: 'D:\\Relatorios\\outubro.pdf' });
}

/** Biblioteca Python baixada (.whl), spec 065. No navegador, o caminho é digitado. */
export async function chooseWheelFile(start = '') {
  if (native()) return call('open_wheel_file', start);
  return askPath({ title: 'Instalar de um arquivo', label: 'Arquivo .whl', placeholder: 'D:\\Downloads\\biblioteca-1.0-py3-none-any.whl' });
}

export async function chooseOpenFile(start = '') {
  if (native()) return call('open_file', start);
  return askPath({ title: 'Abrir fluxo de arquivo', label: 'Arquivo', placeholder: `D:\\Fluxos\\vendas${flowExt()}` });
}

/**
 * Salva um PNG (data URI). No desktop abre o "Salvar como" do Windows e devolve o caminho;
 * no navegador, baixa o arquivo. Devolve null se o usuário cancelar.
 */
export async function savePng(name, dataUrl) {
  if (native()) return call('save_png', name, dataUrl);
  const a = h('a', { href: dataUrl, download: `${name.replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'dashboard'}.png` });
  document.body.append(a);
  a.click();
  a.remove();
  return a.download;
}

/** Arquivo gerado na aba SQL (spec 020): "Salvar como" do Windows no programa; download comum no navegador. */
export async function saveDownload(name, blob) {
  if (native()) {
    const base64 = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
    return call('save_generated', name, base64);
  }
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  return name;
}

/** Abre uma página da web fora do programa: no navegador padrão, no desktop; numa aba nova, no navegador. */
export async function openLink(url) {
  if (!/^https?:\/\//i.test(url || '')) return false;
  if (native()) return call('open_link', url);
  window.open(url, '_blank', 'noopener');
  return true;
}

/** Mostra o arquivo no Explorer (só no desktop). */
export async function reveal(path) {
  return native() ? call('reveal', path) : false;
}

/** Pasta de um caminho do Windows ou POSIX. */
export const dirname = (path) => (path || '').replace(/[\\/][^\\/]*$/, '');
export const basename = (path) => (path || '').split(/[\\/]/).pop();
