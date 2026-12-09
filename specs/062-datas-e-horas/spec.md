# Spec 062: datas com hora, horas e durações

Status: Rascunho · Versão 1.0.0 · Criada: 2026-12-09

## Contexto

Pedido do usuário em 2026-12-09, para a 1.0.0:

> 1) O programa não lida bem com horários, seja para mostrar, para fazer operações, etc. Preciso que isso seja revisto,
> até mesmo ter caixa se fizer sentido, sempre respeitando a UX e a experiência geral do usuário.
> 2) Trabalhar melhor com datas que tem horário, também não trabalha bem nesse sentido.

Situação conferida em 2026-12-09, com um CSV de teste e as fórmulas:

- A **leitura** do CSV já reconhece "08/12/2026 14:30" e "2026-12-08T14:30:00" como data e hora, e "14:30" como hora.
  Mas uma **duração** como "10:00:00" (tempo de atendimento) vira hora do dia, e "26:30:00" não é lida.
- **Mostrar:**
  - a grade mostra a data e hora como o texto técnico ("2026-12-08T14:30:00");
  - a duração aparece como número de segundos;
  - o tipo "Time" aparece em inglês, porque só Data e "data e hora" têm rótulo em português;
  - os formatos de coluna só oferecem padrões de data.
- **Converter:** o Select, a Formula e a Multi-Row só oferecem Inteiro, Decimal, Texto, Booleano e Data. Não dá para
  converter texto em data e hora, em hora ou em duração. A Formula com tipo "Data" corta a hora.
- **Fórmulas** com hora:
  - `Date_Diff('hora', …)` e `Date_Diff('minuto', …)` dão erro técnico em inglês ("extract specifier not recognized");
  - `DateTrunc('hora', …)` dá o mesmo erro;
  - `DateAdd([data_hora], 2, 'hora')` devolve **vazio, sem aviso**, e troca o tipo para data;
  - `DateParse([texto], '%d/%m/%Y %H:%M')` devolve **vazio, sem aviso**;
  - não existem `ToTime`, `Second`, juntar uma data com uma hora, nem tirar só a data ou só a hora de uma data e hora.
- O **Filter básico** compara a data e hora pelo dia quando a pessoa digita só a data, o que está certo. Mas não
  oferece hora (entre 08:00 e 18:00, últimas N horas) e não sabe filtrar uma coluna de hora.
- Não há caixa para as perguntas comuns sobre tempo: quanto tempo levou, em horário comercial ou não, em que faixa de
  horário, juntar a data de uma coluna com a hora de outra, arredondar para a hora ou para 15 minutos.

## Princípios desta spec

- **Quatro tipos de tempo**, com o mesmo nome em toda a tela:
  - **Data** (08/12/2026);
  - **Data e hora** (08/12/2026 14:30);
  - **Hora** (14:30, uma hora do dia);
  - **Duração** (1:15:00, quanto tempo durou; pode passar de 24 horas).
- **Brasileiro por padrão:** dd/mm/aaaa, 24 horas, segundos só quando algum valor tem segundos.
- **Nunca vazio em silêncio.** Unidade desconhecida, formato que não casa ou conversão que perde a hora é um erro em
  português, ou um aviso com a contagem e exemplos, como na conversão de números (spec 018).
- **O mesmo resultado no SQL gerado** em DuckDB, conferido como nas outras fórmulas (o T-SQL e o Spark SQL seguem marcados como não conferidos).

## Requisitos

### A. Os tipos e a leitura

