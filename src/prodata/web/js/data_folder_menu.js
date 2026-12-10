// Os menus da lista da vista Dados (spec 034, spec 061 e spec 066): o da pasta (Ver só esta pasta, Nova subpasta,
// renomear, mover para outra pasta ou de posição, excluir contando todos os níveis), o da série (Empilhar todos no
// fluxo, Marcar todos, Separar) e o arrastar de uma pasta para dentro de outra.

import { removeSourcesDialog } from './data_remove.js';
import { canHaveChild, childrenOf, flatTree, moveTargets, sourcesIn, subtreeIds } from './data_tree.js';
import { allSources } from './data_sources.js';
import { colorOf, deleteFolder, folderDialog, folderPath, folders, moveFolder } from './organization.js';
import { confirmDialog, showMenu, toast } from './ui.js';

export const DND_FOLDER = 'application/x-prodata-folder';

const siblingsOf = (folder) => childrenOf(folders(), folder.parent || '');

/** Leva a pasta para dentro de `parent` ('' é o primeiro nível), no fim das irmãs de lá. */
export function moveInto(id, parent) {
  if (!moveTargets(folders(), id).includes(parent)) {
    toast('Não cabe aí: as pastas vão até 3 níveis, e uma pasta não entra nela mesma', { kind: 'warn' });
    return null;
  }
  return moveFolder(id, childrenOf(folders(), parent).filter((f) => f.id !== id).length, parent);
}

function moveToItems(folder) {
  const targets = new Set(moveTargets(folders(), folder.id));
  const here = folder.parent || '';
  return [
    { label: 'Primeiro nível (sem pasta mãe)', icon: 'folder-closed', disabled: here === '', onSelect: () => moveInto(folder.id, '') },
    'separator',
    ...flatTree(folders()).filter(({ folder: f }) => targets.has(f.id)).map(({ folder: f, level }) => ({
      label: f.name, icon: 'folder-closed', color: colorOf(f), indent: level - 1, disabled: f.id === here, title: folderPath(f.id),
      onSelect: () => moveInto(folder.id, f.id),
    })),
  ];
}

/** Excluir a pasta (RF-6101, RF-6611): conta as fontes de todos os níveis; vazia e sem subpastas sai sem perguntar. */
export async function removeFolder(folder, refresh) {
  const all = folders();
  const inside = sourcesIn(all, allSources(), folder.id);
  const subfolders = subtreeIds(all, folder.id).length - 1;
  if (!inside.length) {
    if (subfolders && !(await confirmDialog({
      title: `Excluir a pasta ${folder.name}?`, danger: true, confirm: 'Excluir',
      message: `${subfolders === 1 ? 'A subpasta sai' : `As ${subfolders} subpastas saem`} junto. Nenhuma fonte está dentro delas.`,
    }))) return;
    await deleteFolder(folder.id);
    return;
  }
  await removeSourcesDialog(inside, { folder, subfolders, deleteFolder: () => deleteFolder(folder.id), refresh });
}

/** O menu da pasta. `ctx`: setScope(id), refresh(). */
export function folderMenu(folder, x, y, ctx) {
  const list = folders();
  const sibs = siblingsOf(folder);
  const index = sibs.findIndex((f) => f.id === folder.id);
  const deep = !canHaveChild(list, folder.id);
  showMenu(x, y, [
    { label: 'Ver só esta pasta', icon: 'eye', onSelect: () => ctx.setScope(folder.id) },
    { label: 'Nova subpasta…', icon: 'plus', disabled: deep, title: deep ? 'As pastas vão até 3 níveis' : null,
      onSelect: () => folderDialog(null, { parent: folder.id }) },
    { label: 'Renomear ou mudar a cor', icon: 'edit', onSelect: () => folderDialog(folder, { count: sourcesIn(list, allSources(), folder.id).length }) },
    { label: 'Mover para', icon: 'folder-closed', value: folder.parent ? 'outra pasta' : '', submenu: () => moveToItems(folder) },
    { label: 'Mover para cima', icon: 'arrow-up', disabled: index <= 0, onSelect: () => moveFolder(folder.id, index - 1) },
    { label: 'Mover para baixo', icon: 'arrow-down', disabled: index === sibs.length - 1, onSelect: () => moveFolder(folder.id, index + 1) },
    'separator',
    { label: 'Excluir pasta', icon: 'trash', danger: true, onSelect: () => removeFolder(folder, ctx.refresh) },
  ]);
}

/** O título da pasta pode ser arrastado para dentro de outra pasta (RF-6611). */
export function folderDrag(el, folder) {
  el.draggable = true;
  el.addEventListener('dragstart', (e) => {
    if (e.target !== el && !e.target.closest?.('.org-folder-title, .dl-group')) return;
    e.dataTransfer.setData(DND_FOLDER, folder.id);
    e.dataTransfer.effectAllowed = 'move';
    e.stopPropagation();
  });
}

/** O menu da série (RF-6623). `ctx`: stack(sources), pick(keys), separate(id). */
export function seriesMenu(node, x, y, ctx) {
  const sources = node.series.items.map((it) => it.source);
  showMenu(x, y, [
    { heading: `${node.series.template} · ${sources.length} arquivos` },
    { label: 'Empilhar todos no fluxo', icon: 'append', title: 'Um Union com os arquivos, na ordem da série', onSelect: () => ctx.stack(sources) },
    { label: 'Marcar todos', icon: 'check', onSelect: () => ctx.pick(sources.map((s) => s.key)) },
    'separator',
    { label: 'Separar esta série', icon: 'split', title: 'Os arquivos voltam a aparecer um por um', onSelect: () => ctx.separate(node.series.id) },
  ]);
}
