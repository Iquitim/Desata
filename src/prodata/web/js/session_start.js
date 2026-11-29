// Começo da sessão (specs 055 e 057): a recuperação do que ficou sem salvar, o fluxo pedido pelo Windows (dois cliques
// no arquivo, ou arrastado para o executável) e o aviso da versão portátil, que registra o arquivo da marca.

import { api } from './api.js';
import { initRecovery } from './recovery.js';
import { initRecoveryDialog, openRecoveryDialog } from './recovery_dialog.js';
import { store } from './store.js';
import { confirmDialog, toast, toastError } from './ui.js';

const association = { portable: false, registeredHere: false, ext: '' };

/** Itens do menu Arquivo da versão portátil (RF-5720): Desfazer a associação, só quando esta cópia é a registrada. */
export function associationItems() {
  if (!association.portable || !association.registeredHere) return [];
  return [{
    label: 'Desfazer a associação', icon: 'x',
    title: `Os arquivos ${association.ext} deixam de abrir com esta cópia e voltam ao ícone comum`,
    onSelect: async () => {
      const ok = await confirmDialog({
        title: 'Desfazer a associação?',
        message: `Os arquivos ${association.ext} deixam de abrir com esta cópia por dois cliques e voltam ao ícone comum. Na próxima vez que você abrir o programa, ele registra de novo; para não registrar, use a versão instalada.`,
        confirm: 'Desfazer',
      });
      if (!ok) return;
      try {
        await api.undoAssociation();
        association.registeredHere = false;
        toast('Associação desfeita', { kind: 'success' });
      } catch (err) {
        toastError(err, 'Não foi possível desfazer a associação');
      }
    },
  }];
}

/** Fluxo vindo do Windows (spec 057): abre numa aba nova; o `openFile` do main.js já faz a abertura protegida. */
function watchWindowsOpen(openFile) {
  window.prodataOpenPath = (path) => openFile(path); // chamado pelo desktop (janela já aberta, RF-5713)
  // Arrastar um arquivo de fluxo para a janela: no desktop, quem sabe o caminho é o programa (RF-5716).
  const isFlow = (name) => (store.catalog.flow_extensions || []).some((ext) => name.toLowerCase().endsWith(ext));
  document.addEventListener('dragover', (e) => { if (e.dataTransfer?.types.includes('Files')) e.preventDefault(); });
  document.addEventListener('drop', (e) => {
    const files = [...(e.dataTransfer?.files || [])];
    if (!files.length || !files.every((f) => isFlow(f.name))) return;
    e.preventDefault();
    if (!window.pywebview) toast('Para abrir um fluxo, use Arquivo → Abrir arquivo…', { detail: 'No navegador, o arquivo arrastado não diz onde está.' });
  });
}

async function noticePortable() {
  try {
    const got = await api.association();
    Object.assign(association, { portable: got.portable, registeredHere: got.registered_here, ext: got.ext });
    if (got.notice) {
      toast(`Os arquivos ${got.ext} agora abrem com esta cópia`, {
        kind: 'success', timeout: 9000,
        detail: 'Dois cliques num fluxo abrem o programa, e os arquivos ganham o ícone da marca. Se você mudar a pasta de lugar, a próxima abertura ajusta sozinha.',
      });
    }
  } catch {
    /* fora do desktop a rota responde igual; sem resposta, nada a avisar */
  }
}

/** Chamado pelo main.js depois de restaurar as abas. `open` abre um fluxo; `openFile(path)` abre um arquivo. */
export async function startSession({ open, openFile }) {
  initRecoveryDialog(open);
  await openRecoveryDialog({ startup: true }); // spec 055: o que ficou sem salvar na sessão anterior
  initRecovery();
  watchWindowsOpen(openFile);
  const asked = new URLSearchParams(location.search).get('abrir'); // dois cliques com o programa fechado (RF-5712)
  if (asked) {
    history.replaceState(null, '', location.pathname);
    await openFile(asked);
  }
  noticePortable();
}
