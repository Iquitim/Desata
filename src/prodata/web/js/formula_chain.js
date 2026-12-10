// Spec 063: na Formula e na Multi-Row, cada fórmula enxerga as colunas criadas pelas de cima (RF-6301..6306).
// Só contas sobre a configuração: sem tela, para os testes no Node.

const STRING = /'(?:[^']|'')*'|"(?:[^"]|"")*"/g;
const REF = /\[(Row[+-]\d+:)?([^[\]]+)\]/gi;

/** A coluna que a fórmula grava: a nova ou a que ela altera. */
export const targetOf = (item) => String((item?.target === 'existing' ? item.existing : item?.column) || '').trim();
const filled = (item) => Boolean(targetOf(item) && String(item?.expression || '').trim());

/** Aplica `change` só fora dos textos entre aspas. */
function outsideTexts(text, change) {
  let out = '';
  let last = 0;
  for (const m of String(text || '').matchAll(STRING)) {
    out += change(text.slice(last, m.index)) + m[0];
    last = m.index + m[0].length;
  }
  return out + change(String(text || '').slice(last));
}

/** As colunas citadas, nas referências comuns e nas de linha ([Row-2:x]); constantes ([#x]) ficam fora. */
export function refsOf(expression) {
  const found = [];
  outsideTexts(expression, (part) => {
    for (const m of part.matchAll(REF)) if (!m[2].startsWith('#')) found.push(m[2].trim());
    return part;
  });
  return [...new Set(found)];
}

/** Troca `[de]` e `[Row±k:de]` por `para`, fora dos textos. Devolve o texto e quantas referências trocou. */
export function renameRefs(expression, from, to) {
  let count = 0;
  const text = outsideTexts(expression, (part) => part.replace(REF, (all, row, name) => {
    if (name.trim() !== from) return all;
    count += 1;
    return `[${row || ''}${to}]`;
  }));
  return { text, count };
}

/** O tipo de cada coluna criada: o Tipo escolhido, ou o da última validação, ou texto (`typeOf` decide). */
const defaultType = (item) => (item?.type && item.type !== 'Auto' ? item.type : 'String');

/**
 * As colunas que cada item cria, em ordem: `{ name, at, type }` (`at` conta de 1). Uma coluna que já existe na
 * entrada, ou que um item de cima já criou, não conta de novo. "Coluna a alterar" não cria coluna.
 */
export function createdBy(items, baseNames, typeOf = defaultType) {
  const known = new Set(baseNames);
  const out = [];
  (items || []).forEach((item, i) => {
    const name = targetOf(item);
    if (item?.target === 'existing' || !filled(item) || known.has(name)) return;
    known.add(name);
    out.push({ name, at: i + 1, type: typeOf(item) });
  });
  return out;
}

/** Para o item `index`: as colunas que ele enxerga (entrada + criadas em cima) e as que só os de baixo criam. */
export function chainFor(items, index, base, typeOf = defaultType) {
  const made = createdBy(items, base.map((c) => c.name), typeOf);
  const above = made.filter((c) => c.at <= index).map((c) => ({ name: c.name, type: c.type, origin: `fórmula ${c.at}` }));
  const later = Object.fromEntries(made.filter((c) => c.at > index + 1).map((c) => [c.name, c.at]));
  return { columns: [...base, ...above], later };
}

/** O erro do RF-6302: a fórmula cita uma coluna que só uma fórmula de baixo cria. */
export function laterError(expression, later, available) {
  const names = new Set(available);
  const name = refsOf(expression).find((c) => !names.has(c) && later[c]);
  return name ? `[${name}] só existe a partir da fórmula ${later[name]}: suba esta fórmula ou mude a ordem.` : null;
}

/** As fórmulas abaixo de `index` que citam a coluna dele (ou a alteram): os números delas, de 1. */
export function usersOf(items, index) {
  const name = targetOf(items[index]);
  if (!name) return [];
  return items.flatMap((item, j) => (j > index && (refsOf(item.expression).includes(name) || (item.target === 'existing' && item.existing === name)) ? [j + 1] : []));
}

/** Renomeia a coluna do item `index` nas fórmulas de baixo. Devolve os itens novos e quantas referências trocou. */
export function renameBelow(items, index, from, to) {
  let count = 0;
  const next = items.map((item, j) => {
    if (j <= index || !from || from === to) return item;
    const { text, count: n } = renameRefs(item.expression, from, to);
    const existing = item.target === 'existing' && item.existing === from;
    count += n + (existing ? 1 : 0);
    return n || existing ? { ...item, expression: text, ...(existing ? { existing: to } : {}) } : item;
  });
  return { items: next, count };
}

/** O esquema da saída antes de executar (RF-6306): a entrada, com o tipo novo das alteradas, e as criadas. */
export function predictedColumns(base, items, typeOf = defaultType) {
  const changed = new Map((items || []).filter((it) => it?.target === 'existing' && filled(it)).map((it) => [targetOf(it), typeOf(it)]));
  const kept = base.map((c) => (changed.has(c.name) ? { ...c, type: changed.get(c.name) } : c));
  const made = createdBy(items, base.map((c) => c.name), typeOf).map((c) => ({ name: c.name, type: c.type }));
  return [...kept, ...made];
}

// Tipos achados pela validação (RF-6301): pela caixa, coluna e expressão, que não mudam ao reordenar.
const validated = new Map();
const typeKey = (nodeId, item) => `${nodeId}|${targetOf(item)}|${String(item?.expression || '').trim()}`;

/** Guarda o tipo validado. Devolve true quando ele mudou (as fórmulas de baixo revalidam). */
export function rememberType(nodeId, item, type) {
  if (!nodeId || !type) return false;
  const key = typeKey(nodeId, item);
  const changed = validated.get(key) !== type;
  validated.set(key, type);
  return changed;
}

/** O tipo da coluna que o item cria: o escolhido, o validado ou texto. */
export const typeFor = (nodeId) => (item) => (item?.type && item.type !== 'Auto' ? item.type : validated.get(typeKey(nodeId, item)) || 'String');
