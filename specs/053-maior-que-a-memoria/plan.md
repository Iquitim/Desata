# Plano da spec 053 (0.9.7)

## Estimativa (RF-5301..5304)

- `ingestion/estimate.py` (novo): `estimate_file(path, options) -> Estimate(bytes, rows, method, factor)` por
  formato: Parquet (metadados: tamanho descompactado dos grupos de linhas), Arrow (o primeiro lote × as linhas), CSV e
  JSON Lines (amostra dos primeiros 4 MB: bytes na memória ÷ bytes no arquivo, vezes o arquivo), JSON (tamanho do
  arquivo), Excel (spec 056: linhas × tamanho médio da amostra, cada aba), pasta (a soma; o fator do 1º arquivo).
- **Sem custo nos arquivos comuns:** antes da amostra, a estimativa rápida (tamanho do arquivo × o maior fator do
  formato) dispensa a medição quando o arquivo claramente cabe. A amostra só é lida perto do limite.
- **Banco:** o tamanho medido na execução anterior (spec 051) é a estimativa, sem custo. Sem execução anterior,
  `COUNT(*)` com 5 s de limite (`statement_timeout`) no Postgres, vezes a largura de uma amostra de mil linhas. Nos
  outros bancos, sem um limite de tempo seguro, fica "sem estimativa" (e a leitura segue como hoje).
- `MemoryAskError` (spec 049) generalizado: `estimate.memory_question(...)` leva a estimativa, o que cabe, a memória
  do computador, o título e a dica da tela. O CNPJ passa a chamar o mesmo (`catalog/cnpj.py`) com o texto de hoje.
- `nodes/memory_guard.py` (novo): `check_file`, `check_folder` e `check_query` comparam a estimativa com o que cabe
  (`NodeContext.memory_budget`, que o runner preenche com o limite da memória dos resultados menos o que ela já
  usa) e guardam a estimativa no relatório (`extra["estimativa"]`). A resposta Continuar assim mesmo vale para
  aquela execução, como o `memory_ok` de hoje.
- O botão **Usar o modo grande volume** na pergunta (RF-5302) entra na T04, junto com o modo do fluxo: antes dele, o
  botão não teria o que fazer.

## Modo grande volume (RF-5311..5316)

- **Ordem das linhas do Join (decisão do usuário, 2026-12-02):** o J sai sempre na ordem do [L] (`maintain_order`),
  nos dois modos. Antes, sem ordem declarada, o Polars seguia a tabela maior: com a esquerda menor, o J saía na ordem
  da direita, e acrescentar linhas a uma tabela podia virar a ordem (e os valores das caixas que dependem dela, como
  soma acumulada, Pareto, Record ID e primeiro/último). As referências dos testes de compatibilidade mudam junto. O
  Sort também declara a ordem dos empates (a de chegada).
- **Formula e Filter por expressão no grande volume (revisão de 2026-12-03, pela medição):** o próprio código do modo
  memória (`formula.evaluate_columns`, `evaluate_mask`), aplicado lote a lote pelo Polars (`map_batches`). Todas as
  funções da linguagem trabalham valor a valor (até `Sum`, `Average` e `Median` são entre colunas da mesma linha), então
  cada lote dá o mesmo que a tabela inteira. Medido: 120 mi de linhas (~2,7 GB) com subida de 20 MB. O caminho anterior
  (o DuckDB lendo o plano do Polars e devolvendo um plano) não fica em partes quando devolve todas as linhas: o pico
  crescia com a tabela (2,1 GB com 120 mi), e juntar as colunas calculadas ao lado das originais obrigava o Polars a
  guardar o lado mais rápido.
  **Revisão de 2026-12-03 (T08):** o `map_batches` sobre a tabela inteira escondia do Polars as colunas usadas, e a
  leitura trazia todas. O código passa a rodar como expressão sobre uma estrutura só com as colunas que a fórmula
  cita (`pl.struct(citadas).map_batches(..., is_elementwise=True)`): as outras passam direto, ou nem são lidas.
  As alteradas ficam no lugar e as novas vão para o fim, na ordem das fórmulas, como no modo memória.
- Configuração que precisa da tabela inteira (amostra aleatória, Join pela data anterior) diz por quê
  (`NotStreamableError`), para a tela mostrar antes de executar (RF-5314).
- `ToolSpec` ganha `streaming: bool` e as ferramentas compatíveis implementam `lazy(inputs: dict[str, LazyFrame],
  cfg, ctx) -> dict[str, LazyFrame]` ao lado do `run` de hoje (mesma lógica, sem `collect`).
- `engine/plan_lazy.py` (novo): agrupa caixas compatíveis ligadas em sequência num plano; fronteiras: caixa não
  compatível, saída com mais de um consumidor (vira `sink_ipc` no cache e `scan_ipc` em cada ramo), caixa que a tela
  está inspecionando, ponto de cache. Cada plano termina em `sink_ipc` (resultado no cache) ou na gravação do Output.
