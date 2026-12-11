# Plano da spec 067

- **Onde:** `src/prodata/cli.py`, que serve o `run` da linha de comando e o do agendador (`--agendamento`).
- **A regra** numa função só, `blocked(result)`: `status == "skipped"` e nenhuma das marcas esperadas em `extra`
  (`held`, `stopped`, `api_waiting`, `export_waiting`). As marcas ficam numa constante com o motivo de cada uma.
- **`_print_report`** devolve as duas contas (erros e bloqueadas); com `--silencioso`, imprime as bloqueadas também.
- **`run`**: falha se houver erro ou bloqueada; a linha final ganha "N caixa(s) não executaram" só quando N > 0;
  `_record` recebe a mensagem do RF-6704.
- **Testes** (`tests/test_cli_run.py`), chamando `cli.main` com uma pasta de dados temporária e o fluxo confiado pelo
  próprio serviço de confiança (o mesmo que o botão Confiar e executar usa):
  - porta inexistente: código 1, `FALHOU`, contagem (CA-1);
  - ponto de cache com caixas `held`: código 0 (CA-2), testando `blocked` direto com os resultados;
  - agendamento: o registro grava `failed` e a mensagem (CA-3);
  - fluxo bom: a linha igual à de antes (CA-4).
- **Mutação** em `blocked`, na contagem e no código de saída.
