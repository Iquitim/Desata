// Restaurar o exemplo de PDF (spec 074): a fonte do exemplo da Receita volta à extração de fábrica, com a de antes
// guardada em Extrações salvas. Só existe na fonte do exemplo (o servidor manda `exemplo` com a de fábrica).

import { api } from './api.js';
import { button, h } from './dom.js';
import { icon } from './icons.js';
import { refreshPdfSources } from './pdf_sources.js';
import { confirmDialog, toast, toastError } from './ui.js';

/** Texto estável de um objeto, com as chaves em ordem (para comparar a extração com a de fábrica). */
const stable = (v) => (Array.isArray(v) ? `[${v.map(stable).join(',')}]`
  : v && typeof v === 'object' ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${stable(v[k])}`).join(',')}}`
    : JSON.stringify(v ?? null));

/** O que difere da extração de fábrica agora (na tela, a cada mudança). Null: não é a fonte do exemplo. */
export function exampleDiff(E) {
  const factory = E.exemplo?.fabrica;
  if (!factory) return null;
  const mine = { campos: E.recipe.campos, tabelas: E.recipe.tabelas };
  const keep = new Set([...factory.campos, ...factory.tabelas].map((x) => x.nome));
  return {
    same: stable(mine) === stable(factory),
    leaving: [...E.recipe.campos, ...E.recipe.tabelas].map((x) => x.nome).filter((n) => !keep.has(n)),
  };
}

async function restore(E, source, reload) {
  const diff = exampleDiff(E);
  if (!diff || diff.same) return;
  const what = diff.leaving.length
    ? `Saem ${diff.leaving.map((n) => `“${n}”`).join(', ')}, e o que mudou nos campos e na tabela do exemplo volta ao original.`
    : 'O que mudou nos campos e na tabela do exemplo volta ao original.';
  const ok = await confirmDialog({
    title: 'Restaurar o exemplo?',
    message: `${what} Nada se perde: a extração de agora fica em Extrações salvas como “${E.recipe.nome} (revisão ${E.revision}, antes de restaurar)” e volta por Trocar por outra extração.`,
    confirm: 'Restaurar exemplo',
  });
  if (!ok) return;
  try {
    const out = await api.restorePdfExample(source.id);
    toast('Exemplo restaurado', { kind: 'success', detail: out.copia ? `A extração de antes está em Extrações salvas: “${out.copia}”.` : '' });
    await refreshPdfSources();
    reload();
  } catch (err) { toastError(err, 'Não foi possível restaurar o exemplo'); }
}

/** Item do menu Extração (RF-7401). */
export function restoreMenuItem(E, source, reload) {
  const diff = exampleDiff(E);
  if (!diff) return null;
  return { label: 'Restaurar o exemplo', icon: 'refresh', disabled: diff.same, title: diff.same ? 'Já está como veio com o programa' : 'Volta à extração que vem com o programa',
    onSelect: () => restore(E, source, reload) };
}

/** Aviso no topo dos cartões quando a extração do exemplo foi mudada (RF-7402). */
export function exampleNotice(E, source, reload) {
  const diff = exampleDiff(E);
  if (!diff || diff.same) return null;
  return h('div', { class: 'pe-example', role: 'note' },
    icon('info', 14),
    h('span', {}, h('b', {}, 'Esta é a extração do exemplo, com mudanças suas. '),
      diff.leaving.length ? `Você incluiu ${diff.leaving.map((n) => `“${n}”`).join(', ')}.` : 'Os campos ou a tabela de fábrica foram alterados.'),
    button({ label: 'Restaurar exemplo', icon: 'refresh', size: 'sm', onClick: () => restore(E, source, reload) }));
}
