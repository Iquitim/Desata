// Cartões do dashboard (spec 014): gráfico, KPI, Venn, tabela e elementos livres.
// Sem dependência do fluxo aberto: os mesmos cartões desenham a página do programa e a do HTML exportado (spec 021).

import { withTooltip } from './chart_kit.js';
import { enableCellFocus } from './cell_focus.js';
import { autoLabels, formatValue, valueFormatFor } from './col_format.js';
import { gaugeChart, renderChart, sparkline } from './charts.js';
import { isClickChart, isCrossChart } from './dash_filters.js';
import { timeLabel } from './date_style.js';
import { button, fmt, h } from './dom.js';
import { icon } from './icons.js';
import { currentPagePalette } from './dash_look.js';

export const AGG_LABELS = {
  sum: 'Soma', mean: 'Média', count: 'Contagem', min: 'Mínimo', max: 'Máximo', n_unique: 'Distintos',
};

// Quem desenha decide o que acontece ao clicar: no HTML exportado não há fluxo para abrir.
// `cross` no cartão liga o filtro por clique: só na página do dashboard, não no painel de insights.
// `formatsFor(caixa)`: formato de exibição das colunas que valem na caixa do visual (spec 050).
const env = { open: null, clickable: () => true, canFilter: () => false, selectedFor: () => null, onCategory: null, formatsFor: () => ({}) };
export function setCardEnv(next) { Object.assign(env, next); }
const formatsOf = (w) => env.formatsFor?.(w.node_id) || {};

/** As duas versões do logo; só uma aparece, pelas variáveis --logo-on-light e --logo-on-dark (brand.css). */
export function logoPair(light, dark, attrs = {}) {
  const cls = [].concat(attrs.class || []);
  return [
    h('img', { ...attrs, class: [...cls, 'logo-on-light'], src: light }),
    h('img', { ...attrs, class: [...cls, 'logo-on-dark'], src: dark, alt: '' }),
  ];
}

const tableMode = new Set();

/** Fundo, borda, cantos e sombra do cartão. */
// Fontes do painel Formato (spec 042, RF-4259): famílias que existem em qualquer Windows, também no HTML exportado.
const FONT_FAMILY = {
  sans: "'Segoe UI', Arial, sans-serif",
  serif: "Georgia, 'Times New Roman', serif",
  mono: "Consolas, 'Courier New', monospace",
};

function cardStyle(f = {}) {
  return {
    fontFamily: FONT_FAMILY[f.font] || null,
    '--card-font': FONT_FAMILY[f.font] || null, // o título usa a fonte de destaque da marca, a não ser que se escolha outra
    '--title-weight': f.title_bold === false ? '400' : null,
    '--title-style': f.title_italic ? 'italic' : null,
    '--title-color': f.title_color || null,
    '--sub-size': f.subtitle_size ? `${f.subtitle_size}px` : null,
    '--sub-style': f.subtitle_italic ? 'italic' : null,
    '--sub-weight': f.subtitle_bold ? '600' : null,
    '--sub-color': f.subtitle_color || null,
    '--label-weight': f.labels_bold === false ? '400' : null,
    '--label-color': f.labels_color || null,
    '--axis-color': f.axis_text_color || null,
    background: f.background || null,
    border: f.border === false ? '0' : null,
    borderColor: f.border !== false && f.border_color ? f.border_color : null,
    borderRadius: f.radius !== undefined ? `${f.radius}px` : null,
    boxShadow: f.shadow ? 'var(--shadow-md)' : null,
  };
}

const titleStyle = (f) => ({ fontSize: f.title_size ? `${f.title_size}px` : null, textAlign: f.title_align === 'center' ? 'center' : null });

const STATUS_ICON = { good: 'check-circle', warning: 'alert', critical: 'alert' };
const OPS = { lt: (a, b) => a < b, le: (a, b) => a <= b, gt: (a, b) => a > b, ge: (a, b) => a >= b, eq: (a, b) => a === b };

/** Primeira regra de cor por faixa que vale para o valor (RF-1414). */
function ruleFor(rules, value, column = null) {
  if (typeof value !== 'number') return null;
  for (const raw of rules || []) {
    const r = { op: 'lt', value: 0, status: 'critical', column: '', ...raw };
    if (column !== null && r.column !== column) continue;
    if (OPS[r.op]?.(value, r.value)) return r.status;
  }
  return null;
}

