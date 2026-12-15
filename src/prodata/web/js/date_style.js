// As datas no modelo escolhido (spec 072): Brasil (31/12/2026 14:30, o padrão), Estados Unidos (12/31/2026 2:30 PM)
// ou ISO (2026-12-31 14:30, RF-7208).
// Toda data que a tela mostra passa por aqui: as colunas (texto ISO, sem fuso) e as datas do próprio programa (um
// instante, no horário do computador). Só a exibição muda: os dados, as fórmulas e os arquivos ficam como estão.
// Não importa nada do programa: vai também no HTML exportado.

const KEY = 'prodata.datas';
export const DATE_STYLES = { br: '31/12/2026 14:30', us: '12/31/2026 2:30 PM', iso: '2026-12-31 14:30' };
export const DATE_NAMES = { br: 'Brasil', us: 'Estados Unidos', iso: 'ISO' };
const known = (value) => (Object.hasOwn(DATE_STYLES, value) ? value : 'br');
const MONTHS = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];

function stored() {
  try {
    return known(JSON.parse(localStorage.getItem(KEY)));
  } catch {
    return 'br';
  }
}

let style = stored();

export const getDateStyle = () => style;

/** Troca a escolha. ``remember``: falso no HTML exportado, que só usa a escolha de quem exportou. */
export function setDateStyle(next, remember = true) {
  style = known(next);
  if (!remember) return;
  try {
    localStorage.setItem(KEY, JSON.stringify(style));
  } catch { /* sem armazenamento: vale até fechar */ }
}

const pad = (n) => String(n).padStart(2, '0');

// ------------------------------------------------------------------ peças

/** O dia, de ano, mês e dia (números ou textos já com dois dígitos). ``year``: falso para só dia e mês. */
export function dayLabel(y, m, d, { year = true } = {}) {
  const [dd, mm] = [pad(d), pad(m)];
  if (style === 'iso') return year ? `${y}-${mm}-${dd}` : `${mm}-${dd}`;
  const head = style === 'us' ? `${mm}/${dd}` : `${dd}/${mm}`;
  return year ? `${head}/${y}` : head;
}

/** Como digitar dia e mês no modelo: DD/MM, MM/DD ou MM-DD. */
export const dayMonthHint = () => ({ us: 'MM/DD', iso: 'MM-DD' })[style] || 'DD/MM';

/** Dia e mês digitados no modelo (com / ou -) → "MM-DD", ou ``null``. Mês antes do dia, menos no Brasil. */
export function readDayMonth(text) {
  const m = /^(\d{1,2})[/-](\d{1,2})$/.exec(String(text ?? '').trim());
  if (!m) return null;
  const [day, month] = style === 'br' ? [m[1], m[2]] : [m[2], m[1]];
  return `${month.padStart(2, '0')}-${day.padStart(2, '0')}`;
}

/** A hora, de horas, minutos e segundos. ``seconds``: mostra os segundos. Estados Unidos: 12 horas, com AM e PM. */
export function clockLabel(hh, mi, ss = 0, { seconds = false } = {}) {
  const tail = seconds ? `:${pad(ss)}` : '';
  if (style !== 'us') return `${pad(hh)}:${pad(mi)}${tail}`;
  const h = Number(hh);
  return `${h % 12 || 12}:${pad(mi)}${tail} ${h < 12 ? 'AM' : 'PM'}`;
}

