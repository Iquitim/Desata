# Spec 067: execução pela linha de comando sem falso sucesso

Status: Rascunho · Versão 1.0.1 · Criada: 2026-12-11

## Contexto

Achado no teste dos executáveis da 1.0.0 (2026-12-11): um fluxo com uma ligação para uma porta que não existe rodou
pelo `prodata-cli.exe run` assim:

```
  [ok] Tabela
  [não executou] Dobro: Conexão em porta inexistente [in].
  [não executou] py.csv: Entrada [I] indisponível: 'Dobro' não foi executado.
Concluído em 0,0 s · 0 erro(s) · relatório: ...
```

e saiu com o código 0. Num agendamento, o histórico gravaria "ok": o fluxo não entregou nada e parece ter dado
certo. Pedido do usuário (2026-12-11): abrir a spec para tratar isso. É interno: o guia e o Manual não mudam.

Situação conferida no código em 2026-12-11:

- `cli._print_report` conta só as caixas com `status == "error"`. As caixas `skipped` ("não executou") não entram na
  conta nem no código de saída, nem no status gravado no histórico do agendamento (`_record`).
- Uma caixa fica `skipped` por motivos **esperados**, que não são falha:
  - o ponto de cache adiante já tem o resultado (`extra.held`);
  - a execução foi interrompida pelo Parar (`extra.stopped`);
  - a caixa só roda com um clique na tela (`extra.api_waiting`) ou o arquivo de saída já existe e a tela pergunta
    (`extra.export_waiting`).
- E por motivos que **são falha**: a caixa não conseguiu rodar. Ligação para porta inexistente, entrada obrigatória
  sem ligação, a caixa de cima não executou, laço com defeito no desenho, o Início do loop não executou.

## Requisitos

| ID | Requisito |
|---|---|
| RF-6701 | Na execução pela linha de comando e na agendada, uma caixa que **não executou por um motivo que não é esperado** conta como falha: o resumo diz `FALHOU`, o código de saída é 1 e o histórico do agendamento grava `failed`. |
| RF-6702 | Os motivos esperados (ponto de cache adiante, Parar, espera de clique na tela, arquivo de saída que a tela pergunta) continuam sem contar como falha. |
| RF-6703 | O resumo separa as duas contas: `FALHOU em 0,0 s · 0 erro(s) · 2 caixa(s) não executaram · relatório: ...`. Sem caixa bloqueada, a linha fica como hoje. |
| RF-6704 | A mensagem gravada no histórico do agendamento é a do primeiro erro ou, sem erro, a da primeira caixa que não executou, com o nome dela: `'Dobro' não executou: Conexão em porta inexistente [in].` |
| RF-6705 | Com `--silencioso`, as caixas que não executaram por falha aparecem junto com as de erro. |
| RF-6706 | A execução pela tela não muda: as caixas já aparecem marcadas no canvas. |

## Critérios de aceite

- CA-1: o fluxo do contexto (porta inexistente) sai com código 1, resumo `FALHOU` e "2 caixa(s) não executaram".
- CA-2: um fluxo com ponto de cache, em que as caixas de antes ficam `skipped` com `held`, sai com código 0.
- CA-3: num agendamento, o histórico grava `failed` e a mensagem do RF-6704.
- CA-4: um fluxo sem nenhuma caixa bloqueada imprime a mesma linha de antes.
- CA-5: a prova por mutação mata os mutantes da regra (`specs/067-execucao-sem-falso-sucesso/mutacao.md`).

## Fora do escopo

- Mudar os status das caixas no motor ou na tela.
- Guia, Manual e prints: nada muda para quem usa a tela.
