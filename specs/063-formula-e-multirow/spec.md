# Spec 063: Formula que enxerga as colunas de cima, e Multi-Row com várias colunas e qualquer distância

Status: Rascunho · Versão 1.0.0 · Criada: 2026-12-09

## Contexto

Pedido do usuário em 2026-12-09, para a 1.0.0:

> 3) Na caixinha formula, quando eu crio uma nova coluna e vou criar uma nova embaixo ou mesmo modificar, a que eu
> criei em cima não reflete e poderia refletir.
> 4) Permitir criar/modificar mais de uma coluna no multirow e também permitir mais do que só a linha imediatamente
> acima ou imediatamente abaixo, ou seja, poder parametrizar +1, +2, -1, -2, etc.

Situação conferida em 2026-12-09:

- **Formula:**
  - o motor já aplica as fórmulas em ordem, e uma fórmula pode usar a coluna criada pela de cima;
  - a tela não acompanha isso, porque o editor de cada fórmula recebe só as colunas da **entrada** da caixa;
  - por isso, a coluna criada em cima não aparece no autocompletar (Ctrl+Espaço) nem na lista de colunas do
    assistente, fica com a cor de "coluna desconhecida" e é marcada como erro na validação ("Expressão válida" não
    aparece);
  - ela também não aparece em "Coluna a alterar", quando a fórmula de baixo quer mudar a coluna criada em cima;
  - renomear a coluna de cima deixa as fórmulas de baixo apontando para o nome antigo, sem aviso.
- **Multi-Row Formula:**
  - cria ou altera **uma** coluna por caixa. Para três colunas, são três caixas em fila, cada uma com a mesma ordenação
    e o mesmo agrupamento repetidos;
  - o motor já aceita `[Row-2:coluna]`, `[Row+3:coluna]` e qualquer distância até 100 linhas, e as receitas guiadas têm
    "Quantas linhas de distância";
  - mas, na expressão livre, a barra só tem os botões **Linha anterior** ([Row-1:…]) e **Linha seguinte**
    ([Row+1:…]). Quem não conhece a sintaxe não descobre que pode usar −2 ou +3;
  - existe a Multi-Field Formula, mas ela aplica **a mesma** fórmula a várias colunas e não olha outras linhas.

## Requisitos

### A. Formula

| ID | Requisito |
|---|---|
| RF-6301 | Cada fórmula enxerga as colunas da entrada **mais as colunas criadas pelas fórmulas de cima**, com o tipo que cada uma vai ter. Isso vale no autocompletar, na lista de colunas do assistente, na cor da coluna no editor, na validação e no editor grande (spec 010). A coluna criada em cima aparece marcada como "criada na fórmula 2". |
| RF-6302 | "Coluna a alterar" lista as colunas da entrada e as criadas pelas fórmulas de cima. Uma fórmula **não** enxerga as colunas criadas pelas de **baixo**: a ordem de execução é a da tela, e a dica diz isso. Uma referência a uma coluna criada mais abaixo é erro claro ("[margem] só existe a partir da fórmula 4: suba esta fórmula ou mude a ordem"). |
| RF-6303 | Renomear a coluna nova de uma fórmula atualiza as referências a ela nas fórmulas de baixo e mostra quantas foram trocadas, com **Desfazer**. Remover uma fórmula cuja coluna é usada mais abaixo avisa quais fórmulas ficam com erro, antes de remover. |
| RF-6304 | As fórmulas podem ser **reordenadas** arrastando ou com subir e descer. Ao mudar a ordem, a validação de todas é refeita na hora, e uma fórmula que passou a citar uma coluna ainda não criada fica marcada com o erro do RF-6302. |
| RF-6305 | Cada fórmula mostra a **prévia** do resultado em algumas linhas da entrada real (quando a caixa de cima já executou), já com o efeito das fórmulas de cima. Mudar a fórmula 1 atualiza a prévia da 2. |
| RF-6306 | O esquema da saída da caixa, visto pelas caixas de baixo antes de executar, já inclui as colunas criadas, com o tipo de cada uma. Assim, uma caixa de baixo oferece a coluna nova sem precisar executar antes. |

### B. Multi-Row com várias colunas

