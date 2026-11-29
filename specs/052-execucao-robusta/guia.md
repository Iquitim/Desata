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

*(Print de Parar / fila será adicionado na T07.)*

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
tempo ou limitar menos memória apenas para uma caixa pesada).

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

## Pendente para as próximas tarefas da spec 052
- **T05:** Retomar do último resultado válido e **Continuar de onde parou** (RF-5241..5244).
- **T06:** Fila do agendador, cache separado e marca no espaço da equipe (RF-5251..5255).
- **T07:** Fila na aba e na barra, **Sair da fila** e prints da fila e de Parar.
