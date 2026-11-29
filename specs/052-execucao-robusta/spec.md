# Spec 052: execução robusta (fila, caixa isolada, cancelar no meio, limites, retomar, agendador)

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

Terceira spec da 0.9.7 a ser implementada. Protege a pessoa antes de a 053 abrir o programa para volumes maiores.

## Contexto

Pedido do usuário (lista "Execução mais robusta e isolada"):

> Melhor isolamento entre fluxos (um fluxo pesado não prejudicar os outros); cancelamento mais fino e confiável;
> recuperação de falha no meio do caminho (retomar a partir do último cache válido); limites de tempo e de memória
> por fluxo/caixa; filas de execução (especialmente útil no espaço de equipe e no agendador).

Situação conferida no código:

- **Uma execução por vez, em silêncio:** o `WorkflowRunner` executa dentro de uma trava única (`self._lock`). Um
  fluxo pesado numa aba segura qualquer execução de outra aba, sem a tela dizer que está esperando.
- **Parar** (`cancel`) só é conferido **entre** caixas e entre voltas de laço: a caixa que está rodando vai até o
  fim, por mais longa que seja.
- **Sem limites:** nenhuma caixa ou fluxo tem tempo ou memória máxima; uma caixa descontrolada leva o computador
  inteiro para o disco de troca.
- **Retomar:** o resultado de cada caixa fica em Arrow no disco, mas depois de fechar o programa (ou de uma queda) a
  execução seguinte refaz tudo.
- **Agendador:** cada agendamento é disparado pelo Agendador de Tarefas do Windows como um `prodata-cli.exe`
  separado. Dois agendamentos no mesmo minuto rodam ao mesmo tempo e disputam a memória, e usam a mesma pasta de
  cache da tela aberta.
- Já existe um processo separado com teto de memória e tempo limite, no leitor de PDF (`documents/worker.py`, Job
  Object no Windows, `RLIMIT_AS` fora dele): é o modelo para a caixa isolada.

## Princípios

- **Nada trava em silêncio:** quem espera vê que está na fila e por quê.
- **Parar é parar:** quando não dá para interromper no meio, a tela diz isso, sem fingir.
- **Limite com explicação:** caixa que passa do limite para com o número e a sugestão, nunca derruba o programa.
- **O resultado é o mesmo:** caixa isolada e caixa no processo principal dão a mesma tabela (testes de equivalência).

## Requisitos

### A. Fila de execução

| ID | Requisito |
|----|-----------|
| RF-5201 | Execuções pedidas enquanto outra roda (outra aba, Executar até aqui, agendada pela tela) entram numa **fila** visível: a barra de status diz "Na fila: 2º, depois de Vendas do mês", a aba mostra o selo "na fila", e o botão Executar vira **Sair da fila**. |
| RF-5202 | A fila é por ordem de chegada; a execução **manual** passa na frente da **automática** (a que roda sozinha ao abrir o fluxo para mostrar o cache). |
| RF-5203 | Enquanto um fluxo executa, os outros continuam navegáveis: abrir resultados guardados, editar, olhar o painel de desempenho e o SQL não esperam a execução. |
| RF-5204 | O painel de desempenho (spec 051) mostra a fila: o que roda, o que espera e desde quando. |

### B. Caixa isolada (processo separado)

| ID | Requisito |
|----|-----------|
| RF-5211 | Uma caixa roda num **processo separado** quando há ganho de verdade (revisado em 2026-11-29, pela medição: isolar pelo tamanho deixou o fluxo de 10 mi de linhas 65% mais lento, porque mandar as tabelas para outro processo custava mais que a caixa): **(a)** a pessoa marcou **Rodar isolada** no Avançado da caixa; **(b)** a caixa tem limite próprio no Avançado (**Tempo máximo** ou **Memória máxima**), para o limite valer na hora (o limite do fluxo inteiro não isola as caixas); **(c)** é das pesadas (Join, Summarize, Sort, SQL, Unique, Fuzzy Match, Multi-Row Formula, Transpose) e, na execução anterior, levou mais de 10 s (aí poder parar no meio vale a pena); **(d)** a memória estimada para ela (três vezes as entradas nas pesadas, duas nas demais) passa da metade do que ainda está livre no computador (aí o teto protege o programa). Caixas que guardam estado na memória do programa (modelos de ML, Compare Runs, laços), que gravam fora dele ou que não têm entrada ficam sempre no processo principal. |
| RF-5212 | As entradas vão para o processo pelos arquivos Arrow que o cache já grava (sem gravar de novo), e o resultado volta do mesmo jeito; a caixa isolada não recebe segredos que não use (a conexão vai sem senha quando a caixa não lê banco). |
| RF-5216 | A regra de isolar não pode deixar o fluxo de referência (spec 051) mais de 10% mais lento que a linha de base: a medição de referência confere. Marcar **Rodar isolada** é escolha da pessoa, e o custo de mandar as tabelas ao processo separado aparece no verso da caixa. |
| RF-5213 | O processo da caixa tem **teto de memória** (o limite da caixa, ou o do fluxo, ou 1/2 da RAM) num Job Object no Windows e `RLIMIT_AS` fora dele, e morre junto se o programa fechar. O pico dele é exato no painel (spec 051). |
| RF-5214 | Abrir o processo custa menos de 1 s (o processo fica pronto, aquecido, depois da primeira caixa isolada da sessão). Caixa pequena nunca isola: o custo seria maior que o ganho. |
| RF-5215 | O verso da caixa e o painel dizem que ela rodou isolada ("em processo separado · pico exato"). |

### C. Parar no meio

