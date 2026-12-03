# Spec 053: maior que a memória (estimativa em todas as fontes, modo grande volume, progresso real)

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

Quarta spec da 0.9.7 a ser implementada. Usa as métricas da 051 e a caixa isolada e os limites da 052.

## Contexto

Pedido do usuário (lista "Out-of-core / processamento maior que a memória", prioridade alta):

> Processar arquivos maiores que a RAM de forma mais transparente; spill mais agressivo e inteligente entre as
> caixas; permitir que o usuário escolha "modo memória" vs "modo grande volume"; progresso real por etapa em fluxos
> pesados. Isso amplia bastante o público (empresas que trabalham com dezenas de milhões de linhas).

E, ao planejar a 0.9.7: "a questão do gerenciamento de memória já está completa como o download do CNPJ? Pense
nisso".

Situação conferida no código (resposta: **não está**):

| Proteção | CNPJ | Resto do motor |
|---|---|---|
| Estima a memória **antes** de ler e pergunta Parar ou Continuar (`MemoryAskError`) | sim | não |
| Lê aos poucos, com freio durante a leitura | sim | não: CSV, Excel, banco e JSON são lidos inteiros |
| Resultado vai para o disco acima de 1/4 da RAM | sim | sim, mas só **depois** que a caixa termina |

O pico **durante** a caixa não tem controle: um CSV grande, um Join que multiplica linhas ou um Summarize levam o
Windows a usar o disco como memória, ou derrubam o programa, sem aviso. O Polars 2.1 e o DuckDB 2.0, que o programa
já usa, leem e processam em partes (`scan_*`, motor `streaming`, `sink_*`; DuckDB com transbordo para o disco):
falta o motor usar isso.

## Princípios

- **O mesmo resultado:** grande volume e memória dão a mesma tabela (testes de equivalência por ferramenta).
- **Perguntar antes de doer:** a estimativa vem antes da leitura, com números, como no CNPJ.
- **Dizer o que não cabe:** caixa que precisa da tabela inteira na memória é dita pelo nome antes de executar.
- **Progresso de verdade:** a porcentagem é de linhas ou bytes lidos, nunca uma animação que finge andar.

## Requisitos

### A. Estimativa antes de ler, em todas as fontes

| ID | Requisito |
|----|-----------|
| RF-5301 | Antes de ler, toda fonte estima quanto vai ocupar na memória: **Parquet e Arrow** pelos metadados (tamanho descompactado das colunas lidas); **CSV e JSON** pelo tamanho do arquivo vezes um fator medido por tipo de coluna numa amostra; **Excel** pelas linhas e colunas da aba (spec 056) vezes o tamanho médio da amostra; **pasta de arquivos** pela soma; **banco** pela contagem de linhas (`COUNT(*)` com tempo limite curto, quando a consulta permite) vezes a largura da amostra. A estimativa e o fator ficam no relatório. |
| RF-5302 | Passando do que cabe (o limite de memória dos resultados menos o que já está na memória), a execução pergunta, como no CNPJ: **Parar**, **Continuar assim mesmo** ou **Usar o modo grande volume** (RF-5311), com a estimativa e a memória do computador em números. A resposta vale para aquela execução. |
| RF-5303 | Sem ninguém olhando (agendada, linha de comando): segue o **modo do fluxo** (RF-5311); no modo memória, para com a estimativa e a sugestão, sem ler. |
| RF-5304 | A pergunta do CNPJ (spec 049) passa a usar este mesmo mecanismo, sem mudar o que ela diz. |

### B. Modo de execução do fluxo

| ID | Requisito |
|----|-----------|
| RF-5311 | Em **Execução do fluxo…** (spec 052), o **modo**: **Automático** (padrão: memória enquanto cabe; grande volume quando a estimativa passa do que cabe), **Memória** (como hoje) e **Grande volume**. Cada um com um desenho e uma frase do que muda. |
| RF-5312 | **Grande volume:** as fontes são lidas aos poucos (`scan_csv`, `scan_parquet`, `scan_ipc`, Excel em blocos de linhas, banco em lotes) e as caixas compatíveis se juntam num plano único executado em partes (motor `streaming` do Polars), lendo **só as colunas e as linhas que o fluxo usa** (projeção e filtro empurrados para a leitura). |
| RF-5313 | **Caixas compatíveis** (primeira leva): Input Data (CSV, Parquet, Arrow, Excel, pasta), Filter, Select, Formula (expressões vetoriais), Sort, Summarize, Join, Union, Unique, Sample (primeiras N), Data Cleansing, Text To Columns, Output Data (gravação em partes: CSV, Parquet, Arrow). A lista fica no catálogo de cada ferramenta (`streaming: true`) e no Manual. |
| RF-5314 | **Caixa que precisa da tabela inteira** (as demais: Multi-Row Formula, modelos de ML, Fuzzy Match, Pivot, gráficos…) recebe a tabela já reduzida pelas caixas anteriores; se ainda assim a estimativa não cabe, a execução para **antes**, dizendo quais caixas são e o que fazer (filtrar antes, resumir antes). No diálogo do modo, a lista dessas caixas do fluxo aparece antes de executar. |
| RF-5315 | **Ramo que se divide** (uma saída ligada em várias caixas): o resultado vai para o disco em partes (`sink_ipc`) uma vez e cada ramo lê de lá, sem refazer a leitura. |
| RF-5316 | **Na tela:** Resultado, Perfil e Dashboard leem do disco em páginas (Arrow), sem trazer a tabela inteira para a memória. O Perfil de colunas é calculado em partes. |

