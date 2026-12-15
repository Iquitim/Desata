// Formato de exibição da coluna (spec 050): moeda, número, porcentagem, documento e data. Só a aparência muda: o
// dado, o tipo e o CSV ficam como estão. Vai também no HTML exportado (dashboard/viewer.py): nada aqui depende do
// programa. A herança segue a mesma regra do motor (domain/display_formats.py), com os casos de
// tests/fixtures/formatos_heranca.json.

import { timeLabel } from './date_style.js';
import { fmt, localNumber } from './dom.js';
import { durationText, durationWords } from './time_format.js';

export const MONTHS = ['jan.', 'fev.', 'mar.', 'abr.', 'mai.', 'jun.', 'jul.', 'ago.', 'set.', 'out.', 'nov.', 'dez.'];
export const MASKS = { cpf: '###.###.###-##', cnpj: '##.###.###/####-##', cep: '#####-###' };
export const MASK_NAMES = { cpf: 'CPF', cnpj: 'CNPJ', cep: 'CEP', phone: 'Telefone' };
export const DATE_PATTERNS = {
  dmy: 'dd/mm/aaaa', my: 'mm/aaaa', dmy_hm: 'dd/mm/aaaa hh:mm', long: '26 de nov. de 2026', iso: 'aaaa-mm-dd',
  dm_h: 'dd/mm 14h', wd_dm_hm: 'seg dd/mm hh:mm', relative: 'há 3 horas (conta a partir de agora)',
};
// Spec 062 (RF-6212): hora e duração
export const TIME_PATTERNS = { hm: '14:30', hms: '14:30:15', ampm: '2:30 PM' };
export const DURATION_PATTERNS = { clock: '1:15:00', minutes: '75 min', hours: '1,25 h', words: '1 dia 2 h' };
const WEEKDAYS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];
export const SYMBOLS = ['R$', 'US$', '€', '£', '¥'];
export const DEFAULTS = { decimals: 2, thousands: true, symbol: 'R$', base: 'fraction', mask: 'cpf', pattern: 'dmy', clock: 'hm', shape: 'clock' };
const KEEP = {
  number: ['decimals', 'thousands'], currency: ['decimals', 'symbol'], percent: ['decimals', 'base'], document: ['mask'], date: ['pattern'],
  time: ['clock'], duration: ['shape'],
};
const NUMERIC = new Set(['Int64', 'Float64']);
const VALUE_AGGS = new Set(['sum', 'mean', 'min', 'max', 'median']);
// Os mesmos caracteres que o motor recusa (RF-5052): o texto vai para a tela, o HTML e o formato do Excel.
export const UNSAFE = /[<>"'\\\u0000-\u001f]/;

/** Os formatos que cabem num tipo de coluna (RF-5002). */
export function kindsFor(type) {
  if (NUMERIC.has(type)) return type === 'Int64' ? ['number', 'currency', 'percent', 'document'] : ['number', 'currency', 'percent'];
  if (type === 'String') return ['document'];
  if (type === 'Date' || type === 'Datetime') return ['date'];
  if (type === 'Time') return ['time'];
  if (type === 'Duration') return ['duration'];
  return [];
}

/** Só os campos do tipo, como o motor grava (DisplayFormat.compact). */
export function compact(spec) {
  const full = { ...DEFAULTS, ...spec };
  return { kind: full.kind, ...Object.fromEntries((KEEP[full.kind] || []).map((k) => [k, full[k]])) };
}

const plain = (v, d, thousands = true) => (thousands ? fmt.number(v, d) : localNumber(Number(v).toFixed(d).replace('.', ',')));

function number(spec, v, compactMode) {
  const d = spec.decimals ?? DEFAULTS.decimals;
  if (spec.kind === 'percent') {
    const p = (spec.base || DEFAULTS.base) === 'fraction' ? v * 100 : v;
    return `${compactMode && Math.abs(p) >= 1000 ? fmt.compact(p) : fmt.number(p, d)}%`;
  }
  const body = (x) => (compactMode && Math.abs(x) >= 1000 ? fmt.compact(x) : plain(x, d, spec.thousands ?? DEFAULTS.thousands));
  if (spec.kind === 'currency') {
    const symbol = spec.symbol ?? DEFAULTS.symbol;
    return `${v < 0 ? '-' : ''}${symbol ? `${symbol} ` : ''}${body(Math.abs(v))}`;
  }
  return body(v);
}

function fill(mask, digits) {
  let i = 0;
  return [...mask].map((c) => (c === '#' ? digits[i++] : c)).join('');
}

function documentText(spec, value) {
  const fromNumber = typeof value === 'number';
  if (fromNumber && !Number.isInteger(value)) return { text: String(value), bad: 'não é um número inteiro' };
  let digits = fromNumber ? String(Math.abs(value)) : String(value).replace(/\D/g, '');
  const key = spec.mask || DEFAULTS.mask;
  const name = MASK_NAMES[key] || 'a máscara';
  if (key === 'cnpj' && !fromNumber) { // o CNPJ alfanumérico (spec 058): letras nas 12 primeiras, em maiúsculas
    const chars = String(value).toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (chars.length !== 14) return { text: String(value), bad: `tem ${chars.length} caracteres; CNPJ tem 14` };
    if (!/^[A-Z0-9]{12}\d{2}$/.test(chars)) return { text: String(value), bad: 'os dois últimos caracteres do CNPJ são números' };
    return { text: fill(MASKS.cnpj, chars), bad: null };
  }
  if (key === 'phone') {
    if (digits.length === 10) return { text: fill('(##) ####-####', digits), bad: null };
    if (digits.length === 11) return { text: fill('(##) #####-####', digits), bad: null };
    return { text: String(value), bad: `tem ${digits.length} dígitos; telefone tem 10 ou 11` };
  }
  const mask = MASKS[key] || key;
  const size = [...mask].filter((c) => c === '#').length;
  if (fromNumber && digits.length < size) digits = digits.padStart(size, '0'); // o zero à esquerda volta (RF-5004)
  if (digits.length !== size) return { text: String(value), bad: `tem ${digits.length} dígitos; ${name} tem ${size}` };
  return { text: fill(mask, digits), bad: null };
}

const ISO = /^(\d{4})-(\d{2})(?:-(\d{2}))?(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/;
const CLOCK = /^(\d{2}):(\d{2})(?::(\d{2}))?/;

/** "há 3 horas", "em 2 dias": a distância até `now`, na maior unidade que cabe. */
function relativeText(when, now) {
  const minutes = Math.round((now - when) / 60000);
  const size = Math.abs(minutes);
  if (size < 1) return 'agora';
  const [n, one, many] = size < 60 ? [size, 'minuto', 'minutos'] : size < 1440 ? [Math.floor(size / 60), 'hora', 'horas']
    : size < 43200 ? [Math.floor(size / 1440), 'dia', 'dias'] : size < 525600 ? [Math.floor(size / 43200), 'mês', 'meses']
      : [Math.floor(size / 525600), 'ano', 'anos'];
  const words = `${n} ${n === 1 ? one : many}`;
  return minutes > 0 ? `há ${words}` : `em ${words}`;
}

function dateText(spec, value, now) {
  const m = ISO.exec(String(value));
  if (!m) return { text: String(value), bad: 'não é uma data' };
  const [, y, mo, d = '01', hh = '00', mi = '00', ss = '00'] = m;
  const pattern = spec.pattern || DEFAULTS.pattern;
  const exact = `${d}/${mo}/${y} ${hh}:${mi}`;
  if (pattern === 'relative') { // relativo ao momento da tela, com a data exata na dica (RF-6212)
    const when = new Date(Number(y), Number(mo) - 1, Number(d), Number(hh), Number(mi), Number(ss));
    return { text: relativeText(when, now ?? new Date()), bad: null, title: exact };
  }
  const weekday = WEEKDAYS[new Date(Number(y), Number(mo) - 1, Number(d)).getDay()];
  const text = {
    dmy: `${d}/${mo}/${y}`,
    my: `${mo}/${y}`,
    dmy_hm: exact,
    long: `${Number(d)} de ${MONTHS[Number(mo) - 1] || mo} de ${y}`,
    iso: `${y}-${mo}-${d}`,
    dm_h: `${d}/${mo} ${hh}h`,
    wd_dm_hm: `${weekday} ${d}/${mo} ${hh}:${mi}`,
  }[pattern];
  return { text: text ?? String(value), bad: null };
}

function timeText(spec, value) {
  // A hora média de um visual vem em segundos desde a meia-noite (spec 062).
  if (typeof value === 'number' && Number.isFinite(value)) {
    const s = Math.round(value);
    value = `${String(Math.floor(s / 3600) % 24).padStart(2, '0')}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  }
  const m = CLOCK.exec(String(value));
  if (!m) return { text: String(value), bad: 'não é uma hora' };
  const [, hh, mi, ss = '00'] = m;
  const clock = spec.clock || DEFAULTS.clock;
  if (clock === 'ampm') {
    const h = Number(hh);
    return { text: `${h % 12 || 12}:${mi} ${h < 12 ? 'AM' : 'PM'}`, bad: null };
  }
  return { text: clock === 'hms' ? `${hh}:${mi}:${ss}` : `${hh}:${mi}`, bad: null };
}

function durationShape(spec, value) {
  const n = typeof value === 'number' ? value : Number(value);
  if (typeof value === 'boolean' || !Number.isFinite(n)) return { text: String(value), bad: 'não é uma duração' };
  switch (spec.shape || DEFAULTS.shape) {
    case 'minutes': return { text: `${fmt.number(Math.trunc(n / 60), 0)} min`, bad: null };
    case 'hours': return { text: `${fmt.number(n / 3600, 2)} h`, bad: null };
    case 'words': return { text: durationWords(n).replace(', ', ' '), bad: null };
    default: return { text: durationText(n), bad: null };
  }
}

/**
 * O valor no formato: `{ text, bad, title? }`, com `bad` dizendo por que não coube (o texto volta como veio,
 * RF-5031) e `title` a dica (a data exata do "há 3 horas"). Sem formato (ou nulo): null, e quem chamou mostra como
 * sempre mostrou. `compact`: eixo e rótulos (R$ 1,2 mi). `now`: o momento do relativo (os testes fixam).
 */
export function formatValue(spec, value, { compact: compactMode = false, now = null } = {}) {
  if (!spec || !spec.kind || spec.kind === 'none' || value === null || value === undefined) return null;
  if (spec.kind === 'document') return documentText(spec, value);
  if (spec.kind === 'date') return dateText(spec, value, now);
  if (spec.kind === 'time') return timeText(spec, value);
  if (spec.kind === 'duration') return durationShape(spec, value);
  const n = typeof value === 'number' ? value : Number(value);
  if (typeof value === 'boolean' || !Number.isFinite(n) || (typeof value === 'string' && !value.trim())) {
    return { text: String(value), bad: 'não é um número' };
  }
  return { text: number(spec, n, compactMode), bad: null };
}

/** Texto do valor no formato, ou o que `fallback` daria sem formato. Para quem não marca o que não coube. */
export const formatted = (spec, value, fallback, opts) => formatValue(spec, value, opts)?.text ?? fallback(value);

/** Selo curto do cabeçalho (RF-5013). */
export function badge(spec) {
  switch (spec?.kind) {
    case 'currency': return spec.symbol || '$';
    case 'percent': return '%';
    case 'number': return localNumber('1,2');
    case 'document': return MASK_NAMES[spec.mask] || '###';
    case 'date': return { dmy: 'dd/mm', my: 'mm/aa', dmy_hm: 'dd/mm hh', long: 'nov.', iso: 'aaaa-mm', dm_h: 'dd/mm h', wd_dm_hm: 'seg', relative: 'há' }[spec.pattern] || 'data';
    case 'time': return { hm: 'hh:mm', hms: 'hh:mm:ss', ampm: 'AM/PM' }[spec.clock] || 'hora';
    case 'duration': return { clock: 'h:mm', minutes: 'min', hours: 'h', words: 'dias' }[spec.shape] || 'duração';
    default: return '';
  }
}

const casas = (d) => `${d} ${d === 1 ? 'casa' : 'casas'}`;

/** O formato por extenso, para a dica e o diálogo. */
export function describe(spec) {
  const s = { ...DEFAULTS, ...spec };
  switch (s.kind) {
    case 'currency': return `Moeda ${s.symbol || '(sem símbolo)'}, ${casas(s.decimals)}`;
    case 'percent': return `Porcentagem, ${casas(s.decimals)} (${s.base === 'fraction' ? '0,15 → 15%' : '15 → 15%'})`;
    case 'number': return `Número, ${casas(s.decimals)}${s.thousands ? ', com milhar' : ', sem milhar'}`;
    case 'document': return MASK_NAMES[s.mask] ? `Documento: ${MASK_NAMES[s.mask]}` : `Documento: máscara ${s.mask}`;
    case 'date': return `Data: ${DATE_PATTERNS[s.pattern]}`;
    case 'time': return `Hora: ${TIME_PATTERNS[s.clock]}`;
    case 'duration': return `Duração: ${DURATION_PATTERNS[s.shape]}`;
    case 'none': return 'Sem formato';
    default: return '';
  }
}

/**
 * Formatos que valem na caixa: os dela e, por coluna que ela não definiu, os das entradas, na ordem das portas da
 * ferramenta (a primeira entrada ganha). `none` bloqueia o herdado e não aparece. Cada formato leva `from`: a caixa
 * onde foi definido (RF-5013).
 */
export function effectiveFormats(formats, nodes, edges, nodeId, ports = () => []) {
  const types = new Map((nodes || []).map((n) => [n.id, n.type]));
  const incoming = new Map();
  for (const e of edges || []) {
    if (!incoming.has(e.target)) incoming.set(e.target, []);
    incoming.get(e.target).push(e);
  }
  const memo = new Map();
  const walk = (id, seen) => {
    if (memo.has(id)) return memo.get(id);
    const order = ports(types.get(id)) || [];
    const rank = (h) => (order.includes(h) ? [order.indexOf(h), ''] : [order.length, h]);
    const list = [...(incoming.get(id) || [])].sort((a, b) => {
      const [ra, ha] = rank(a.targetHandle || 'in');
      const [rb, hb] = rank(b.targetHandle || 'in');
      return ra - rb || ha.localeCompare(hb);
    });
    const out = {};
    for (const e of list) {
      if (seen.has(e.source)) continue;
      for (const [col, spec] of Object.entries(walk(e.source, new Set([...seen, id])))) if (!(col in out)) out[col] = spec;
    }
    for (const [col, spec] of Object.entries(formats?.[id] || {})) out[col] = { ...spec, from: id };
    memo.set(id, out);
    return out;
  };
  return Object.fromEntries(Object.entries(walk(nodeId, new Set())).filter(([, s]) => s.kind && s.kind !== 'none'));
}

const isNumericKind = (spec) => ['number', 'currency', 'percent'].includes(spec?.kind);

/** Formato dos valores de um visual (RF-5023, RF-5024): soma, média, mínimo ou máximo de coluna com formato numérico. */
export function valueFormatFor(w, formats) {
  const column = w.widget_type === 'kpi' ? w.column : w.y_column;
  const agg = w.widget_type === 'kpi' ? w.metric : w.agg;
  const spec = column && VALUE_AGGS.has(agg) ? formats?.[column] : null;
  if (w.value_kind && VALUE_AGGS.has(agg)) {
    // Duração e hora (spec 062): o formato escolhido na coluna, ou "1:30:00" e "08:30".
    return spec?.kind === w.value_kind ? spec : { kind: w.value_kind };
  }
  return isNumericKind(spec) ? spec : null;
}

const isLabelKind = (spec) => spec?.kind === 'date' || spec?.kind === 'document';
/** Formato das categorias de um visual: a coluna do eixo com formato de data ou documento (número em categoria,
 * como o ano, ficaria "2.026,00"). */
export const labelFormatFor = (w, formats) => (isLabelKind(formats?.[w.x_column]) ? formats[w.x_column] : null);

/** Nomes das categorias no formato da coluna, para o mesmo caminho dos nomes trocados no painel Formato. */
export function autoLabels(w, formats) {
  const out = {};
  const put = (spec, label) => {
    if (!spec || label === null || label === undefined || label === 'Outros') return;
    const r = formatValue(spec, label);
    if (r && !r.bad && r.text !== String(label)) out[label] = r.text;
  };
  const lf = labelFormatFor(w, formats);
  for (const s of w.series || []) put(lf, s.label);
  for (const p of w.points || []) put(lf, p.label);
  const sf = isLabelKind(formats?.[w.series_column]) ? formats[w.series_column] : null;
  for (const n of w.series_names || []) put(sf, n);
  // Spec 072 (RF-7205): o eixo e a série de tempo no modelo de Exibir › Datas, quando a coluna não tem formato próprio
  const dated = (kind, label) => {
    const text = label === null || label === undefined ? label : timeLabel(label, { time: kind === 'time' });
    if (text !== label && text !== String(label)) out[label] = text;
  };
  if (w.x_time && !lf) for (const s of w.series || []) dated(w.x_time, s.label);
  if (w.series_time && !sf) for (const n of w.series_names || []) dated(w.series_time, n);
  return out;
}
