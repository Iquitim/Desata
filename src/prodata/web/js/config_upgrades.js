// Configurações de caixas num formato antigo, lidas no formato de hoje (espelho de domain/config_upgrades.py).
// Vale para o que entra no fluxo sem passar pelo servidor: caixa criada com configuração, colada da área de
// transferência (que sobrevive ao reinício e pode ser de uma versão anterior) e inserida por receita.

// Spec 063, RF-6315: a Multi-Row de uma fórmula só (até a 0.9.8) guardava a fórmula solta na caixa.
export const MULTIROW_ITEM_KEYS = ['recipe', 'base', 'distance', 'window', 'target', 'column', 'existing', 'type', 'expression'];

/** `{recipe, column, …, order_by}` → `{formulas: [{recipe, column, …}], order_by}`; o resto fica igual. */
export function multirowFormulas(config) {
  if (!config || 'formulas' in config || !MULTIROW_ITEM_KEYS.some((k) => k in config)) return config;
  const item = Object.fromEntries(MULTIROW_ITEM_KEYS.filter((k) => k in config).map((k) => [k, config[k]]));
  const rest = Object.fromEntries(Object.entries(config).filter(([k]) => !MULTIROW_ITEM_KEYS.includes(k)));
  return { ...rest, formulas: [item] };
}

const UPGRADES = { 'prep.multirow': multirowFormulas };

/** A configuração no formato de hoje. Com `defaults`, cada fórmula convertida ganha os campos que faltam do item padrão. */
export function upgradeConfig(type, config, defaults = null) {
  const upgrade = UPGRADES[type];
  const out = upgrade ? upgrade(config) : config;
  if (out === config || !defaults?.formulas?.length) return out;
  const base = defaults.formulas[0];
  return { ...out, formulas: out.formulas.map((f) => ({ ...JSON.parse(JSON.stringify(base)), ...f })) };
}

/** A caixa com a configuração no formato de hoje (para o que é colado ou inserido de uma vez). */
export const upgradeNode = (n, tools = {}) => ({ ...n, config: upgradeConfig(n.type, n.config || {}, tools[n.type]?.default_config) });
