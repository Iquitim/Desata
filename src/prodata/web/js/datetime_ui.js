// Caixa Data e hora na tela (spec 062, RF-6242..6249): o formato da conversão, as partes, as faixas com a régua das
// 24 horas e o expediente da semana. Cada editor guarda o próprio desenho e só grava a configuração: digitar não perde
// o foco (o inspetor não redesenha estes campos).

import { button, h } from './dom.js';
import { icon } from './icons.js';
import { FORMAT_CHOICES, NEEDS_DATE, NEEDS_TIME, PARTS, clockMinutes } from './datetime_recipes.js';

/** Campo de hora curto ("08:00"): o relógio nativo do navegador não cabe no painel. */
const clockInput = (attrs) => h('input', {
  class: 'input input-sm dt-clock', inputmode: 'numeric', maxlength: 5, placeholder: '08:00', autocomplete: 'off', ...attrs,
});

const columnType = (ctx, name) => (ctx.columns?.('in') || []).find((c) => c.name === name)?.type || null;

// ------------------------------------------------------------------ formato da conversão (RF-6242)

/** Automático, um formato comum (com um exemplo) ou um escrito. Depois de executar, mostra o que foi achado. */
export function datetimeFormat(field, value, set, ctx, id, values) {
  const result = values?.result_type || 'Datetime';
  const choices = FORMAT_CHOICES[result] || [];
  const current = (value || 'auto').trim() || 'auto';
  const known = current === 'auto' || choices.some(([f]) => f === current);
  const own = h('input', {
    class: 'input code', value: known ? '' : current, placeholder: '%d/%m/%Y %H:%M', hidden: known,
    'aria-label': 'Formato escrito', oninput: (e) => set(e.target.value || 'auto'),
  });
  const picker = h('select', {
    id, class: 'input', disabled: result === 'Duration',
    onchange: (e) => {
      const v = e.target.value;
      own.hidden = v !== '__own';
      if (v === '__own') { own.focus(); return; }
      set(v);
    },
  },
  h('option', { value: 'auto', selected: current === 'auto' }, result === 'Duration' ? 'Automático (1:30, 90 min, 2h30)' : 'Automático: acha nas primeiras linhas'),
  choices.map(([f, example]) => h('option', { value: f, selected: f === current }, `${example}  ·  ${f}`)),
  result === 'Duration' ? null : h('option', { value: '__own', selected: !known }, 'Escrever outro formato…'));
  const info = ctx.datetimeInfo;
  const found = info?.formato
    ? h('p', { class: 'field-help dt-found' }, icon('check-circle', 12), ` Achado na última execução: ${info.formato}`)
    : null;
  return h('div', { class: 'stack-xs' }, picker, own, found,
    h('p', { class: 'field-help' }, '%d dia, %m mês, %Y ano com 4 dígitos, %y com 2, %H hora (0–23), %I hora (1–12) com %p (AM/PM), %M minuto, %S segundo.'));
}

// ------------------------------------------------------------------ partes (RF-6243)

/** Uma caixa de seleção por parte, com o nome sugerido (que dá para trocar) e um exemplo. */
export function datetimeParts(field, value, set, ctx, _id, values) {
  const column = values?.column || '';
  const type = columnType(ctx, column);
  let items = Array.isArray(value) ? value.map((p) => ({ ...p })) : [];
  const save = () => set(items.map(({ part, name }) => ({ part, name: name || '' })));
  const rows = PARTS.map(([part, label, suffix, example]) => {
    const missing = (type === 'Date' && NEEDS_TIME.has(part)) || (type === 'Time' && NEEDS_DATE.has(part));
    const chosen = () => items.find((p) => p.part === part);
    const name = h('input', {
      class: 'input input-sm', value: chosen()?.name || '', placeholder: `${column || 'coluna'}_${suffix}`,
      disabled: !chosen() || missing, 'aria-label': `Nome da coluna de ${label}`,
      oninput: (e) => { const p = chosen(); if (p) { p.name = e.target.value; save(); } },
    });
    const box = h('input', {
      type: 'checkbox', checked: Boolean(chosen()) && !missing, disabled: missing,
      onchange: (e) => {
        if (e.target.checked) items.push({ part, name: '' });
        else items = items.filter((p) => p.part !== part);
        name.disabled = !e.target.checked;
        save();
      },
    });
    return h('label', { class: ['dt-part', missing && 'off'], title: missing ? `A coluna não tem ${type === 'Date' ? 'hora' : 'data'}` : `Ex.: ${example}` },
      box, h('span', { class: 'dt-part-label' }, label), h('span', { class: 'dt-part-ex' }, example), name);
  });
  return h('div', { class: 'dt-parts' }, rows);
}

