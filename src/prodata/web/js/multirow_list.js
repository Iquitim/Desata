// As fórmulas da Multi-Row (spec 063, RF-6311..6314): cada item tem os cartões das receitas, a coluna, a direção,
// a distância, a fórmula que vai rodar (ou o editor, na livre) e a prévia. A ordenação, o agrupamento e a linha que
// falta ficam na caixa e valem para todas.

import { button, h } from './dom.js';
import { formulaPreview, learnType } from './formula_field.js';
import { listField } from './list_field.js';
import { isGuided, recipeOf, recipePatch } from './multirow_recipes.js';

const LEAD = ['recipe', 'base', 'direction', 'distance', 'window'];
const NUMERIC = ['Int64', 'Float64'];
// Mudar estes campos troca o que aparece (nome sugerido, coluna a alterar): o item é redesenhado de uma vez.
const REDRAW = new Set(['recipe', 'base', 'target', 'direction', 'distance', 'window']);

/** A fórmula que a receita escreveu, à vista: é ela que roda, e dá para assumir a partir dali. */
function formulaBox(onEdit) {
  const root = h('div', { class: 'mr-formula' });
  root.refresh = (item) => {
    root.hidden = !isGuided(item);
    root.replaceChildren(...(item.expression
      ? [h('span', { class: 'field-label' }, 'A fórmula que vai rodar'), h('code', {}, item.expression),
        button({ icon: 'edit', label: 'Editar esta fórmula', size: 'sm', variant: 'ghost', onClick: onEdit })]
      : [h('p', { class: 'field-help' }, 'Escolha a coluna para montar a fórmula.')]));
  };
  return root;
}

function itemBody(field, renderFields) {
  return (i, item, chained, setItem, current, update) => {
    // A dica da referência de linha diz se ela fica no mesmo grupo (RF-6323).
    const ctx = { ...chained, groups: () => chained.currentConfig?.()?.group_by || [] };
    const lead = field.item_fields.filter((f) => LEAD.includes(f.name));
    const rest = field.item_fields.filter((f) => !LEAD.includes(f.name));
    // Na receita numérica, a lista de colunas só traz número: texto não tem diferença nem variação.
    const leadCtx = recipeOf(item.recipe).numeric
      ? { ...ctx, columns: (port) => (ctx.columns(port) || []).filter((c) => NUMERIC.includes(c.type)) }
      : ctx;
    const box = formulaBox(() => setItem(['recipe'], 'custom'));
    const onChange = (path, value) => {
      if (path.length === 1 && REDRAW.has(path[0])) {
        const now = { ...current()[i], [path[0]]: value };
        const next = { ...now, ...recipePatch(now, path[0]) };
        update(current().map((it, j) => (j === i ? next : it)));
        return;
      }
      setItem(path, value);
      if (path.length !== 1) return;
      // Texto digitado (o nome da coluna): só as chaves que a receita muda, sem redesenhar e perder o foco.
      for (const [key, next] of Object.entries(recipePatch(current()[i], path[0]))) setItem([key], next);
      box.refresh(current()[i]);
      if (isGuided(current()[i])) learnType(ctx);
    };
    box.refresh(item);
    if (isGuided(item)) learnType(ctx);
    // Na fórmula livre, a prévia já vem embaixo do editor; na receita, embaixo da fórmula que vai rodar.
    const preview = isGuided(item) && ctx.nodeId ? formulaPreview(ctx) : null;
    return h('div', {}, renderFields(lead, item, onChange, leadCtx), box, preview, renderFields(rest, item, onChange, ctx));
  };
}

export function multirowFormulas(field, value, set, ctx, renderFields) {
  return listField(field, value, set, ctx, renderFields, { body: itemBody(field, renderFields) });
}
