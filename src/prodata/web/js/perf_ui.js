// Perfis de execução e memória para os resultados (spec 054, RF-5431..5435): a seção Perfil em Execução do fluxo… e o
// diálogo Exibir → Desempenho do programa. Cada perfil com um desenho, a frase do que muda e o efeito neste computador.

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { openDialog, toast, toastError } from './ui.js';

const SVG = 'http://www.w3.org/2000/svg';
function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
  el.append(...children.flat().filter(Boolean));
  return el;
}

const lanes = (count, width) => Array.from({ length: count }, (_, i) =>
  s('rect', { class: 'pf-lane', x: 8, y: 6 + i * (28 / count), width, height: Math.max(3, 28 / count - 3), rx: 1.5 }));

/** Os desenhos: faixas de caixas rodando juntas e o tamanho da memória para os resultados. */
const ART = {
  // O do programa: a tela do computador com as faixas dentro (segue o que estiver em Desempenho do programa).
  program: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 },
    s('rect', { class: 'pf-mem', x: 22, y: 3, width: 48, height: 28, rx: 3 }),
    s('rect', { class: 'pf-lane', x: 28, y: 9, width: 36, height: 4, rx: 1.5 }),
    s('rect', { class: 'pf-lane', x: 28, y: 16, width: 28, height: 4, rx: 1.5 }),
    s('rect', { class: 'pf-lane', x: 28, y: 23, width: 20, height: 4, rx: 1.5 }),
    s('rect', { class: 'pf-mem-fill', x: 38, y: 33, width: 16, height: 3, rx: 1.5 })),
  balanced: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 }, lanes(3, 46), s('rect', { class: 'pf-mem', x: 66, y: 14, width: 18, height: 20, rx: 2 }), s('rect', { class: 'pf-mem-fill', x: 66, y: 24, width: 18, height: 10, rx: 2 })),
  high: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 }, lanes(6, 46), s('rect', { class: 'pf-mem', x: 66, y: 14, width: 18, height: 20, rx: 2 }), s('rect', { class: 'pf-mem-fill', x: 66, y: 18, width: 18, height: 16, rx: 2 })),
  low: () => s('svg', { viewBox: '0 0 92 40', width: 92, height: 40 }, lanes(1, 46), s('rect', { class: 'pf-mem', x: 66, y: 14, width: 18, height: 20, rx: 2 }), s('rect', { class: 'pf-mem-fill', x: 66, y: 30, width: 18, height: 4, rx: 2 })),
};

export const PROFILES = {
  balanced: { title: 'Equilibrado', text: 'Algumas caixas ao mesmo tempo e um quarto da memória para os resultados. Bom para o dia a dia.' },
  high: { title: 'Alta performance', text: 'Quase todos os núcleos ao mesmo tempo, metade da memória para os resultados e o DuckDB nas caixas grandes.' },
  low: { title: 'Baixo consumo', text: 'Uma caixa por vez, pouca memória para os resultados e o grande volume para fontes acima de 100 MB.' },
};

/** O cartão do fluxo que segue o perfil do programa (padrão do fluxo). */
export const PROGRAM = { title: 'O do programa', text: 'Segue o perfil escolhido em Exibir → Desempenho do programa, também nos agendamentos e na linha de comando.' };

let programProfile = null; // o perfil do programa, quando /api/desempenho respondeu

export const profileLabel = (p) => (p === 'program'
  ? `perfil do programa${programProfile ? ` (${PROFILES[programProfile].title.toLowerCase()})` : ''}`
  : `perfil ${PROFILES[p]?.title.toLowerCase() || 'equilibrado'}`);

export const gbText = (bytes) => (bytes >= 1024 ** 3
  ? `${(bytes / 1024 ** 3).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} GB`
  : `${Math.round(bytes / 1024 ** 2).toLocaleString('pt-BR')} MB`);

function effectText(effect) {
  if (!effect) return '';
  const together = effect.ao_mesmo_tempo === 1 ? 'uma caixa por vez' : `até ${effect.ao_mesmo_tempo} caixas ao mesmo tempo`;
  return `Aqui: ${together} · ${gbText(effect.memoria_resultados)} para os resultados`;
}

function cardEffect(key, info) {
  if (!info) return null;
  if (key !== 'program') return h('small', { class: 'pf-effect' }, effectText(info.perfis?.[key]));
  return h('small', { class: 'pf-effect' }, `Hoje: ${PROFILES[info.perfil]?.title || 'Equilibrado'} · `, effectText(info.perfis?.[info.perfil]).replace(/^Aqui: /, ''));
}

/** Os cartões; `choose(perfil)` na escolha. `info` (de /api/desempenho) traz o efeito neste computador.
 * `withProgram`: no fluxo, o primeiro cartão é O do programa, o padrão (RF-5431). */
export function profileCards(current, choose, info, { programNote = false, withProgram = false } = {}) {
  const entries = withProgram ? [['program', PROGRAM], ...Object.entries(PROFILES)] : Object.entries(PROFILES);
  const isDefault = (key) => (withProgram ? key === 'program' : key === 'balanced');
  return h('div', { class: 'rm-modes', role: 'radiogroup', 'aria-label': 'Perfil de execução' },
    entries.map(([key, p]) => h('button', {
      type: 'button', role: 'radio', class: 'rm-mode', 'aria-checked': String(key === current), dataset: { profile: key },
      tabindex: key === current ? '0' : '-1', onclick: () => choose(key),
    },
    h('span', { class: 'rm-art', 'aria-hidden': 'true' }, ART[key]()),
    h('span', { class: 'rm-text' },
      h('strong', {}, p.title, isDefault(key) && (withProgram || programNote) ? h('span', { class: 'rm-default' }, 'padrão') : null),
      h('small', {}, p.text),
      cardEffect(key, info)))));
}

