# Plano da spec 052 (0.9.7)

## Fila (RF-5201..5204)

- `engine/queue.py` (novo): `RunQueue` com prioridade (manual antes de automática) e ordem de chegada; o
  `WorkflowRunner.run` pede a vez à fila em vez de esperar a trava muda. `progress()` passa a dizer `queued`,
  `position` e `waiting_for`.
- As rotas que só leem (resultados, perfil, SQL, prévia) deixam de pegar a trava de execução: leem do cache com a
  trava própria do `ResultCache` (que já existe).
- Tela: selo "na fila" na aba, barra de status, **Sair da fila** (`api/routes/execution.py`: `DELETE` na fila).

## Caixa isolada (RF-5211..5215)

- `engine/isolated.py` (novo), no modelo de `documents/worker.py`: processo filho aquecido (`multiprocessing`,
  `spawn`), Job Object com teto de memória no Windows e `RLIMIT_AS` fora; pedido = (tipo da caixa, configuração já
  resolvida, caminhos Arrow das entradas, pasta de saída); resposta = caminhos Arrow das saídas, `extra` e o pico.
- `runner._run_node_inner` decide isolar (`should_isolate`: marcada, limite próprio na caixa, pesada que levou mais de 10 s na anterior, ou memória estimada acima da metade do que está livre), usa as entradas (o cache já tem os
  Arrow; só garante que estão no disco) e chama o processo; erros voltam pelo mesmo `_error_result`.
- O `NodeContext` do filho não leva lojas que a caixa não usa (sem cofre de segredos).

## Parar (RF-5221..5223)

- `cancel` encerra o processo da caixa isolada (`terminate`, depois `kill`) e o runner marca o resto como parado.
- Mensagem de "não pode ser interrompida" vem do `progress()` (`detail`).
- `nodes/excel_output.py` e `nodes/io.py`: toda gravação via arquivo temporário na mesma pasta e `os.replace`.

## Limites (RF-5231..5234)

- `domain/execution_settings.py` (novo): `ExecutionSettings` (tempo do fluxo, memória por caixa, modo, perfil) em
  `Workflow.execution`, com `exclude_if` quando padrão; por caixa, campos `limit_seconds`, `limit_memory_mb`,
  `isolate` no `ToolConfig` base (grupo Avançado).
- Tempo: o runner confere o relógio entre caixas e, na isolada, encerra o processo; memória: teto do Job Object na
  isolada, amostrador da 051 no principal.
- Tela: diálogo **Execução do fluxo…** (`web/js/run_settings.js`).

## Retomar (RF-5241..5244)

- `ResultCache`: índice em disco por fluxo (`indice.json`, gravação atômica) com impressão, portas e hora; ao
  iniciar, `restore(workflow_id)` lê o índice e os Arrow sob demanda (os `StoredTables` já recarregam do disco).
- `runner`: com o índice, a caixa de impressão igual vira `cached` com `origin = "disk"` e a hora.
- **Continuar de onde parou**: `run(workflow, resume=True)` começa da primeira caixa com erro ou parada.

## Agendador (RF-5251..5255)

- `scheduling/queue.py` (novo): trava de arquivo com fila (`msvcrt.locking` no Windows, `fcntl` fora), um arquivo
  por pedido com a hora; `cli.run` espera a vez antes de executar e registra a espera no histórico (051).
- `cli.py`: cache em `<cache>/agendado/`; tempo máximo do agendamento aplicado com o mesmo mecanismo do fluxo.
- Fluxo igual na tela e no agendado: marca `<dados>/rodando/<fluxo>.marca` com o PID e a hora; quem chega espera.
- Espaço: `team/schedules.py` ganha `running_since`, `running_on` assinados; marca vencida pelo tempo máximo.

## Conferências

- `tests/test_run_queue.py`, `tests/test_isolated.py` (equivalência por ferramenta, teto de memória, parar < 1 s,
  sem segredos no filho), `tests/test_limits.py`, `tests/test_resume.py` (reabrir com o índice, arquivo estragado),
  `tests/test_schedule_queue.py` (dois processos, espera registrada, marca no espaço).
- `scripts/conferir_tela_097.py`: `fila`, `parar_isolada`, `limites`, `retomar`.
- Medição de referência (051) depois da spec, comparada com a linha de base.