/** Número do KPI no formato escolhido na caixa (automático, compacto, completo ou percentual). */
function kpiNumber(w, v = w.value) {
  const nf = w.number_format || 'auto';
  // Sem prefixo, sufixo nem formato escolhidos na caixa, vale o formato da coluna (spec 050, RF-5024 e RF-5025).
  const spec = !w.prefix && !w.suffix && nf === 'auto' ? valueFormatFor(w, formatsOf(w)) : null;
  if (spec) {
    const exactText = formatValue(spec, v)?.text ?? fmt.number(v);
    return { exact: exactText, shown: Math.abs(v) >= 1e6 ? formatValue(spec, v, { compact: true })?.text ?? exactText : exactText };
  }
  const pct = nf === 'percent';
  const n = pct ? v * 100 : v;
  const affix = (s) => `${w.prefix || ''}${s}${pct ? '%' : ''}${w.suffix || ''}`;
  const exact = affix(fmt.number(n, w.decimals ?? 0));
  const compact = nf === 'compact' || (nf === 'auto' && Math.abs(n) >= 1e6);
  return { exact, shown: compact ? affix(fmt.compact(n)) : exact };
}

/** Variação contra a meta ou o período anterior: seta + número + texto, com cor de status. */
function deltaBadge(w) {
  const c = w.compare;
  if (!c) return null;
  const up = c.delta > 0;
  const text = c.delta_pct === null ? kpiNumber(w, Math.abs(c.delta)).shown : `${fmt.number(Math.abs(c.delta_pct), 1)}%`;
  const state = c.good === null ? 'neutral' : c.good ? 'good' : 'critical';
  return h('div', { class: ['kpi-delta', `status-${state}`], title: `Referência: ${kpiNumber(w, c.reference).exact}` },
    c.delta === 0 ? h('span', {}, '=') : icon(up ? 'arrow-up' : 'arrow-down', 13),
    h('b', {}, c.delta === 0 ? 'igual' : text),
    h('span', {}, c.label.replace(/^vs (.+)$/, (_, p) => `vs ${timeLabel(p)}`))); // o período no modelo (spec 072)
}

const WIDE_KPI = 420;

export function kpiTile(w, { compact = false, className = '', fmt: f = {}, width = 260 } = {}) {
  const { exact, shown } = kpiNumber(w);
  const status = ruleFor(f.value_rules, w.value);
  const label = f.show_title === false ? null : h('div', { class: 'kpi-label', style: titleStyle(f) },
    status ? icon(STATUS_ICON[status], 13) : null, f.title || w.title, w.period_label ? h('span', { class: 'muted' }, ` · ${timeLabel(w.period_label)}`) : null);
  const foot = f.show_footer === false ? null : h('div', { class: 'kpi-foot' },
    f.subtitle || `${AGG_LABELS[w.metric] || w.metric}${w.column && w.metric !== 'count' ? ` de ${w.column}` : ''} · ${fmt.int(w.row_count)} linhas`);
  const card = h('article', {
    class: ['kpi', compact && 'compact', className, f.align === 'center' && 'centered', status && `rule-${status}`], tabindex: 0, style: cardStyle(f),
    onclick: () => env.clickable() && env.open?.(w.node_id),
  });
  if (w.display === 'gauge' && !compact) {
    const body = h('div', { class: 'kpi-gauge' }, gaugeChart(w, Math.max(160, width - 36), 200, shown));
    card.append(...[label, body, deltaBadge(w), foot].filter(Boolean)); // append() nativo escreveria "null"
    withTooltip(card, body);
    return card;
  }
  // Cartão largo: o valor à esquerda, e a tendência ou a descrição à direita, sem metade vazia (RF-2952).
  const wide = !compact && width >= WIDE_KPI && f.align !== 'center';
  const sparkWidth = wide ? Math.max(120, width - 300) : Math.max(80, width - 40);
  const spark = !compact && w.trend?.length ? h('div', { class: 'kpi-spark' }, sparkline(w.trend.map((t) => ({ ...t, label: timeLabel(t.label) })), sparkWidth, 32)) : null;
  if (wide) card.classList.add('wide', spark ? 'with-spark' : 'no-spark');
  card.append(...[label,
    h('div', { class: 'kpi-row' },
      h('div', { class: 'kpi-value', title: exact, style: { fontSize: f.value_size ? `${f.value_size}px` : null, color: f.value_color || null } }, shown),
      deltaBadge(w)),
    spark, foot].filter(Boolean));
  if (spark) withTooltip(card, spark);
  return card;
}

