# Rascunho do guia — Spec 052: execução robusta (0.9.7)

> Rascunho acumulado durante as tarefas da spec 052. Vai para `docs/guia/guia.html` e para o Manual no fechamento
> da versão 0.9.7, depois de concluídas todas as specs (051 a 057).

## Parar no meio e gravação segura (T03 — RF-5221..5223)

### Para que serve
Quando um fluxo demora mais do que o esperado, clicar em **Parar** interrompe a execução sem corromper os arquivos
que já existiam na pasta de saída.

### Como funciona
- **Caixa isolada (processo separado):** clicar em **Parar** encerra a caixa imediatamente (em menos de 1 segundo) e
  marca as caixas seguintes como **não executado** (`Interrompido`). O programa continua aberto e pronto para rodar
  de novo.
- **Caixa no processo principal:** nem toda caixa pode ser interrompida no meio de um passo interno. Quando isso
  acontece, a barra de status mostra:
  > *Parando depois de &lt;nome da caixa&gt; (esta caixa não pode ser interrompida no meio) · 12 s*
  Assim que ela termina, o fluxo para e as caixas seguintes não executam. Em laços, o fluxo para antes da próxima
  volta.
- **Gravação sempre atômica no Output Data:** todos os formatos (**CSV**, **Parquet**, **JSON**, **Arrow** e
  **Excel**, inclusive com modelo e em "Adicionar planilha") gravam primeiro num arquivo temporário na mesma pasta e
  só substituem o arquivo final quando a gravação termina inteira. Parar ou sofrer uma falha no meio nunca deixa um
  arquivo pela metade nem estraga uma versão anterior.

### Dica
- Se uma caixa pesada (como **Join**, **Sort**, **Summarize** ou **SQL**) costuma demorar e você quer poder parar na
  hora, marque **Rodar isolada** no grupo **Avançado** dela.

- **Print:** `parar-no-meio.png` (barra de status com *"Parando depois de Consolidação SQL (esta caixa não pode ser
  interrompida no meio) · ..."* e o botão **Parando…**).

---

## Limites de tempo e de memória (T04 — RF-5231..5234)

### Para que serve
Evita que uma consulta ou transformação inesperadamente grande trave o computador ou fique rodando por horas sem
ninguém notar. Quando uma caixa passa do limite, só ela para — com o motivo, o pico medido e a sugestão do que
fazer — e o programa continua aberto.

### Passo a passo: limites do fluxo
1. Clique na seta ao lado do botão **Executar** (ou abra **Arquivo › Execução do fluxo…**, ou busque por
   *Execução do fluxo* em `Ctrl+K`).
2. Escolha o **Tempo máximo do fluxo** (atalhos de *Sem limite*, *5 min*, *15 min*, *30 min*, *2 h* ou o valor em
   minutos).
3. Escolha a **Memória máxima por caixa** (atalhos de *Padrão (½ da RAM)*, *1 GB*, *2 GB*, *4 GB*, *8 GB* ou o valor
   em MB).
4. Clique em **Aplicar**. Um ponto discreto na seta do botão **Executar** indica que o fluxo usa limites próprios.
   Para voltar ao padrão, abra o diálogo e clique em **Restaurar padrão**.

- **Print:** `execucao-fluxo.png` (diálogo **Execução do fluxo** com 15 min e 2 GB escolhidos e o resumo "Neste fluxo:").

### Passo a passo: limites de uma caixa específica e Rodar isolada
1. Selecione a caixa no canvas e abra a aba **Configurar**.
2. Expanda a seção **Avançado** no final do formulário.
3. Ajuste **Tempo máximo (segundos)**, **Memória máxima (MB)** ou ligue **Rodar isolada**.

Os limites configurados no **Avançado** de uma caixa **valem mais que os do fluxo** (por exemplo, você pode dar mais
tempo ou limitar menos memória apenas para uma caixa pesada). Quando a caixa tem limite próprio e é de um tipo que
pode rodar isolado, ela roda em processo separado automaticamente para o limite valer na hora — o painel avisa logo
abaixo dos limites. O limite do fluxo inteiro não isola as caixas.

