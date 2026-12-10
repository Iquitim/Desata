# Plano da spec 063

## O que a leitura do código de 2026-12-10 achou, além do que a spec já lista

- **`nodes/prep.py` tem 768 linhas.** A Multi-Row com várias fórmulas não cabe ali sem passar das 800. A caixa vai
  para um módulo próprio, `nodes/prep_multirow.py`, e o SQL dela para `nodes/prep_multirow_sql.py`.
- **`web/js/fields.js` tem 782 linhas.** A lista de itens (`list`) sai para um módulo próprio, `list_field.js`, junto
  com o encadeamento das colunas. `fields.js` só registra o widget.
- **O editor de cada fórmula** recebe `ctx.columns(port)`, que é a lista da entrada (`upstreamColumns`). A lista é
  genérica (`renderFields` de cada item com o mesmo `ctx`): é ali que entra o encadeamento.
- **O campo de texto grava a cada tecla** (`oninput`). Renomear a cada tecla trocaria `[margem]` por `[m]`, `[ma]`…
  e poderia capturar uma coluna de verdade com o nome do meio. O renomear olha o nome **ao sair do campo**.
- **A validação** (`/api/formula/validate`) não devolve o tipo do resultado. O tipo da coluna criada em cima vem
  daí (ou do Tipo escolhido, quando não é Automático).
- **As caixas de baixo** veem as colunas da última execução (`anchors`). Depois de mudar a Formula, a caixa fica
  pendente, e a de baixo vê o esquema antigo.
- **O inspetor da Multi-Row** é montado à mão: os 4 primeiros campos (receita, coluna, distância, janela) vão em
  cima, depois "A fórmula que vai rodar", o esquema e o resto. `recipePatch` age na configuração da caixa inteira.
- **O esquema da Multi-Row** (`explainers.multirowExplain`) calcula a receita em JS sobre a amostra da entrada.
- **O motor da Multi-Row** já aceita qualquer distância até 100; a validação (`for_validation`) troca `[Row-2:x]` por
  `[x]` e não confere a distância: `[Row-0:x]` passa na tela e quebra ao executar.
- **O SQL da Multi-Row** numera as linhas com `row_number() OVER ()` sobre o bloco anterior e ordena por
  `ordem, __linha`. A consulta recursiva (a própria coluna em `[Row-1:…]`) já sai com `WITH RECURSIVE` dentro do
  bloco, e o T-SQL e o Spark SQL já recebem isso convertido e não conferido.
- **"Linha que não existe vale"** é escondido nas receitas de janela (média e soma móvel), que fixam "vazio". Com
  várias fórmulas, o campo fica na caixa: uma fórmula de janela fixa "vazio" para a caixa toda, com a dica.

## A. Motor

- **`engine/formula.py`:**
  - `evaluate_columns` confere, antes de rodar, se alguma fórmula cita uma coluna que só uma fórmula de baixo cria,
    e dá o erro do RF-6302: "[margem] só existe a partir da fórmula 4: suba esta fórmula ou mude a ordem";
  - `validate` passa a devolver `type`: a família do resultado (Int64, Float64, String, Boolean, Date, Datetime,
    Time, Duration), pelo `describe` que já existe.
- **`engine/multirow.py`:**
  - `for_validation` confere a distância (0 ou acima de 100 é erro em português, RF-6323);
  - `evaluate_many(df, items, group_by, missing)` aplica as fórmulas em ordem. Cada uma é o `evaluate` de hoje
    sobre a tabela já com as de cima, e o erro do RF-6302 vale também aqui;
  - devolve também, por fórmula, quantas linhas ficaram sem a vizinha (RF-6325): a linha em que alguma referência
    caiu fora do grupo.
