// Data e hora, hora e duração na tela (spec 062, RF-6211). A API manda a data e hora e a hora em ISO
// ("2026-12-08T14:30:15", "14:30:00") e a duração em segundos (serialize.json_value). Sem formato escolhido, a grade,
// a prévia e os detalhes da coluna mostram "08/12/2026 14:30", "14:30" e "26:30:00". Nada aqui depende do programa:
// vai também no HTML exportado.

const STAMP = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?/;
const CLOCK = /^(\d{2}):(\d{2})(?::(\d{2})(\.\d+)?)?$/;

/** Se algum valor da coluna tem segundos (ou fração): então a coluna toda mostra os segundos. */
export function hasSeconds(type, values) {
  if (type !== 'Datetime' && type !== 'Time') return false;
  const pattern = type === 'Datetime' ? STAMP : CLOCK;
  for (const v of values) {
    if (typeof v !== 'string') continue;
    const m = pattern.exec(v);
    if (!m) continue;
    const [sec, frac] = type === 'Datetime' ? [m[6], m[7]] : [m[3], m[4]];
    if ((sec && sec !== '00') || (frac && Number(frac) !== 0)) return true;
  }
  return false;
}

const pad = (n) => String(n).padStart(2, '0');

/** Duração em segundos como "1:15:00", passando de 24 horas ("26:30:00"), com o sinal ("-0:15:00"). */
export function durationText(seconds) {
  const n = Number(seconds);
  if (!Number.isFinite(n)) return String(seconds);
  const whole = Math.trunc(Math.abs(n));
  const text = `${Math.floor(whole / 3600)}:${pad(Math.floor((whole % 3600) / 60))}:${pad(whole % 60)}`;
  return n < 0 && whole ? `-${text}` : text;
}

/** A duração por extenso, para a dica: "1 dia, 2 h 30 min". */
export function durationWords(seconds) {
  const n = Number(seconds);
  if (!Number.isFinite(n)) return '';
  let rest = Math.trunc(Math.abs(n));
  const days = Math.floor(rest / 86400);
  rest %= 86400;
  const parts = [];
  if (days) parts.push(`${days} ${days === 1 ? 'dia' : 'dias'}`);
  const clock = [[Math.floor(rest / 3600), 'h'], [Math.floor((rest % 3600) / 60), 'min'], [rest % 60, 's']]
    .filter(([v]) => v).map(([v, u]) => `${v} ${u}`).join(' ');
  if (clock) parts.push(clock);
  const text = parts.join(', ') || '0 s';
  return n < 0 && Math.trunc(Math.abs(n)) ? `menos ${text}` : text;
}

/**
 * O valor de um tipo de tempo no jeito brasileiro, ou `null` quando o tipo não é de tempo ou o valor não está no
 * formato esperado (quem chamou mostra como sempre mostrou). `seconds`: a coluna tem segundos (`hasSeconds`).
 */
export function temporalText(type, value, { seconds = false } = {}) {
  if (value === null || value === undefined) return null;
  if (type === 'Duration') return typeof value === 'number' ? durationText(value) : null;
  if (type === 'Datetime') {
    const m = STAMP.exec(String(value));
    if (!m) return null;
    const [, y, mo, d, hh, mi, ss = '00'] = m;
    return `${d}/${mo}/${y} ${hh}:${mi}${seconds ? `:${ss}` : ''}`;
  }
  if (type === 'Time') {
    const m = CLOCK.exec(String(value));
    if (!m) return null;
    const [, hh, mi, ss = '00'] = m;
    return `${hh}:${mi}${seconds ? `:${ss}` : ''}`;
  }
  return null;
}

/** A dica da célula: a duração por extenso; a data e hora e a hora, como vieram (com os segundos). */
export function temporalTitle(type, value) {
  if (value === null || value === undefined) return null;
  return type === 'Duration' ? durationWords(value) : temporalText(type, value, { seconds: true });
}
