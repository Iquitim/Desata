# Spec 073: Tabela de PDF sem os valores do mês

Status: Aprovada · Versão 1.0.1 (correção na mesma versão) · Criada: 2026-12-15

## Contexto

Relato do usuário, em 2026-12-15:

> quando passei o programa para outro computador o extrador pdf da receita falhou na leitura de dois pdfs

Na outra máquina, o usuário marcou na Extração a tabela de indicadores da página 5 do relatório de julho. Ela vai da
linha ". VENDAS DE SERVIÇOS (PMS/IBGE) 2,01% 2,27%" para baixo. Julho ficou aprovado, mas agosto e setembro ficaram
"a revisar", com "não achei o cabeçalho da tabela". Não foi o computador nem o tamanho da página. Foram dois defeitos
da sugestão de tabela:

1. **O cabeçalho e o fim guardaram valores do mês.** A sugestão copiou "2,01%" e "2,27%" para o começo e
   "TOTAL 289.346" para o fim. Em agosto a mesma linha diz 0,86% e 2,13%, e o total é 235.566. O nome do indicador
   e a palavra TOTAL não mudam, mas o resto muda.
2. **O fim pulou a linha logo abaixo da tabela.** A tabela termina antes de "Destaques de Julho de 2026", na mesma
   página. Mas a sugestão prefere qualquer "TOTAL" depois da seleção, mesmo em outra página. Ela achou um na página
   7, e a tabela engoliu o texto das páginas 5 a 7.

Os rótulos de campo já trocam mês, ano e data por curingas (0.9.6). O começo, o fim e as linhas excluídas da tabela
não aceitam curinga, e a sugestão não os protege.

## Requisitos

| ID | Requisito |
|---|---|
| RF-7301 | O começo da tabela (cabeçalho), o fim e as linhas excluídas aceitam os curingas do rótulo: `[número]`, `[mês]`, `[ano]`, `[data]` e `[*]`. O início e o fim da seção dos campos também aceitam. Sem curinga, a comparação continua igual (palavra por palavra, sem acento, maiúscula nem pontuação nas pontas). |
| RF-7302 | A sugestão de tabela nunca guarda valor que muda de um PDF para outro: número, porcentagem, data, mês, ano e mês/ano ("JUN/26", "DEZ/25-JUN/26"). Vale ao criar a tabela, ao arrastar as bordas de cima e de baixo, na sugestão de onde termina e na sugestão de linhas para excluir. Nas pontas do texto, o valor sai: "TOTAL 289.346" vira "TOTAL". No meio, vira curinga: "Receita de julho de 2026 acumulada" vira "Receita de [mês] de [ano] acumulada". Parte do cabeçalho só com valores ("2,01%") sai do cabeçalho, desde que sobre ao menos uma parte com texto fixo. Se nada sobrar, o cabeçalho fica com os curingas. |
| RF-7303 | A sugestão de onde termina usa o que vem primeiro depois da última linha marcada: uma linha de total, ou, na mesma página, a primeira linha que não é dado (nota, título, rodapé). Um total só vale numa página seguinte quando a tabela vai até o fim da página. |
| RF-7304 | O conserto de uma extração já salva: quando o começo, o fim ou as linhas excluídas de uma tabela têm valores que mudam, o cartão da tabela mostra um aviso no mesmo estilo da sugestão de excluir. Exemplo: "O começo e o fim têm valores que mudam de um PDF para outro (2,01%, 289.346). Trocar por curingas?" O botão **Trocar** aplica a regra do RF-7302 numa só mudança, que o Ctrl+Z desfaz e o aviso de impacto mostra ("2 corrigidos"). |
| RF-7305 | Guia: o parágrafo dos curingas diz que eles valem também no começo, no fim e nas linhas excluídas da tabela, e que a sugestão já tira os valores do mês. Só texto, sem print novo. |

## Fora do escopo

- Escolher outro cabeçalho quando a seleção começa numa linha de dados. A primeira linha marcada continua sendo o
  cabeçalho, e a borda de cima arrastável continua sendo o jeito de trocar.
- Mudar extrações salvas sem a pessoa pedir. O RF-7304 só propõe.

## Critérios de aceite

1. No relatório de julho, marcar a tabela de indicadores da página 5 de ". VENDAS DE SERVIÇOS" até ". VALOR EM DÓLAR
   DAS IMPORTAÇÕES" sugere o começo sem "2,01%" e "2,27%" e o fim "Destaques de", e não "TOTAL 289.346". Com essa
   tabela, os três relatórios (julho, agosto e setembro) acham a tabela, com o mesmo número de linhas.
2. A extração como ficou na outra máquina (começo ". VENDAS DE SERVIÇOS (PMS/IBGE)", "2,01%", "2,27%"; fim
   "TOTAL 289.346") falha em agosto e setembro. Depois de **Trocar**, os três acham a tabela.
3. Fim `TOTAL [número]` acha "TOTAL 235.566 208.791 …". Cabeçalho `[mês] [ano]` acha "julho 2026".
4. Os cabeçalhos e fins de texto fixo de hoje ("VAR.", "PARTICIPAÇÃO", "Total geral", "SUBTOTAL [A]") continuam
   iguais, e os testes do leitor de PDF continuam passando.
5. O exemplo da Receita (a tabela "acumulado no ano") dá o mesmo resultado de antes nos três relatórios.
