# Plano da spec 056 (0.9.7)

## Motor

**Abas do arquivo** (`ingestion/sheets.py`, novo):

- `sheet_summary(path, opts) -> list[SheetInfo]`: `{name, rows, columns, empty, hidden}` por aba, com `fastexcel`
  (`sheet_names`, `visible`, `total_height`, largura do cabeçalho). Guardado em memória pela assinatura do arquivo
  (tamanho e data), para não reabrir o Excel a cada listagem.
- `SheetChoices` (`<dados>/datasets_abas.json`): `{fonte: {"chosen": [abas], "decided": bool}}`. Nomes de aba
  validados (até 31 caracteres, sem `[]:*?/\`, as regras do Excel); a fonte precisa existir no `DatasetStore`.

**Rotas** (`api/routes/datasets.py`):

| Rota | O que faz |
|---|---|
| `GET /api/datasets` | cada Excel ganha `sheets` (nomes, na ordem do arquivo), `chosen` e `decided` |
| `GET /api/datasets/{name}/sheets` | `SheetInfo` de cada aba, mais as primeiras linhas de cada uma para a prévia |
| `PUT /api/datasets/{name}/sheets` | grava `chosen` (recusa aba que não existe; recusa tirar aba usada, com a lista) |

**Input Data** (`nodes/io.py`, `ingestion/readers.py`):

- `ReadOptions.sheets: list[str]` (Abas empilhadas) e `sheet_column: str = "aba"`, visíveis só para Excel.
- Leitura: com `sheets`, lê cada aba com as mesmas opções e junta com `pl.concat(how="diagonal_relaxed")`, depois de
  pôr a coluna da aba; colunas com tipos diferentes ficam com o tipo comum (o mesmo do Union); as notas dizem o que diferia.
- Aba que não existe: `InvalidInputError` com o nome e as abas do arquivo (RF-5641), antes de ler.
- `_source_annotation`: "arquivo · aba X" ou "arquivo · 3 abas empilhadas".
- `UsageIndex`: o leitor de um Excel guarda a aba (ou as abas) que lê, para "onde é usada" por aba.

## Tela

- `web/js/excel_sheets.js` (novo): janela **Quais abas usar** (RF-5602..5606) e janela **Como trazer as abas**
  (RF-5622, RF-5633), com o esquema e a prévia.
- `datasets.js`: depois de `uploadFiles` e do vínculo, para cada Excel com várias abas e `decided = false`, abre a
  janela, em sequência (RF-5604).
- `data_sources.js`: cada aba escolhida vira um item `kind: 'sheet'` filho do arquivo (`parent`, `sheet`), com
  `dragValue` próprio; a busca casa pelo nome da aba.
- `data_panel.js` e a lista da vista Dados: itens filhos recuados; o detalhe da aba (`data_detail.js`) usa a prévia
  com `sheet`.
- `canvas.js` (`onDrop`): tipo de arraste novo `application/x-prodata-sheet` (`{dataset, sheet}`); arrastar o arquivo
  com várias abas abre a janela de RF-5622.
- `canvas_nodes.js`: menu da caixa com **Trocar a aba** (RF-5624).
- Configurar (`fields.js`, widget `sheet`): escolhidas primeiro, deixadas de fora num grupo; widget novo
  `sheets` (lista com ordem) para as abas empilhadas.

## Conferências

- `tests/test_excel_sheets.py`: resumo das abas (vazia, oculta), escolhas guardadas e validadas, empilhar por nome
  (colunas faltando, tipos diferentes, coluna `aba`), equivalência com o Union por nome, aba que sumiu, uso por aba.
- `scripts/conferir_tela_097.py`: `abas_excel` (janela ao subir, lista na vista Dados e no painel, arrastar aba,
  arrastar arquivo com as três opções, trocar aba pelo menu, aba que sumiu) e prints nos dois temas.