| ID | Requisito |
|---|---|
| RF-6311 | A Multi-Row Formula aceita **várias fórmulas** na mesma caixa, como a Formula. Cada fórmula tem seu destino (coluna nova ou existente), tipo, receita ou expressão. A **ordenação**, o **agrupamento** e o "valor da linha que não existe" ficam na caixa e valem para todas. |
| RF-6312 | As fórmulas executam em ordem. Uma fórmula usa, na linha atual e nas vizinhas, as colunas criadas ou alteradas pelas de cima, já calculadas. Uma fórmula que cita a **própria** coluna em outra linha ([Row-1:saldo] em `saldo`) continua usando o valor já calculado, como hoje. |
| RF-6313 | As receitas guiadas (preencher para baixo, diferença, variação, anterior, seguinte, mudou, média e soma móvel) existem em cada fórmula. Dá para ter, na mesma caixa, uma fórmula com "Preencher para baixo" e outra com expressão livre. |
| RF-6314 | Valem para a Multi-Row as mesmas regras de colunas vistas, renomear, remover, reordenar e prévia dos RF-6301 a RF-6305. |
| RF-6315 | Um fluxo salvo com a Multi-Row de uma coluna só abre igual, como uma caixa com uma fórmula, e dá o mesmo resultado. O arquivo do fluxo antigo continua sendo lido. |
| RF-6316 | O SQL gerado (spec 027) aplica as fórmulas em ordem, com o mesmo resultado do motor no DuckDB (teste de equivalência); no T-SQL e no Spark SQL, convertido e marcado como não conferido, como hoje. A fórmula que cita a própria coluna em outra linha segue a regra de hoje do SQL. |

### C. Qualquer distância, sem decorar a sintaxe

| ID | Requisito |
|---|---|
| RF-6321 | Na expressão livre, a barra troca os botões de "Linha anterior" e "Linha seguinte" por um botão **Outra linha**. Ele abre um seletor com a **direção** (acima ou abaixo), a **distância** (1, 2, 3… até 100, com setas e digitável) e a **coluna**, e mostra o que vai ser inserido ("[Row-2:valor], o valor de 2 linhas acima"). |
| RF-6322 | O seletor mostra uma régua com a linha atual e as vizinhas (−3 … +3), com a linha escolhida destacada, no estilo dos esquemas das receitas. Assim, a pessoa vê de qual linha vem o valor. |
| RF-6323 | No editor, cada referência de linha mostra uma dica ao passar o mouse ("2 linhas acima, no mesmo grupo"). Uma distância acima de 100 ou igual a zero é erro em português, antes de executar. |
| RF-6324 | As receitas que comparam com outra linha (diferença, variação, anterior, seguinte, mudou) aceitam também **a linha de baixo**, com um campo de direção. Por exemplo, "diferença para 2 linhas abaixo". |
| RF-6325 | O verso da caixa (o que fez em números) diz, por fórmula, quantas linhas ficaram sem a vizinha (início ou fim de cada grupo) e por isso receberam o "valor da linha que não existe". |

### D. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6331 | Testes do motor: fórmula que usa a coluna da de cima; referência a coluna de baixo dá erro; renomear propaga; várias fórmulas na Multi-Row, com encadeamento entre elas; −2 e +3 com grupos; fluxo antigo de uma fórmula dá o mesmo resultado. Prova por mutação na ordem de execução e na distância. |
| RF-6332 | Conferência de tela nas duas marcas: o autocompletar com a coluna de cima, o renomear com Desfazer, a Multi-Row com duas fórmulas e o seletor **Outra linha**. |
| RF-6333 | O guia atualiza as seções da Formula e da Multi-Row, com print das colunas de cima no autocompletar, da Multi-Row com várias fórmulas e do seletor **Outra linha**. |

## Fora do escopo

- Referência a uma linha por condição ("a última linha em que status = 'aberto'"). Isso é Running Total ou Estado por
  período, e continua lá.
- Distância vinda de uma coluna ([Row-[n]:valor]). A distância é um número fixo na fórmula.

## Critérios de aceite

1. Na Formula, a fórmula 2 escreve `[margem] * 2`, sendo `margem` criada na fórmula 1. O autocompletar oferece
   `margem`, o editor não a marca como desconhecida e aparece "Expressão válida".
2. Renomear `margem` para `margem_bruta` na fórmula 1 troca a referência na fórmula 2, e Desfazer volta.
3. Uma Multi-Row com duas fórmulas, `anterior = [Row-2:valor]` e `delta = [valor] - [anterior]`, agrupada por `uf`,
   dá o mesmo resultado que duas caixas em fila.
4. O seletor **Outra linha** com "acima, 3, valor" insere `[Row-3:valor]`.
5. Um fluxo da 0.9.8 com uma Multi-Row abre na 1.0.0 e dá o mesmo resultado.
