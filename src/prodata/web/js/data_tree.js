// Spec 066, RF-6611..6613: as pastas da vista Dados como árvore (até 3 níveis). Só contas sobre a lista de pastas
// que vem do servidor ({ id, name, color, parent }): sem tela, para os testes no Node.

export const MAX_DEPTH = 3;

const parentOf = (folder) => folder?.parent || '';

/** As pastas que estão direto dentro de `parent` ('' é a raiz), na ordem da lista. */
export const childrenOf = (folders, parent = '') => folders.filter((f) => parentOf(f) === parent);

/** Da raiz até a pasta: [Financeiro, Fechamento, 2026]. Uma mãe que sumiu termina o caminho. */
export function pathOf(folders, id) {
  const byId = new Map(folders.map((f) => [f.id, f]));
  const out = [];
  const seen = new Set();
  for (let cur = byId.get(id); cur && !seen.has(cur.id); cur = byId.get(parentOf(cur))) {
    seen.add(cur.id);
    out.unshift(cur);
  }
  return out;
}

/** "Financeiro › Fechamento › 2026". */
export const pathText = (folders, id) => pathOf(folders, id).map((f) => f.name).join(' › ');

/** 1 para uma pasta na raiz. */
export const depthOf = (folders, id) => pathOf(folders, id).length;

/** A pasta e todas as de dentro, em qualquer nível. */
export function subtreeIds(folders, id) {
  const out = [];
  const todo = [id];
  while (todo.length) {
    const cur = todo.pop();
    if (out.includes(cur)) continue;
    out.push(cur);
    todo.push(...childrenOf(folders, cur).map((f) => f.id));
  }
  return out;
}

/** Quantos níveis a pasta ocupa com as subpastas (1 sem subpastas). */
export function heightOf(folders, id) {
  const kids = childrenOf(folders, id);
  return 1 + (kids.length ? Math.max(...kids.map((k) => heightOf(folders, k.id))) : 0);
}

/** As fontes da pasta e das subpastas. */
export function sourcesIn(folders, sources, id) {
  const ids = new Set(subtreeIds(folders, id));
  return sources.filter((s) => ids.has(s.info?.folder || ''));
}

/** Para onde a pasta pode ir: a raiz ('') e as pastas fora dela que não passam de 3 níveis com ela dentro. */
export function moveTargets(folders, id) {
  const inside = new Set(subtreeIds(folders, id));
  const height = heightOf(folders, id);
  return ['', ...folders.map((f) => f.id).filter((t) => !inside.has(t) && depthOf(folders, t) + height <= MAX_DEPTH)];
}

/** Uma subpasta nova cabe aqui? */
export const canHaveChild = (folders, id) => depthOf(folders, id) < MAX_DEPTH;

/** A árvore em ordem de leitura: [{ folder, level }], a mãe antes das filhas. */
export function flatTree(folders) {
  const out = [];
  const walk = (parent, level) => {
    for (const f of childrenOf(folders, parent)) {
      out.push({ folder: f, level });
      if (level < MAX_DEPTH + 1) walk(f.id, level + 1);
    }
  };
  const known = new Set(folders.map((f) => f.id));
  walk('', 1);
  // Mãe que sumiu: a pasta aparece na raiz, em vez de sumir da tela.
  for (const f of folders) if (parentOf(f) && !known.has(parentOf(f)) && !out.some((o) => o.folder.id === f.id)) {
    out.push({ folder: f, level: 1 });
    walk(f.id, 2);
  }
  return out;
}
