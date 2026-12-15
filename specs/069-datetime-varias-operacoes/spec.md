# Spec 069: DateTime com várias operações e conta com duração

Status: Aprovada · Versão 1.0.1 · Criada: 2026-12-14

## Contexto

Retorno de uso da 1.0.0, em 2026-12-14:

> 1) Na ferramenta multirow, quando clico em expandir e coloco para adicionar as linhas especiais (+1,-1, etc) a tela
> corta e não consigo colocar, somente no modo não expandido
> 2) Na ferramenta date time só consigo executar uma operação, se eu precisar colocar mais coisas preciso empilhar
> caixas datetime
> 3) Não consigo adicionar ou remover tempo de duração e muitas vezes preciso fazer isso

Situação conferida no código e na tela:

- **Outra linha:** o seletor mede 394 px, mas a conta da posição reserva 330. Na janela expandida o botão da barra fica
  mais baixo, e o **Inserir** cai para fora da tela (medido em 1440×900, 1280×720 e 1100×620). É correção de defeito.
- **DateTime:** a caixa tem um cartão só. Converter, separar e somar são três caixas em fila.
- **Duração:** "Somar ou tirar tempo" só aceita coluna de data, data e hora ou hora, e a quantidade só pode ser número.
  Uma coluna de duração não pode receber tempo nem dizer quanto somar. Para tirar tempo é preciso saber que se digita um
  número negativo. Na Formula, `[data_hora] + [duracao]` já funciona.

## Requisitos

| ID | Requisito |
|---|---|
| RF-6901 | O seletor **Outra linha** aparece inteiro, com o botão **Inserir** à vista, no painel e na janela expandida, em qualquer tamanho de tela. Sem espaço embaixo do botão, abre para cima; sem espaço dos dois lados, encosta na borda e rola por dentro. O catálogo de funções segue a mesma regra. |
| RF-6902 | A DateTime aceita **várias operações** na mesma caixa, em ordem. Cada uma tem seu cartão e seus campos. Dá para adicionar, remover, recolher, dar nome e reordenar (setas e arrastar), como na Multi-Row. |
| RF-6903 | Uma operação enxerga as colunas criadas ou convertidas pelas de cima, com o tipo novo: converter um texto na 1 permite somar dias a ele na 2. As listas de colunas dizem de qual operação ela vem. |
| RF-6904 | Um fluxo salvo até a 1.0.0 abre igual, como uma caixa com uma operação, e dá o mesmo resultado. Vale também para caixa colada. |
| RF-6905 | Com mais de uma operação, o erro diz em qual ela está ("Operação 2: …"), e o verso e os avisos somam as de todas. O "Como funciona" explica a operação que está aberta, com o número. |
| RF-6906 | O SQL gerado aplica as operações em ordem, com o mesmo resultado do motor no DuckDB. O modo de grande volume também. Com uma operação só, o SQL é o mesmo de antes. |
| RF-6907 | As caixas de baixo veem as colunas da DateTime, com o tipo, antes de executar. |
| RF-6911 | "Somar ou tirar tempo" tem a escolha **Somar** ou **Tirar**. Um número negativo continua valendo. |
| RF-6912 | A coluna que recebe o tempo pode ser de **duração**. O resultado é duração; pode ser negativo. Meses, anos e dias úteis não valem para duração, porque não têm tamanho fixo, e o erro diz isso. |
| RF-6913 | A quantidade pode vir de uma coluna de **duração** (ou de hora do dia, lida como duração). Nesse caso a unidade não é usada, e a tela diz isso. Duração com duração também vale. |
| RF-6914 | A unidade **Duração** aceita uma quantidade escrita: `1:30:00`, `90 min`, `2h30`, com as mesmas regras do "Converter texto". Texto que não é duração é erro claro. |
| RF-6921 | Guia: seção da DateTime com as várias operações, a conta com duração e os prints. |

## Fora do escopo

- Um expediente só para a caixa inteira: cada operação de horário comercial tem o seu.

## Critérios de aceite

1. Em 1280×720, na janela expandida da Multi-Row, **Outra linha** → Inserir escreve `[Row-1:valor]`.
2. Uma caixa com converter `texto`, somar 2 horas e separar o mês dá o mesmo que três caixas em fila, na memória, em
   grande volume e no SQL.
3. `duracao` de 1:30 mais 45 minutos dá 2:15; menos `pausa` (duração) de 0:20 dá 1:10.
4. Um fluxo da 1.0.0 com a DateTime abre e dá o mesmo resultado.
