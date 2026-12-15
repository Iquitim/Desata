// A lista de operações da DateTime no Configurar (spec 069): em ordem, cada uma com o seu cartão e os seus campos.

import { columnsAfter, renameSteps, stepReads, stepUsers } from './datetime_columns.js';
import { recipeOfDatetime, stepTargets } from './datetime_recipes.js';
import { listField } from './list_field.js';
import { toast } from './ui.js';

const LEAD = ['recipe'];
/** Só quem conta dias úteis ou expediente usa os feriados: fora disso o campo só confunde. */
const usesHolidays = (s) => s.recipe === 'business' || (s.recipe === 'diff' && s.business_days) || (s.recipe === 'shift' && s.shift_unit === 'business_days');
const summaryOf = (step) => {
  const reads = stepReads(step);
  return reads.length ? `${reads.join(' e ')} → ${stepTargets(step).join(', ')}` : 'escolha a coluna';
};

/** A regra de encadear das operações, no lugar da regra das fórmulas (list_field.js). */
const CHAIN = {
  word: 'operação',
  title: (step) => recipeOfDatetime(step.recipe).name,
  summary: summaryOf,
  users: (steps, i, ctx) => stepUsers(steps, i, ctx.columns?.('in') || []),
  made: (step) => stepTargets(step).join('], ['),
  context(ctx, current, i, update) {
    const info = [].concat(ctx.datetimeInfo || [])[i];
    return {
      ...ctx,
      columns: (port) => columnsAfter(current(), ctx.columns?.(port) || [], i),
      datetimeInfo: info?.receita === (current()[i]?.recipe || 'convert') ? info : null,
      index: i,
      // Sair do campo do nome: quem usa a coluna embaixo acompanha. Vazio vale o nome sugerido.
      renamed: (from, to) => {
        const now = current();
        const named = (target) => stepTargets({ ...now[i], target })[0];
        const { items, count } = renameSteps(now, i, named(from), named(to));
        if (!count) return;
        const undo = now.map((it, j) => (j === i ? { ...it, target: from } : it));
        update(items);
        toast(`${count} ${count === 1 ? 'referência trocada' : 'referências trocadas'} para [${named(to)}]`, {
          detail: 'As operações de baixo acompanharam o nome novo.', timeout: 9000,
          actions: [{ label: 'Desfazer', icon: 'undo', onClick: () => update(undo) }],
        });
      },
    };
  },
};

/** A lista de operações: os cartões, os campos do cartão escolhido e o nome da coluna nova. */
export function datetimeSteps(field, value, set, ctx, renderFields) {
  const body = (i, item, local, setItem) => {
    const lead = field.item_fields.filter((f) => LEAD.includes(f.name));
    const rest = field.item_fields.filter((f) => !LEAD.includes(f.name) && (f.name !== 'place' || usesHolidays(item)));
    const root = renderFields(lead, item, setItem, local);
    root.append(...renderFields(rest, item, setItem, local).childNodes);
    return root;
  };
  return listField(field, value, set, ctx, renderFields, { body, chain: CHAIN, addLabel: 'Adicionar operação', collapseOnAdd: true });
}
