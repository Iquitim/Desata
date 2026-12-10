// "Como funciona" da caixa Data e hora (spec 062, RF-6250): antes e depois, com a coluna nova em destaque, e o que a
// caixa fez em números. Depois de executar, usa as linhas de verdade; antes, um exemplo do cartão escolhido.

import { api } from './api.js';
import { fmt, h } from './dom.js';
import { icon } from './icons.js';
import { nodeResult, store } from './store.js';
import { datetimeFacts, recipeOfDatetime, suggestedName } from './datetime_recipes.js';
import { temporalText } from './time_format.js';

const UNIT = { minutes: 'minutos', hours: 'horas', days: 'dias', duration: 'duração' };

/** Linhas e tipos de uma porta (a saída da caixa, ou o que chega nela). */
async function page(n, own) {
  let source = n.id;
  let port = 'out';
  if (!own) {
    const edge = store.workflow.edges.find((e) => e.target === n.id && e.targetHandle === 'in');
    if (!edge) return null;
    [source, port] = [edge.source, edge.sourceHandle];
  }
  if (!nodeResult(source)?.anchors?.[port]) return null;
  try {
    const p = await api.results(store.workflow.id, source, port, { limit: 4 });
    const types = Object.fromEntries((p.profile?.columns || []).map((c) => [c.name, c.type]));
    return { rows: p.rows || [], types };
  } catch {
    return null;
  }
}

const shown = (types, name, value) => {
  if (value === null || value === undefined || value === '') return '—';
  const type = types[name];
  if (type === 'Date') { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value)); if (m) return `${m[3]}/${m[2]}/${m[1]}`; }
  if (typeof value === 'number' && type !== 'Duration') return fmt.number(value);
  if (typeof value === 'boolean') return value ? 'verdadeiro' : 'falso';
  const seconds = /:\d{2}:(?!00)\d{2}/.test(String(value)); // segundos só quando há
  return temporalText(type, value, { seconds }) ?? String(value);
};

/** As colunas que o cartão lê e as que ele cria, e um exemplo para antes de executar. */
function plan(cfg) {
  const target = (cfg.target || '').trim() || suggestedName(cfg);
  switch (cfg.recipe || 'convert') {
    case 'convert': {
      const col = cfg.column || 'data_texto';
      const out = (cfg.target || '').trim() || col;
      return { reads: [col], makes: out === col ? [] : [out], replaces: out === col ? [col] : [],
        example: [{ [col]: '31/12/2026 14:30' }, { [col]: '01/01/2027 08:05' }, { [col]: 'sem data' }],
        after: [{ [out]: '31/12/2026 14:30' }, { [out]: '01/01/2027 08:05' }, { [out]: '—' }],
        caption: `O texto de [${col}] vira ${{ Date: 'data', Datetime: 'data e hora', Time: 'hora', Duration: 'duração' }[cfg.result_type || 'Datetime']}${(cfg.text_format || 'auto') === 'auto' ? ', no formato que o programa acha nas primeiras linhas' : ` no formato ${cfg.text_format}`}. O que não converte fica vazio e é contado.` };
    }
    case 'parts': {
      const col = cfg.column || 'data_hora';
      const parts = (cfg.parts || []).map((p) => (p.name || '').trim() || `${col}_${{ date: 'data', time: 'hora', year: 'ano', month: 'mes', month_name: 'nome_mes', day: 'dia', weekday: 'dia_semana', weekday_name: 'nome_dia', week: 'semana', quarter: 'trimestre', hour: 'hora_do_dia', minute: 'minuto', year_month: 'ano_mes' }[p.part]}`);
      return { reads: [col], makes: parts.slice(0, 4), example: [{ [col]: '31/12/2026 14:30' }],
        after: [Object.fromEntries(parts.slice(0, 4).map((p) => [p, '…']))],
        caption: `Cada parte de [${col}] vira uma coluna nova${parts.length > 4 ? ` (${parts.length} ao todo)` : ''}. A coluna original continua.` };
    }
    case 'diff': {
      const a = cfg.start || 'abertura';
      const b = cfg.end_now ? null : cfg.end || 'fechamento';
      return { reads: b ? [a, b] : [a], makes: [target],
        example: [{ [a]: '06/03/2026 17:00', [b || 'agora']: '09/03/2026 09:30' }],
        after: [{ [target]: cfg.business_days ? '1' : cfg.unit === 'duration' ? '64:30:00' : cfg.unit === 'minutes' ? '3.870' : cfg.unit === 'days' ? '2,69' : '64,5' }],
        caption: `${b ? `De [${a}] até [${b}]` : `De [${a}] até agora`}, ${cfg.business_days ? 'em dias úteis (sem fins de semana e feriados)' : `em ${UNIT[cfg.unit || 'hours']}`}. Fim antes do início dá negativo, e a caixa conta quantas linhas ficaram assim.` };
    }
    case 'shift': {
      const col = cfg.column || 'vencimento';
      const how = cfg.amount_column ? `[${cfg.amount_column}]` : String(cfg.amount ?? 1);
      return { reads: cfg.amount_column ? [col, cfg.amount_column] : [col], makes: [target],
        example: [{ [col]: '06/03/2026' }], after: [{ [target]: '09/03/2026' }],
        caption: `Soma ${how} ${{ seconds: 'segundos', minutes: 'minutos', hours: 'horas', days: 'dias', business_days: 'dias úteis', weeks: 'semanas', months: 'meses', years: 'anos' }[cfg.shift_unit || 'days']} a [${col}]. Número negativo tira. Em dias úteis, um sábado +1 vira a segunda, como o DIATRABALHO do Excel.` };
    }
    case 'round': {
      const col = cfg.column || 'abertura';
      return { reads: [col], makes: [target], example: [{ [col]: '09/03/2026 10:08' }],
        after: [{ [target]: cfg.round_mode === 'nearest' ? '09/03/2026 10:15' : '09/03/2026 10:00' }],
        caption: `Leva cada valor de [${col}] ${cfg.round_mode === 'nearest' ? 'ao período mais próximo' : 'ao início do período'}. Serve para agrupar por hora ou por quarto de hora no Summarize ou num gráfico.` };
    }
    case 'combine': {
      const d = cfg.date_column || 'data';
      const t = cfg.time_column || 'hora';
      return { reads: [d, t], makes: [target], example: [{ [d]: '06/03/2026', [t]: '08:15' }, { [d]: '07/03/2026', [t]: '' }],
        after: [{ [target]: '06/03/2026 08:15' }, { [target]: cfg.empty_time === 'null' ? '—' : '07/03/2026 00:00' }],
        caption: `Junta [${d}] e [${t}] numa data e hora. Hora vazia ${cfg.empty_time === 'null' ? 'deixa o resultado vazio' : 'vale 00:00'}; hora que não é hora fica vazia e é contada.` };
    }
    case 'bands': {
      const col = cfg.column || 'hora';
      return { reads: [col], makes: [target], example: [{ [col]: '05:59' }, { [col]: '22:30' }],
        after: [{ [target]: (cfg.bands || [])[0]?.name || 'Madrugada' }, { [target]: (cfg.bands || []).at(-1)?.name || 'Noite' }],
        caption: `Cada hora de [${col}] ganha o nome da faixa em que cai. Cada faixa vai do seu começo até o começo da próxima.` };
    }
    default: {
      const a = cfg.start || 'abertura';
      const b = cfg.end;
      return { reads: b ? [a, b] : [a], makes: [target],
        example: [{ [a]: '06/03/2026 17:00', ...(b ? { [b]: '09/03/2026 09:30' } : {}) }],
        after: [{ [target]: b ? '2,5' : 'verdadeiro' }],
        caption: b
          ? `Só o tempo dentro do expediente entre [${a}] e [${b}], sem o almoço, os fins de semana e os feriados de ${cfg.place || 'BR'}. É o tempo de SLA de um chamado.`
          : `Diz se [${a}] caiu dentro do expediente (fora do almoço e dos feriados de ${cfg.place || 'BR'}).` };
    }
  }
}