const SUBTITLES = {
  pareto: (w) => `Participação de cada ${w.x_column} e acumulado`,
  scatter: (w) => `${w.y_column} × ${w.x_column}`,
  funnel: (w) => `Etapas de ${w.x_column}`,
  bubble: (w) => `${w.y_column} × ${w.x_value} por ${w.x_column}`,
  sankey: (w) => `${w.x_column} → ${w.series_column}`,
};

/** Linhas da tabela equivalente a cada visual (modo tabela: o dado nunca depende só do gráfico). */
function tableData(w, num = fmt.number) {
  if (w.widget_type === 'venn') {
    return {
      head: ['Região', 'Quantidade', '%'],
      rows: w.regions.map((r) => [r.sets.map((i) => w.sets[i].name).join(' e ') + (r.sets.length < w.sets.length ? ' (só)' : ''), fmt.int(r.count), `${fmt.number(r.pct, 1)}%`]),
    };
  }
  if (w.chart_type === 'scatter') {
    const s = w.points?.[0]?.s !== undefined;
    return { head: [...(s ? [w.series_column] : []), w.x_column, w.y_column], rows: (w.points || []).slice(0, 300).map((p) => [...(s ? [p.s] : []), fmt.number(p.x), fmt.number(p.y)]) };
  }
  if (w.chart_type === 'bubble') {
    return { head: [w.x_column, w.x_value, w.y_column, w.size_column || 'linhas'], rows: (w.points || []).map((p) => [p.label, fmt.number(p.x), fmt.number(p.y), fmt.number(p.size)]) };
  }
  if (w.chart_type === 'sankey') {
    return { head: [w.x_column, w.series_column, w.y_column || 'contagem'], rows: (w.links || []).map((l) => [l.source, l.target, num(l.value)]) };
  }
  if (w.series_names?.length) {
    return { head: [w.x_column, ...w.series_names, 'Total'], rows: w.series.map((c) => [c.label, ...w.series_names.map((n) => num(c.values[n] || 0)), num(c.value)]) };
  }
  if (w.chart_type === 'pareto') {
    return { head: [w.x_column, w.y_column || 'contagem', 'Acumulado'], rows: w.series.map((s) => [s.label, num(s.value), `${fmt.number(s.cum_pct, 1)}%`]) };
  }
  return { head: [w.x_column, w.y_column || 'contagem'], rows: w.series.map((s) => [s.label, num(s.value)]) };
}

/**
 * Nomes trocados no painel Formato (spec 015, RF-1502): muda só o texto exibido (eixo, legenda, tooltip e
 * modo tabela). `_keyOf` devolve o nome original, que é o que as cores por categoria usam.
 */
function relabel(w, labels) {
  if (!labels || !Object.keys(labels).length) return w;
  const rename = (name) => labels[name] ?? name;
  const back = new Map(Object.entries(labels).map(([from, to]) => [to, from]));
  const out = { ...w, _keyOf: (name) => back.get(name) ?? name };
  if (w.series) {
    out.series = w.series.map((s) => ({
      ...s,
      label: rename(s.label),
      values: s.values && Object.fromEntries(Object.entries(s.values).map(([k, v]) => [rename(k), v])),
    }));
  }
  if (w.series_names) out.series_names = w.series_names.map(rename);
  if (w.sets) out.sets = w.sets.map((set) => ({ ...set, name: rename(set.name) }));
  if (w.points) out.points = w.points.map((pt) => ({ ...pt, ...(pt.s !== undefined && { s: rename(pt.s) }), ...(pt.label !== undefined && { label: rename(pt.label) }) }));
  if (w.links) out.links = w.links.map((l) => ({ ...l, source: rename(l.source), target: rename(l.target) }));
  return out;
}

/**
 * Cartão de gráfico. `w`: widget publicado pela caixa (Chart ou Venn). Clicar no título leva ao nó de
 * origem. `actions`: botões extras no cabeçalho; `fmt`: formato do visual.
 */
