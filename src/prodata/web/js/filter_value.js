// O campo de valor do Filter básico (spec 040 e spec 062): calendário quando a coluna é data, com a hora quando é
// data e hora; relógio quando é hora ou quando a operação é "pela hora do dia"; texto com exemplo quando é duração;
// número quando é "nas últimas…". O "Até" (value2) usa o mesmo campo.

import { h } from './dom.js';
import { icon } from './icons.js';
import { joinDateTime, sayDate, splitDateTime } from './date_hints.js';

const CLOCK = /^(\d{1,2}):(\d{2})/;

function plain(field, value, set, id, extra = {}) {
  return h('input', { id, class: 'input', value: value ?? '', placeholder: field.placeholder || '', oninput: (e) => set(e.target.value), ...extra });
}

/** Relógio hh:mm. Um valor antigo como "14h30" aparece no relógio já certo. */
function clockField(value, set, id, label) {
  const m = CLOCK.exec(String(value ?? '').replace('h', ':'));
  const shown = m ? `${m[1].padStart(2, '0')}:${m[2]}` : '';
  return h('div', { class: 'date-value' },
    h('input', { id, class: 'input date-time', type: 'time', step: 60, value: shown, 'aria-label': label, onchange: (e) => set(e.target.value) }),
    value && !m ? h('p', { class: 'field-warn' }, icon('alert', 13), ` “${value}” não é uma hora: escolha no relógio.`) : null);
}

export function filterValue(field, value, set, ctx, id, values) {
  const col = (ctx.columns?.('in') || []).find((c) => c.name === values?.column);
  const op = values?.operator;
  const second = field.name === 'value2';
  if (op === 'last_n') {
    return h('div', { class: 'date-value' }, plain(field, value, set, id, { type: 'number', min: 1, step: 1, placeholder: '7', 'aria-label': 'Quantos' }),
      h('small', { class: 'field-help' }, 'Conta a partir de agora, na unidade escolhida abaixo.'));
  }
  if (op === 'time_between' || col?.type === 'Time') {
    const label = op === 'time_between' ? (second ? 'Até a hora (fora)' : 'Da hora') : `Hora para comparar com ${col.name}`;
    const out = clockField(value, set, id, label);
    if (op === 'time_between' && second) out.append(h('small', { class: 'field-help' }, 'Com o início depois do fim (22:00 até 06:00), passa a meia-noite.'));
    return out;
  }
  if (col?.type === 'Duration') {
    return h('div', { class: 'date-value' }, plain(field, value, set, id, { placeholder: '1:30 ou 90 min', 'aria-label': `Duração para comparar com ${col.name}` }),
      h('small', { class: 'field-help' }, 'Escreva como 1:30, 2h30, 90 min ou 1,5 h.'));
  }
  if (!col || !['Date', 'Datetime'].includes(col.type)) return plain(field, value, set, id);
  const withTime = col.type === 'Datetime'; // RF-4007: hora opcional; sem hora, o dia inteiro
  const { day, time, parsed } = splitDateTime(value);
  const canonical = joinDateTime(day, withTime ? time : '');
  if (canonical && canonical !== value) queueMicrotask(() => set(canonical)); // fluxo antigo com 07/08/2026: grava na forma do calendário
  const dayInput = h('input', { id, class: 'input', type: 'date', value: day, 'aria-label': `Data para comparar com ${col.name}`,
    onchange: (e) => set(joinDateTime(e.target.value, withTime ? timeInput?.value : '')) });
  const timeInput = withTime ? h('input', { class: 'input date-time', type: 'time', step: 60, value: time, 'aria-label': 'Hora (opcional)',
    title: 'Opcional. Sem hora, vale o dia inteiro.', onchange: (e) => set(joinDateTime(dayInput.value, e.target.value)) }) : null;
  const help = !day ? '' : withTime && !time ? `${sayDate(parsed)} (o dia inteiro)` : sayDate(parsed);
  return h('div', { class: 'date-value' },
    h('div', { class: 'date-row' }, dayInput, timeInput),
    value && !day ? h('p', { class: 'field-warn' }, icon('alert', 13), ` “${value}” não é uma data: escolha no calendário.`) : null,
    help ? h('small', { class: 'field-help' }, help) : null);
}
