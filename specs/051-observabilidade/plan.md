# Plano da spec 051 (0.9.7)

## Motor

- `engine/metrics.py` (novo): `MemorySampler` (thread que lê a memória do processo a cada 50 ms enquanto uma caixa
  roda; Windows: `GetProcessMemoryInfo` via `ctypes`, como `total_memory`; fora dele, `/proc/self/statm`),
  `cpu_time()` (`time.process_time`) e `NodeMetrics` (pydantic: `cpu_ms`, `peak_bytes`, `peak_exact`,
  `ports: {porta: {rows, cols, bytes, in_memory, on_disk}}`, `inputs`, `origin`).
- `runner._run_node_inner`: abre e fecha o amostrador em volta da execução da caixa; preenche `NodeResult.metrics`.
  Caixas do cache recebem `origin` e o tamanho guardado, sem amostrar. O amostrador é um só por execução (liga e
  desliga por caixa), para o custo ficar abaixo de 3%.
- `ResultCache`: `placement(workflow, node)` diz por porta o que está na memória e no disco; o cache conta quantas
  vezes soltou resultados da memória durante a execução (aviso RF-5144).
- `engine/perf_warnings.py` (novo): uma função por aviso, com os limites em constantes nomeadas; recebe o relatório
  e o histórico e devolve `PerfWarning(kind, node_id, numbers, text, hint)`.
- `services/run_history.py` (novo): `RunHistory` (JSONL por fluxo, rotação por quantidade e tamanho, gravação com
  `os.replace`), `record(report, origin)`, `list(workflow_id)`, `export(workflow_id, format)`, `clear`.
  Gravado pelo `api/routes/execution.py` (manual) e pelo `cli.py` (agendada e linha de comando).
- `api/routes/performance.py` (novo): `GET /api/performance` (memória do programa, RAM, disco do cache, limite,
  total do computador) e `GET/DELETE /api/workflows/{id}/historico`, `GET .../historico/exportar?formato=`.

## Tela

- `web/js/perf_state.js`: liga e desliga (verso, mapa, métrica), lidos do `localStorage`; estado de virada por caixa
  em memória (não vai no fluxo).
- `web/js/canvas_flip.js`: botão de virar no cartão da caixa (só com a opção ligada), verso desenhado com o mesmo
  tamanho, animação com `transform: rotateY` e `prefers-reduced-motion`. `canvas_nodes.js` inclui o verso na chave de
  redesenho da caixa.
- Botão **Virar todas** em `main.js` (barra do canvas), atrás da opção (o `main.js` está no limite de linhas: o botão
  vem de `canvas_flip.js`, `flipToolbarButton()`).
- `web/js/canvas_heat.js`: halo e faixa por caixa e a legenda; escala por quantis, paleta em tokens (`--heat-1..5`
  em `tokens.css`, claros e escuros).
- `web/js/perf_panel.js` e `perf_panel_parts.js`: janela flutuante (arrastar, redimensionar, minimizar),
  seções Programa, Fluxo, Linha do tempo, Avisos e Histórico; `web/css/perf.css`.
- Exibir (`top_menus.js`): **Desempenho nas caixas**, **Mapa de calor** (submenu com a métrica), **Painel de
  desempenho**. Busca de comandos com os mesmos itens.

## Medição

- `scripts/medir_motor.py`: gera os dados em `<scratch>/medicao/` (CSV e Parquet), monta os fluxos por código,
  executa com o `WorkflowRunner` e grava `docs/desempenho/0.9.7-base.json`.

## Conferências

- `tests/test_metrics.py`: métricas no relatório, pico aproximado e exato, origem do cache, custo menor que 3% (medido
  com repetição e margem), lugar dos resultados.
- `tests/test_perf_warnings.py`: cada aviso no limite e logo abaixo dele.
- `tests/test_run_history.py`: gravar, rotação, nada de colunas nem valores, exportar, apagar, fluxo apagado.
- `scripts/conferir_tela_097.py`: `desempenho_caixa`, `painel_desempenho`, `mapa_calor`, prints nos dois temas.