| ID | Requisito |
|---|---|
| RF-6201 | Os quatro tipos têm rótulo curto e nome por extenso em toda a interface: grade, cabeçalho, Select, painel de colunas, prévia, Browse e dicas. Rótulos: "data", "data/hora", "hora" e "duração". Nenhum tipo aparece com o nome técnico em inglês. |
| RF-6202 | Na leitura de CSV e texto, uma coluna no formato hh:mm ou hh:mm:ss vira **Duração** quando algum valor passa de 23:59:59 ou é negativo, ou quando o nome da coluna indica tempo gasto ("duração", "tempo", "tma", "tme", "sla", "espera", "permanência", com ou sem acento). Nos outros casos, vira **Hora**. A nota da leitura diz o que foi escolhido e como trocar. |
| RF-6203 | Datas com hora em formatos comuns também são lidas: "08/12/2026 14h30", "08/12/2026 2:30 PM", "2026-12-08 14:30:00.123" e ISO com fuso ("…-03:00", "…Z"). Um valor com fuso é convertido para o horário do computador, e a nota da leitura avisa ("convertido de UTC para o horário de Brasília"). |
| RF-6204 | No Excel, a célula de hora (fração do dia, com formato de hora) vira Hora. A célula com formato de duração ("[h]:mm:ss") vira Duração. A célula de data com hora diferente de 00:00 vira Data e hora. A coluna em que todas as horas são 00:00 continua Data. |
| RF-6205 | O Select converte para **Data e hora**, **Hora** e **Duração**, entendendo os formatos do RF-6203, "14h30", "1:30" (duração) e número de horas ou de minutos (com a unidade escolhida). Mostra quantos valores não converteram e exemplos, como já faz com números (spec 018). |
| RF-6206 | Converter Data e hora em Data avisa que a hora será descartada e mostra quantas linhas tinham hora diferente de 00:00. |

### B. Mostrar

| ID | Requisito |
|---|---|
| RF-6211 | Sem formato escolhido, a grade, o Browse, a prévia e os detalhes da coluna mostram: Data e hora como "08/12/2026 14:30" ("…14:30:15" quando a coluna tem segundos); Hora como "14:30"; Duração como "1:15:00", passando de 24 horas ("26:30:00"), com a dica por extenso ("1 dia, 2 h 30 min"). |
| RF-6212 | Os **formatos de coluna** (spec 038) ganham padrões de hora e de duração: "14:30", "14:30:15", "2:30 PM", "1:15:00", "75 min", "1,25 h", "1 dia 2 h". A data e hora ganha "08/12/2026 14:30", "08/12 14h", "seg 08/12 14:30" e "há 3 horas". |
| RF-6213 | No **Output Data**, o Excel recebe os tipos nativos com formato brasileiro: data e hora como "dd/mm/aaaa hh:mm", hora como "hh:mm" e duração como "[h]:mm:ss". Assim, somar uma duração no Excel funciona. CSV e texto gravam no formato escolhido (ISO, que é o padrão, ou brasileiro). Parquet e banco gravam o tipo nativo. |
| RF-6214 | Nos gráficos e no dashboard, um eixo de data e hora se agrupa por hora, dia, semana ou mês, sem mostrar o texto técnico. Uma Duração pode ser somada e tirada a média, e aparece no formato de duração. |

### C. Fórmulas

| ID | Requisito |
|---|---|
| RF-6221 | `Date_Diff`, `DateAdd` e `DateTrunc` aceitam as unidades 'hora', 'minuto' e 'segundo', além das de hoje, com e sem acento, no singular e no plural. `DateTrunc` aceita também '15 minutos' e '30 minutos'. Uma unidade desconhecida é erro em português, que lista as aceitas. |
| RF-6222 | `DateAdd` mantém o tipo: data e hora continua data e hora, e somar horas a uma Data a transforma em Data e hora. Nunca devolve vazio porque o tipo não combinou. |
| RF-6223 | `DateParse` devolve Data e hora quando o formato tem hora (%H, %M, %S, %I %p), e Data quando não tem. |
| RF-6224 | Funções novas, com documentação, exemplo e assistente da Formula (spec 010): **ToTime**(texto), **ToDuration**(texto ou número, unidade), **Second**(valor), **DateOf**(data e hora) para só a data, **TimeOf**(data e hora) para só a hora, **DateTime**(data, hora) para juntar, **DurationBetween**(início, fim) e **TotalHours**, **TotalMinutes** e **TotalSeconds**(duração). |
| RF-6225 | A Formula e a Multi-Row oferecem os tipos **Data e hora**, **Hora** e **Duração** no Tipo do resultado. Com o tipo "Automático", uma expressão de data e hora continua data e hora, sem perder a hora. |
| RF-6226 | Contas entre os tipos dão o que se espera, ou um erro claro: data e hora − data e hora = duração; data e hora + duração = data e hora; duração + duração = duração; duração × número = duração; e comparar data e hora com data compara pelo dia, como no Filter. |
| RF-6227 | O SQL gerado em DuckDB dá o mesmo resultado do motor para todas as funções e contas desta seção, conferido pelo teste de equivalência (spec 027). No T-SQL e no Spark SQL do Fabric vale a regra de hoje: o texto é convertido e sai marcado como **não conferido**, e uma função do programa sem tradução fica listada no aviso do bloco, nunca cortada em silêncio. |

