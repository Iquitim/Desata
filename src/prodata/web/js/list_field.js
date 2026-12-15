// A lista de itens do Configurar (fórmulas, agregações, chaves…), com subir, descer, remover e adicionar.
//
// Lista encadeada (`field.chain`, spec 063): na Formula e na Multi-Row, cada fórmula enxerga as colunas criadas
// pelas de cima (RF-6301), renomear a coluna nova acompanha nas de baixo com Desfazer (RF-6303), remover avisa quem
// fica com erro (RF-6303) e os itens podem ser arrastados (RF-6304).

import { button, h } from './dom.js';
import { chainFor, renameBelow, targetOf, typeFor, usersOf } from './formula_chain.js';
import { icon } from './icons.js';
import { listItem, listToolbar, withUi } from './list_items.js';
import { confirmDialog, toast } from './ui.js';

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const WORDS = { fórmula: 'fórmulas', operação: 'operações' };
const numbers = (list, word) => (list.length === 1 ? `a ${word} ${list[0]}` : `as ${WORDS[word]} ${list.slice(0, -1).join(', ')} e ${list.at(-1)}`);

/** O `ctx` de um item da lista encadeada: sempre lido da configuração atual, que muda a cada tecla. */
function chainContext(ctx, current, i, update) {
  const typeOf = typeFor(ctx.nodeId);
  const chain = (port) => chainFor(current(), i, ctx.columns?.(port) || [], typeOf);
  return {
    ...ctx,
    columns: (port) => chain(port).columns,
    later: () => chain().later,
    item: () => current()[i],
    index: i,
    selfColumn: () => {
      const it = current()[i];
      return it?.target === 'existing' ? null : targetOf(it) || null;
    },
    renamed: (from, to) => {
      const now = current();
      const { items, count } = renameBelow(now, i, from, to);
      if (!count) return;
      const undo = now.map((it, j) => (j === i ? { ...it, column: from } : it));
      update(items);
      toast(`${plural(count, 'referência trocada', 'referências trocadas')} para [${to}]`, {
        detail: 'As fórmulas de baixo acompanharam o nome novo.',
        timeout: 9000,
        actions: [{ label: 'Desfazer', icon: 'undo', onClick: () => update(undo) }],
      });
    },
  };
}

/** Como os itens se encadeiam. A Formula e a Multi-Row usam esta regra; a DateTime traz a dela (spec 069). */
const FORMULAS = {
  word: 'fórmula',
  title: targetOf,
  summary: null,
  users: usersOf,
  made: targetOf,
  context: chainContext,
};

/** Arrastar pela alça (RF-6304): o cartão só fica arrastável enquanto a alça está apertada. */
function dragHandle(card, index, move) {
  const handle = h('span', { class: 'li-drag', title: 'Arraste para mudar a ordem', 'aria-hidden': 'true' }, icon('grip', 12));
  handle.addEventListener('pointerdown', () => { card.draggable = true; });
  card.addEventListener('dragstart', (e) => {
    e.dataTransfer.setData('text/x-pd-item', String(index));
    e.dataTransfer.effectAllowed = 'move';
    card.classList.add('li-dragging');
  });
  card.addEventListener('dragend', () => { card.draggable = false; card.classList.remove('li-dragging'); });
  card.addEventListener('dragover', (e) => {
    if (!e.dataTransfer.types.includes('text/x-pd-item')) return;
    e.preventDefault();
    card.classList.add('li-drop');
  });
  card.addEventListener('dragleave', () => card.classList.remove('li-drop'));
  card.addEventListener('drop', (e) => {
    card.classList.remove('li-drop');
    const from = Number(e.dataTransfer.getData('text/x-pd-item'));
    if (Number.isInteger(from) && from !== index) { e.preventDefault(); move(from, index); }
  });
  card.querySelector('.list-item-head')?.prepend(handle);
}

/** Remover um item cuja coluna é usada mais abaixo: a confirmação diz quem fica com erro. */
async function removeChecked(link, ctx, items, i, remove) {
  const users = link.users(items, i, ctx);
  if (users.length) {
    const ok = await confirmDialog({
      title: `Remover esta ${link.word}?`,
      message: `A coluna [${link.made(items[i])}] é usada n${numbers(users, link.word)}, que ${users.length === 1 ? 'vai' : 'vão'} ficar com erro.`,
      confirm: 'Remover', danger: true,
    });
    if (!ok) return;
  }
  remove();
}

/**
 * `hooks.body(i, item, ctx, setItem, current, update)`: o corpo do item, no lugar dos campos em fila (a Multi-Row
 * usa para os cartões das receitas e a fórmula que vai rodar). `hooks.chain`: a regra de encadear, quando não é a das
 * fórmulas; `hooks.collapseOnAdd`: adicionar recolhe os que já estavam.
 */
export function listField(field, value, set, ctx, renderFields, hooks = {}) {
  const items = Array.isArray(value) ? value : [];
  const link = hooks.chain || FORMULAS;
  const update = (next) => set(next);
  const current = () => {
    const live = ctx.currentConfig?.()?.[field.name];
    return Array.isArray(live) ? live : items;
  };
  const move = (from, to) => {
    const n = [...current()];
    n.splice(to, 0, n.splice(from, 1)[0]);
    update(n);
  };
  const wrap = h('div', { class: 'list-field' }, listToolbar(items, (patch) => update(items.map((it) => withUi(it, patch)))));
  items.forEach((item, i) => {
    const local = field.chain ? link.context(ctx, current, i, update) : ctx;
    const setItem = (path, v) => set(v, [i, ...path]);
    const body = hooks.body ? hooks.body(i, item, local, setItem, current, update) : renderFields(field.item_fields, item, setItem, local);
    const remove = () => update(current().filter((_, j) => j !== i));
    const card = listItem({
      index: i, item, fields: field.item_fields, body,
      // Na lista encadeada, o cabeçalho diz a coluna que a fórmula cria ou altera (é por ela que as de baixo a usam).
      title: field.chain ? link.title(item) || null : null,
      summary: link.summary?.(item),
      setUi: (patch) => update(items.map((it, j) => (j === i ? withUi(it, patch) : it))),
      actions: [
        button({ icon: 'arrow-up', title: 'Mover para cima', size: 'sm', variant: 'ghost', disabled: i === 0,
          onClick: () => move(i, i - 1) }),
        button({ icon: 'arrow-down', title: 'Mover para baixo', size: 'sm', variant: 'ghost', disabled: i === items.length - 1,
          onClick: () => move(i, i + 1) }),
        button({ icon: 'trash', title: 'Remover', size: 'sm', variant: 'ghost',
          onClick: () => (field.chain ? removeChecked(link, ctx, current(), i, remove) : remove()) }),
      ],
    });
    if (field.chain && items.length > 1) dragHandle(card, i, move);
    wrap.append(card);
  });
  wrap.append(button({ icon: 'plus', label: hooks.addLabel || 'Adicionar', size: 'sm',
    onClick: () => update([...(hooks.collapseOnAdd ? items.map((it) => withUi(it, { collapsed: true })) : items), structuredClone(field.item_default)]) }));
  return wrap;
}
