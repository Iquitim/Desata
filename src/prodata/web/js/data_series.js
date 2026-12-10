// Spec 066, RF-6621..6622: séries de arquivos. fechamento_jan.csv … fechamento_dez.csv viram uma linha só,
// "fechamento_*.csv · 12 arquivos · jan a dez", na ordem do calendário e com os buracos ("falta: jun").
// Só contas sobre os nomes: sem tela, para os testes no Node.

export const MIN_SERIES = 3;

const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
const FULL = ['janeiro', 'fevereiro', 'marco', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
const MONTH_WORD = `(${FULL.join('|')}|março|${MONTHS.join('|')})`;
const monthIndex = (word) => {
  const w = word.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
  const full = FULL.indexOf(w);
  return full >= 0 ? full : MONTHS.indexOf(w.slice(0, 3));
};
const yearOf = (text) => (text.length === 2 ? 2000 + Number(text) : Number(text));
const validMonth = (m) => m >= 1 && m <= 12;

// A parte que varia, da mais específica para a mais geral. Cada uma devolve { kind, ordinal, label } ou null.
// Os separadores em volta (_ - . espaço) ficam no prefixo e no sufixo.
const NB = '(?<![A-Za-z0-9])'; // não colado em letra ou número antes
const NA = '(?![A-Za-z0-9])'; // nem depois
const PARTS = [
  { re: new RegExp(`${NB}(\\d{4})[-_.]?(\\d{2})[-_.]?(\\d{2})${NA}`), read: ([, y, m, d]) => (validMonth(+m) && +d >= 1 && +d <= 31
    ? { kind: 'date', ordinal: +y * 10000 + +m * 100 + +d, label: `${d}/${m}/${y}` } : null) },
  { re: new RegExp(`${NB}(\\d{4})[-_.]?(\\d{2})${NA}`), read: ([, y, m]) => (validMonth(+m) && +y >= 1900
    ? { kind: 'ym', ordinal: +y * 12 + +m - 1, label: `${MONTHS[+m - 1]}/${y}` } : null) },
  { re: new RegExp(`${NB}(\\d{2})[-_.](\\d{4})${NA}`), read: ([, m, y]) => (validMonth(+m)
    ? { kind: 'ym', ordinal: +y * 12 + +m - 1, label: `${MONTHS[+m - 1]}/${y}` } : null) },
  { re: new RegExp(`(?<![A-Za-z])${MONTH_WORD}[-_. ]?(\\d{4}|\\d{2})${NA}`, 'i'), read: ([, w, y]) => {
    const m = monthIndex(w);
    return m >= 0 ? { kind: 'ym', ordinal: yearOf(y) * 12 + m, label: `${MONTHS[m]}/${yearOf(y)}` } : null;
  } },
  { re: new RegExp(`(?<![A-Za-z])${MONTH_WORD}(?![A-Za-z])`, 'i'), read: ([, w]) => {
    const m = monthIndex(w);
    return m >= 0 ? { kind: 'month', ordinal: m, label: MONTHS[m] } : null;
  } },
  { re: new RegExp(`${NB}((?:19|20)\\d{2})${NA}`), read: ([, y]) => ({ kind: 'year', ordinal: +y, label: y }) },
  { re: /(\d+)(?!.*\d)/, read: ([, n]) => ({ kind: 'num', ordinal: Number(n), label: n }) },
];

/** O nome partido: { template: 'fechamento_*.csv', kind, ordinal, label } ou null quando nada varia. */
export function splitName(name) {
  const dot = name.lastIndexOf('.');
  const base = dot > 0 ? name.slice(0, dot) : name;
  const ext = dot > 0 ? name.slice(dot).toLowerCase() : '';
  for (const part of PARTS) {
    // a última ocorrência: em "vendas_2025_jan", o que varia costuma estar no fim
    const all = [...base.matchAll(new RegExp(part.re.source, `${part.re.flags.replace('g', '')}g`))];
    for (const m of all.reverse()) {
      const got = part.read(m);
      if (!got) continue;
      const template = `${base.slice(0, m.index)}*${base.slice(m.index + m[0].length)}${ext}`;
      if (template.replace(/[*._\- ]/g, '') === ext.replace('.', '')) return null; // só a data, sem nome: "2026-01.csv"
      return { template, ...got };
    }
  }
  return null;
}

/** Os rótulos que faltam entre o primeiro e o último, para os tipos com passo conhecido. */
function gapsOf(kind, ordinals) {
  if (kind === 'date' || ordinals.length < 2) return [];
  const have = new Set(ordinals);
  const [lo, hi] = [ordinals[0], ordinals[ordinals.length - 1]];
  if (hi - lo + 1 > Math.max(24, ordinals.length * 3)) return []; // espaçados demais para ser buraco
  const out = [];
  for (let o = lo; o <= hi; o += 1) {
    if (have.has(o)) continue;
    out.push(kind === 'ym' ? `${MONTHS[o % 12]}/${Math.floor(o / 12)}` : kind === 'month' ? MONTHS[o] : String(o));
  }
  return out;
}

/** "jan a dez", "jan/2026 a dez/2026": o resumo da faixa. */
const span = (items) => (items.length ? `${items[0].label} a ${items[items.length - 1].label}` : '');

/**
 * Agrupa as fontes de arquivo em séries. `off`: agrupamento desligado; `separated`: ids das séries separadas.
 * Devolve `{ series, rest }`: cada série com `id`, `template`, `items` (na ordem certa), `gaps` e `summary`.
 */
export function groupSeries(sources, { off = false, separated = [] } = {}) {
  if (off) return { series: [], rest: sources };
  const groups = new Map();
  for (const s of sources) {
    if (s.kind !== 'file' || s.parentKey) continue;
    const parts = splitName(s.raw?.name || s.name);
    if (!parts) continue;
    const id = `${parts.kind}|${parts.template.toLowerCase()}`;
    if (!groups.has(id)) groups.set(id, { id, template: parts.template, kind: parts.kind, items: [] });
    groups.get(id).items.push({ source: s, ordinal: parts.ordinal, label: parts.label });
  }
  const series = [];
  const taken = new Set();
  for (const g of groups.values()) {
    const unique = new Set(g.items.map((i) => i.ordinal));
    if (unique.size < MIN_SERIES || separated.includes(g.id)) continue; // 3 partes diferentes, no mínimo
    g.items.sort((a, b) => a.ordinal - b.ordinal);
    g.gaps = gapsOf(g.kind, [...unique].sort((a, b) => a - b));
    g.summary = `${g.template} · ${g.items.length} arquivos · ${span(g.items)}`;
    for (const i of g.items) taken.add(i.source.key);
    series.push(g);
  }
  series.sort((a, b) => a.template.localeCompare(b.template, 'pt-BR'));
  return { series, rest: sources.filter((s) => !taken.has(s.key)) };
}

/** "falta: jun" ou "faltam: jun, ago". */
export const gapsText = (gaps) => (!gaps.length ? '' : `${gaps.length === 1 ? 'falta' : 'faltam'}: ${gaps.slice(0, 6).join(', ')}${gaps.length > 6 ? '…' : ''}`);
