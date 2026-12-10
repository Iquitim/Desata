// Tipos de coluna em português (spec 029, RF-2921 e RF-2962): o mesmo rótulo curto em toda a interface,
// com o nome por extenso na dica. O motor fala Int64, Float64, String, Boolean e Date.

const LABELS = {
  Int64: ['123', 'número inteiro'],
  Float64: ['1,2', 'número decimal'],
  String: ['abc', 'texto'],
  Boolean: ['v/f', 'verdadeiro ou falso'],
  Date: ['data', 'data'],
  Datetime: ['data/hora', 'data e hora'],
  Time: ['hora', 'hora do dia'], // spec 062: antes apareciam como "Time" e "Duration"
  Duration: ['duração', 'duração (quanto tempo levou)'],
};

/** Rótulo curto: 123, 1,2, abc, v/f ou data. Tipo desconhecido aparece como veio. */
export const typeLabel = (type) => LABELS[type]?.[0] || type || '';

/** Nome por extenso, para dicas: "número inteiro", "texto". */
export const typeName = (type) => LABELS[type]?.[1] || type || '';
