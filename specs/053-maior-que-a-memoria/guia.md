# Rascunho do guia — Spec 053: maior que a memória (0.9.7)

> Rascunho acumulado durante as tarefas da spec 053. Vai para o capítulo **Tabelas grandes** de `docs/guia/guia.html`
> e para o Manual no fechamento da versão 0.9.7, depois de concluídas todas as specs (051 a 057).

## Perguntar antes de doer (T01 — RF-5301..5304)

### Para que serve
Uma planilha ou um CSV maior do que a memória do computador deixa tudo muito lento: o Windows passa a usar o disco
como se fosse memória. O programa calcula, **antes de ler**, quanto a fonte vai ocupar e, se não couber, para e
pergunta o que fazer.

### Como funciona
- **Cada fonte estima do jeito mais barato:** Parquet pelos metadados do arquivo; Arrow pelas primeiras linhas e o
  número de linhas do arquivo; CSV e JSON por uma amostra dos primeiros megabytes; Excel pelas linhas de cada aba;
  pasta de arquivos pela soma; consulta de banco pelo tamanho da execução anterior (ou, no Postgres, contando as
  linhas com um limite de 5 segundos).
- **Arquivos comuns não pagam nada:** quando o arquivo claramente cabe, o programa nem lê a amostra.
- **O que cabe:** a memória para os resultados (Desempenho do programa, spec 054) menos o que ela já usa.
- **A pergunta** mostra a estimativa, o que cabe agora e a memória do computador, numa régua:
  - **Parar:** nada é lido. Dá para pôr um limite de linhas na fonte ou filtrar na origem.
  - **Continuar assim mesmo:** lê desta vez (na próxima execução, pergunta de novo).
  - **Usar o modo grande volume:** lê e calcula em partes, só nesta execução. Aparece quando ajuda de verdade: CSV,
    Parquet, Arrow, JSON Lines, pasta deles e banco (menos ODBC). Excel, JSON em lista e o CNPJ são lidos inteiros
    também no grande volume, então a pergunta deles fica com Parar e Continuar assim mesmo.
- **Agendado e linha de comando:** seguem o modo do fluxo (T04). No modo Memória, ninguém para responder, então a
  caixa para sem ler, com a estimativa e a sugestão na mensagem; no Automático, o fluxo passa sozinho para o grande
  volume.
- **Limite de linhas na fonte:** não pergunta (a leitura já é pequena).
- **A estimativa fica no relatório** da caixa (quanto, quantas linhas, como foi medida).
- **O CNPJ** usa o mesmo mecanismo, com a régua de 1/4 da memória e a dica do filtro na fonte, como antes.

### Dica
- Uma fonte grande que você só precisa de parte: ponha o filtro na consulta do banco, ou divida o arquivo. No modo
  grande volume, o programa lê só as colunas e as linhas que o fluxo usa.

- **Print:** `memoria-pergunta.png` (a pergunta antes de ler um CSV de 9,4 GB num computador de 16 GB, com os três
  botões).
- **Manual:** na ferramenta Input Data, um parágrafo "Fontes grandes" com o resumo acima.

## Ferramentas que leem em partes (T02 — RF-5313)

### Para que serve
No modo grande volume, as caixas compatíveis trabalham em partes, sem trazer a tabela inteira para a memória. O
resultado é o mesmo do modo memória.

### Como funciona
- **Compatíveis (selo "lê em partes" no Manual):** Input Data (CSV, Parquet, Arrow, Excel, pasta), Filter, Select,
  Formula, Sort, Summarize, Join, Union, Unique, Sample (primeiras e últimas N), Data Cleansing, Text To Columns e
  Output Data (CSV, Parquet, Arrow).
- **Precisam da tabela inteira:** a amostra aleatória e o Join pela data anterior mais próxima, além das caixas fora
  da lista (Multi-Row Formula, modelos, Fuzzy Match, Pivot, gráficos). Elas recebem a tabela já reduzida pelas
  caixas anteriores.

### Mudança de comportamento (avisar na nota da versão)
- **O resultado J do Join sai sempre na ordem da esquerda [L].** Antes, a ordem seguia a tabela maior: quando a
  esquerda era a menor, o J saía na ordem da direita. Em fluxos assim, a ordem do J muda, e caixas que dependem da
  ordem das linhas (soma acumulada, Pareto, Record ID, primeiro/último, treino de modelos) podem dar outros números.
  O conteúdo e a quantidade de linhas do J não mudam.
- **Sort:** linhas empatadas mantêm a ordem em que chegaram.

## O plano único em partes (T03 — RF-5312, RF-5314, RF-5315)

### Como funciona
- No modo grande volume, as caixas compatíveis seguidas viram um plano só, lido e executado em partes: a fonte não é
  lida inteira, e as caixas do meio não guardam resultado (aparecem como "parte do mesmo plano").
- O resultado vai para o disco só onde precisa: quando uma saída alimenta duas caixas (cada ramo lê do disco, sem
  refazer a leitura), antes de uma caixa que precisa da tabela inteira, no fim do fluxo e nos pontos de cache.
