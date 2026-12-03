# Rascunho do guia — Spec 054: paralelismo e motor (0.9.7)

> Rascunho acumulado durante as tarefas da spec 054. Vai para o capítulo **Desempenho** de `docs/guia/guia.html` e
> para o Manual no fechamento da versão 0.9.7, depois de concluídas todas as specs (051 a 057).

## Caixas ao mesmo tempo (T01 — RF-5401, RF-5406)

### Para que serve
Ramos do fluxo que não dependem um do outro (ler os clientes enquanto lê as vendas, por exemplo) rodam juntos, e o
fluxo termina antes.

### Como funciona
- Cada caixa começa assim que as caixas antes dela terminam. No desenho, todas as que estão rodando ficam acesas ao
  mesmo tempo.
- **Quantas ao mesmo tempo:** no perfil Equilibrado (padrão), a metade dos núcleos do computador, de 2 a 4.
- **Rodam sozinhas** (nada roda junto): o Fim de um laço, o subfluxo e a caixa com limite de memória próprio que fica
  no processo principal (a medida da memória seria a do programa inteiro). No grande volume e com limite de memória
  no fluxo, as caixas rodam uma de cada vez.
- **Agendado e linha de comando:** as fontes leem primeiro, todas; se o formato de uma mudou de um jeito perigoso,
  nada mais roda (como antes).
- O relatório, o Log e o histórico continuam na ordem do fluxo, não na ordem em que as caixas terminaram.
- **O resultado é o mesmo** em paralelo e em sequência.

### Quanto ganha
- No fluxo de exemplo, 6,2 s viram 5,5 s: quase todo o tempo está numa caixa só (o API Loop dos municípios, 5,3 s),
  e uma caixa não fica mais rápida rodando junto com outras. Fluxos com vários ramos pesados ganham mais.

### Dica
- Ramos independentes lado a lado no desenho aproveitam o paralelismo; uma corrente longa de caixas, uma depois da
  outra, não.