/** A seção Perfil do diálogo Execução do fluxo (RF-5431, RF-5432). */
export function profileSection(state, onChange) {
  const holder = h('div', {});
  let info = null;
  const draw = () => holder.replaceChildren(profileCards(state.profile, (p) => { state.profile = p; draw(); onChange(); }, info, { withProgram: true }));
  draw();
  api.performance().then((got) => { info = got; programProfile = got.perfil; draw(); onChange(); }).catch(() => {});
  const section = h('div', { class: 'run-cfg-section' },
    h('h3', { class: 'run-cfg-heading' }, 'Perfil'),
    holder,
    h('p', { class: 'field-help' }, 'Escolha um perfil para este fluxo rodar sempre do mesmo jeito, neste e em outros computadores; O do programa muda junto com Exibir → Desempenho do programa.'));
  section.redraw = draw;
  return section;
}

/** Exibir → Desempenho do programa (RF-5431, RF-5434, RF-5435). */
export async function openProgramPerformance() {
  let info;
  try { info = await api.performance(); } catch (err) { toastError(err, 'Não foi possível abrir o desempenho do programa'); return; }
  const body = h('div', { class: 'run-cfg-form' });
  const save = async (change, message) => {
    try {
      info = await api.updatePerformance(change);
      draw();
      toast(message, { kind: 'success', detail: `${gbText(info.memoria_resultados)} para os resultados` });
    } catch (err) { toastError(err, 'Não foi possível mudar o desempenho do programa'); }
  };
  const draw = () => {
    const fixed = info.origem_memoria === 'variavel';
    const custom = info.origem_memoria === 'personalizado';
    const profileMb = Math.round(info.perfis[info.perfil].memoria_resultados / 1024 ** 2);
    const currentMb = Math.round(info.memoria_resultados / 1024 ** 2);
    const slider = h('input', {
      type: 'range', id: 'pfMem', class: 'pf-range', min: String(info.minimo_mb), max: String(info.maximo_mb), step: '256',
      value: String(currentMb), disabled: fixed, 'aria-label': 'Memória para os resultados',
    });
    const value = h('strong', {}, gbText(currentMb * 1024 ** 2));
    const warn = h('p', { class: 'pf-warn', hidden: currentMb * 1024 ** 2 <= info.ram / 2 },
      icon('alert', 13), ' Acima de metade da memória, o Windows pode passar a usar o disco como memória e deixar tudo lento.');
    slider.addEventListener('input', () => {
      const mb = Number(slider.value);
      value.textContent = gbText(mb * 1024 ** 2);
      warn.hidden = mb * 1024 ** 2 <= info.ram / 2;
    });
    slider.addEventListener('change', () => save({ memoria_resultados_mb: Number(slider.value) }, 'Memória para os resultados mudada'));
    const pct = (mb) => `${((mb - info.minimo_mb) / (info.maximo_mb - info.minimo_mb)) * 100}%`;
    body.replaceChildren(
      h('div', { class: 'run-cfg-section' },
        h('h3', { class: 'run-cfg-heading' }, 'Perfil do programa'),
        profileCards(info.perfil, (p) => save({ perfil: p }, `Perfil do programa: ${PROFILES[p].title}`), info, { programNote: true }),
        h('p', { class: 'field-help' }, `Este computador: ${info.nucleos} núcleos e ${gbText(info.ram)} de memória. Vale para os fluxos em O do programa (o padrão), também agendados; o fluxo com perfil próprio, escolhido em Execução do fluxo…, usa o dele.`)),
      h('details', { class: 'run-cfg-section pf-advanced', open: custom || fixed },
        h('summary', { class: 'run-cfg-heading' }, 'Avançado'),
        h('div', { class: 'field' },
          h('label', { class: 'field-label', for: 'pfMem' }, 'Memória para os resultados'),
          h('p', { class: 'field-help' }, 'Quanto o programa guarda dos resultados na memória antes de mandá-los para o disco. Vale na hora e também para a linha de comando e os agendamentos.'),
          h('div', { class: 'pf-slider' }, slider,
            h('span', { class: 'pf-mark', style: { left: pct(profileMb) }, title: `O do perfil: ${gbText(profileMb * 1024 ** 2)}` })),
          h('div', { class: 'pf-legend' }, h('span', {}, gbText(info.minimo_mb * 1024 ** 2)), value,
            h('span', {}, `${gbText(info.maximo_mb * 1024 ** 2)} (75% de ${gbText(info.ram)})`)),
          h('p', { class: 'pf-origin' }, fixed ? 'Definida pela variável PRODATA_CACHE_MEMORY_MB: muda só por ela.'
            : custom ? `Personalizado: ${gbText(info.memoria_resultados)} (o do perfil: ${gbText(profileMb * 1024 ** 2)}).`
              : `O do perfil: ${gbText(info.memoria_resultados)}.`),
          warn,
          custom ? button({ icon: 'refresh', label: 'Voltar ao do perfil', size: 'sm', onClick: () => save({ voltar_ao_perfil: true }, 'Memória de volta ao do perfil') }) : null)));
  };
  draw();
  openDialog({ title: 'Desempenho do programa', size: 'md', body, actions: [] });
}
