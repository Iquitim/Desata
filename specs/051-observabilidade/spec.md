# Spec 051: observabilidade do motor (desempenho nas caixas, painel, mapa de calor, avisos e histórico)

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

Não muda **como** o fluxo executa: mostra onde o tempo e a memória vão, e os números dela orientam as specs 052,
053 e 054. Feita em duas partes (revisado em 2026-11-28, a pedido do usuário):

1. **Parte do motor, primeiro** (seções A, E, F gravado e G): a medição de referência é o "antes" que prova as specs
   052 a 054, e o amostrador de memória é usado pelos limites (052) e pelo transbordo (053).
2. **Telas, por último**, depois da 054 (seções B, C, D e a tela do histórico em F): o painel e o verso da caixa nascem
   já com a fila, a caixa isolada com pico exato, as faixas do paralelismo e o progresso real, sem refazer.

## Contexto

Pedido do usuário (lista "Observabilidade do motor"):

> Tempo por caixa + consumo de memória/CPU; quais caixas estão indo para o disco; avisos de performance ("essa
> junção está gerando explosão de linhas"); histórico de execuções com métricas. Você já mostra tempo nas caixas.
> Evoluir isso para um painel de performance ajuda muito.

Pedidos de tela feitos ao planejar a 0.9.7:

> Um botão estilo virar em cada caixa, que quando clicado mostre um pequeno resumo de desempenho, um indicativo
> visual de quanto a tabela está consumindo na memória (se tem algo na RAM ou fora dela) e quanto tempo demorou para
> rodar, isso dentro da caixa. E um botão geral naquela nossa barra onde troca a função do mouse para virar ou
> desvirar todas as caixas também.

> Isso também deveria poder ser habilitado ou desabilitado em Exibir, porque para o usuário comum pode ficar muito
> poluído. Se ficar desabilitado, continua como é hoje.

> Em Exibir, a possibilidade de colocar uma janela flutuante de desempenho do fluxo e do programa, indicando quanto
> de memória está gastando (separado no que é RAM e no que está fora dela).

> Gosto da ideia do mapa de calor, se bem implementado.

Decisões do usuário (2026-11-28): histórico **só local**; memória por caixa com o **resultado exato** (RAM e
disco) e o **pico aproximado**, marcado com "~", quando vem do total do processo (exato quando a caixa roda num
processo separado, spec 052).

Situação conferida no código:

- O tempo de cada caixa já existe (`NodeResult.elapsed_ms`, **Exibir → Tempo nas caixas**, soma na etapa recolhida).
- O cache (`ResultCache`) sabe quanto cada resultado ocupa na memória (`StoredTables.in_memory`) e grava tudo em
  Arrow no disco; acima de 1/4 da RAM, solta da memória os mais antigos. Nada disso aparece na tela.
- O Join já avisa quando a chave repete e as linhas se multiplicam (`multiplication_warning`), só nele.
- Só os agendamentos guardam histórico (`agendamentos.jsonl`), sem métricas; execução manual não deixa registro.

## Princípios

- **Medir não pode atrapalhar:** coletar as métricas custa no máximo 3% do tempo da execução (teste de desempenho).
- **Honestidade funcional (constituição VI):** número aproximado aparece como aproximado ("~"), com o motivo na dica.
- **Desligado, nada muda:** o verso da caixa e o mapa de calor vêm desligados; a tela do usuário comum fica igual.
- **Nada de dado no histórico:** só nomes de caixas, contagens, tempos e tamanhos.
- **Identidade visual impecável:** tokens do tema, dois temas, duas marcas, esquema **Como funciona**, print no guia.

## Requisitos

### A. Métricas de cada caixa

| ID | Requisito |
|----|-----------|
| RF-5101 | Cada caixa executada registra: **tempo** (já existe), **tempo de CPU**, **linhas e colunas** de cada entrada e de cada saída, **tamanho do resultado** (exato, por porta) e **onde ele está** (na memória, no disco ou nos dois), **pico de memória** durante a caixa e a **origem** do resultado (executada, do cache, do ponto de cache, de um ramo pulado). |
| RF-5102 | **Pico de memória:** amostrado da memória do processo (conjunto de trabalho no Windows, `statm` fora dele) a cada 50 ms enquanto a caixa roda, menos a memória de antes dela. Marcado como **aproximado** ("~ 3,5 GB") com a dica "medido pelo programa inteiro: inclui o que outras partes usaram ao mesmo tempo". Quando a caixa roda num processo separado (spec 052), o pico é o do processo dela e aparece sem "~". |
| RF-5103 | **CPU:** tempo de CPU do processo durante a caixa e a relação CPU ÷ tempo ("usou 3,2 núcleos em média"), aproximada pelo mesmo motivo. |
| RF-5104 | As métricas vão no `NodeResult` (`metrics`), no relatório da execução e na linha de comando (`--metricas`), sem quebrar quem lê o relatório antigo. |
| RF-5105 | **Custo:** com o fluxo de referência de 1 mi de linhas (RF-5161), executar com as métricas leva no máximo 3% a mais que sem elas. |

### B. Desempenho nas caixas (virar a caixa)

| ID | Requisito |
|----|-----------|
| RF-5111 | **Exibir → Desempenho nas caixas**, **desligado** por padrão e lembrado neste computador. Desligado, a caixa e a barra do canvas ficam exatamente como hoje. |
| RF-5112 | Ligado, cada caixa ganha um botão pequeno de **virar** (ícone de medidor, no canto da caixa, junto dos selos que já existem), e a barra de ferramentas do canvas ganha, ao lado de Navegar e Selecionar, o botão **Virar todas** / **Desvirar todas** (atalho `P`). |
| RF-5113 | **O verso da caixa** tem o mesmo tamanho da frente e mostra **duas pilhas verticais** (decisão do usuário em 2026-12-03: a barra horizontal comparava só a RAM e o disco da própria caixa e aparecia sempre cheia): a do **tempo**, cheia na proporção do tempo desta caixa em relação à mais lenta do fluxo, e a da **memória**, cheia na proporção do resultado desta caixa em relação ao maior do fluxo, com a RAM sólida embaixo e o disco listrado em cima. Ao lado, os números: tempo; tamanho do resultado e, quando houver, quanto está só no disco ("1,2 GB · 0,4 no disco"); o pico ("~ 3,5 GB"); linhas que entram → que saem ("2,1 mi → 6,3 mi"), em vermelho com o "×3" quando multiplicou; a origem quando não foi executada agora (do cache, do ponto de cache…) e um selo de aviso quando houver (seção E). Caixa compacta (recolhida) mostra só as duas pilhas e o tempo. |
| RF-5114 | Caixa ainda não executada mostra "Ainda não executada" no verso; caixa com erro, o tempo até o erro e o motivo curto. |
| RF-5115 | **Virar** é uma animação de giro de 0,35 s; com "reduzir movimento", troca direto. O estado de cada caixa (frente ou verso) é só da tela: não vai no arquivo do fluxo nem marca "não salvo". Clicar no verso abre o painel de desempenho na caixa (seção C). |
| RF-5116 | Arrastar, ligar fios e selecionar funcionam igual com a caixa virada; as portas continuam nos mesmos lugares. |

### C. Painel de desempenho (janela flutuante)

| ID | Requisito |
|----|-----------|
| RF-5121 | **Exibir → Painel de desempenho** abre uma janela flutuante sobre o programa: arrastável pelo título, redimensionável, minimizável numa pílula, com a posição e o tamanho lembrados. Fica aberta ao trocar de vista e de aba. Atalho `Ctrl+Shift+P`. |
| RF-5122 | **Programa:** memória do programa agora, separada em **RAM** (o que o programa ocupa na memória do computador) e **fora dela** (resultados guardados no disco, pasta do cache), com o limite de memória dos resultados (1/4 da RAM) e a memória total do computador. Minigráfico dos últimos 2 minutos, atualizado a cada segundo enquanto a janela está aberta. |
| RF-5123 | **Fluxo aberto:** tempo total da última execução, pico, quanto dos resultados está na RAM e no disco, quantas caixas vieram do cache e quantas foram para o disco, e as 5 caixas que mais demoraram e as 5 que mais ocupam (clicar leva à caixa no canvas). Durante a execução, a caixa da vez e a memória ao vivo. |
| RF-5124 | **Linha do tempo** da última execução: uma barra por caixa, na ordem em que rodou, com o comprimento do tempo (cascata), cor da família da caixa e a memória ao passar o mouse. Com o paralelismo (spec 054), barras simultâneas ficam em faixas. |
| RF-5125 | **Avisos** (seção E) da última execução, com o critério e a sugestão; clicar leva à caixa. |
| RF-5126 | **Histórico** (seção F): as execuções do fluxo, comparação com a anterior e com a média. |
| RF-5127 | O painel lê os números de `GET /api/performance` (programa) e do relatório da execução (fluxo); aberto ou fechado, ele não muda a execução. |

### D. Mapa de calor

| ID | Requisito |
|----|-----------|
| RF-5131 | **Exibir → Mapa de calor**, desligado por padrão, com a métrica: **tempo**, **memória** (tamanho do resultado) ou **linhas**. |
| RF-5132 | Ligado, cada caixa executada ganha uma faixa e um halo na cor da escala; caixas não executadas ficam neutras. A escala é **relativa ao fluxo** (a caixa de maior valor no topo, por quantis), numa paleta sequencial de um tom só que funciona nos dois temas e para daltônicos; o valor de cada caixa está na dica. |
| RF-5133 | Uma **legenda** no canto do canvas diz a métrica, a escala (do menor ao maior valor, com unidades) e tem o × para desligar. Não cobre a barra do canvas nem o minimapa. |
| RF-5134 | O mapa de calor e o verso das caixas convivem: o verso usa a mesma cor na barra do valor escolhido. |

### E. Avisos de desempenho

Cada aviso tem um **critério escrito** (abaixo), mostra o número que o disparou e uma sugestão; aparece no verso da
caixa, no painel e no Log. Nada é heurística escondida.

| ID | Aviso | Critério | Sugestão |
|----|-------|----------|----------|
| RF-5141 | **Linhas se multiplicaram** | a maior saída com mais de 2× as linhas da maior entrada e pelo menos 100 mil linhas a mais, em qualquer caixa (o Join já explica a chave repetida). No Union, que empilha, a referência é a soma das entradas; a saída U do Join, que repete L, J e R, não dobra a conta (revisto na spec 060) | conferir a chave, tirar repetidos antes |
| RF-5142 | **Caixa dominante** | uma caixa com mais de 50% do tempo do fluxo e mais de 2 s | ver se dá para filtrar antes, ou usar o ponto de cache |
| RF-5143 | **Memória perto do limite** | pico do programa acima de 80% do limite de memória dos resultados | modo grande volume (spec 053), filtrar antes |
| RF-5144 | **Resultado foi para o disco** | resultado solto da memória durante a execução | normal em tabelas grandes; ponto de cache evita refazer |
| RF-5145 | **Mais lenta que de costume** | execução com mais de 2× a mediana das últimas 5 execuções e mais de 5 s a mais | ver o que mudou: fonte maior, caixa nova |
| RF-5146 | Os critérios ficam num lugar só (`engine/perf_warnings.py`), testados um a um, e no guia numa tabela. |

### F. Histórico de execuções (só local)

| ID | Requisito |
|----|-----------|
| RF-5151 | Toda execução **manual, agendada ou pela linha de comando** é registrada na pasta de dados deste computador (`<dados>/historico/<id do fluxo>.jsonl`), nunca no espaço da equipe nem no arquivo do fluxo. Execução automática ao abrir o fluxo, que só reaproveita o cache, não entra. |
| RF-5152 | **O que vai:** data e hora, origem (manual, agendada, linha de comando), duração, situação, pico, e por caixa: id, nome, tipo, tempo, pico, linhas de entrada e saída, tamanho do resultado, origem e situação. **Nunca:** valores, nomes de colunas, caminhos de arquivo, consultas, segredos. |
| RF-5153 | Até 200 execuções ou 5 MB por fluxo; passando disso, as mais antigas saem. Fluxo apagado da biblioteca leva o histórico junto. |
| RF-5154 | No painel: a lista das execuções com a duração num minigráfico, a comparação com a anterior ("esta levou o dobro") e com a mediana, e o detalhe de uma execução com a tabela das caixas. |
| RF-5155 | **Exportar** o histórico do fluxo em JSON ou CSV, e **Apagar o histórico** (com confirmação). |

### G. Medição de referência

| ID | Requisito |
|----|-----------|
| RF-5161 | `scripts/medir_motor.py` gera dados fixos (1 mi e 10 mi de linhas, sementes fixas, fora do repositório) e mede fluxos típicos: ler CSV e Parquet, filtrar, fórmula, Join, Summarize, Sort e gravar. Grava o resultado em `docs/desempenho/<versão>.json` (tempo, pico, CPU por caixa) e compara com a medição anterior, apontando o que piorou mais de 10%. |
| RF-5162 | A medição da 0.9.7 antes das specs 052 a 054 é a linha de base; cada uma delas registra a sua medição depois. |

### H. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5171 | Guia: capítulo **Desempenho** (verso da caixa, painel, mapa de calor, avisos com a tabela de critérios, histórico), prints nos dois temas e nas duas marcas. Atalhos e busca de comandos com os itens novos. |

## Critérios de aceite

- CA-01: com **Desempenho nas caixas** desligado, a caixa e a barra ficam iguais às da 0.9.6 (comparação de prints).
- CA-02: ligado, virar uma caixa mostra tempo, barra RAM/disco, pico com "~", linhas e origem; **Virar todas** vira e
  desvira todas; nada marca o fluxo como não salvo.
- CA-03: o painel mostra a memória do programa separada em RAM e disco, atualizada a cada segundo, e as 5 caixas
  mais lentas; clicar leva à caixa.
- CA-04: o mapa de calor pinta as caixas pela métrica escolhida, com legenda, nos dois temas.
- CA-05: um Join que multiplica 1 mi de linhas por 3 gera o aviso com os números; uma caixa com 70% do tempo gera o
  aviso de caixa dominante.
- CA-06: três execuções manuais aparecem no histórico, sem nenhum valor nem nome de coluna no arquivo.
- CA-07: medir custa no máximo 3% a mais no fluxo de referência.
