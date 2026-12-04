# Plano da spec 057 (0.9.7)

## Marca (RF-5701..5705)

- `brand.py`: `FileType` (`extensao`, `descricao`), `Brand.arquivo: FileType | None` com validação (padrão, lista
  de reservadas) e `Brand.flow_ext` (com o padrão do nome curto). `flow_extensions()`: as extensões de todas as
  marcas do pacote e `.prodata.json`, na ordem (a da marca ativa primeiro).
- `marcas/desata`, a pasta da marca PRO.DATA, `marcas/neutra`: `[arquivo]` no `marca.toml`; `icone-arquivo.png` opcional.
- `services/workflows.py`: `SUFFIX` vira a extensão da marca ativa para gravar; abrir aceita `flow_extensions()`;
  as rotas de abrir e salvar arquivo (`api/routes/files.py`) validam pela lista (constituição IV atualizada antes).
- Tela: `save_flow.js`, `desktop.js` e os diálogos nativos (`desktop.py`: `save_file`, `open_file`) recebem as
  extensões do catálogo (`store.catalog.flow_extensions`).

## Instalador e ícone do arquivo (RF-5711)

- `packaging/make_icon.py`: `arquivo.ico` (16 a 256 px) do `icone-arquivo.png` ou desenhado: folha com dobra, o
  ícone da marca no centro, cores da paleta clara.
- `packaging/installer.iss`: `ChangesAssociations=yes`; `[Registry]` em `HKCU\Software\Classes`:
  `.{ext}` → ProgID `{ShortName}.Fluxo`; ProgID com a descrição, `DefaultIcon` = `{app}\arquivo.ico`,
  `shell\open\command` = `"{app}\{ShortName}.exe" "%1"`; `Flags: uninsdeletekey`. `build.py` passa `/DFileExt`,
  `/DFileDesc`.

## Portátil (RF-5717..5720)

- `desktop_assoc.py` (novo): `is_portable()` (sem `unins*.exe` ao lado do executável), `current_handler(ext)` (lê
  `HKCU\Software\Classes\<ProgID>\shell\open\command` e o `HKLM` da instalada com `winreg`), `register(ext,
  progid, desc, icon, exe)` e `unregister`; `SHChangeNotify(SHCNE_ASSOCCHANGED)` por `ctypes`. Só no Windows.
- `desktop.main()`: na portátil, registra se não há instalada válida e o registro atual não é desta cópia; grava
  `<dados>/associacao.json` para o aviso de primeira vez. O build copia `arquivo.ico` para a pasta do app.
- Menu Arquivo: **Desfazer a associação** só aparece com registro desta cópia (`GET /api/desktop/associacao`).

## Uma janela só (RF-5712..5716)

- `desktop.py`: `main()` lê o caminho de `sys.argv`. Antes de abrir uma janela, procura a que já está aberta:
  `<dados>/janela.json` (porta, PID, segredo aleatório de 32 bytes, gravado pela janela aberta com permissão só do
  usuário). Se ela responde em `/api/health`, manda `POST /api/desktop/abrir` com o segredo no cabeçalho e sai.
- `api/routes/desktop.py` (novo): `POST /api/desktop/abrir` confere o segredo (comparação em tempo constante) e chama
  o gancho da janela (`window.evaluate_js("prodataOpenPath(...)")`) e traz a janela para a frente.
- Sem janela aberta: o caminho vai na URL inicial (`?abrir=`, só lido uma vez, validado pela lista de extensões).
- `main.js` está no limite de linhas: `window.prodataOpenPath` mora em `web/js/open_path.js`, que chama o `openFile`
  existente (abertura protegida incluída) e trata o arrastar do Explorer (`dragover`/`drop` com arquivos de fluxo).

## Identificador (RF-5721, RF-5722)

- `inspector.js`: tira `· ${n.id}`; o `title` do nome leva o identificador. Menu da caixa (`canvas.js`): **Copiar o
  identificador** (`navigator.clipboard`).

## Prévia e título (RF-5731..5734)

- `ingestion/header_guess.py` (novo): `guess_header(path, opts) -> HeaderGuess | None` lendo as primeiras 30 linhas sem
  cabeçalho; regra de RF-5732; devolve a linha, o texto do título e o `skip_rows` sugerido.
- `inspect_file` devolve `header_guess`; a prévia (`datasets.js`) mostra a faixa com **Usar**; o Configurar
  (`inspector.js`) e o detalhe da fonte (`data_detail.js`) mostram a mesma faixa quando há colunas `__UNNAMED__`.
  **Dispensar** guardado por fonte e aba no `localStorage`.
- `datasets.js`: depois de `askSheetsAfterUpload` com um arquivo só, `openPreview(name, { sheet: primeira escolhida })`;
  guias das abas fora da escolha esmaecidas.

## Conferências

- `tests/test_brand_file.py` (extensões, reservadas, padrão, lista para abrir), `tests/test_flow_files.py` (gravar e
  abrir com cada extensão, `.prodata.json` antigo), `tests/test_desktop_open.py` (segredo, recusa sem ele, caminho
  validado), `tests/test_header_guess.py` (título, observação, tabela sem título não sugere nada, por aba).
- `scripts/conferir_tela_097.py`: `arquivo_fluxo` (salvar com a extensão, abrir pelo `?abrir=`, sem `n_…` na tela,
  copiar o identificador), `titulo_planilha` (faixa, Usar, por aba, prévia depois de escolher as abas).
- `scripts/conferir_exe.py`: no executável instalado, o registro da extensão e os dois cliques.