// ------------------------------------------------------------------ faixas de horário (RF-6248)

const BAND_COLORS = ['#6366f1', '#f59e0b', '#ef4444', '#0ea5e9', '#10b981', '#a855f7', '#f97316', '#14b8a6'];
const pad = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

/** O que está errado nas faixas, na mesma regra do motor; vazio quando está tudo certo. */
export function bandProblem(bands) {
  if (!bands.length) return 'Crie ao menos uma faixa.';
  const starts = bands.map((b) => clockMinutes(b.start));
  if (starts.some((s) => s === null)) return 'Escreva cada começo como 08:00.';
  if (starts[0] !== 0) return 'A primeira faixa precisa começar às 00:00: senão a madrugada fica sem faixa.';
  if (starts.some((s, i) => i > 0 && s <= starts[i - 1])) return 'As faixas precisam estar em ordem e não podem começar no mesmo horário.';
  if (bands.some((b) => !String(b.name || '').trim())) return 'Dê um nome para cada faixa.';
  return '';
}

/** A régua das 24 horas: cada faixa do seu começo até o próximo; a última vai até a meia-noite. */
export function bandRuler(bands) {
  const starts = bands.map((b) => clockMinutes(b.start));
  const ok = !bandProblem(bands);
  const parts = bands.map((b, i) => {
    const from = starts[i] ?? 0;
    const to = starts[i + 1] ?? 1440;
    const width = ok ? ((to - from) / 1440) * 100 : 100 / bands.length;
    return h('span', {
      class: 'dt-band', style: { width: `${width}%`, '--band': BAND_COLORS[i % BAND_COLORS.length] },
      title: `${b.name || 'sem nome'}: ${pad(from)}–${pad(to === 1440 ? 0 : to)}`,
    }, h('span', {}, b.name || '—'));
  });
  const ticks = [0, 6, 12, 18, 24].map((hour) => h('span', { class: 'dt-tick', style: { left: `${(hour / 24) * 100}%` } }, `${hour}h`));
  return h('div', { class: ['dt-ruler', !ok && 'invalid'], role: 'img', 'aria-label': 'As faixas nas 24 horas do dia' },
    h('div', { class: 'dt-bands' }, parts), h('div', { class: 'dt-ticks' }, ticks));
}

export function timeBands(field, value, set) {
  let bands = Array.isArray(value) ? value.map((b) => ({ ...b })) : [];
  const root = h('div', { class: 'dt-bands-editor' });
  const ruler = h('div');
  const problem = h('p', { class: 'field-help dt-problem', role: 'alert' });
  const list = h('div', { class: 'dt-band-rows' });
  const refresh = () => {
    ruler.replaceChildren(bandRuler(bands));
    const why = bandProblem(bands);
    problem.textContent = why;
    problem.hidden = !why;
  };
  const save = () => { refresh(); set(bands.map(({ name, start }) => ({ name, start }))); };
  const draw = () => {
    list.replaceChildren(...bands.map((b, i) => h('div', { class: 'dt-band-row' },
      h('span', { class: 'dt-swatch', style: { background: BAND_COLORS[i % BAND_COLORS.length] } }),
      h('input', { class: 'input input-sm', value: b.name || '', placeholder: 'Nome', 'aria-label': `Nome da faixa ${i + 1}`,
        oninput: (e) => { b.name = e.target.value; save(); } }),
      clockInput({ value: b.start || '', disabled: i === 0,
        title: i === 0 ? 'A primeira faixa começa à meia-noite' : 'Começa às', 'aria-label': `Começo da faixa ${i + 1}`,
        oninput: (e) => { b.start = e.target.value; save(); } }),
      button({ icon: 'trash', title: 'Remover a faixa', size: 'sm', variant: 'ghost', disabled: bands.length === 1,
        onClick: () => { bands.splice(i, 1); if (bands[0]) bands[0].start = '00:00'; draw(); save(); } }))));
  };
  const add = button({ icon: 'plus', label: 'Faixa', size: 'sm', onClick: () => {
    const last = clockMinutes(bands.at(-1)?.start) ?? 0;
    bands.push({ name: '', start: pad(Math.min(1439, last + Math.max(60, Math.floor((1440 - last) / 2)))) });
    draw(); save();
  } });
  draw();
  refresh();
  root.append(ruler, list, problem, add);
  return root;
}

