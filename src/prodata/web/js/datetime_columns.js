// As operações da DateTime em fila (spec 069): as colunas que cada uma lê e cria, e quem usa o quê. Só contas sobre a
// configuração, sem tela: o `store` prevê o esquema com elas, e os testes conferem com o motor no Node.

import { stepTargets } from './datetime_recipes.js';

/** Os campos que guardam o nome de uma coluna que chega. */
const COLUMN_FIELDS = {
  convert: ['column'], parts: ['column'], shift: ['column', 'amount_column'], round: ['column'], bands: ['column'],
  diff: ['start', 'end'], combine: ['date_column', 'time_column'], business: ['start', 'end'],
};
const TEXT_PARTS = new Set(['month_name', 'weekday_name', 'year_month']);

const recipeId = (step) => step?.recipe || 'convert';
/** As colunas que a operação lê. */
export const stepReads = (step) => COLUMN_FIELDS[recipeId(step)]
  .filter((k) => !(k === 'end' && step.end_now && recipeId(step) === 'diff')).map((k) => step[k]).filter(Boolean);

function shiftType(step, types) {
  const base = types[step.column] || 'Datetime';
  if (base !== 'Date') return base;
  const timed = step.amount_column ? ['Duration', 'Time'].includes(types[step.amount_column]) : step.shift_unit === 'duration';
  return timed || ['seconds', 'minutes', 'hours'].includes(step.shift_unit || 'days') ? 'Datetime' : 'Date';
}

/** As colunas que a operação grava, com o tipo; vazio enquanto falta escolher a coluna de entrada. */
export function stepColumns(step, columns = []) {
  const types = Object.fromEntries(columns.map((c) => [c.name, c.type]));
  const recipe = recipeId(step);
  if (!stepReads(step).length) return [];
  const names = stepTargets(step);
  if (recipe === 'parts') {
    return (step.parts || []).map((p, i) => ({
      name: names[i], type: { date: 'Date', time: 'Time' }[p.part] || (TEXT_PARTS.has(p.part) ? 'String' : 'Int64'),
    }));
  }
  const timed = step.unit === 'duration' ? 'Duration' : 'Float64';
  const type = {
    convert: () => step.result_type || 'Datetime',
    diff: () => (step.business_days ? 'Int64' : timed),
    shift: () => shiftType(step, types),
    round: () => types[step.column] || 'Datetime',
    combine: () => 'Datetime',
    bands: () => 'String',
    business: () => (step.end ? timed : 'Boolean'),
  }[recipe]();
  return [{ name: names[0], type }];
}

/** As colunas depois das `count` primeiras operações: as da entrada (com o tipo novo das trocadas) e as criadas. */
export function columnsAfter(steps, base, count = steps.length) {
  let columns = base;
  steps.slice(0, count).forEach((step, i) => {
    const made = new Map(stepColumns(step, columns).map((c) => [c.name, { ...c, origin: `operação ${i + 1}` }]));
    columns = [...columns.map((c) => {
      const changed = made.get(c.name);
      made.delete(c.name);
      return changed ? { ...c, type: changed.type } : c;
    }), ...made.values()];
  });
  return columns;
}

/** As operações de baixo que leem uma coluna que só a operação `index` cria: os números delas, de 1. */
export function stepUsers(steps, index, base = []) {
  const before = new Set(columnsAfter(steps, base, index).map((c) => c.name));
  const own = new Set(stepReads(steps[index]));
  const made = stepColumns(steps[index]).map((c) => c.name).filter((n) => !before.has(n) && !own.has(n));
  return steps.flatMap((s, j) => (j > index && stepReads(s).some((c) => made.includes(c)) ? [j + 1] : []));
}

/** Troca o nome de uma coluna nas operações abaixo de `index`. */
export function renameSteps(steps, index, from, to) {
  let count = 0;
  const items = steps.map((step, j) => {
    if (j <= index || from === to) return step;
    const keys = COLUMN_FIELDS[recipeId(step)].filter((k) => step[k] === from);
    count += keys.length;
    return keys.length ? { ...step, ...Object.fromEntries(keys.map((k) => [k, to])) } : step;
  });
  return { items, count };
}