- **Caixa que precisa da tabela inteira** recebe a tabela já reduzida pelas caixas anteriores. Se mesmo assim não
  couber, a execução para antes de carregar, com o nome da caixa e a sugestão: filtrar ou resumir antes dela.
- Antes de executar, a lista dessas caixas aparece no diálogo Execução do fluxo… (T04).

### Dica
- Ponha os filtros e os resumos o mais cedo possível no fluxo: o que vem depois recebe menos linhas, e as caixas que
  precisam da tabela inteira cabem na memória.

- **Prints (T07/T09):** caixas "parte do mesmo plano" no canvas; a parada antes de uma caixa que precisa da tabela
  inteira.

## O modo do fluxo (T04 — RF-5302, RF-5303, RF-5311)

### Para que serve
Escolher como o fluxo trata a memória: tudo na memória (o mais rápido, quando cabe), tudo em partes (para tabelas
maiores que a memória) ou deixar o programa decidir.

### Como funciona
- **Onde:** botão Executar › seta › **Execução do fluxo…** (ou Arquivo › Execução do fluxo…), seção **Modo de
  execução**, com três cartões, cada um com um desenho:
  - **Automático** (padrão): memória enquanto cabe. Quando a estimativa de uma fonte passa do que cabe, o fluxo
    inteiro roda no grande volume, sem perguntar. O aviso de fim diz "no grande volume (automático)" e o Log ganha a
    linha **Modo de execução** com o motivo ("Vendas deve ler cerca de 9,4 GB, mais do que cabe agora…").
  - **Memória:** cada caixa recebe a tabela inteira na memória. Se uma leitura não couber, o programa pergunta antes.
  - **Grande volume:** as caixas compatíveis leem e calculam em partes, só com as colunas e as linhas que o fluxo usa.
- **Caixas que trabalham com a tabela inteira:** no Automático e no Grande volume, o diálogo lista essas caixas, cada
  uma com o motivo ("Esta ferramenta ainda não lê em partes", "A amostra aleatória sorteia entre todas as linhas",
  "Está dentro de um laço…"). Clicar numa delas fecha o diálogo e mostra a caixa no desenho. As fontes não entram
  na lista: a leitura que não cabe tem a pergunta própria.
- **Usar o modo grande volume** na pergunta de memória vale só para aquela execução; o modo do fluxo não muda.
- **Agendado e linha de comando** seguem o modo do fluxo, com a mesma decisão do Automático.
- **Limite de memória:** quando uma caixa passa do limite, a sugestão inclui "use o modo grande volume (em Execução
  do fluxo…)". No fluxo que já está no grande volume, a sugestão fica em filtrar antes ou aumentar o limite.

### Dica
- Deixe no Automático: os fluxos do dia a dia rodam na memória, e o arquivo gigante do fim do mês passa sozinho para
  o grande volume.
- Fluxo que você sabe que é grande (dezenas de milhões de linhas): escolha Grande volume, para o programa nem
  estimar antes.

- **Prints:** `modo-execucao.png` (o diálogo com os três cartões e a lista de uma caixa que trabalha com a tabela
  inteira); `memoria-pergunta.png` (atualizado, com o terceiro botão).
- **Manual:** no tópico Execução do fluxo, os três modos com o desenho.

## A tela lendo do disco (T05 — RF-5316)

### Como funciona
- **Resultado, Perfil e Dashboard** de um resultado que está no disco (o do grande volume, o que saiu da memória ou o
  que voltou de outra sessão) leem só o que a tela mostra: a página pedida, as colunas do visual, as contas do perfil.
  A tabela não volta inteira para a memória.
- **Ordenar** pelo cabeçalho guarda só as linhas da página. Linhas empatadas aparecem na ordem em que chegaram.
- **Perfil:** os números são os mesmos de antes (mínimo, máximo, média, mediana, desvio, faixas do histograma). Nos
  valores mais comuns, os empates aparecem em ordem alfabética. Contar os valores diferentes guarda os valores
  diferentes: uma coluna em que cada linha é diferente (um código, um CPF) é a parte mais pesada do perfil.
- **Dashboard:** cada visual lê do disco só as colunas que usa e as dos filtros.

### Dica
- Para olhar um resultado enorme, use os filtros e a busca do Resultado: o programa lê o arquivo em partes e mostra só
  o que passa.

- **Sem print novo:** a tela é a mesma; muda o que fica na memória.

## Transbordo mais inteligente (T06 — RF-5321..5323)

### Como funciona
- **Antes de uma caixa que cria uma tabela grande** (um Join que multiplica as linhas, um Summarize com muitos grupos),
  o programa estima o tamanho da saída e, se não couber com o que já está na memória, manda para o disco primeiro os
  resultados de que nenhuma caixa seguinte precisa, depois os usados há mais tempo. As entradas da caixa ficam.
- **Entre caixas:** se a memória do programa passa de 80% do limite, os resultados vão para o disco até ficar em 60%.
- **No fim da execução:** o resultado que só alimentava caixas já executadas sai da memória. Ele continua no disco, e
  o Resultado e o Perfil o leem de lá em partes (T05). O das caixas sem caixa depois fica na memória.
