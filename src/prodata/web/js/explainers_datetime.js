// "Como funciona" da caixa Data e hora (spec 062, RF-6250): antes e depois, com a coluna nova em destaque, e o que a
// caixa fez em números. Depois de executar, usa as linhas de verdade; antes, um exemplo do cartão escolhido.

import { api } from './api.js';
import { fmt, h } from './dom.js';
import { icon } from './icons.js';
import { nodeResult, store } from './store.js';
import { datetimeFacts, recipeOfDatetime, stepTargets, suggestedName } from './datetime_recipes.js';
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

const two = (n) => String(n).padStart(2, '0');

/** O exemplo de "Somar ou tirar tempo" antes de executar, com a conta da configuração: sexta, 06/03/2026 às 10:00. */
function shiftExample(cfg, col, target) {
  const sign = cfg.direction === 'subtract' ? -1 : 1;
  const unit = cfg.shift_unit || 'days';
  const by = cfg.amount_column ? 1 : Number(cfg.amount ?? 1);
  const extra = cfg.amount_column ? { [cfg.amount_column]: unit === 'duration' ? '1:30:00' : '1' } : {};
  if (unit === 'duration') {
    const [h1, m1 = 0, s1 = 0] = String(cfg.amount_column ? '1:30:00' : cfg.amount_text || '1:00:00').split(':').map(Number);
    if ([h1, m1, s1].some(Number.isNaN)) return { example: [{ [col]: '6:00:00' }], after: [{ [target]: '…' }] };
    const total = 6 * 3600 + sign * (h1 * 3600 + m1 * 60 + s1);
    const abs = Math.abs(total);
    return { example: [{ [col]: '6:00:00', ...extra }],
      after: [{ [target]: `${total < 0 ? '-' : ''}${Math.floor(abs / 3600)}:${two(Math.floor(abs / 60) % 60)}:${two(abs % 60)}` }] };
  }
  const d = new Date(Date.UTC(2026, 2, 6, 10, 0, 0));
  const n = sign * by;
  if (unit === 'months') d.setUTCMonth(d.getUTCMonth() + Math.trunc(n));
  else if (unit === 'years') d.setUTCFullYear(d.getUTCFullYear() + Math.trunc(n));
  else if (unit === 'business_days') {
    for (let left = Math.min(400, Math.abs(Math.trunc(n))); left > 0;) {
      d.setUTCDate(d.getUTCDate() + Math.sign(n));
      if (d.getUTCDay() % 6) left -= 1;
    }
  } else d.setTime(d.getTime() + n * 1000 * { seconds: 1, minutes: 60, hours: 3600, days: 86400, weeks: 604800 }[unit]);
  const seconds = d.getUTCSeconds() ? `:${two(d.getUTCSeconds())}` : '';
  return { example: [{ [col]: '06/03/2026 10:00', ...extra }],
    after: [{ [target]: `${two(d.getUTCDate())}/${two(d.getUTCMonth() + 1)}/${d.getUTCFullYear()} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}${seconds}` }] };
}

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
      const parts = stepTargets({ ...cfg, column: col });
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
      const unit = cfg.shift_unit || 'days';
      const take = cfg.direction === 'subtract';
      const written = unit === 'duration' && !cfg.amount_column;
      const how = cfg.amount_column ? `o valor de [${cfg.amount_column}]` : written ? String(cfg.amount_text || '1:00:00') : String(cfg.amount ?? 1);
      const word = written ? '' : ` ${{ seconds: 'segundos', minutes: 'minutos', hours: 'horas', days: 'dias', business_days: 'dias úteis', weeks: 'semanas', months: 'meses', years: 'anos', duration: '' }[unit]}`;
      const tip = cfg.amount_column ? ' Uma coluna de duração já diz quanto tempo é; uma de número usa a unidade.'
        : unit === 'business_days' ? ' Um sábado +1 vira a segunda, como o DIATRABALHO do Excel.'
          : ' Vale para data, hora e duração.';
      return { reads: cfg.amount_column ? [col, cfg.amount_column] : [col], makes: [target],
        ...shiftExample(cfg, col, target),
        caption: `${take ? 'Tira' : 'Soma'} ${how}${cfg.amount_column && unit === 'duration' ? '' : cfg.amount_column ? ` (em${word}, se for número)` : word} ${take ? 'de' : 'a'} [${col}].${tip}` };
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

/** A operação que o esquema explica: a primeira aberta (a última que a pessoa mexeu fica aberta). */
function openStep(config) {
  const steps = config.steps?.length ? config.steps : [{}];
  const at = Math.max(0, steps.findIndex((s) => !s?._ui?.collapsed));
  return { cfg: steps[at], at, many: steps.length > 1 };
}

export async function datetimeExplain(n, config, { arrow }) {
  const { cfg, at, many } = openStep(config);
  const p = plan(cfg);
  const recipe = recipeOfDatetime(cfg.recipe);
  const [entry, after] = await Promise.all([page(n, false), page(n, true)]);
  // Da operação 2 em diante, o que ela lê pode ter nascido ou mudado em cima: a saída da caixa é que tem. Se ela troca a
  // própria coluna, o valor de antes não está em lugar nenhum: vale o exemplo.
  const before = at ? after : entry;
  const known = [...(p.makes || []), ...(p.replaces || [])].every((c) => c in (after?.types || {})) && !(at && p.replaces?.length);
  const live = Boolean(after?.rows?.length) && known;
  const reads = p.reads.filter((c) => !live || c in (before?.types || after.types));
  const made = [...p.makes, ...(p.replaces || [])];
  const beforeRows = live && before ? before.rows : p.example;
  const afterRows = live ? after.rows : p.after;
  const types = live ? { ...(before?.types || {}), ...after.types } : {};
  const facts = datetimeFacts([].concat(nodeResult(n.id)?.extra?.datetime || [])[at]);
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
    caption: many ? `Operação ${at + 1} (${recipe.name}): ${p.caption}` : p.caption,
    sample: live,
  };
}

export const DATETIME_EXPLAINERS = { datetime: datetimeExplain };
