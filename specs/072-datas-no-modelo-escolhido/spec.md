# Spec 072: As datas no modelo escolhido

Status: Aprovada · Versão 1.0.1 · Criada: 2026-12-14

## Contexto

Pedido do usuário, em 2026-12-14:

> assim como temos a opção de como queremos ver os numeros, com modelo de decimal virgula ou ponto, deviamos ter
> uma opção geral de como ver data ou data-hora no modelo brasileiro ou no estado unidense, isso configurado em
> exibir no menu superior

O separador decimal já é uma escolha geral (spec 038, Exibir › Números). As datas não são:

- A coluna de data e hora aparece como 08/12/2026 14:30 (spec 062).
- A coluna só de data aparece como veio da API, 2026-12-08.
- As datas do próprio programa ("modificado em", versões, comentários, agendamentos, catálogo) passam por cerca de
  58 chamadas com `pt-BR` fixo, espalhadas por 40 arquivos.

## Requisitos

| ID | Requisito |
|---|---|
| RF-7201 | **Exibir › Datas** é um submenu com duas opções, cada uma com o exemplo: **31/12/2026 14:30 · Brasil** (o padrão) e **12/31/2026 2:30 PM · Estados Unidos**. O valor atual aparece à direita, como em Números. A escolha fica guardada neste computador e vale na hora, sem recarregar. |
| RF-7202 | As colunas de data, data e hora e hora seguem a escolha na grade, na prévia, nos detalhes e no resumo da coluna e nas dicas das células. Brasil: 31/12/2026, 31/12/2026 14:30, 14:30. Estados Unidos: 12/31/2026, 12/31/2026 2:30 PM, 2:30 PM. Os segundos aparecem quando a coluna tem segundos (spec 062), nos dois modelos. |
| RF-7203 | As datas do próprio programa seguem a escolha: modificado em, lida em, última execução, versões, comentários, agendamentos, catálogo de dados públicos, feriados, Python aprovado e as demais. Nenhuma tela formata data com `pt-BR` fixo: tudo passa por um só lugar, conferido por teste. |
| RF-7204 | Os textos com data montados pelo servidor (a próxima execução do agendamento, os avisos do catálogo de dados públicos, os feriados de data única) seguem a escolha. A tela manda o modelo em cada pedido. |
| RF-7205 | Os eixos de data dos painéis seguem a escolha. O HTML exportado leva a escolha de quem exportou, como já faz com os números. |
| RF-7206 | Onde a data aparece por extenso ao lado do calendário (o filtro por data, por exemplo), o texto segue a escolha. Assim a pessoa confere o dia mesmo quando o calendário do Windows usa outro modelo. |
| RF-7207 | Guia: a seção de exibição mostra a opção, com print nos dois modelos e o que ela não muda. |
| RF-7208 | Adendo de 2026-12-15, pedido do usuário ("tem como colocar aquele formato iso tambem? que é por exemplo 2026-12-15?"): uma terceira opção, **2026-12-31 14:30 · ISO**. Data 2026-12-31, data e hora 2026-12-31 14:30, hora 14:30 (24 horas); sem o ano, 12-31. Vale em todos os lugares dos RF-7202 a RF-7206, no servidor (cabeçalho `iso`) e no HTML exportado. O campo de feriado fixo pede MM-DD. O texto por extenso continua por extenso, com a hora em 24 horas. |

## O que a escolha não muda

- **Os dados.** Os arquivos gravados, as fórmulas (`DateFormat`, `ToDate`) e a leitura de arquivos seguem como estão. A escolha é só de exibição, como a dos números.
- **O formato escolhido na coluna** (spec 050). Quem escolheu "dd/mm/aaaa" numa coluna continua vendo assim.
- **O calendário do campo de data.** O calendário é desenhado pelo Windows, no idioma do sistema. O texto ao lado dele segue a escolha (RF-7206).
- **Os textos relativos** ("há 2 dias", "amanhã, 07:00"). A data completa, quando aparece, segue a escolha.

## Critérios de aceite

1. Em Estados Unidos, a coluna Date 2026-12-31 aparece 12/31/2026; a Datetime 2026-12-31T14:30:00 aparece 12/31/2026 2:30 PM; a Time 14:30:15 aparece 2:30:15 PM.
2. Em Brasil, a coluna Date 2026-12-31 aparece 31/12/2026, e não mais 2026-12-31.
3. Trocar a escolha redesenha a grade aberta sem executar o fluxo de novo.
4. Nenhum arquivo da tela chama `toLocaleDateString`, `toLocaleTimeString` ou `toLocaleString` para data fora do módulo de datas (teste de qualidade do código).
5. A próxima execução do agendamento, com a escolha Estados Unidos, aparece como 12/15, 07:00 PM… e com Brasil como 15/12, 07:00.
6. O CSV gravado por um fluxo é o mesmo nos dois modelos.
7. Em ISO, a coluna Date 2026-12-31 aparece 2026-12-31; a Datetime 2026-12-31T14:30:00 aparece 2026-12-31 14:30; a próxima execução do agendamento aparece 12-15, 19:00; um feriado fixo de 9 de julho aparece "todo ano em 07-09".