### D. Filtrar, ordenar, agrupar e juntar

| ID | Requisito |
|---|---|
| RF-6231 | O **Filter básico** numa coluna de data e hora tem estas opções: **no dia**, **antes de** e **depois de** (data, ou data e hora), **entre** duas datas e horas, **nas últimas N horas, dias ou meses**, **hoje**, **ontem** e **neste mês**. Também filtra **pela hora do dia** (entre 08:00 e 18:00). O campo de valor tem calendário com hora. |
| RF-6232 | O Filter básico numa coluna **Hora** aceita igual, antes, depois e entre. "Entre 22:00 e 06:00" atravessa a meia-noite e pega as 22:00, as 02:00 e as 05:59. Numa coluna **Duração**, aceita maior que, menor que e entre, com o valor digitado como "1:30" ou "90 min". |
| RF-6233 | Sort, Unique, Summarize (Mín., Máx., Contar) e Join funcionam nos quatro tipos. A Summarize **soma** e tira a **média** de Duração. No Join entre Data e Data e hora, o programa avisa que as horas não vão casar com o dia e oferece **juntar pelo dia** (usa só a data da coluna com hora). |

### E. Caixa Data e hora

Uma caixa guiada para as perguntas comuns sobre tempo, no padrão das receitas da Multi-Row: cartões com a pergunta,
os campos que a pergunta precisa e a prévia do resultado em linhas reais.

