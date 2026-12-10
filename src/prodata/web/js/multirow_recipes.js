// Receitas da Multi-Row Formula (spec 026): a pessoa escolhe o que quer fazer e a fórmula sai pronta.
// A fórmula continua sendo a única regra que o motor executa; a receita só a escreve.

/** [c] + [Row-1:c] + … + [Row-(k-1):c] */
const windowTerms = (c, k) => [`[${c}]`, ...Array.from({ length: k - 1 }, (_, i) => `[Row-${i + 1}:${c}]`)].join(' + ');

/** "1 linha antes", "2 linhas depois" (spec 063: as receitas que comparam olham para cima ou para baixo). */
const away = (k, below) => `${k === 1 ? 'uma linha' : `${k} linhas`} ${below ? 'depois' : 'antes'}`;

const NUMBER = (v) => (v === null || v === undefined || v === '' || Number.isNaN(Number(v)) ? null : Number(v));

export const RECIPES = [
  {
    id: 'fill', icon: 'arrow-down', name: 'Preencher para baixo', hint: 'O vazio recebe o valor de cima',
    target: 'existing', suffix: 'preenchido', offset: -1, fixedDistance: true,
    formula: (c, k, t) => `IF IsNull([${c}]) THEN [Row-1:${t}] ELSE [${c}] ENDIF`,
    calc: ({ value, before }) => (value === null || value === undefined ? before : value),
    explain: (c) => `Quando [${c}] está vazio, a linha repete o valor de cima, mesmo em vários vazios seguidos.`,
  },
  {
    id: 'diff', icon: 'trending-up', name: 'Diferença', hint: 'Esta linha menos a anterior', numeric: true,
    target: 'new', suffix: 'diferenca', offset: -1,
    formula: (c, k) => `[${c}] - [Row-${k}:${c}]`,
    calc: ({ value, neighbor }) => (NUMBER(value) === null || NUMBER(neighbor) === null ? null : NUMBER(value) - NUMBER(neighbor)),
    explain: (c, k, below) => `Cada linha mostra [${c}] menos o valor de ${away(k, below)}.`,
  },
  {
    id: 'pct', icon: 'gauge', name: 'Variação %', hint: 'Quanto mudou sobre a anterior', numeric: true,
    target: 'new', suffix: 'variacao_pct', offset: -1,
    formula: (c, k) => `IF IsNull([Row-${k}:${c}]) OR [Row-${k}:${c}] = 0 THEN Null ELSE ([${c}] - [Row-${k}:${c}]) / [Row-${k}:${c}] * 100 ENDIF`,
    calc: ({ value, neighbor }) => (NUMBER(value) === null || !NUMBER(neighbor) ? null : ((NUMBER(value) - NUMBER(neighbor)) / NUMBER(neighbor)) * 100),
    explain: (c, k, below) => `Cada linha mostra, em %, quanto [${c}] mudou em relação a ${away(k, below)}.`,
  },
  {
    id: 'prev', icon: 'arrow-up', name: 'Valor anterior', hint: 'Traz o valor da linha de cima',
    target: 'new', suffix: 'anterior', offset: -1,
    formula: (c, k) => `[Row-${k}:${c}]`,
    calc: ({ neighbor }) => neighbor ?? null,
    explain: (c, k, below) => `Uma coluna nova com [${c}] de ${away(k, below)}, para comparar lado a lado.`,
  },
  {
    id: 'next', icon: 'arrow-down', name: 'Próximo valor', hint: 'Traz o valor da linha de baixo',
    target: 'new', suffix: 'seguinte', offset: 1,
    formula: (c, k) => `[Row+${k}:${c}]`,
    calc: ({ neighbor }) => neighbor ?? null,
    explain: (c, k) => `Uma coluna nova com [${c}] de ${away(k, true)}.`,
  },
  {
    id: 'changed', icon: 'refresh', name: 'Mudou?', hint: 'Marca quando o valor muda',
    target: 'new', suffix: 'mudou', offset: -1,
    formula: (c, k) => `IF IsNull([Row-${k}:${c}]) THEN 'Início' ELSEIF [${c}] == [Row-${k}:${c}] THEN 'Igual' ELSE 'Mudou' ENDIF`,
    calc: ({ value, neighbor, hasNeighbor }) => (!hasNeighbor || neighbor === null || neighbor === undefined ? 'Início' : value === neighbor ? 'Igual' : 'Mudou'),
    explain: (c, k, below) => `Cada linha diz se [${c}] mudou em relação a ${away(k, below)}.`,
  },
  // Janelas (spec 044): a linha atual e as N-1 anteriores; vazio enquanto a janela não está completa.
  {
    id: 'mavg', icon: 'trending-up', name: 'Média móvel', hint: 'Média desta linha e das anteriores', numeric: true,
    target: 'new', suffix: 'media_movel', offset: -1, window: true,
    formula: (c, k) => `IF IsNull([Row-${k - 1}:${c}]) THEN Null ELSE (${windowTerms(c, k)}) / ${k} ENDIF`,
    calc: ({ win, k }) => (win.length < k || win.some((v) => NUMBER(v) === null) ? null : win.reduce((a, v) => a + NUMBER(v), 0) / k),
    explain: (c, k) => `Cada linha mostra a média de [${c}] nela e nas ${k - 1} anteriores. As primeiras ${k - 1} ficam vazias: ainda não há ${k} linhas.`,
  },
  {
    id: 'msum', icon: 'sigma', name: 'Soma móvel', hint: 'Soma desta linha e das anteriores', numeric: true,
    target: 'new', suffix: 'soma_movel', offset: -1, window: true,
    formula: (c, k) => `IF IsNull([Row-${k - 1}:${c}]) THEN Null ELSE ${windowTerms(c, k)} ENDIF`,
    calc: ({ win, k }) => (win.length < k || win.some((v) => NUMBER(v) === null) ? null : win.reduce((a, v) => a + NUMBER(v), 0)),
    explain: (c, k) => `Cada linha mostra a soma de [${c}] nela e nas ${k - 1} anteriores. As primeiras ${k - 1} ficam vazias: ainda não há ${k} linhas.`,
  },
  { id: 'custom', icon: 'function', name: 'Escrever a minha', hint: 'Fórmula livre, com ajuda para olhar outras linhas' },
];