- Fontes (`ingestion/scan.py`, `nodes/lazy_io.py`): `scan_csv` (com as opções de leitura convertidas), `scan_parquet`,
  `scan_ipc`, `scan_ndjson`; pasta como concatenação dos `scan_*`, com a coluna do arquivo e o aviso das colunas
  diferentes. CSV fora do UTF-8: convertido em partes para um temporário em UTF-8 (o Polars só lê UTF-8 em partes). Os
  zeros à esquerda seguem a regra do modo memória, conferida no arquivo inteiro numa passada em partes.
- **Banco em lotes:** o connectorx entrega o resultado em lotes (`return_type="arrow_stream"`), gravados num Arrow
  temporário que o plano lê em partes; a memória fica no tamanho de um lote. ODBC não lê em lotes: lê como hoje.
- **Excel lido inteiro (revisão de 2026-12-02):** a biblioteca (`fastexcel`/calamine) carrega a aba inteira de qualquer
  jeito, e ler em blocos com `skip_rows`/`n_rows` faria reler o arquivo do começo a cada bloco. Como uma aba do Excel
  tem no máximo ~1 mi de linhas, a aba é lida inteira e as caixas seguintes seguem em partes. O mesmo vale para JSON
  em lista, API, PDF, Jira, o CNPJ (que já lê com o filtro) e a fonte com limite de linhas.
- Os temporários e as conexões do DuckDB vivem em `NodeContext.keep_alive` até o plano terminar; quem roda o plano
  (T03) os fecha.