- **`nodes/prep_multirow.py` (novo):**
  - `MultiRowItem`: receita, coluna base, **direção** (acima ou abaixo, RF-6324: diferença, variação, anterior e
    mudou), distância, janela, resultado em, coluna nova, coluna a alterar, tipo e expressão;
  - `MultiRowConfig`: `formulas: list[MultiRowItem]`, `order_by`, `group_by` e `missing`;
  - um `model_validator(mode="before")` lê o fluxo antigo (receita, coluna, expressão… soltos na caixa) como uma
    lista de uma fórmula (RF-6315). O arquivo gravado depois já sai no formato novo;
  - a caixa devolve `extra.multirow` com o que fez, para o verso;
  - o `annotate` lista as colunas, como na Formula.

## B. SQL

- **`nodes/prep_multirow_sql.py` (novo):**
  - a etapa 0 numera as linhas uma vez (`__pd_ordem`, pela ordenação da caixa e pela ordem de chegada);
  - cada fórmula vira uma subconsulta sobre a anterior, com `lag`/`lead` sobre `PARTITION BY grupo ORDER BY
    __pd_ordem`. O agrupamento usa os valores do momento, como o motor;
  - a fórmula que cita a própria coluna em `[Row-1:…]` segue com a consulta recursiva de hoje, agora sobre
    `__pd_ordem`;
  - o resultado final tira as colunas auxiliares e ordena por `__pd_ordem` (RF-6316);
  - o erro do RF-6302 também sai aqui e no SQL da Formula;
  - testes de equivalência no DuckDB com várias fórmulas, encadeadas, com grupos e com −2/+3.

## C. API

- **`/api/formula/validate`** devolve também o tipo (`type`).
- **`/api/formula/preview` (novo, RF-6305):**
  - recebe o fluxo, a caixa, o tipo dela (Formula ou Multi-Row), a configuração e até qual fórmula calcular;
  - lê a amostra que chegou na caixa (o resultado guardado da caixa de cima, como o `results`), roda as fórmulas até
    a pedida e devolve até 5 linhas, só com as colunas citadas e o resultado;
  - sem execução de cima, responde `{ "ready": false }` e a tela diz "Execute a caixa de cima para ver a prévia";
  - o erro da fórmula volta em português, como na validação.

## D. Tela da Formula (RF-6301..6306)

- **`list_field.js` (novo, sai do `fields.js`).** A lista recebe `chain` (marcado no campo `formulas` da Formula e da
  Multi-Row, `ui(chain=True)`). Com `chain`, cada item recebe um `ctx` próprio:
  - `columns()`: as da entrada mais as criadas pelos itens de cima, cada uma com `origin: "fórmula 2"` e o tipo
    (Tipo escolhido, ou o da última validação, ou texto);
  - `later()`: as colunas criadas pelos itens de baixo, com o número da fórmula, para o erro do RF-6302;
  - "Coluna a alterar" já usa `ctx.columns`, e passa a oferecer as criadas em cima.
- **`formula_chain.js` (novo):**
  - `createdBy(items)`, `refsOf(expression)` e `renameRefs(expression, old, new)` (troca `[old]` e `[Row±k:old]`,
    fora dos textos entre aspas);
  - o cache dos tipos validados por caixa e item.
- **Validação (`formulaValidator`)**: antes de ir ao servidor, uma coluna citada que só existe mais abaixo dá o erro
  do RF-6302. O tipo devolvido entra no cache e redesenha as fórmulas de baixo.
- **Autocompletar e assistente (`formula_editor.js`, `formula_large.js`)**: a coluna criada em cima aparece com a
  marca "criada na fórmula 2".
- **Renomear (RF-6303)**: o nome da coluna nova é um campo `new_column`: ao sair dele com outro nome, as fórmulas de
  baixo que citavam o nome antigo são trocadas e um aviso diz "2 referências trocadas", com **Desfazer** (`toast`
  com ação, que volta os itens como estavam).
- **Remover (RF-6303)**: se a coluna da fórmula é citada mais abaixo, a confirmação lista as fórmulas que ficam com
  erro, antes de remover.