### C. Transbordo mais inteligente no modo memória

| ID | Requisito |
|----|-----------|
| RF-5321 | Antes de uma caixa que vai materializar (pela estimativa de saída: Join pela multiplicação estimada da chave, Summarize pelos grupos, as demais pelo tamanho das entradas), o cache solta para o disco os resultados de que nenhuma caixa seguinte precisa, e depois os mais antigos, até caber. |
| RF-5322 | Entre caixas, se a memória do programa passar de 80% do limite (amostrador da 051), o cache solta resultados até 60%. O painel de desempenho mostra quando isso aconteceu. |
| RF-5323 | Resultado que só alimenta caixas já executadas sai da memória ao fim da execução (continua no disco para a tela). |

### D. Progresso real

| ID | Requisito |
|----|-----------|
| RF-5331 | Fontes lidas aos poucos informam linhas (ou bytes) lidos sobre o total: "lendo 3,2 mi de 10 mi linhas (32%)", e, depois de 10% e de 5 s, a estimativa de quanto falta. |
| RF-5332 | A caixa em execução mostra uma barra fina de progresso no rodapé do cartão; o painel de desempenho mostra a mesma barra e a memória ao vivo. No plano único (RF-5312), o progresso é o das fontes do plano, e todas as caixas do plano mostram que estão juntas ("parte do mesmo plano"). |
| RF-5333 | Caixa sem como medir (banco que não diz o total, API) mostra a contagem que já leu, sem porcentagem. |

### E. Aviso das colunas lidas sem uso

| ID | Requisito |
|----|-----------|
| RF-5341 | No modo memória, fonte acima de 100 MB que lê muitas colunas que o fluxo não usa ganha o aviso "lê 80 colunas, o fluxo usa 6: no modo grande volume só as 6 seriam lidas", com o tamanho estimado da economia. Entra na tabela de avisos da 051. |

### F. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5351 | Guia: capítulo "Tabelas grandes" (estimativa, os três modos com o desenho, caixas compatíveis, progresso), prints nos dois temas e nas duas marcas. Manual: selo "lê em partes" nas ferramentas compatíveis. |

## Critérios de aceite

- CA-01: um CSV estimado em 3× o limite de memória pergunta antes de ler, com os números; **Usar o modo grande
  volume** executa sem passar do limite (pico medido pela 051).
- CA-02: o fluxo ler → filtrar → resumir → gravar Parquet no modo grande volume dá a mesma tabela do modo memória;
  com 30 mi de linhas, o grande volume usa menos de 1/10 da memória do modo memória; e, de 10 mi para 30 mi, a
  memória do grande volume sobe menos de 300 MB. (Decisões do usuário em 2026-12-03: com 10 mi, o modo memória cabe e
  o Automático o escolhe; o que o grande volume promete é não crescer com a tabela. Números fixos em vez de
  porcentagem de crescimento: com blocos de 4 MB, o pico ficou em dezenas a centenas de MB, e a porcentagem variava
  de +50% a +500% entre rodadas do mesmo código.)
- CA-03: o fluxo com uma Multi-Row Formula depois de um Filter que reduz a 1% roda no grande volume; sem o Filter, a
  execução para antes, dizendo o nome da caixa e a sugestão.
- CA-04: a leitura de 10 mi de linhas mostra a porcentagem subindo de verdade e a estimativa do que falta.
- CA-05: cada ferramenta compatível dá o mesmo resultado nos dois modos (testes de equivalência).
- CA-06: agendado no modo memória com a estimativa acima do que cabe para antes de ler, com a mensagem.