export const recipeOf = (id) => RECIPES.find((r) => r.id === id) || RECIPES.at(-1);
export const isGuided = (cfg) => recipeOf(cfg.recipe).id !== 'custom';
export const distanceOf = (cfg) => Math.min(100, Math.max(1, Math.round(Number(cfg.distance) || 1)));
export const windowOf = (cfg) => Math.min(24, Math.max(2, Math.round(Number(cfg.window) || 3)));
export const targetOf = (cfg) => (cfg.target === 'existing' ? cfg.existing : cfg.column) || '';
// Spec 063, RF-6324: diferença, variação, valor anterior e mudou também olham para baixo.
export const DIRECTED = new Set(['diff', 'pct', 'prev', 'changed']);
export const lookingDown = (cfg) => DIRECTED.has(recipeOf(cfg.recipe).id) && cfg.direction === 'below';

const AUTO_NAME = new RegExp(`^(nova_coluna|.*_(${RECIPES.filter((r) => r.suffix).map((r) => r.suffix).join('|')}))?$`);

/** Fórmula da receita para a configuração de agora; vazia até escolher a coluna. */
function formulaFor(cfg) {
  const recipe = recipeOf(cfg.recipe);
  if (recipe.id === 'custom' || !cfg.base) return '';
  const text = recipe.formula(cfg.base, recipe.window ? windowOf(cfg) : distanceOf(cfg), targetOf(cfg) || cfg.base);
  return lookingDown(cfg) ? text.replaceAll('[Row-', '[Row+') : text;
}

/**
 * O que muda numa fórmula da Multi-Row quando um campo da receita muda. Nome digitado pela pessoa nunca é trocado.
 * A média e a soma móvel usam sempre vazio na linha que falta: o motor cuida disso (spec 063).
 */
export function recipePatch(cfg, field) {
  const recipe = recipeOf(cfg.recipe);
  if (recipe.id === 'custom') return {};
  const next = { ...cfg };
  if (field === 'recipe') next.target = recipe.target;
  if (field === 'recipe' || field === 'base') {
    if (next.target === 'existing' && next.base && (field === 'base' || !next.existing)) next.existing = next.base;
    if (next.target === 'new' && next.base && AUTO_NAME.test(next.column || '')) next.column = `${next.base}_${recipe.suffix}`;
  }
  if (field === 'target' && next.target === 'new' && next.base && AUTO_NAME.test(next.column || '')) next.column = `${next.base}_${recipe.suffix}`;
  if (field === 'target' && next.target === 'existing' && !next.existing) next.existing = next.base;
  next.expression = formulaFor(next);
  return Object.fromEntries(Object.entries(next).filter(([k, v]) => v !== cfg[k]));
}

/** O que a Multi-Row fez, em números, para o verso (spec 063, RF-6325): as fórmulas com linhas sem a vizinha. */
export function multirowFacts(info) {
  if (!Array.isArray(info)) return [];
  return info.filter((f) => f.sem_vizinha > 0).map((f) => ({
    text: `${f.coluna}: ${Number(f.sem_vizinha).toLocaleString('pt-BR')} ${f.sem_vizinha === 1 ? 'linha sem a vizinha' : 'linhas sem a vizinha'}`,
    tone: 'muted',
  }));
}