| ID | Requisito |
|----|-----------|
| RF-5221 | **Parar** encerra na hora a caixa isolada (o processo é encerrado) e as caixas seguintes ficam "não executado". O tempo até parar fica abaixo de 1 s. |
| RF-5222 | Caixa no processo principal que não dá para interromper no meio mostra "Parando depois de Join (esta caixa não pode ser interrompida no meio)", com o tempo que ela já levou; a leitura em partes (spec 053) confere o pedido entre uma parte e outra. |
| RF-5223 | Parar nunca deixa arquivo de saída pela metade: Output Data grava num arquivo temporário e só troca no fim (já é assim para alguns formatos; passa a ser para todos). |

### D. Limites de tempo e de memória

| ID | Requisito |
|----|-----------|
| RF-5231 | **Execução do fluxo…** (novo, no menu do botão Executar e em Arquivo): tempo máximo do fluxo, memória máxima por caixa, e o modo de execução (spec 053) e o perfil (spec 054). Guardado no fluxo (`Workflow.execution`), fora do arquivo quando está no padrão. |
| RF-5232 | No Avançado de cada caixa: **Tempo máximo** e **Memória máxima** da caixa, que valem mais que os do fluxo; e **Rodar isolada** (RF-5211). Quando a caixa tem limite próprio e é de um tipo que pode ser isolado, ela roda isolada automaticamente (para o limite valer na hora), e o Avançado exibe abaixo dos limites a linha *"Com limite próprio, esta caixa roda isolada para o limite valer na hora."* (só quando há limite próprio e a caixa pode ser isolada). O limite do fluxo inteiro não isola as caixas. |
| RF-5233 | **Padrões:** na tela, sem limite de tempo; execução agendada, 2 horas por fluxo (o agendamento pode mudar); memória da caixa isolada, 1/2 da RAM. |
| RF-5234 | Passou do limite: a caixa para com "Passou do limite de memória de 2 GB (pico 2,3 GB)" ou "Passou do tempo máximo de 10 min", com a sugestão (filtrar antes, modo grande volume) e um link para mudar o limite. Na caixa isolada o limite é exato; no processo principal, a memória é conferida pelo amostrador da spec 051 e a caixa para no próximo ponto em que dá para parar (RF-5222), com o aviso de que passou. |

### E. Retomar do último resultado válido

| ID | Requisito |
|----|-----------|
| RF-5241 | Os resultados gravados no disco ganham um índice (`<cache>/<fluxo>/indice.json`) com a impressão de cada caixa (configuração, entradas e fontes) e a hora. Ao abrir o programa de novo, a execução reaproveita do disco toda caixa cuja impressão continua igual, e a caixa mostra "do disco, da execução de 14:32". |
| RF-5242 | Execução que falhou ou foi parada oferece **Continuar de onde parou**: roda só a caixa que falhou (ou a primeira não executada) e as seguintes, reaproveitando as anteriores. |
| RF-5243 | Arquivo de resultado estragado (queda no meio da gravação) é descartado com aviso no Log e a caixa roda de novo; nunca é lido pela metade (gravação atômica, `os.replace`). |
| RF-5244 | O índice respeita o limite do cache em disco (spec 033) e some com **Limpar o cache**. |

### F. Fila no agendador e no espaço da equipe

| ID | Requisito |
|----|-----------|
| RF-5251 | Execuções agendadas no mesmo computador passam por uma **fila de agendamentos** (`<dados>/agendamentos.fila`, uma trava de arquivo com a ordem de chegada): no máximo **1** por vez por padrão (ajustável de 1 a 4 em Agendamentos). A que espera aparece em Agendamentos como "na fila" e o histórico diz "esperou 12 min na fila". |
| RF-5252 | Uma execução agendada não usa a pasta de cache da tela aberta: usa `<cache>/agendado/`, para nenhuma apagar a outra. |
| RF-5253 | Uma execução agendada que encontra a tela executando o mesmo fluxo espera a da tela terminar (e vice-versa), com o aviso dos dois lados. |
| RF-5254 | **Espaço da equipe:** o mesmo agendamento nunca roda em dois computadores ao mesmo tempo: quem começa grava uma marca assinada `rodando` no estado do agendamento (spec 048), com validade; o outro vê "rodando no computador de Ana desde 08:02" e não começa. Marca vencida (computador desligou no meio) é ignorada depois do tempo máximo do fluxo. |
| RF-5255 | Agendamento que passou do tempo máximo é encerrado e registrado como "passou do tempo máximo de 2 h", e o aviso de falha dos agendamentos (spec 044) mostra isso. |

### G. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5261 | Guia: fila, caixa isolada, Parar, limites, Continuar de onde parou e a fila do agendador, com esquema e prints nos dois temas e nas duas marcas. |

## Critérios de aceite

- CA-01: executar o fluxo B enquanto o A roda mostra "Na fila: 1º, depois de A"; B começa quando A termina; abrir
  os resultados de B durante a espera funciona.
- CA-02: um Sort de 5 mi de linhas roda isolado; **Parar** encerra em menos de 1 s.
- CA-03: limite de 500 MB numa caixa isolada que precisa de 2 GB faz a caixa parar com o pico e a sugestão; o
  programa continua aberto.
- CA-04: fechar o programa no meio de um fluxo de 10 caixas e abrir de novo: a execução reaproveita as caixas que
  terminaram ("do disco") e roda só o resto.
- CA-05: dois agendamentos no mesmo minuto rodam um depois do outro; o segundo registra quanto esperou.
- CA-06: o mesmo agendamento em dois computadores do espaço roda só num.
- CA-07: caixa isolada e caixa no processo principal dão a mesma tabela, para cada ferramenta que pode isolar.