export function chartCard(original, { width, height = 260, className = '', actions = [], fmt: f = {}, cross = false } = {}) {
  // Formato das colunas (spec 050): as categorias pelo mesmo caminho dos nomes trocados no painel Formato (que valem
  // mais), e os valores pelas opções do gráfico.
  const formats = original.widget_type === 'venn' ? {} : formatsOf(original);
  const w = relabel(original, { ...autoLabels(original, formats), ...(f.labels || {}) });
  const valueFormat = valueFormatFor(original, formats);
  const own = f.prefix || f.suffix;
  const num = (v) => (!own && valueFormat ? formatValue(valueFormat, v)?.text : null) ?? fmt.number(v);
  const card = h('article', { class: ['chart-card', className], style: cardStyle(f) });
  const asTable = tableMode.has(w.node_id);
  const subtitle = f.subtitle || w.subtitle || (w.widget_type === 'venn' ? `${fmt.int(w.union)} em pelo menos um conjunto`
    : SUBTITLES[w.chart_type]?.(w)
      || (w.agg === 'count' ? `Contagem por ${w.x_column}` : `${AGG_LABELS[w.agg] || w.agg} de ${w.y_column} por ${w.x_column}`)
      + (w.series_column ? ` e ${w.series_column}` : ''));
  const redraw = () => card.replaceWith(chartCard(original, { width, height, className, actions, fmt: f, cross }));
  const showTitle = f.show_title !== false;
  const showSub = f.show_subtitle !== false;
  card.append(h('header', { class: ['chart-head', !showTitle && !showSub && 'bare'] },
    showTitle || showSub ? h('button', { type: 'button', class: 'chart-title', title: env.open ? 'Ir para a caixa' : null, style: titleStyle(f), onclick: () => env.open?.(w.node_id) },
      showTitle ? h('h3', { style: { fontSize: f.title_size ? `${f.title_size}px` : null } }, f.title || w.title) : null,
      showSub ? h('p', { class: 'muted' }, subtitle) : null) : h('span', { class: 'grow' }),
    h('div', { class: 'chart-actions' }, actions,
      button({ icon: asTable ? 'chart' : 'table', title: asTable ? 'Ver gráfico' : 'Ver tabela', size: 'sm', variant: 'ghost',
        onClick: () => { if (asTable) tableMode.delete(w.node_id); else tableMode.add(w.node_id); redraw(); } }))));

  const empty = w.widget_type === 'venn' ? !w.union : !(w.series?.length || w.points?.length || w.links?.length);
  if (empty) {
    card.append(h('div', { class: 'empty' }, 'Sem dados para exibir.'));
  } else if (asTable) {
    const t = tableData(w, num);
    const table = h('table', { class: 'data-table compact' },
      h('thead', {}, h('tr', {}, t.head.map((c, i) => h('th', { class: i ? 'num' : null }, c)))),
      h('tbody', {}, t.rows.map((r) => h('tr', {}, r.map((v, i) => h('td', { class: i ? 'num' : null }, v))))));
    const wrap = h('div', { class: 'chart-body table-wrap' }, table);
    card.append(wrap, enableCellFocus(wrap, table));
  } else {
    const canCross = cross && isCrossChart(w);
    const filterable = cross && isClickChart(w) && env.canFilter(original);
    const note = [logNote(w, f), limitNote(w)].filter(Boolean).join(' '); // o aviso do rodapé tira uma linha da altura
    const body = h('div', { class: 'chart-body' }, renderChart(w.chart_type, w.series || [], Math.max(220, width - 34), note ? height - 20 : height, {
      ...f, _keyOf: w._keyOf, _filterable: filterable, _selected: canCross ? env.selectedFor(original) : null, _page_palette: currentPagePalette(),
      _value_format: valueFormat, _formats: formats,
    }, w));
    // Eixos escondidos (spec 042, RF-4236): as margens já encolheram; aqui saem os textos.
    if (f.show_x_labels === false) body.querySelectorAll('.x-tick').forEach((t) => t.remove());
    if (f.show_y_values === false) body.querySelectorAll('.y-tick').forEach((t) => t.remove());
    styleGrid(body, f);
    if (filterable) {
      body.addEventListener('click', (e) => {
        const mark = e.target.closest('[data-cat]');
        if (mark) env.onCategory(original, mark.dataset.cat, e.ctrlKey || e.metaKey);
      });
    }
    card.append(body);
    if (note) card.append(h('p', { class: 'chart-note' }, icon('alert', 12), h('span', {}, note)));
    withTooltip(card, body);
  }
  return card;
}

// Linhas de grade do formato (spec 042, RF-4256): estilo, cor e transparência, também no PNG e no HTML.
const GRID_DASH = { dashed: '6 4', dotted: '1.5 3.5' };
function styleGrid(body, f) {
  if (!f.grid_style && !f.grid_color && !f.grid_opacity) return;
  for (const line of body.querySelectorAll('line.grid')) {
    if (GRID_DASH[f.grid_style]) { line.setAttribute('stroke-dasharray', GRID_DASH[f.grid_style]); line.setAttribute('stroke-linecap', 'round'); }
    if (f.grid_color) line.style.stroke = f.grid_color;
    if (f.grid_opacity) line.style.strokeOpacity = String(f.grid_opacity / 100);
  }
}