// ------------------------------------------------------------------ valores das colunas (ISO, sem fuso)

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;
const STAMP = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?/;
const CLOCK = /^(\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?$/;

/** "2026-12-31" no modelo escolhido, ou ``null`` se não for uma data. */
export function isoDay(value) {
  const m = DAY.exec(String(value));
  return m ? dayLabel(m[1], m[2], m[3]) : null;
}

/** "2026-12-31T14:30:15" no modelo escolhido, ou ``null``. */
export function isoStamp(value, { seconds = false } = {}) {
  const m = STAMP.exec(String(value));
  return m ? `${dayLabel(m[1], m[2], m[3])} ${clockLabel(m[4], m[5], m[6] || 0, { seconds })}` : null;
}

/** "14:30:15" no modelo escolhido, ou ``null``. */
export function isoClock(value, { seconds = false } = {}) {
  const m = CLOCK.exec(String(value));
  return m ? clockLabel(m[1], m[2], m[3] || 0, { seconds }) : null;
}

// ------------------------------------------------------------------ datas do programa (um instante)

/** Date, milissegundos ou ISO; um dia sozinho ("2026-12-31") vale ao meio-dia, para nenhum fuso trocar o dia. */
function asDate(value) {
  if (value instanceof Date) return value;
  if (typeof value === 'string' && DAY.test(value)) return new Date(`${value}T12:00:00`);
  return new Date(value);
}

const valid = (d) => !Number.isNaN(d.getTime());

/** 31/12/2026 (ou 12/31/2026). ``year: false``: 31/12. */
export function whenDay(value, { year = true } = {}) {
  const d = asDate(value);
  return valid(d) ? dayLabel(d.getFullYear(), d.getMonth() + 1, d.getDate(), { year }) : '';
}

/** 14:30 (ou 2:30 PM). */
export function whenClock(value, { seconds = false } = {}) {
  const d = asDate(value);
  return valid(d) ? clockLabel(d.getHours(), d.getMinutes(), d.getSeconds(), { seconds }) : '';
}

/** 31/12/2026 14:30 (ou 12/31/2026 2:30 PM). ``year: false``: sem o ano. */
export function whenStamp(value, { seconds = false, year = true } = {}) {
  const d = asDate(value);
  return valid(d) ? `${whenDay(d, { year })} ${whenClock(d, { seconds })}` : '';
}

/** Por extenso, para o que precisa ser lido com calma: "31 de dezembro de 2026, 14:30" (a hora no modelo). */
export function whenLong(value) {
  const d = asDate(value);
  return valid(d) ? `${d.getDate()} de ${MONTHS[d.getMonth()]} de ${d.getFullYear()}, ${whenClock(d)}` : '';
}

// ------------------------------------------------------------------ rótulos de tempo dos painéis

/** A hora cheia de um eixo: 08h (Brasil e ISO) ou 8 AM. */
const hourLabel = (hh) => (style === 'us' ? `${Number(hh) % 12 || 12} ${Number(hh) < 12 ? 'AM' : 'PM'}` : `${pad(hh)}h`);

/**
 * O rótulo de tempo de um gráfico, de um filtro ou de um indicador no modelo escolhido (RF-7205). O motor monta os
 * rótulos num modelo só (31/12/2026, 31/12/2026 14:30, 31/12/2026 08h, sem. 28/12/26, 08h, 2026-12-31), que também
 * são os valores dos filtros; aqui muda só o texto mostrado. ``time``: a coluna é só de hora (14:30 vira 2:30 PM).
 * O que não é desses formatos (mês, trimestre, duração, "(vazio)") fica como está.
 */
export function timeLabel(label, { time = false } = {}) {
  const s = String(label ?? '');
  let m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (m) return dayLabel(m[1], m[2], m[3]);
  m = /^(\d{2})\/(\d{2})\/(\d{4})(?: (\d{2})(?:h|:(\d{2})(?::(\d{2}))?))?$/.exec(s);
  if (m) {
    const day = dayLabel(m[3], m[2], m[1]);
    if (m[4] === undefined) return day;
    return `${day} ${m[5] === undefined ? hourLabel(m[4]) : clockLabel(m[4], m[5], m[6] || 0, { seconds: m[6] !== undefined })}`;
  }
  m = /^sem\. (\d{2})\/(\d{2})(?:\/(\d{2}))?$/.exec(s);
  if (m) {
    if (m[3] === undefined) return `sem. ${dayLabel(0, m[2], m[1], { year: false })}`;
    return `sem. ${dayLabel(style === 'iso' ? `20${m[3]}` : m[3], m[2], m[1])}`;
  }
  m = /^(\d{2})h$/.exec(s);
  if (m) return hourLabel(m[1]);
  m = time ? /^(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(s) : null;
  return m ? clockLabel(m[1], m[2], m[3] || 0, { seconds: m[3] !== undefined }) : s;
}

/** O mês e o ano, abreviados: "dez/2026". Igual nos dois modelos. */
export function monthYear(y, m) {
  return `${MONTHS[Number(m) - 1].slice(0, 3)}/${y}`;
}