- **Print:** `caixa-limites-avancado.png` (painel **Configurar** com a seção **Avançado** aberta mostrando Tempo
  máximo, Memória máxima e Rodar isolada).

### Padrões e diferenças entre caixa isolada e processo principal
- **Tempo máximo padrão:** na tela, **sem limite**; em execuções agendadas, **2 horas por fluxo** (ajustável em cada
  agendamento).
- **Memória padrão:** na caixa isolada, **metade da memória RAM** do computador.
- **Caixa isolada:** o teto de memória e o tempo máximo são aplicados pelo sistema operacional no processo separado —
  o pico mostrado é **exato** (ex.: `pico 2,3 GB`) e a caixa é encerrada na hora se passar do limite.
- **Processo principal:** a memória é acompanhada pelo amostrador do programa considerando apenas **o quanto esta
  caixa subiu** acima da memória já usada pelo programa; o pico é aproximado e aparece com `~` (ex.: `pico ~2,3 GB`),
  e a caixa para no próximo ponto seguro.

### Quando uma caixa passa do limite
A caixa fica marcada com erro, explicando o limite atingido e sugerindo filtrar linhas, escolher só as colunas
necessárias ou aumentar o limite, com o botão **Mudar o limite** logo abaixo (que abre o **Avançado** da caixa ou
**Execução do fluxo…**, conforme qual limite foi atingido).

- **Print:** `limite-erro.png` (painel **Configurar** com o aviso de limite de memória atingido e o botão **Mudar o
  limite**).

*(Nota: o seletor de **Modo de execução** entra neste diálogo na spec 053 T04, e o **Perfil** na spec 054 T06.)*

---

## Retomar do último resultado válido e Continuar de onde parou (T05 — RF-5241..5244)

### Para que serve
Quando um fluxo grande falha na 8ª caixa, é parado no meio ou o programa fecha antes de terminar, você não precisa
esperar o começo do fluxo rodar tudo de novo. O resultado de cada caixa concluída já fica guardado em disco e é
reaproveitado automaticamente.

### Como funciona ao reabrir o programa
1. Cada caixa concluída grava suas saídas em disco (formato Arrow) e atualiza o índice do fluxo (`indice.json`) de
   forma atômica — uma queda de energia ou parada no meio nunca deixa o índice pela metade.
2. Quando você reabre o programa e executa o fluxo de novo, ele lê apenas o índice (sem carregar todas as tabelas para
   a memória de uma vez) e só busca do disco o que cada caixa realmente precisa.
3. As caixas já concluídas e que não mudaram aparecem como **reaproveitadas do disco**, indicando a hora da execução
   anterior (por exemplo: *do disco, da execução de 14:32*) no painel **Configurar**, na dica da caixa no canvas e na
   aba **Log**.
4. Se você alterar uma caixa no meio do fluxo, as anteriores continuam reaproveitadas e apenas a caixa alterada e as
   seguintes executam de novo.

- **Print:** `retomar-disco.png` (painel **Configurar** de uma caixa reaproveitada do disco mostrando *do disco, da
  execução de 14:32*).

### Passo a passo: Continuar de onde parou
Quando uma execução termina com erro ou é parada depois de já ter concluído caixas anteriores:
1. Corrija o problema na caixa que falhou (por exemplo, ajuste uma fórmula, um filtro ou um limite).
2. Clique em **Continuar de onde parou** — o botão aparece em três lugares:
   - no topo do menu da seta ao lado de **Executar**;
   - no card de aviso que surge ao terminar com erro ou parada;
   - diretamente no aviso de erro do painel **Configurar** da caixa selecionada.
3. O fluxo reaproveita tudo o que já tinha terminado bem (inclusive **Output Data** que já tinha gravado antes da
   falha, sem gravar duas vezes) e executa só a partir do ponto em que parou.

- **Print:** `retomar-continuar.png` (fluxo parado com erro mostrando **Continuar de onde parou** no menu do botão
  **Executar**, no painel da caixa e no card de aviso).

