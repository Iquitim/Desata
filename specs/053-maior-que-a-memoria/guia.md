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
  - **Usar o modo grande volume:** chega com o modo do fluxo (T04).
- **Agendado e linha de comando:** ninguém para responder, então a caixa para sem ler, com a estimativa e a
  sugestão na mensagem.
- **Limite de linhas na fonte:** não pergunta (a leitura já é pequena).
- **A estimativa fica no relatório** da caixa (quanto, quantas linhas, como foi medida).
- **O CNPJ** usa o mesmo mecanismo, com a régua de 1/4 da memória e a dica do filtro na fonte, como antes.

### Dica
- Uma fonte grande que você só precisa de parte: ponha o filtro na consulta do banco, ou divida o arquivo. No modo
  grande volume (T04), o programa lê só as colunas e as linhas que o fluxo usa.

- **Print:** `memoria-pergunta.png` (a pergunta antes de ler um CSV de 9,4 GB num computador de 16 GB).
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