function table(title, columns, rows, types, tone) {
  return h('div', { class: 'x-table' }, h('div', { class: 'x-title' }, title),
    h('table', {}, h('thead', {}, h('tr', {}, columns.map((c) => h('th', { class: tone(c) }, c)))),
      h('tbody', {}, rows.map((r) => h('tr', {}, columns.map((c) => h('td', { class: tone(c) }, shown(types, c, r[c]))))))));
}

export async function datetimeExplain(n, cfg, { arrow }) {
  const p = plan(cfg);
  const recipe = recipeOfDatetime(cfg.recipe);
  const [before, after] = await Promise.all([page(n, false), page(n, true)]);
  const live = Boolean(after?.rows?.length);
  const reads = p.reads.filter((c) => !live || c in (before?.types || after.types));
  const made = [...p.makes, ...(p.replaces || [])];
  const beforeRows = live && before ? before.rows : p.example;
  const afterRows = live ? after.rows : p.after;
  const types = live ? { ...(before?.types || {}), ...after.types } : {};
  const facts = datetimeFacts(nodeResult(n.id)?.extra?.datetime);
  const tone = (kind) => (c) => (kind === 'from' && p.reads.includes(c) ? 'x-from' : kind === 'to' && made.includes(c) ? 'x-to' : null);
  const chips = facts.length
    ? h('div', { class: 'x-chips' }, facts.map((f) => h('span', { class: ['x-chip', `x-chip-${f.tone}`] }, icon(f.tone === 'warn' ? 'alert' : 'check', 13), h('span', {}, f.text))))
    : null;
  return {
    body: [
      h('div', { class: 'x-row' },
        table('Antes', reads, beforeRows.slice(0, 3), before?.types || {}, tone('from')),
        arrow(recipe.name),
        table('Depois', made.length ? made : reads, afterRows.slice(0, 3), types, tone('to'))),
      chips,
    ],
    caption: p.caption,
    sample: live,
  };
}

export const DATETIME_EXPLAINERS = { datetime: datetimeExplain };