// Escala logarítmica (spec 042, RF-4257): zero e negativos não cabem no log, e alguns gráficos não usam log.
const LOG_CHARTS = new Set(['bar', 'hbar', 'line', 'area', 'grouped', 'scatter']);
const STACKED = new Set(['stacked', 'stacked100', 'area_stacked']);

/** O aviso do rodapé quando a escala logarítmica não vale do jeito pedido (ou null). */
/** O que ficou de fora do gráfico (0.9.6): nunca em silêncio. A dispersão já escreve a amostra dentro do gráfico. */
export function limitNote(w) {
  if (w.widget_type !== 'chart' || w.chart_type === 'scatter') return null;
  if (w.sampled && w.point_count) return `Mostrando ${fmt.int(w.series?.length)} de ${fmt.int(w.point_count)} pontos, espalhados pela série inteira.`;
  if (!w.category_count) return null;
  const shown = (w.series || []).filter((s) => s.label !== 'Outros').length;
  const rest = (w.series || []).some((s) => s.label === 'Outros') ? 'as demais estão somadas em Outros' : 'as demais ficam de fora';
  return `${fmt.int(shown)} de ${fmt.int(w.category_count)} categorias; ${rest}. Mude em Máximo de categorias, na caixa.`;
}

export function logNote(w, f) {
  if (f.y_scale !== 'log') return null;
  const type = w.chart_type;
  if (w.widget_type === 'venn' || !LOG_CHARTS.has(type) || (w.series_names?.length && STACKED.has(type))) {
    return 'Escala logarítmica não vale para este tipo de gráfico: o eixo continua linear.';
  }
  const values = type === 'scatter' ? (w.points || []).map((p) => p.y)
    : w.series_names?.length ? (w.series || []).flatMap((c) => Object.values(c.values || {}))
      : (w.series || []).map((s) => s.value);
  const numbers = values.filter((v) => typeof v === 'number' && Number.isFinite(v));
  if (!numbers.some((v) => v > 0)) return 'Escala logarítmica: nenhum valor acima de zero, então o eixo continua linear.';
  const out = numbers.filter((v) => v <= 0).length;
  if (!out) return null;
  const who = out === 1 ? '1 valor zero ou negativo fica' : `${out} valores zero ou negativos ficam`;
  return `Escala logarítmica: ${who} no pé do eixo, fora da escala.`;
}

/** Tabela formatada (ferramenta Table): totais, linhas alternadas e cores por faixa com ícone. */
export function tableCard(w, { className = '', fmt: f = {}, actions = [] } = {}) {
  const card = h('article', { class: ['chart-card', 'table-card', className, f.compact && 'dense', f.zebra === false && 'plain'], style: cardStyle(f) });
  const showTitle = f.show_title !== false;
  const showSub = f.show_subtitle !== false;
  card.append(h('header', { class: ['chart-head', !showTitle && !showSub && 'bare'] },
    showTitle || showSub ? h('button', { type: 'button', class: 'chart-title', title: env.open ? 'Ir para a caixa' : null, style: titleStyle(f), onclick: () => env.open?.(w.node_id) },
      showTitle ? h('h3', { style: { fontSize: f.title_size ? `${f.title_size}px` : null } }, f.title || w.title) : null,
      showSub ? h('p', { class: 'muted' }, f.subtitle || `${fmt.int(Math.min(w.rows.length, w.row_count))} de ${fmt.int(w.row_count)} linhas`) : null) : h('span', { class: 'grow' }),
    h('div', { class: 'chart-actions' }, actions)));
  const formats = formatsOf(w); // cada coluna no seu formato, também nos totais (spec 050, RF-5024)
  const show = (col, v) => formatValue(formats[col.name], v)?.text ?? (col.numeric && typeof v === 'number' ? fmt.number(v) : (v ?? '—'));
  const cellOf = (col, v) => {
    const status = col.numeric ? ruleFor(f.rules, v, col.name) : null;
    return h('td', { class: [col.numeric && 'num', status && `cell-${status}`] },
      status ? icon(STATUS_ICON[status], 12) : null, show(col, v));
  };
  const table = h('table', { class: 'data-table compact dash-table' },
    h('thead', {}, h('tr', {}, w.columns.map((c) => h('th', { class: c.numeric ? 'num' : null }, c.name)))),
    h('tbody', {}, w.rows.map((r) => h('tr', {}, r.map((v, i) => cellOf(w.columns[i], v))))),
    w.totals ? h('tfoot', {}, h('tr', {}, w.columns.map((c, i) => h('td', { class: c.numeric ? 'num' : null },
      c.numeric ? show(c, w.totals[c.name]) : i === 0 ? 'Total' : '')))) : null);
  const wrap = h('div', { class: 'chart-body table-wrap' }, table);
  card.append(wrap, enableCellFocus(wrap, table, { nameAt: (i) => w.columns[i]?.name })); // célula em destaque (spec 041)
  return card;
}