| ID | Requisito |
|---|---|
| RF-6241 | Caixa nova **DateTime** ("Data e hora"), categoria Preparar, com uma entrada e uma saída. Escolhe-se um cartão: **Converter texto em data/hora**, **Separar em partes**, **Quanto tempo entre duas**, **Somar ou tirar tempo**, **Arredondar**, **Juntar data e hora**, **Faixa de horário** ou **Horário comercial**. |
| RF-6242 | **Converter texto em data/hora** detecta o formato nas primeiras linhas e mostra o formato achado com três exemplos convertidos. A pessoa troca o formato numa lista de formatos comuns ou escreve um. A prévia conta os valores que não converteram e mostra exemplos. Escolhe-se o tipo do resultado (Data, Data e hora, Hora ou Duração). |
| RF-6243 | **Separar em partes** cria, com uma caixa de seleção por parte, as colunas: data, hora, ano, mês, nome do mês, dia, dia da semana, nome do dia, semana do ano, trimestre, hora do dia (0–23), minuto e "ano-mês". Os nomes das colunas novas vêm sugeridos (`data_hora_dia`) e podem ser trocados. |
| RF-6244 | **Quanto tempo entre duas** recebe o início e o fim (colunas, ou "agora") e dá o resultado em minutos, horas, dias ou como Duração. Tem a opção de contar só os **dias úteis** (sem fins de semana e feriados, com os feriados do programa, spec 049). Fim antes do início dá valor negativo, e a prévia mostra quantas linhas ficaram assim. |
| RF-6245 | **Somar ou tirar tempo** soma uma quantidade fixa ou de uma coluna, em segundos, minutos, horas, dias, dias úteis, semanas, meses ou anos. |
| RF-6246 | **Arredondar** leva cada data e hora ao início do período (minuto, 5, 15 ou 30 minutos, hora, dia, semana, mês) ou ao período mais próximo. Serve para agrupar por hora ou por quarto de hora. |
| RF-6247 | **Juntar data e hora** junta uma coluna Data e uma coluna Hora (ou texto de hora) numa Data e hora. Se a hora estiver vazia, a pessoa escolhe: 00:00 ou resultado vazio. |
| RF-6248 | **Faixa de horário** classifica a hora do dia em faixas com nome, editáveis numa tabela (padrão: Madrugada 00–06, Manhã 06–12, Tarde 12–18, Noite 18–24). As faixas não podem se sobrepor nem deixar buraco, e o editor mostra a régua das 24 horas. |
| RF-6249 | **Horário comercial** recebe o expediente (padrão: seg–sex, 08:00–18:00, editável por dia da semana, com intervalo de almoço opcional) e dá, à escolha: **dentro ou fora** do expediente (para uma data e hora); ou o **tempo útil entre duas datas e horas** (só o que caiu dentro do expediente, sem feriados). O tempo útil serve para contar SLA, como o de chamados do Jira. |
| RF-6250 | Cada cartão gera o SQL equivalente (spec 027) quando o fluxo é exportado para SQL. O que não tem equivalente (dias úteis com a lista de feriados) leva a lista de feriados como tabela no SQL, e não é cortado em silêncio. A caixa tem esquema no Designer, dica, verso (o que fez em números) e explicação, como as outras caixas guiadas. |

### F. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6261 | Testes do motor para cada RF das seções A a E, com prova por mutação nos pontos de risco: duração lida como hora, hora perdida no DateAdd, a meia-noite na faixa "22:00–06:00", o tempo útil com almoço e feriado, e o fuso. |
| RF-6262 | Conferência de tela nas duas marcas: os rótulos dos tipos, a grade, o formato de coluna, o Filter com hora e os oito cartões da caixa Data e hora com a prévia. |
| RF-6263 | O guia ganha a seção "Datas, horas e durações", com o esquema dos quatro tipos, a caixa Data e hora com os oito cartões (um print de cada um nos dois temas), o Filter com hora e as funções novas na tabela das fórmulas. O `contexto-ia.md` é regerado. |

## Fora do escopo

- **Fusos horários guardados na coluna.** O programa trabalha no horário do computador. Um valor com fuso é convertido
  na leitura (RF-6203), mas a coluna não guarda o fuso.
- Calendários de expediente diferentes por pessoa ou por equipe, além do que a caixa recebe (RF-6249).
- Detectar sozinho o formato de datas americanas (mm/dd). Continua valendo o padrão brasileiro, e o formato americano é
  escolhido na conversão (RF-6242).

## Critérios de aceite

1. O CSV de teste da auditoria lê "10:00:00" na coluna `duracao` como Duração, e "14:30" como Hora.
2. A grade mostra "08/12/2026 14:30", "14:30" e "1:15:00". Somar a duração na Summarize dá "11:15:00" para "10:00:00 +
   1:15:00".
3. `DateAdd([data_hora], 2, 'hora')`, `Date_Diff('minuto', a, b)` e `DateTrunc('hora', x)` dão o resultado certo no
   motor e no SQL do DuckDB. Uma unidade inventada dá erro em português.
4. Na caixa Data e hora, o tempo útil entre sexta 17:00 e segunda 09:00, no expediente 08–18, dá 2 horas.
5. O Filter "entre 22:00 e 06:00" numa coluna Hora pega 23:10 e 03:00, e não pega 12:00.
6. O Excel gravado pelo Output Data abre a duração como "[h]:mm:ss", e a soma da coluna no Excel dá o mesmo que no
   programa.