// ------------------------------------------------------------------ expediente da semana (RF-6249)

const DAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'];

/** O que está errado num dia, na mesma regra do motor. */
export function dayProblem(d) {
  if (!d.on) return '';
  const start = clockMinutes(d.start);
  const end = clockMinutes(d.end);
  if (start === null || end === null) return 'escreva a entrada e a saída como 08:00';
  if (end <= start) return 'a saída precisa ser depois da entrada';
  const ls = String(d.lunch_start || '').trim();
  const le = String(d.lunch_end || '').trim();
  if (Boolean(ls) !== Boolean(le)) return 'preencha o começo e o fim do almoço (ou deixe os dois vazios)';
  if (ls && !(start <= clockMinutes(ls) && clockMinutes(ls) < clockMinutes(le) && clockMinutes(le) <= end)) return 'o almoço precisa ficar dentro do expediente';
  return '';
}

export function workWeek(field, value, set) {
  const byDay = new Map((Array.isArray(value) ? value : []).map((d) => [d.day, { ...d }]));
  const week = DAYS.map((_, i) => byDay.get(i) || { day: i, on: i < 5, start: '08:00', end: '18:00', lunch_start: '', lunch_end: '' });
  const table = h('div', { class: 'dt-week', role: 'table', 'aria-label': 'Expediente por dia da semana' });
  const note = h('p', { class: 'field-help dt-problem', role: 'alert' });
  const rows = [];
  const save = () => set(week.map((d) => ({ ...d })));
  // Só troca classes e a nota: redesenhar tiraria o foco do campo de hora que a pessoa está preenchendo.
  const check = () => {
    week.forEach((d, i) => {
      const why = dayProblem(d);
      rows[i].row.classList.toggle('off', !d.on);
      rows[i].row.classList.toggle('invalid', Boolean(why));
      rows[i].row.title = why;
      for (const input of rows[i].clocks) input.disabled = !d.on;
    });
    const first = week.find((d) => dayProblem(d));
    note.textContent = first ? `${DAYS[first.day]}: ${dayProblem(first)}.` : '';
    note.hidden = !first;
  };
  const clock = (d, key, label) => clockInput({
    value: d[key] || '', 'aria-label': `${label} de ${DAYS[d.day]}`, placeholder: key.startsWith('lunch') ? '—' : '08:00',
    oninput: (e) => { d[key] = e.target.value.trim(); save(); check(); },
  });
  table.append(h('div', { class: 'dt-week-row head', role: 'row' },
    [['Dia', ''], ['Entra', 'Entrada'], ['Sai', 'Saída'], ['Almoço', 'Começo do almoço (opcional)'], ['Volta', 'Fim do almoço']]
      .map(([t, title]) => h('span', { role: 'columnheader', title }, t))));
  for (const d of week) {
    const clocks = [clock(d, 'start', 'Entrada'), clock(d, 'end', 'Saída'), clock(d, 'lunch_start', 'Começo do almoço'),
      clock(d, 'lunch_end', 'Fim do almoço')];
    const row = h('div', { class: 'dt-week-row', role: 'row' },
      h('label', { class: 'dt-day' }, h('input', { type: 'checkbox', checked: d.on, onchange: (e) => { d.on = e.target.checked; save(); check(); } }),
        DAYS[d.day]), ...clocks);
    rows.push({ row, clocks });
    table.append(row);
  }
  const copy = button({ icon: 'copy', label: 'Repetir a segunda nos dias úteis', size: 'sm', variant: 'ghost', onClick: () => {
    const [mon] = week;
    week.slice(1, 5).forEach((d, k) => {
      Object.assign(d, { on: mon.on, start: mon.start, end: mon.end, lunch_start: mon.lunch_start, lunch_end: mon.lunch_end });
      const [a, b, c, e] = rows[k + 1].clocks;
      [a.value, b.value, c.value, e.value] = [d.start, d.end, d.lunch_start, d.lunch_end];
      rows[k + 1].row.querySelector('input[type=checkbox]').checked = d.on;
    });
    save(); check();
  } });
  check();
  return h('div', { class: 'stack-xs' }, table, note, copy);
}