- O relatório de cada caixa diz quanto foi para o disco, de quais caixas e por quê; o painel de desempenho mostra isso
  (telas da 051). A caixa cujo resultado foi para o disco ganha o aviso "foi para o disco para liberar memória".

### Dica
- Nada some: o que foi para o disco volta quando alguma caixa ou a tela precisar. Só fica um pouco mais lento.

- **Sem print novo** (o painel de desempenho é das telas da 051).

## Progresso de verdade (T07 — RF-5331..5333)

### Como funciona
- **No grande volume**, quando o plano roda, a barra de status mostra as linhas lidas sobre o total: "lendo 3,2 mi de
  ~10 mi linhas (32%)". O "~" diz que o total é uma estimativa (CSV e JSON Lines, por uma amostra); Arrow e o
  resultado que já estava no disco têm o total exato. Depois de 10% e de 5 segundos, aparece quanto falta: "· faltam
  ~40 s".
- **No desenho**, as caixas que rodam juntas ganham o selo "parte do mesmo plano", a borda tracejada e uma barra fina
  no rodapé do cartão, que sobe com a leitura. Depois da execução, as caixas do meio do plano ficam com o selo "no
  plano": elas não guardam resultado próprio; o resultado está na caixa seguinte que foi ao disco.
- **Sem total, sem porcentagem:** o Parquet pula partes do arquivo pelo filtro, e o banco nem sempre diz quantas
  linhas vêm; aí aparece só a contagem ("lidas 1,2 mi linhas"), nunca uma barra que finge andar.
- **Banco no grande volume:** enquanto grava em lotes, mostra as linhas gravadas (e a porcentagem, quando o modo
  Automático contou as linhas antes).
- **No modo memória**, a biblioteca lê cada fonte de uma vez, sem passos no meio: fica o "Executando…" de sempre.

### Dica
- A estimativa do que falta melhora conforme a leitura avança: nos primeiros segundos, ela ainda não aparece.

- **Print:** `progresso-plano.png` (três caixas do plano no meio da leitura de 6 mi de linhas, com a barra e a frase
  da barra de status). O gerador sobe o servidor com uma pausa por lote (`PRODATA_CONFERIR_LOTE_MS`), porque num
  computador rápido 6 mi de linhas leem em décimos de segundo.

## Aviso das colunas lidas sem uso (T08 — RF-5341)

### Como funciona
- No modo memória, quando uma fonte de arquivo grande (mais de 100 MB na memória) lê muitas colunas que o fluxo não
  usa, o aviso de desempenho diz: "Vendas lê 80 colunas, o fluxo usa 6: no modo grande volume só as 6 seriam lidas
  (economia de ~1,2 GB)".
- **Como o programa sabe** quais colunas o fluxo usa: ele monta o plano do fluxo com a tabela vazia e vê o que cada
  caixa pede. Uma caixa que precisa da tabela inteira, um Output Data e uma caixa sem caixa depois contam com todas as
  colunas que chegam a elas (a pessoa pode olhar todas). Nada é lido de novo nem gravado.
- Vale para CSV, Parquet, Arrow, JSON Lines e pasta deles. Excel e banco leem todas as colunas também no grande
  volume, então não ganham o aviso.
- **Formula e Filter por expressão** passaram a deixar a leitura pular as colunas que eles não citam (antes, no
  grande volume, uma Formula no caminho fazia ler todas).

### Dica
- Sem trocar de modo, um Select logo depois da fonte, tirando as colunas que não importam, já economiza a memória.
  O aviso aparece no painel de desempenho (telas da 051).

## Medição de referência (T09 — CA-02)

- `scripts/medir_motor.py --linhas 10000000 --rotulo 053 --modo ambos`: cada modo num processo separado, com as
  tabelas gravadas comparadas. Resultados em `docs/desempenho/053-10000k-modos.json` e `053-30000k-modos.json`.
- **Medição de 2026-12-03, com blocos de 4 MB** (antes, 16 MB): ler → filtrar → resumir → gravar sobe, no grande
  volume, 50 MB com 10 mi de linhas (contra 1,6 GB no modo memória) e 301 MB com 30 mi (contra 3,6 GB): de 3% a 8%.
  Em repetições, 107 MB e 161–184 MB: o pico é pequeno e varia de uma rodada para outra. Com blocos de 16 MB, o mesmo
  fluxo subia ~580 MB e ~900 MB. Ler em blocos menores custa ~20% de tempo nesse fluxo (4,8 s contra 4,0 s com 10 mi).
- O fluxo típico (ler, filtrar, calcular, juntar, resumir, ordenar, gravar), com 30 mi: 1,4 GB no grande volume contra
  11,1 GB no modo memória.
- **Ordenar** guarda todas as linhas também no grande volume: um Sort numa tabela enorme continua pesado.
- O grande volume costuma levar um pouco mais de tempo (lê e grava em partes): para tabelas que cabem, o modo
  memória (ou o Automático) é o mais rápido.

### Para o guia (capítulo Tabelas grandes)
- Uma tabela com os números acima, em linguagem simples: "com 30 milhões de linhas, o mesmo resultado com menos de
  um décimo da memória".
