# Plano da spec 060

## A. Soltar uma pasta

- `desktop.py` `_watch_drops`: item com `Path(path).is_dir()` vai para a página por
  `window.evaluate_js("window.prodataDropFolders(<json>)")`, com todas as pastas soltas; o teste de fluxo passa a exigir
  `is_file()` (RF-6005).
- `folder_drop.js` (novo): no `drop` do documento (captura), guarda onde foi solto (vista, ponto do canvas, hora) e
  descobre as pastas pelo `webkitGetAsEntry().isDirectory`; no navegador, avisa (RF-6004). `window.prodataDropFolders`
  usa o último ponto guardado: vista Dados → `newFolderFrom(path)`; Designer → janela com `folderEditor` e, ao salvar,
  a caixa no ponto. O `enableFileDropOnCanvas` tira as pastas da lista de envio.
- `folder_sources.js`: `folderEditor(existing, { initial: { folder, name } })`; `data_view.js` exporta `newFolderFrom`.

## B. O que tem na pasta

- `ingestion/folders.py`: `scan_folder(folder) -> dict` com `total`, `types` (formato, extensão, quantos, padrão
  `*.ext`), `groups` (padrão pelo começo comum dos nomes do mesmo tipo, até o último separador; só grupos com 2+;
  quantos e até 4 nomes), `others` (nome e motivo, até 50) e `others_total`, `subfolders`, `truncated` (2.000 itens).
- `routes/folders.py`: `POST /api/folders/scan {folder}`, com os mesmos erros da prévia (`missing`).
- `folder_sources.js`: bloco **Na pasta** abaixo do campo Arquivos, refeito quando a pasta muda; os chips aplicam o
  padrão; ajuste automático do RF-6012 só quando a prévia volta sem arquivos.

## C. Várias fontes

- `data_panel.js`: estado `picked` (chaves) e `anchor`; Ctrl/Shift+clique e caixa de seleção; barra com Inserir e
  Desmarcar; `dragstart` de uma marcada leva `DND_SOURCES` (lista de chaves).
- `multi_insert.js` (novo): `nodeSpecOf(source)` (tipo, config, rótulo, sem criar) a partir do que hoje fazem
  `addInputNode`, `addFolderNode`, `addQueryNode`, `addApiNode`, `addPdfNode` e a aba do Excel; `openMultiInsert(sources,
  at)` com as formas (desenho no estilo das abas do Excel, `xb-*`), colunas pela prévia de arquivos e pastas, e
  `insertMany(specs, shape, at, key)` num `mutate` só (caixas, Unions em corrente, Join com `keys`, etapa).
- `canvas.js` `onDrop`: `DND_SOURCES` abre a pergunta no ponto.

## D. Conferência

- `tests/test_folder_scan.py`, `tests/test_desktop_open.py` (pasta solta), conferência de tela `varios_de_uma_vez` no
  `conferir_tela_097.py`, prints no `novas_097.py`.