### Segurança, espaço em disco e limpeza do cache
- **Arquivo estragado nunca trava o fluxo:** se um arquivo do cache ou o `indice.json` ficar corrompido, o programa
  descarta apenas o que estragou, registra um aviso no **Log** e refaz a caixa automaticamente.
- **Limite em disco:** o cache em disco tem limite padrão de **4 GB** (ajustável pela variável `PRODATA_CACHE_DISK_MB`).
  Quando o limite é atingido, o programa remove automaticamente as caixas mais antigas do disco e do índice.
- **Limpar o cache manualmente:** abra a seta ao lado de **Executar** e clique em **Limpar o cache deste fluxo** para
  forçar tudo a rodar do zero na próxima execução.

---

## Fila do agendador, cache separado e tempo máximo no agendado (T06 — RF-5251..5255)

### Para que serve
Quando vários fluxos estão agendados para o mesmo horário (por exemplo, todos às 06:00), eles não disputam a memória
do computador ao mesmo tempo nem interferem no que você está fazendo na tela aberta.

### Como funciona
- **Fila de agendamentos:** por padrão roda **1 agendamento por vez** neste computador, em ordem de chegada. Em
  **Arquivo › Agendamentos…**, você pode ajustar de **1 a 4** execuções ao mesmo tempo. Quem espera aparece com o selo
  **na fila**, e o histórico registra quanto tempo esperou (por exemplo: *esperou 12 min na fila*).
- **Cache separado:** execuções agendadas usam sua própria pasta de cache (`<cache>/agendado/`), sem apagar nem
  misturar com o cache da tela aberta.
- **Mesmo fluxo na tela e no agendado:** se você estiver rodando um fluxo na tela na hora em que o agendamento dele
  dispara, o agendado espera a tela terminar (e vice-versa), avisando dos dois lados.
- **Espaço da equipe:** ao rodar um agendamento de fluxo do espaço, o computador grava uma marca assinada **rodando**
  com validade igual ao tempo máximo do fluxo. Se outro computador tentar rodar o mesmo agendamento ao mesmo tempo, ele
  vê quem está rodando e desde quando, e não duplica a execução. Se o computador desligar no meio, a marca vence após o
  tempo máximo e não trava os dias seguintes.
- **Tempo máximo no agendado (vigia):** todo agendamento tem um **Tempo máximo** (padrão **2 horas**, ajustável em
  **Opções** do agendamento). Se o fluxo passar desse prazo — mesmo com uma caixa pesada travada no processo
  principal —, o vigia encerra a execução, grava *"Passou do tempo máximo de 2 h."* no histórico e o aviso de falha
  dos agendamentos mostra o motivo ao abrir o programa.

---

## Fila de execução entre abas e Sair da fila (T07 — RF-5201..5204)

### Para que serve
Enquanto um fluxo pesado está rodando numa aba, o programa continua livre: você pode trocar de aba, consultar
resultados já guardados, editar outro fluxo ou abrir a vista **SQL** sem esperar o primeiro terminar.

### Como funciona
1. Se você clicar em **Executar** numa segunda aba enquanto a primeira ainda está rodando, o segundo fluxo entra numa
   **fila visível**:
   - a primeira aba mostra o selo **rodando**;
   - a segunda aba mostra o selo **na fila**;
   - a barra de status mostra *"Na fila: 1º, depois de Vendas do mês"*;
   - o botão **Executar** vira **Sair da fila**.
2. A fila segue a ordem de chegada, e uma execução **manual** (pedida por você) passa na frente de uma execução
   **automática** (a que roda ao abrir uma aba).
3. Para desistir antes de começar, clique em **Sair da fila** — o fluxo sai da fila sem afetar o que está rodando.
4. Assim que o fluxo da frente termina (ou é parado), o seguinte sai da fila e começa automaticamente.

- **Print:** `fila-execucao.png` (aba **Vendas do mês** rodando, aba **Relatório** com selo **na fila**, resultados
  anteriores acessíveis, barra *"Na fila: 1º, depois de Vendas do mês"* e botão **Sair da fila**).

---

*Rascunho completo da spec 052 (T03 a T07). Vai para `docs/guia/guia.html` e para o Manual no fechamento da 0.9.7.*
