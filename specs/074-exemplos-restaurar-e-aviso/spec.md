# Spec 074: Restaurar o exemplo de PDF e o aviso de fluxo de exemplo

Status: Aprovada · Versão 1.0.1 (na mesma versão) · Criada: 2026-12-15

## Contexto

Pedido do usuário, em 2026-12-15, depois da spec 073:

> Acho o botão útil, pare a build e coloque esse botão para fazermos. Se precisar, faça print só dele, ainda vai
> na versão 1.0.1. Quero também um detalhe, ao abrir o fluxo a primeira vez ou abrindo de outra forma e ser um
> exemplo vir um pop up dizendo que é um exemplo das funcionalidades do programa

O "botão" é o **Restaurar exemplo** discutido na spec 073. A fonte de PDF do exemplo (Arrecadação federal) vem com a
extração de fábrica. Quem mexe nela, como na tabela marcada em julho na outra máquina, não tinha como voltar ao
original. O conserto da spec 073 (**Trocar**) não sabe onde a tabela deveria terminar.

O exemplo também não se apresenta. O fluxo "Pipeline 360° de clientes" abre sozinho na primeira vez, e os exemplos
do guia abrem pelo **Experimentar**. Mas nada diz que é um exemplo para conhecer o programa e mexer à vontade.

## Requisitos

| ID | Requisito |
|---|---|
| RF-7401 | Na fonte de PDF do exemplo da Receita, o menu **Extração** tem **Restaurar o exemplo**. Ele devolve a extração de fábrica (os campos e a tabela que vêm com o programa). |
| RF-7402 | Quando a extração do exemplo está diferente da de fábrica, o topo dos cartões mostra um aviso: "Esta é a extração do exemplo, com mudanças suas." O aviso tem o botão **Restaurar exemplo**. Igual à de fábrica, o aviso não aparece e o item do menu fica desligado, com a dica "Já está como veio com o programa". |
| RF-7403 | Antes de restaurar, uma confirmação diz o que sai: os campos e tabelas que hoje existem e não existem na de fábrica. Ela também diz que nada se perde: a extração atual fica em **Extrações salvas** como "<nome> (revisão N, antes de restaurar)" e volta por **Trocar por outra extração…**. Depois de restaurar, a revisão sobe e os documentos são lidos de novo. |
| RF-7404 | Só a fonte do exemplo tem o Restaurar. O servidor recusa o pedido para qualquer outra fonte. As correções feitas à mão nos documentos continuam. |
| RF-7405 | Ao abrir um fluxo de exemplo, uma janela diz o que ele é. Os fluxos de exemplo são a demonstração "Pipeline 360° de clientes" e os exemplos do guia (**Experimentar**). Título: **Fluxo de exemplo**. O texto diz que ele mostra as funcionalidades do programa com dados de exemplo, que dá para mexer à vontade, que ele não é gravado sozinho e que nada nele altera os fluxos da pessoa. A janela tem um esquema do que o fluxo faz (de onde vêm os dados, o que é feito com eles, o que sai) e os botões **Novo fluxo** e **Explorar o exemplo**. |
| RF-7406 | A janela aparece na primeira vez que o exemplo abre e sempre que a pessoa o abre de novo: pela biblioteca, pelo arquivo ou pelo Experimentar. Ela não aparece ao trocar de aba nem quando o programa reabre as abas da sessão anterior, se aquele exemplo já foi apresentado. **Não mostrar de novo** desliga a janela neste computador. As lições guiadas não mostram a janela, porque já têm o próprio cartão. |
| RF-7407 | Guia: o Restaurar exemplo no capítulo do leitor de PDF, com print só do aviso e do botão. A janela de exemplo no começo do guia, com print só dela. Os demais prints não mudam. |

## Fora do escopo

- Restaurar o fluxo "Pipeline 360° de clientes": ele já volta sozinho quando falta ou fica de uma versão antiga, e
  pode ser aberto de novo pela biblioteca.
- Guardar o histórico de revisões de toda extração. A cópia de segurança vale só para o Restaurar.

## Critérios de aceite

1. Com a tabela da outra máquina na extração do exemplo, o aviso aparece. **Restaurar exemplo** pede confirmação,
   citando a "tabela" que sai. Depois, a extração tem os 2 campos e a tabela "acumulado no ano", os três relatórios
   ficam aprovados e a revisão sobe.
2. A extração de antes está em Extrações salvas, com a tabela marcada, e volta pela troca de extração.
3. Na extração de fábrica, o aviso não aparece e o item do menu está desligado.
4. O pedido de restaurar para outra fonte é recusado.
5. Com o programa novo, a primeira abertura mostra a janela sobre o "Pipeline 360° de clientes". Ao reabrir o
   programa, ela não volta. Ao abrir o exemplo pela biblioteca, ela volta.
6. Com **Não mostrar de novo** marcado, a janela não aparece mais neste computador.
7. **Experimentar** no guia abre o exemplo com a janela. A lição guiada abre sem ela.
