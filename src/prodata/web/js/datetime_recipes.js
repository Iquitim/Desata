// Caixa Data e hora (spec 062, RF-6241): os oito cartões, os formatos comuns, as partes e os nomes sugeridos.
// As contas são do motor (engine/datetime_recipes.py); aqui só a tela e o mesmo nome sugerido que ele usa.

export const DATETIME_RECIPES = [
  { id: 'convert', icon: 'type', name: 'Converter texto', hint: 'Texto vira data, hora ou duração' },
  { id: 'parts', icon: 'scissors', name: 'Separar em partes', hint: 'Ano, mês, dia da semana, hora…' },
  { id: 'diff', icon: 'hourglass', name: 'Tempo entre duas', hint: 'Em minutos, horas, dias ou dias úteis' },
  { id: 'shift', icon: 'plus', name: 'Somar ou tirar tempo', hint: 'Horas, dias, meses, dias úteis e duração' },
  { id: 'round', icon: 'target', name: 'Arredondar', hint: 'Para a hora, o quarto de hora, o mês…' },
  { id: 'combine', icon: 'link', name: 'Juntar data e hora', hint: 'Uma coluna de data e outra de hora' },
  { id: 'bands', icon: 'stack', name: 'Faixa de horário', hint: 'Madrugada, manhã, tarde e noite' },
  { id: 'business', icon: 'building', name: 'Horário comercial', hint: 'Dentro do expediente e tempo útil (SLA)' },
];

export const recipeOfDatetime = (id) => DATETIME_RECIPES.find((r) => r.id === id) || DATETIME_RECIPES[0];

// Os mesmos formatos do motor, com um exemplo de como o texto aparece.
export const FORMAT_CHOICES = {
  Date: [
    ['%d/%m/%Y', '31/12/2026'], ['%Y-%m-%d', '2026-12-31'], ['%d-%m-%Y', '31-12-2026'], ['%d.%m.%Y', '31.12.2026'],
    ['%Y/%m/%d', '2026/12/31'], ['%d/%m/%y', '31/12/26'], ['%Y%m%d', '20261231'], ['%m/%d/%Y', '12/31/2026 (americano)'],
  ],
  Datetime: [
    ['%d/%m/%Y %H:%M:%S', '31/12/2026 14:30:15'], ['%d/%m/%Y %H:%M', '31/12/2026 14:30'],
    ['%Y-%m-%d %H:%M:%S', '2026-12-31 14:30:15'], ['%Y-%m-%dT%H:%M:%S', '2026-12-31T14:30:15'],
    ['%Y-%m-%d %H:%M', '2026-12-31 14:30'], ['%d-%m-%Y %H:%M', '31-12-2026 14:30'],
    ['%m/%d/%Y %H:%M', '12/31/2026 14:30 (americano)'], ['%m/%d/%Y %I:%M %p', '12/31/2026 2:30 PM (americano)'],
  ],
  Time: [['%H:%M:%S', '14:30:15'], ['%H:%M', '14:30'], ['%I:%M %p', '2:30 PM'], ['%I:%M:%S %p', '2:30:15 PM']],
  Duration: [],
};

export const PARTS = [
  ['date', 'Data', 'data', '2026-12-31'], ['time', 'Hora', 'hora', '14:30'], ['year', 'Ano', 'ano', '2026'],
  ['month', 'Mês', 'mes', '12'], ['month_name', 'Nome do mês', 'nome_mes', 'dezembro'], ['day', 'Dia', 'dia', '31'],
  ['weekday', 'Dia da semana (1 = segunda)', 'dia_semana', '4'], ['weekday_name', 'Nome do dia', 'nome_dia', 'quinta-feira'],
  ['week', 'Semana do ano', 'semana', '53'], ['quarter', 'Trimestre', 'trimestre', '4'],
  ['hour', 'Hora do dia (0–23)', 'hora_do_dia', '14'], ['minute', 'Minuto', 'minuto', '30'], ['year_month', 'Ano-mês', 'ano_mes', '2026-12'],
];
export const NEEDS_TIME = new Set(['time', 'hour', 'minute']);
export const NEEDS_DATE = new Set(['date', 'year', 'month', 'month_name', 'day', 'weekday', 'weekday_name', 'week', 'quarter', 'year_month']);

const UNIT_NAME = { minutes: 'minutos', hours: 'horas', days: 'dias', duration: 'tempo' };
const PERIOD_SUFFIX = { minute: 'minuto', '5min': '5min', '15min': '15min', '30min': '30min', hour: 'hora', day: 'dia', week: 'semana', month: 'mes' };

/** O nome que o motor dá à coluna nova quando "Nome da coluna nova" fica vazio. */
export function suggestedName(cfg) {
  switch (cfg.recipe || 'convert') {
    case 'convert': return cfg.column || 'a própria coluna';
    case 'parts': return 'um nome por parte';
    case 'diff': return cfg.business_days ? 'dias_uteis_entre' : `${UNIT_NAME[cfg.unit || 'hours']}_entre`;
    case 'shift': return `${cfg.column || 'coluna'}_${cfg.direction === 'subtract' ? 'subtraido' : 'somado'}`;
    case 'round': return `${cfg.column || 'coluna'}_${PERIOD_SUFFIX[cfg.period || 'hour']}`;
    case 'combine': return 'data_hora';
    case 'bands': return `${cfg.column || 'coluna'}_faixa`;
    default: return cfg.end ? 'tempo_util' : 'no_expediente';
  }
}

/** Os nomes das colunas que a operação grava (o mesmo que `targets` no motor). */
export function stepTargets(step) {
  if (step.recipe === 'parts') {
    const suffix = Object.fromEntries(PARTS.map(([part, , name]) => [part, name]));
    return (step.parts || []).map((p) => (p.name || '').trim() || `${step.column}_${suffix[p.part]}`);
  }
  return [(step.target || '').trim() || suggestedName(step)];
}

/** "08:30" → 510 minutos; vazio ou fora do padrão: null. */
export function clockMinutes(text) {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(String(text || '').trim());
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

/** O que a caixa fez, em números, para o verso e o esquema (o motor manda em `extra.datetime`). */
export function datetimeFacts(infos) {
  // Uma lista, um item por operação (spec 069); um resultado guardado da 1.0.0 traz um só.
  return [].concat(infos || []).flatMap(factsOf);
}

function factsOf(info) {
  const n = (v) => Number(v || 0).toLocaleString('pt-BR');
  const one = (v, single, plural) => `${n(v)} ${Number(v) === 1 ? single : plural}`;
  const facts = [];
  if (info.convertidas !== undefined) facts.push({ text: one(info.convertidas, 'convertida', 'convertidas'), tone: 'ok' });
  if (info.falhas) facts.push({ text: one(info.falhas, 'não converteu', 'não converteram'), tone: 'warn' });
  if (info.negativas) facts.push({ text: one(info.negativas, 'negativa', 'negativas'), tone: 'warn' });
  if (info.fora !== undefined) facts.push({ text: `${n(info.fora)} fora do expediente`, tone: info.fora ? 'muted' : 'ok' });
  return facts;
}
