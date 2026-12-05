// Arquivo de fluxo arrastado para a janela (spec 057): a extensão de uma marca, ou um .json que é fluxo (RF-5752).
// Um .json também pode ser dado (Input Data): é fluxo quando é um objeto com as listas `nodes` e `edges`, a mesma
// regra do `looks_like_flow_json` do desktop (services/workflows.py), que abre o fluxo numa aba.

import { store } from './store.js';

const FLOW_JSON_MAX_BYTES = 64 * 1024 * 1024; // igual ao FLOW_JSON_MAX_BYTES do desktop: dado grande não é lido

/** Termina com a extensão de fluxo de uma marca do pacote ou com a antiga `.prodata.json`. */
export const isFlowName = (name) => (store.catalog?.flow_extensions || []).some((ext) => name.toLowerCase().endsWith(ext));

/** O texto de um .json é um fluxo? */
export function isFlowJsonText(text) {
  try {
    const data = JSON.parse(text.replace(/^\uFEFF/, ''));
    return Boolean(data) && typeof data === 'object' && !Array.isArray(data) && Array.isArray(data.nodes) && Array.isArray(data.edges);
  } catch {
    return false;
  }
}

/** Separa os arquivos soltos: os fluxos (abrem numa aba) e os dados (viram Input Data). `jsonFlows` conta os .json. */
export async function splitFlowFiles(files) {
  const marks = await Promise.all(files.map(async (file) => {
    if (isFlowName(file.name)) return 'name';
    if (!file.name.toLowerCase().endsWith('.json') || file.size > FLOW_JSON_MAX_BYTES) return '';
    try { return isFlowJsonText(await file.text()) ? 'json' : ''; } catch { return ''; }
  }));
  return {
    flows: files.filter((_, i) => marks[i]),
    data: files.filter((_, i) => !marks[i]),
    jsonFlows: marks.filter((m) => m === 'json').length,
  };
}

// Pasta solta (spec 060): o navegador entrega a pasta como um "arquivo" vazio; ela nunca vira envio.
/** Índices (entre os arquivos soltos) que são pastas. Lido na hora do drop: depois o navegador esvazia a lista. */
export function droppedFolderIndexes(dataTransfer) {
  const items = [...(dataTransfer?.items || [])].filter((i) => i.kind === 'file');
  const out = new Set();
  items.forEach((item, i) => { if (item.webkitGetAsEntry?.()?.isDirectory) out.add(i); });
  return out;
}

/** Os arquivos soltos sem as pastas: uma pasta nunca vira um envio vazio (RF-6004). */
export function droppedFiles(dataTransfer) {
  const folders = droppedFolderIndexes(dataTransfer);
  return [...(dataTransfer?.files || [])].filter((_, i) => !folders.has(i));
}
