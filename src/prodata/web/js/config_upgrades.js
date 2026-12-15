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

// Spec 069, RF-6904: a DateTime de uma operação só (até a 1.0.0) guardava o cartão solto na caixa.
export const DATETIME_STEP_KEYS = ['recipe', 'column', 'text_format', 'result_type', 'parts', 'start', 'end_now', 'end', 'unit', 'business_days',
  'direction', 'amount', 'amount_text', 'amount_column', 'shift_unit', 'period', 'round_mode', 'date_column', 'time_column', 'empty_time', 'bands',
  'schedule', 'place', 'target'];

/** `{recipe, column, …}` → `{steps: [{recipe, column, …}]}`; o resto fica igual. */
export function datetimeSteps(config) {
  if (!config || 'steps' in config || !DATETIME_STEP_KEYS.some((k) => k in config)) return config;
  const item = Object.fromEntries(DATETIME_STEP_KEYS.filter((k) => k in config).map((k) => [k, config[k]]));
  const rest = Object.fromEntries(Object.entries(config).filter(([k]) => !DATETIME_STEP_KEYS.includes(k)));
  return { ...rest, steps: [item] };
}

const UPGRADES = { 'prep.multirow': multirowFormulas, 'prep.datetime': datetimeSteps };
const LISTS = { 'prep.multirow': 'formulas', 'prep.datetime': 'steps' }; // onde fica a lista de itens no formato de hoje

/** A configuração no formato de hoje. Com `defaults`, cada item convertido ganha os campos que faltam do item padrão. */
export function upgradeConfig(type, config, defaults = null) {
  const upgrade = UPGRADES[type];
  const out = upgrade ? upgrade(config) : config;
  const list = LISTS[type];
  if (out === config || !defaults?.[list]?.length) return out;
  const base = defaults[list][0];
  return { ...out, [list]: out[list].map((f) => ({ ...JSON.parse(JSON.stringify(base)), ...f })) };
}

/** A caixa com a configuração no formato de hoje (para o que é colado ou inserido de uma vez). */
export const upgradeNode = (n, tools = {}) => ({ ...n, config: upgradeConfig(n.type, n.config || {}, tools[n.type]?.default_config) });
