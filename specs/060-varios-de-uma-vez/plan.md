# Plano da spec 060

## A. Soltar uma pasta

- `desktop.py` `_watch_drops`: item com `Path(path).is_dir()` vai para a página por
  `window.evaluate_js("window.prodataDropFolders(<json>)")`, com todas as pastas soltas; abrir como fluxo passa a
  exigir `is_file()` (RF-6005).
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

## C/D/E. Ponto de várias entradas

O executor continua com uma porta por fio: o ponto único é só da tela. A ferramenta declara as portas `in1`…`inN` com
`Port(group="in")`; o fio guarda a porta numerada (`in3`), e a ordem é o número. Assim o cache, a impressão digital, o
grande volume, a caixa isolada, a consulta no banco, a mesclagem do espaço em equipe e os fluxos antigos (`in1`, `in2`)
seguem sem mudança.

- `nodes/base.py`: `Port.group: str | None`; `ctx.group_inputs("in")` (e o equivalente preguiçoso) devolve as
  entradas ligadas na ordem. O catálogo da API leva `group` para a tela.
- `nodes/transform.py`: Union com `in1..in32` (`group="in"`, só a `in1` obrigatória); eager, `lazy_rows` e `sql_for`
  sobre todas as do grupo; `source_column` com "número" ou "nome da caixa" (`source_values`).
- `store.js` `visibleInputs`: as portas de um grupo viram uma só na tela (id do grupo); `groupPorts(n, group)`.
- `actions.js` `connect`: alvo num grupo → a primeira porta livre do grupo, sem substituir; mesma saída repetida
  recusada; `disconnect`/apagar fio renumera (`compactGroup`). `reorderGroup(nodeId, group, order)` para a lista.
- `canvas.js`/`canvas_edges.js`/`canvas_snap.js`: todos os fios do grupo terminam no mesmo ponto, com o selo `#k`
  perto do ponto; o encaixe aceita o grupo mesmo ocupado.
- `group_inputs.js` (novo): o bloco **Entradas** no inspetor (lista, ↑ ↓, arrastar, desligar, linhas de cada uma).
- `nodes/join_multi.py` (novo, `transform.join_multi`): `MultiJoinConfig` (`keys: list[MultiKey(columns: list[str])]`,
  `keep: all|base|any`, `prefixes: list[str]`, `fields`, `order`, `allow_multiply`), execução eager (joins em sequência
  a partir da #1 com chave coalescida), `lazy_of` e `sql_for`; aviso de multiplicação por entrada reaproveitando
  `multiplication`; `extra.multi_join` com casaram/de fora por entrada.
- `explainers_multi.js` (novo): explicação do Union com N entradas e do Multiple Join; manual, paleta de comandos,
  `manual_targets.js`, ícone.
- Formulário da chave: widget `multi_keys` (grade entrada × parte da chave) em `forms` + JS.

## C. Várias fontes

- `data_panel.js`: estado `picked` (chaves) e `anchor`; Ctrl/Shift+clique e caixa de seleção; barra com Inserir e
  Desmarcar; `dragstart` de uma marcada leva `DND_SOURCES` (lista de chaves).
- `multi_insert.js` (novo): `nodeSpecOf(source)` (tipo, config, rótulo, sem criar) a partir do que hoje fazem
  `addInputNode`, `addFolderNode`, `addQueryNode`, `addApiNode`, `addPdfNode` e a aba do Excel; `openMultiInsert(sources,
  at)` com as formas (desenho no estilo das abas do Excel, `xb-*`), colunas pela prévia de arquivos e pastas, e
  `insertMany(specs, shape, at, opts)` num `mutate` só (caixas; um Union com todos; Join ou Multiple Join com a chave).
- `canvas.js` `onDrop`: `DND_SOURCES` abre a pergunta no ponto.

## F. Conferência

- `tests/test_folder_scan.py`, `tests/test_desktop_open.py` (pasta solta), `tests/test_union_many.py`,
  `tests/test_join_multi.py` (inclui a equivalência com Joins em corrente nos três modos de execução), testes JS de
  fios no grupo; conferência de tela `varios_de_uma_vez` no `conferir_tela_097.py`, prints no `novas_097.py`.
