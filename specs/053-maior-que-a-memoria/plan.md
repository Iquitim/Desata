# Plano da spec 053 (0.9.7)

## Estimativa (RF-5301..5304)

- `engine/estimate.py` (novo): `estimate_source(node, ctx) -> Estimate(bytes, rows, method, factor)` por formato:
  Parquet (`pyarrow`/`polars` metadados: `total_uncompressed_size` das colunas), Arrow (tamanho do arquivo), CSV e
  JSON (amostra de 10 mil linhas: bytes na memória ÷ bytes no arquivo, vezes o arquivo), Excel (spec 056: linhas ×
  tamanho médio da amostra), pasta (soma), banco (`COUNT(*)` com 5 s de limite, senão "sem estimativa").
- `MemoryAskError` (spec 049) generalizado: `memory_question(estimate, memory, what)`; ganha a opção
  `big_volume`. O CNPJ passa a chamar o mesmo (`catalog/cnpj.py`).
- `runner`: antes de cada fonte, `estimate` contra `cache.memory_limit - cache.used`; resposta guardada por
  execução, como o `memory_ok` de hoje.

## Modo grande volume (RF-5311..5316)

- `ToolSpec` ganha `streaming: bool` e as ferramentas compatíveis implementam `lazy(inputs: dict[str, LazyFrame],
  cfg, ctx) -> dict[str, LazyFrame]` ao lado do `run` de hoje (mesma lógica, sem `collect`).
- `engine/plan_lazy.py` (novo): agrupa caixas compatíveis ligadas em sequência num plano; fronteiras: caixa não
  compatível, saída com mais de um consumidor (vira `sink_ipc` no cache e `scan_ipc` em cada ramo), caixa que a tela
  está inspecionando, ponto de cache. Cada plano termina em `sink_ipc` (resultado no cache) ou na gravação do Output.
- Fontes: `scan_csv` (com as opções de leitura convertidas), `scan_parquet`, `scan_ipc`; Excel em blocos (`fastexcel`
  com `skip_rows` e `n_rows`); banco em lotes (cursor com `fetchmany`); pasta como concatenação de `scan_*`.
- Antes de executar, `plan_lazy.check(workflow)` lista as caixas que vão materializar e a estimativa de cada entrada
  (RF-5314), para o diálogo e para parar antes.
- Tela: `results.js`, perfil e dashboard pedem páginas ao servidor, que lê com `scan_ipc().slice()`; perfil com
  agregações em `LazyFrame`.

## Transbordo (RF-5321..5323)

- `ResultCache.make_room(bytes, keep=set(ids))`: solta primeiro o que nenhuma caixa seguinte usa (o runner passa o
  conjunto), depois por ordem de uso. `runner` chama antes das caixas que materializam, com a estimativa de saída.
- O amostrador da 051 chama `make_room` quando passa de 80% do limite, entre caixas.

## Progresso (RF-5331..5333)

- Leitura em partes informa `ctx.report_progress(done, total, unit)`; `progress()` ganha `fraction`, `eta_s`.
- Tela: barra no rodapé do cartão (`canvas_nodes.js`), mesma barra no painel (051); caixas de um plano com o selo
  "parte do mesmo plano".

## Aviso das colunas (RF-5341)

- `perf_warnings.py` (051): `unused_columns(report, workflow)`: colunas da fonte × colunas que alguma caixa seguinte
  lê (o plano lazy sabe; no modo memória, a análise de colunas que o SQL já faz em `engine/sql`).

## Conferências

- `tests/test_estimate.py` (cada formato, erro máximo de 50% nos dados de referência), `tests/test_streaming_equiv.py`
  (cada ferramenta compatível, nos dois modos, mesmo resultado), `tests/test_big_volume.py` (fronteiras do plano,
  ramo que divide, parar antes com a lista, progresso), `tests/test_make_room.py`.
- `scripts/medir_motor.py` com 10 mi de linhas nos dois modos (CA-02).
- `scripts/conferir_tela_097.py`: `grande_volume` (pergunta, diálogo do modo, barra de progresso, aviso das colunas).
