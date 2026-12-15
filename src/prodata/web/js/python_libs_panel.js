// Seção Bibliotecas do painel da caixa Python (spec 071, RF-7101): o que o código usa, cada uma com o estado (vem com
// o programa, instalada com a versão, ou falta, com Instalar), as que vêm com o programa e Gerenciar bibliotecas….
// A lista acompanha o código: o painel manda a resposta de /bibliotecas/do-codigo a cada mudança.

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';

const STATES = {
  programa: { text: 'vem com o programa', icon: 'check-circle', cls: 'ok' },
  instalada: { text: 'instalada', icon: 'check-circle', cls: 'ok' },
  falta: { text: 'falta', icon: 'alert', cls: 'warn' },
};

export const openLibraries = (install = '') => import('./python_window.js').then((m) => m.openPythonWindow({ tab: 'libs', install }));

let bundled = null; // as do pacote (polars, pandas, numpy, pyarrow), lidas uma vez

function row(lib) {
  const st = STATES[lib.estado] || STATES.falta;
  const label = lib.estado === 'instalada' && lib.versao ? `${st.text} · ${lib.versao}` : st.text;
  return h('li', { class: `py-lib py-lib-${st.cls}` },
    icon(st.icon, 13), h('b', { class: 'mono' }, lib.nome),
    h('span', { class: 'py-lib-state' }, label),
    lib.estado === 'falta'
      ? button({ icon: 'download', label: 'Instalar', size: 'sm', onClick: () => openLibraries(lib.nome) })
      : null);
}

/** A seção. `show(resposta)` redesenha com o que o código usa agora. */
export function librariesSection() {
  const list = h('ul', { class: 'py-uses' });
  const note = h('p', { class: 'field-help py-libs-bundled' });
  const el = h('section', { class: 'py-block py-libs-block', 'aria-label': 'Bibliotecas' },
    h('div', { class: 'py-row space-between' },
      h('span', { class: 'field-label' }, icon('stack', 13), ' Bibliotecas'),
      button({ icon: 'stack', label: 'Gerenciar bibliotecas…', size: 'sm', variant: 'ghost', onClick: () => openLibraries() })),
    list, note);
  const show = (res) => {
    const used = res?.usadas || [];
    list.replaceChildren(...(used.length ? used.map(row)
      : [h('li', { class: 'muted' }, 'O código ainda não importa nenhuma biblioteca além das do Python.')]));
  };
  const drawBundled = () => {
    if (!bundled?.length) return;
    note.replaceChildren(icon('info', 12), ' Vêm com o programa, sem instalar: ',
      bundled.map((b) => `${b.nome} ${b.versao}`).join(', '), '. As outras do PyPI se instalam em Gerenciar bibliotecas.');
  };
  if (bundled) drawBundled();
  else api.pythonLibs().then((o) => { bundled = o.pacote || []; drawBundled(); }).catch(() => {});
  return { el, show };
}
