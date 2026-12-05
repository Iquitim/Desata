// Soltar uma pasta na janela (spec 060, RF-6001..6005). Só o programa de desktop sabe onde a pasta está: ele chama
// `window.prodataDropFolders(caminhos)` logo depois do drop. A página guarda onde foi solto (vista e ponto do canvas)
// e, no navegador, explica por que a pasta não entra.

import { addNode, updateContainer, wrapInContainer } from './actions.js';
import { toWorld, viewportCenter } from './canvas_state.js';
import { newFolderFrom } from './data_view.js';
import { folderEditor } from './folder_sources.js';
import { droppedFolderIndexes } from './flow_files.js';
import { FOLDER_PREFIX, oneStep, sourceLabel, store } from './store.js';
import { openDialog, toast } from './ui.js';

const RECENT_MS = 8000; // o desktop responde em milissegundos; depois disso, vale a vista atual
const last = { view: null, x: 0, y: 0, onCanvas: false, at: 0 };

const baseName = (path) => String(path || '').split(/[\\/]/).filter(Boolean).pop() || 'Pasta';

/** Onde a caixa nasce: no ponto solto, se foi no canvas há pouco; senão, no centro. */
function dropPoint() {
  if (last.onCanvas && Date.now() - last.at < RECENT_MS) return toWorld(last.x, last.y);
  return viewportCenter();
}

function placeFolder(saved, at) {
  oneStep(() => addNode('io.input_data', at.x - 94, at.y - 28, { dataset: `${FOLDER_PREFIX}${saved.id}`, __label: saved.name }));
}

function placeFiles(names, folder, at) {
  if (!names.length) return;
  oneStep(() => {
    const ids = names.map((name, i) => addNode('io.input_data', at.x - 94, at.y - 28 + i * 110, { dataset: name, __label: sourceLabel(name) })?.id).filter(Boolean);
    if (ids.length > 1) {
      const stage = wrapInContainer(ids, { heightOf: () => 56 });
      if (stage) updateContainer(stage.id, { title: baseName(folder) });
    }
  });
}

/** Designer (RF-6002): o cadastro numa janela; ao cadastrar, a caixa (ou uma por arquivo) no ponto solto. */
function openInDesigner(folder) {
  const at = dropPoint();
  const host = {};
  const editor = folderEditor(null, {
    initial: { folder },
    onSaved: (saved) => { host.close?.(); placeFolder(saved, at); },
    onLinked: (names) => { host.close?.(); placeFiles(names, folder, at); },
  }, host);
  const { close } = openDialog({ title: editor.title, size: 'xl', body: editor.body, actions: editor.actions });
  host.close = close;
}

/** Chamado pelo desktop com os caminhos das pastas soltas. */
export function receiveFolders(paths) {
  const [first, ...rest] = (paths || []).filter(Boolean);
  if (!first) return;
  if (rest.length) {
    toast('Uma pasta por vez', { kind: 'info', detail: `Abri ${baseName(first)}. ${rest.length === 1 ? 'A outra ficou' : `As outras ${rest.length} ficaram`} de fora: solte depois.` });
  }
  const view = Date.now() - last.at < RECENT_MS && last.view ? last.view : store.view;
  if (view === 'designer') { openInDesigner(first); return; }
  if (view !== 'data') document.querySelector('#viewSwitch .segment[data-view=data]')?.click();
  newFolderFrom(first);
}

export function initFolderDrop() {
  document.addEventListener('drop', (e) => {
    Object.assign(last, { view: store.view, x: e.clientX, y: e.clientY, onCanvas: Boolean(e.target?.closest?.('#canvas')), at: Date.now() });
    const folders = droppedFolderIndexes(e.dataTransfer);
    if (!folders.size) return;
    e.preventDefault(); // o navegador abriria a listagem da pasta
    if (!window.pywebview) {
      toast('Soltar uma pasta funciona no programa instalado ou portátil', {
        kind: 'info', timeout: 9000,
        detail: 'Aqui, use Dados → Adicionar → Pasta de arquivos e cole o caminho.',
      });
    }
  }, true);
  window.prodataDropFolders = (paths) => receiveFolders(paths);
}