- **Reordenar (RF-6304)**: além de subir e descer, o cartão do item ganha uma alça de arrastar (`list_items.js`).
  Mudar a ordem redesenha a lista, e cada item revalida.
- **Esquema previsto (RF-6306)**: `upstreamColumns` (store.js), quando a caixa de cima é Formula ou Multi-Row e
  está pendente ou sem execução, usa as colunas da entrada dela mais as criadas, com o tipo do cache. A conta fica em
  `formula_chain.js`.

## E. Prévia por fórmula (RF-6305)

- Embaixo do editor de cada fórmula, uma mini tabela de até 5 linhas: as colunas citadas e o resultado, com o efeito
  das fórmulas de cima. Atualiza com atraso curto ao mudar qualquer fórmula da caixa (a de cima muda a de baixo).
- Na Multi-Row, as linhas já saem na ordem da caixa, e a prévia mostra o grupo quando há agrupamento.

## F. Multi-Row com várias fórmulas (RF-6311..6315, RF-6324, RF-6325)

- **`multirow_list.js` (novo)**: o widget da lista de fórmulas da Multi-Row. Cada item é um cartão recolhível (o
  mesmo `listItem`) com os cartões das receitas, a coluna, a direção, a distância, a janela, o resultado em, o
  nome, o tipo, "A fórmula que vai rodar" (receita) ou o editor (livre) e a prévia.
- **`multirow_recipes.js`**: `recipePatch(item, field, box)` passa a agir no item. A direção entra na fórmula
  (`[Row+k:c]` para abaixo) e nas frases. "Próximo valor" continua como atalho de "Valor anterior" para baixo.
- **Inspetor**: a Multi-Row deixa de ter os campos de cima soltos. Fica: Fórmulas → Ordenar por → Agrupar por →
  Linha que não existe vale. O "Como funciona" explica a fórmula aberta (a primeira, se nenhuma estiver aberta), com
  o número dela no título.
- **Verso (RF-6325)**: `extra.multirow` vira linhas no verso ("lucro: 3 linhas sem a vizinha"), como a DateTime.
- **Fluxo antigo**: um teste abre um fluxo da 0.9.8 com a Multi-Row de uma fórmula e confere o resultado igual.

## G. Outra linha, sem decorar a sintaxe (RF-6321..6323)

- **`formula_toolbar.js`**: na expressão com `rowRefs`, os botões "Linha anterior" e "Linha seguinte" dão lugar a
  **Outra linha**, que abre um painel (`row_picker.js`, novo):
  - direção (acima/abaixo), distância (campo numérico de 1 a 100, com setas) e coluna;
  - a régua −3…+3 com a linha atual e a escolhida em destaque (acima de 3, a régua mostra "…" e o número);
  - a frase do que vai entrar ("[Row-2:valor], o valor de 2 linhas acima") e **Inserir**.
- **Dica ao passar o mouse** na referência de linha, no editor: "2 linhas acima, no mesmo grupo" (ou "na tabela
  inteira", sem agrupamento).
- **Distância 0 ou acima de 100**: erro em português na validação (servidor) antes de executar.

## H. Conferência e guia

- Testes do motor e do SQL (RF-6331), com prova por mutação em `mutacao.md` (ordem de execução, distância, direção,
  migração do fluxo antigo, contagem do verso).
- Testes JS no Node para `formula_chain.js` (renomear sem tocar textos entre aspas, colunas criadas, previsão do
  esquema) e para as receitas com direção.
- Conferência de tela nas duas marcas (`scripts/conferir_tela_063.py`): autocompletar com a coluna de cima, erro da
  coluna de baixo, renomear com Desfazer, remover com aviso, prévia, a Multi-Row com duas fórmulas e o seletor
  **Outra linha** (RF-6332).
- Guia: as seções da Formula e da Multi-Row, com os prints novos (RF-6333). Os PDFs saem no fechamento da 1.0.0.