/** Cartão certo para cada widget publicado (dashboard e painel de insights). */
export function visualCard(w, opts = {}) {
  if (w.widget_type === 'message') return messageCard(w);
  if (w.widget_type === 'kpi') return kpiTile(w, opts);
  if (w.widget_type === 'table') return tableCard(w, opts);
  return chartCard(w, opts);
}

/** Texto, imagem e forma (RF-1440..RF-1442). O texto entra como texto puro, nunca como HTML. */
export function freeEl(item, { editing }) {
  const f = item.format || {};
  if (item.kind === 'text') {
    return h('div', {
      class: 'dash-text',
      style: {
        fontSize: `${f.size || 16}px`, fontWeight: f.bold ? '700' : null, fontStyle: f.italic ? 'italic' : null,
        fontFamily: FONT_FAMILY[f.font] || null, textDecoration: f.underline ? 'underline' : null,
        color: f.color || null, textAlign: f.align || null, background: f.background || null,
        justifyContent: { middle: 'center', bottom: 'flex-end' }[f.vertical] || null,
      },
    }, h('span', {}, item.content || (editing ? 'Texto vazio' : '')));
  }
  if (item.kind === 'image') {
    if (!item.content) return editing ? h('div', { class: 'dash-placeholder' }, icon('file', 22), h('span', {}, 'Escolha uma imagem no painel Formato')) : null;
    const style = { objectFit: f.fit || 'contain', opacity: f.opacity !== undefined ? f.opacity / 100 : null, borderRadius: f.radius ? `${f.radius}px` : null };
    const logo = env.brandLogo;
    // O logo da marca, reconhecido pelo conteúdo (também em fluxos antigos), leva a versão para fundo escuro junto.
    if (logo?.dark && item.content === logo.light) return logoPair(logo.light, logo.dark, { class: 'dash-image', alt: '', draggable: false, style });
    return h('img', { class: 'dash-image', src: item.content, alt: '', draggable: false, style });
  }
  if (item.kind === 'shape') {
    const opacity = f.opacity !== undefined ? f.opacity / 100 : null;
    if (f.shape === 'line') {
      const horizontal = item.w >= item.h;
      return h('div', { class: ['dash-line', horizontal ? 'h' : 'v'], style: { opacity } },
        h('span', { style: { [horizontal ? 'borderTopWidth' : 'borderLeftWidth']: `${f.stroke_width ?? 1}px`, borderColor: f.stroke || null } }));
    }
    return h('div', {
      class: 'dash-shape',
      style: {
        background: f.fill || null, opacity, borderRadius: `${f.radius ?? 12}px`,
        borderWidth: `${f.stroke_width ?? 1}px`, borderColor: f.stroke || null,
      },
    });
  }
  return null;
}

/** Visual que não pôde ser calculado com os filtros de agora (ex.: um só período para comparar). */
function messageCard(w) {
  return h('article', { class: 'chart-card fill' },
    h('header', { class: 'chart-head' }, h('h3', {}, w.title)),
    h('div', { class: 'empty' }, w.message));
}

/** Altura do cabeçalho do cartão: o resto da altura do item é do gráfico. */
export function chartChrome(f) {
  const title = f.show_title === false ? 0 : Math.round((f.title_size || 14) * 1.45);
  const sub = f.show_subtitle === false ? 0 : 18;
  return 30 + (title || sub ? title + sub + 12 : 24);
}

/** Posiciona um conteúdo na página. */
export function placeItem(item, content, extra = null, attrs = {}) {
  return h('div', {
    ...attrs,
    class: ['dash-item', `kind-${item.kind}`, attrs.class],
    dataset: { id: item.id },
    style: { left: `${item.x}px`, top: `${item.y}px`, width: `${item.w}px`, height: `${item.h}px` },
  }, content, extra);
}
