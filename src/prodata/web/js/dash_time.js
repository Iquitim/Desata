// Tempo nos visuais do HTML exportado (spec 062, RF-6214): espelho de prodata/nodes/bi_time.py. O eixo de data e hora
// agrupado por hora, dia, semana ou mês, com o rótulo em português, e a duração (ou a hora do dia) em segundos.
// O arquivo traz a data e hora e a hora em texto ("2026-03-04 08:05:00.000000", "08:05:00") e a duração em segundos.

import { durationText } from './time_format.js';

export const AXIS_KEY = '__pd_eixo';
const EMPTY = '(vazio)';
const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
const PERIOD_LABELS = {
  auto: 'Como está (cada valor)', hour: 'Hora (dia a dia)', hour_of_day: 'Hora do dia (0h a 23h)', day: 'Dia',
  week: 'Semana (começa na segunda)', month: 'Mês',
};
const STAMP = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?)?/;
const CLOCK = /^(\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?$/;
const FAMILY = { datetime: 'Datetime', date: 'Date', time: 'Time', duration: 'Duration' };
const two = (n) => String(n).padStart(2, '0');
const missing = (v) => v === null || v === undefined;

/** As partes de uma data e hora ou de uma data, ou null. */
function stamp(v) {
  const m = STAMP.exec(String(v));
  if (!m) return null;
  return { y: +m[1], mo: +m[2], d: +m[3], hh: +(m[4] || 0), mi: +(m[5] || 0), ss: +(m[6] || 0), frac: Number(m[7] || 0) };
}

function clock(v) {
  const m = CLOCK.exec(String(v));
  return m ? { hh: +m[1], mi: +m[2], ss: +(m[3] || 0), frac: Number(m[4] || 0) } : null;
}

const clockText = (p) => `${two(p.hh)}:${two(p.mi)}${p.ss ? `:${two(p.ss)}` : ''}`;

/** O valor como a pessoa lê, sem agrupar: o mesmo texto do motor (gráfico, lista do filtro, clique na barra). */
export function plainLabel(v, type) {
  if (missing(v)) return EMPTY;
  if (type === 'datetime') {
    const p = stamp(v);
    return p ? `${two(p.d)}/${two(p.mo)}/${p.y} ${clockText(p)}` : String(v);
  }
  if (type === 'time') {
    const p = clock(v);
    return p ? clockText(p) : String(v);
  }
  if (type === 'duration') return durationText(v);
  return String(v);
}

export const isTimeType = (type) => type in FAMILY;

function periodError(column, family, period) {
  if (family === 'Date') return new Error(`A coluna ${column} só tem a data, sem a hora: agrupe por dia, semana ou mês.`);
  if (family === 'Time') return new Error(`A coluna ${column} só tem a hora, sem o dia: agrupe por hora ou deixe como está.`);
  return new Error(`A coluna ${column} é uma duração: ela não se agrupa por ${PERIOD_LABELS[period].toLowerCase()}. `
    + "Deixe 'Como está' ou use a duração como valor (soma ou média).");
}

/** Chave de ordem do valor sem agrupar: o instante, os segundos do dia ou a duração. */
function plainKey(v, family) {
  if (missing(v)) return null;
  if (family === 'Duration') return Number(v);
  if (family === 'Time') {
    const p = clock(v);
    return p ? p.hh * 3600 + p.mi * 60 + p.ss + p.frac : null;
  }
  const p = stamp(v);
  return p ? Date.UTC(p.y, p.mo - 1, p.d, p.hh, p.mi, p.ss) + p.frac * 1000 : null;
}

function grouped(v, family, period) {
  if (missing(v)) return [EMPTY, null];
  if (family === 'Time' || period === 'hour_of_day') {
    const p = family === 'Time' ? clock(v) : stamp(v);
    return p ? [`${two(p.hh)}h`, p.hh] : [String(v), null];
  }
  const p = stamp(v);
  if (!p) return [String(v), null];
  if (period === 'hour') return [`${two(p.d)}/${two(p.mo)}/${p.y} ${two(p.hh)}h`, Date.UTC(p.y, p.mo - 1, p.d, p.hh)];
  if (period === 'month') return [`${MONTHS[p.mo - 1]}/${p.y}`, Date.UTC(p.y, p.mo - 1, 1)];
  let day = new Date(Date.UTC(p.y, p.mo - 1, p.d));
  if (period === 'week') {
    day = new Date(day.getTime() - ((day.getUTCDay() + 6) % 7) * 86400000);
    return [`sem. ${two(day.getUTCDate())}/${two(day.getUTCMonth() + 1)}/${two(day.getUTCFullYear() % 100)}`, day.getTime()];
  }
  return [`${two(p.d)}/${two(p.mo)}/${p.y}`, day.getTime()];
}

/** Rótulos e chaves do eixo, ou null quando a coluna fica como está (texto, número, data sem agrupar). */
export function axis(values, type, period, column) {
  const family = FAMILY[type];
  if (!family || (family === 'Date' && period === 'auto')) return null;
  if (period === 'auto') return { labels: values.map((v) => plainLabel(v, type)), keys: values.map((v) => plainKey(v, family)) };
  const byHour = period === 'hour' || period === 'hour_of_day';
  if ((family === 'Date' && byHour) || (family === 'Time' && !byHour) || family === 'Duration') throw periodError(column, family, period);
  const pairs = values.map((v) => grouped(v, family, period));
  return { labels: pairs.map((p) => p[0]), keys: pairs.map((p) => p[1]) };
}

/** Duração em segundos, ou a hora do dia em segundos desde a meia-noite; null para os demais tipos. */
export function secondsOf(values, type) {
  if (type === 'duration') return values.map((v) => (missing(v) ? null : Number(v)));
  if (type === 'time') return values.map((v) => (missing(v) ? null : plainKey(v, 'Time')));
  return null;
}

const valueKind = (type) => ({ duration: 'duration', time: 'time' }[type] || null);

export function checkValue(column, type, agg) {
  if (type === 'time' && agg === 'sum') {
    throw new Error(`Somar a hora do dia (${column}) não dá um número com sentido: use Média, Mínimo ou Máximo. `
      + 'Para somar tempo, calcule a duração na caixa DateTime (Tempo entre duas).');
  }
}

/** A tabela do gráfico com o eixo em texto (e a chave de ordem), a série em texto e os valores em segundos. */
export function prepareChart(table, cfg) {
  const columns = { ...table.columns };
  const types = { ...table.types };
  const info = {};
  const plotted = cfg.chart_type !== 'scatter'; // na dispersão o eixo X é um número; nas bolhas, a categoria
  const made = plotted ? axis(table.columns[cfg.x_column], table.types[cfg.x_column], cfg.x_period || 'auto', cfg.x_column) : null;
  if (made) {
    columns[cfg.x_column] = made.labels;
    types[cfg.x_column] = 'string';
    columns[AXIS_KEY] = made.keys;
    types[AXIS_KEY] = 'key';
    if ((cfg.x_period || 'auto') !== 'auto') info.x_period = cfg.x_period;
  }
  // o eixo e a série de tempo, para o cartão mostrar no modelo de Exibir › Datas (spec 072); o mesmo de bi_time.py
  const xType = table.types[cfg.x_column];
  if (plotted && ['date', 'datetime', 'time'].includes(xType)) info.x_time = xType;
  const sType = table.types[cfg.series_column];
  if (plotted && ['date', 'datetime', 'time'].includes(sType)) info.series_time = sType;
  if (plotted && cfg.series_column && cfg.series_column in table.columns && isTimeType(sType) && sType !== 'date') {
    columns[cfg.series_column] = table.columns[cfg.series_column].map((v) => plainLabel(v, sType));
    types[cfg.series_column] = 'string';
  }
  if (cfg.agg !== 'count' && cfg.y_column in table.columns) {
    checkValue(cfg.y_column, table.types[cfg.y_column], cfg.agg);
    const kind = valueKind(table.types[cfg.y_column]);
    if (kind) info.value_kind = kind;
  }
  const values = new Set([cfg.y_column, ...(cfg.tip_columns || [])]);
  for (const name of values) {
    if (!name || name === cfg.x_column || name === cfg.series_column || !(name in table.columns)) continue;
    const secs = secondsOf(table.columns[name], table.types[name]);
    if (secs) { columns[name] = secs; types[name] = 'float'; }
  }
  return { table: { ...table, columns, types }, info };
}

/** O indicador de uma duração ou hora: o valor em segundos, e como a tela formata. */
export function prepareKpi(table, column, metric) {
  if (['count', 'n_unique'].includes(metric) || !(column in table.columns)) return { table, kind: null };
  const type = table.types[column];
  checkValue(column, type, metric);
  const secs = secondsOf(table.columns[column], type);
  if (!secs) return { table, kind: null };
  return { table: { ...table, columns: { ...table.columns, [column]: secs }, types: { ...table.types, [column]: 'float' } }, kind: valueKind(type) };
}