- `engine/large_mode.py` (o que o plano chamava de `plan_lazy`): cada caixa compatível junta o próprio passo ao plano
  das anteriores; o plano vai para o disco (`sink_ipc`, as saídas de uma caixa juntas com `collect_all`) quando uma
  saída alimenta mais de uma caixa, uma caixa seguinte precisa da tabela inteira, a caixa não tem caixa depois, é um
  ponto de cache ou a última de "Executar até aqui". A caixa no meio do plano não guarda resultado ("parte do mesmo
  plano"). O que foi para o disco entra no cache sem ser lido (`ResultCache.put_written`), com o resumo calculado em
  partes. `large_mode.check(workflow, order)` lista as caixas que vão trabalhar com a tabela inteira, com o motivo
  (RF-5314), para o diálogo; e, antes de carregar a entrada de uma delas, o tamanho é conferido pelo arquivo do disco
  e a execução para antes, se não couber. As caixas dos laços ficam fora do plano.
- **O modo do fluxo (T04, RF-5302, RF-5303, RF-5311):** `Workflow.execution.mode` (`auto`, `memory`, `large`).
  - **Automático:** quando o fluxo ganha a vez de executar, `large_mode.decide` estima as fontes (Input Data de
    arquivo, pasta e banco, fora dos laços e sem limite de linhas) pelo mesmo `io_sources.estimate_input` que a caixa
    usa antes de ler; passando do que cabe, o fluxo inteiro roda no grande volume. A estimativa fica guardada para a
    caixa não estimar de novo (a contagem do banco não roda duas vezes). Sem ninguém olhando, a mesma decisão (RF-5303).
  - O relatório diz o modo usado (`ExecutionReport.run_mode`: modo, o que estava escolhido e o motivo), o aviso de fim
    diz "no modo grande volume" e o Log ganha uma linha com o motivo quando o Automático escolheu o grande volume.
  - **Pergunta de memória:** o terceiro botão, **Usar o modo grande volume**, só aparece quando ele ajuda de verdade
    (`MemoryAskError.large`): fonte que lê em partes (CSV, Parquet, Arrow, JSON Lines, pasta deles, banco que lê em
    lotes) e fluxo fora do grande volume. Excel, JSON em lista e o CNPJ continuam com Parar e Continuar assim mesmo. A
    resposta vale para aquela execução (`ExecuteRequest.modo`), como o Continuar assim mesmo.
  - **Diálogo Execução do fluxo…:** os três modos em cartões com um desenho e uma frase; no Automático e no Grande
    volume, a lista das caixas que precisam da tabela inteira, com o motivo (`POST /api/execute/grande-volume`, pelo
    `large_mode.check`), cada uma levando à caixa no desenho.
  - **Mensagem do limite de memória** (`engine/limits.py`): fora do grande volume, a sugestão volta a dizer "ou use o
    modo grande volume (Execução do fluxo…)"; a mensagem da estimativa sem ninguém olhando também.
- **A tela lendo do disco (T05, RF-5316; revisão de 2026-12-03, pela medição):** a saída é lida lote a lote
  (`engine/table_parts.py`): do disco, o `pyarrow` lê um lote do Arrow por vez (os lotes que a gravação já deixa no
  arquivo), só com as colunas pedidas; da memória, fatias da tabela. As contas da tela juntam os resultados de cada
  lote. A mesma conta vale para as duas origens, então elas dão o mesmo resultado.
  - **Por que não o motor em partes do Polars:** medido pela memória privada do processo, com 1 e 8 mi de linhas, o
    `scan_ipc` num Arrow comprimido descomprime as colunas inteiras (só contar os nulos subia ~350 MB com 8 mi), e as
    agregações do motor em partes crescem com a tabela (contagem por grupos de 267 para 575 MB com poucos valores
    diferentes; a mediana junta a coluna). Lote a lote, contar os nulos fica em ~30 MB nos dois tamanhos.
  - **Resultado:** filtros e busca valem em cada lote; sem ordem, a leitura para quando a página está pronta (o total
    vem dos metadados); com ordem, cada lote entrega os melhores candidatos e fica guardado só o que cabe até o fim da
    página, com os empates na ordem de chegada (a mesma ordem do `sort` com `maintain_order` na memória). Os valores
    distintos de uma coluna juntam as contagens de cada lote.
  - **Perfil:** contagens, vazios, espaços sobrando, mínimo, máximo e soma somados lote a lote; média e desvio pela
    junção de Chan (o mesmo que uma passada só); as faixas do histograma contadas com as bordas do numpy
    (`numpy.histogram` com as mesmas bordas dá as mesmas contagens); a mediana exata por faixas cada vez mais finas
    até sobrar poucos valores perto do meio; valores diferentes e mais comuns por contagens juntadas de tempos em
    tempos (guardam os valores diferentes, nunca a tabela). Os empates dos mais comuns ficam em ordem alfabética.
  - **Grande volume:** o plano também lê o disco lote a lote (`ingestion/arrow_parts.py`, uma fonte do Polars que
    entrega um lote por vez): o ramo que divide, o resultado reaproveitado, a consulta de banco gravada em lotes e a
    fonte Arrow do usuário. Antes, o `scan_ipc` trazia as colunas inteiras.
  - **Dashboard:** os visuais leem do disco só as colunas que usam (`used_columns`: as do visual e as dos filtros); as
    opções de filtro, uma coluna por vez. O visual em si já recebe a tabela que coube na memória (a caixa de BI
    precisa da tabela inteira, RF-5314).
  - **Gravação que espera a leitura:** no Windows, trocar um arquivo que está sendo lido é negado; a gravação atômica
    tenta de novo por até ~2 s (`nodes/atomic.py`).

## Transbordo (RF-5321..5323)

- `engine/spill.py` (T06), chamado em três pontos do runner, só no modo memória:
  - **Antes da caixa** (RF-5321), depois de saber que ela vai executar (não está no cache): a estimativa da saída é,
    no Join exato, as linhas do J pela multiplicação da chave (linhas de cada valor em [L] × em [R]) × a largura das
    duas tabelas, mais [L] e [R]; no Summarize, os grupos × uma linha do resumo; nas demais, o tamanho das entradas.
    Se o que está na memória mais a estimativa passa do limite, `ResultCache.make_room(need, keep, later)` solta
    primeiro o que nenhuma caixa ainda por executar vai ler, depois o usado há mais tempo, até caber. As entradas da
    caixa e ela mesma ficam.
  - **Entre caixas** (RF-5322): a memória do programa (`metrics.process_memory`, a mesma do amostrador da 051) acima
    de 80% do limite faz o cache soltar até usar 60% (`ResultCache.release_to`), na mesma ordem.
  - **No fim** (RF-5323): o resultado cujas caixas seguintes já executaram sai da memória (`release_nodes`); o das
    caixas sem caixa depois fica, porque é o que a pessoa costuma olhar. A tela lê do disco lote a lote (T05).
  - Só sai da memória o que está gravado no disco. O que saiu fica no relatório da caixa
    (`extra["transbordo"]`: o motivo, quanto, de quais caixas e a estimativa), e a caixa que saiu é marcada como "foi
    para o disco" (aviso da 051). O painel de desempenho mostra isso quando chegar a tela dele (telas da 051).

## Progresso (RF-5331..5333)

- **Grande volume (T07):** cada fonte do plano ganha um contador das linhas que passam por ela
  (`map_batches` que só conta, com a projeção empurrada para a leitura; o filtro não é empurrado para baixo do
  contador, senão ele contaria só as linhas que passam no filtro). O total vem dos metadados (Parquet, Arrow) ou da
  estimativa da fonte (CSV, JSON Lines, pasta); no Parquet, a leitura pula grupos de linhas pelo filtro, então ele
  mostra a contagem sem porcentagem (RF-5333). O plano guarda, junto de cada saída, as caixas e os contadores que ela
  carrega (`linhagem`); quando o plano vai para o disco, o andamento passa a ser o desses contadores e
  `plan_nodes` lista as caixas que rodam juntas.
- **Banco em lotes:** a gravação lote a lote informa as linhas sobre a contagem (quando a estimativa contou); sem total,
  só a contagem. `NodeContext.report_progress(feitas, total, unidade)` vale para qualquer caixa.
- `progress()` ganha `andamento` (feitas, total, unidade, fração, segundos que faltam) e `plan_nodes`; a estimativa do
  que falta aparece depois de 10% e de 5 s (RF-5331). O texto da barra de status: "lendo 3,2 mi de 10 mi linhas (32%)
  · faltam ~40 s", ou "lidas 3,2 mi linhas" sem total.
- No modo memória, as fontes são lidas de uma vez pela biblioteca (sem passos intermediários): o andamento fica no
  "Executando…" de sempre.
- **Tela:** barra fina no rodapé do cartão da caixa da vez e das caixas do plano (`canvas_nodes.js`), o selo "parte
  do mesmo plano" nelas durante a execução e, depois, "no plano" nas caixas do meio (que não guardam resultado). O
  painel de desempenho mostra a mesma barra quando chegar a tela dele (telas da 051).

## Aviso das colunas (RF-5341)

- `engine/unused_columns.py` (T08), no fim de uma execução no modo memória: para cada Input Data de arquivo que lê em
  partes (CSV, Parquet, Arrow, JSON Lines ou pasta deles; Excel e banco leem todas as colunas também no grande
  volume) cujo resultado passa de 100 MB, monta o plano do fluxo a partir dela com a tabela vazia de mesmo formato e
  um contador de colunas logo depois (a projeção desce até ele, como desceria até a leitura). As caixas compatíveis
  entram com a versão em partes; a caixa que precisa da tabela inteira, o Output Data e a caixa sem caixa depois
  contam com todas as colunas que chegam a elas; as outras fontes entram com a tabela vazia, sem contador. Nada é
  lido nem gravado.
- O aviso entra na lista da 051 (`PerfWarning`, tipo `colunas`) quando as colunas sem uso somam mais da metade do
  tamanho da fonte (pelo tamanho de cada coluna na memória): "Vendas lê 80 colunas, o fluxo usa 6: no modo grande
  volume só as 6 seriam lidas (economia de ~1,2 GB)", com a sugestão de usar o grande volume ou escolher as colunas
  logo depois de ler.

## Conferências

- `tests/test_estimate.py` (cada formato, erro máximo de 50% nos dados de referência), `tests/test_streaming_equiv.py`
  (cada ferramenta compatível, nos dois modos, mesmo resultado), `tests/test_big_volume.py` (fronteiras do plano,
  ramo que divide, parar antes com a lista, progresso), `tests/test_make_room.py`.
- `scripts/medir_motor.py --modo ambos` (T09): cada modo num processo separado, as tabelas gravadas comparadas (a
  menos do último dígito das somas de decimais em paralelo) e o CA-02 conferido.
- **O que a medição de 10 mi de linhas mostrou (revisão de 2026-12-03, T09), pela memória privada do processo:**
  - o `pl.scan_csv` do Polars 2.1, no Windows, cresce com o arquivo (~870 MB para um CSV de 260 MB, ~1,6 GB para um
    de 800 MB, com ou sem `low_memory`, com qualquer tamanho de pedaço, também pelo `collect_batches`): o CSV do
    grande volume passa a ser lido em blocos de bytes cortados numa quebra de linha fora das aspas, e cada bloco pelo
    mesmo `read_csv` com as mesmas opções do modo memória e o esquema da inferência (`ingestion/csv_parts.py`); a
    conferência dos zeros à esquerda no arquivo inteiro também vai bloco a bloco;
  - o `read_csv` com limite de linhas carrega o arquivo inteiro: a amostra da estimativa passa a ser lida de um
    temporário com os mesmos bytes (+640 MB virou o custo de iniciar as threads);
  - gravar o plano no disco com zstd custava ~400 MB a mais que sem compressão; os arquivos do plano (o cache) passam
    a lz4 (metade do custo, ainda compactos);
  - resultado: com 30 mi de linhas, o CA-02 sobe 757 MB no grande volume contra 3,8 GB no modo memória (20%), e o
    fluxo típico, 1,7 GB contra 10,1 GB; com 10 mi, 664 MB contra 1,7 GB (39%): o custo fixo do grande volume
    (~650 MB numa máquina de 16 núcleos: os blocos lidos em paralelo, a gravação, as threads) ainda pesa perto do
    modo memória nesse tamanho. Ordenar (Sort) guarda todas as linhas também no grande volume.
- `scripts/conferir_tela_097.py`: `grande_volume` (pergunta, diálogo do modo, barra de progresso, aviso das colunas).
