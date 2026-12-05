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

## T05 em detalhe (2026-12-03)

- `perf_state.js`: `flipOn()`/`setFlipOn()` (`localStorage`, desligado por padrão), o conjunto das caixas viradas
  (só em memória), `toggleFlip(id)`, `flipAll()` (vira todas; se todas já estão viradas, desvira) e o evento `flip`.
- `canvas_flip.js`:
  - `flipButton(n)`: o botão com o medidor no canto de cima à esquerda, sobre a borda, como o de excluir no outro canto (os selos de tempo, cache e
    comentários ficam à direita e embaixo; com "fonte ausente", desce), só com a opção ligada; não seleciona nem arrasta.
  - `nodeBack(n)`: o verso, do tamanho da frente. À esquerda, as **duas pilhas verticais** (revisão de 2026-12-03,
    pedido do usuário): tempo (esta caixa ÷ a mais lenta do fluxo; do cache, vazia e tracejada) e memória (este
    resultado ÷ o maior do fluxo, a RAM sólida embaixo e o disco listrado em cima), com um mínimo visível quando há
    valor; os máximos do fluxo calculados uma vez por relatório. À direita, três linhas: tempo, a origem quando não foi
    executada agora e o selo de aviso; o tamanho e o pico ("3,1 MB · pico ~2,5 MB"; com disco, "1,2 GB · 0,4 no
    disco"); linhas que entram → que saem ("×3" em vermelho quando a maior saída passa de 2× a maior entrada; no Union, da soma das entradas). Caixa
    recolhida: as duas pilhas e o tempo. Não executada: "Ainda não executada"; com erro: o tempo até o erro e o motivo
    curto. Com o mapa de calor, a pilha da métrica escolhida usa o tom dele (RF-5134).
  - O verso fica no DOM com a opção ligada, de costas (`backface-visibility`); virar só troca a classe `flipped` no
    elemento que já existe, para a animação de 0,35 s acontecer (refazer o elemento cortaria o giro); "reduzir
    movimento" troca direto. A chave de redesenho da caixa (`canvas_nodes.js`) inclui a opção e os números do verso,
    não o lado virado.
  - `flipToolbarButton()`: **Virar todas** / **Desvirar todas** na barra do canvas, ao lado de Navegar e Selecionar,
    escondido com a opção desligada. Atalho `P` no Designer (`main.js`, junto do H e do V).
- Exibir → **Desempenho nas caixas** (seção Canvas) e, na busca de comandos, ligar/desligar e virar todas.
- O clique no verso seleciona a caixa como na frente; na T06, também abre o painel nela.
- `css/perf.css` (novo): o verso, o botão e a barra, com os tokens do tema; nada de cor fixa.

## T06 em detalhe (2026-12-03)

- `perf_panel.js`: a janela flutuante no `body` (fica aberta ao trocar de vista e de aba): título que arrasta,
  canto que redimensiona, **Minimizar** numa pílula no canto de baixo à direita (clicar volta), **Fechar**; posição,
  tamanho e aba lembrados no `localStorage`, sempre dentro da janela do programa. Exibir → **Painel de desempenho**
  (`Ctrl+Shift+P`, tratado no próprio módulo: o `main.js` está no limite de linhas) e a busca de comandos. Abas:
  **Agora** (Programa e Fluxo), **Linha do tempo**, **Avisos** e **Histórico**.
- **Programa** (RF-5122): `GET /api/performance` a cada segundo, só com a janela aberta e não minimizada; a barra da
  memória do computador com o programa na RAM, a barra dos resultados (RAM até o limite e o que está só no disco) e
  o minigráfico de 2 minutos (120 pontos) da RAM do programa e do disco dos resultados.
- **Fluxo** (RF-5123), do relatório da última execução (`store.execution`): tempo total, pico (o maior das caixas,
  "~" salvo se todos exatos), resultados na RAM e no disco, quantas vieram do cache e quantas foram para o disco, e
  as 5 mais lentas e as 5 que mais ocupam; clicar leva à caixa (seleciona e mostra no canvas). Durante a execução: as
  caixas da vez (`store.progress`) e a memória ao vivo. O clique no verso de uma caixa (T05) abre o painel em
  **Agora** com o cartão **Esta caixa**: tempo, CPU e núcleos em média, pico, cada saída (linhas, colunas, tamanho,
  RAM ou disco), origem e avisos.
- `perf_panel_parts.js`:
  - **Linha do tempo** (RF-5124): uma barra por caixa executada, na ordem do relatório, começando em `started_ms`
    (sem ele, em cascata) com o comprimento do tempo; as que se sobrepõem vão para faixas (a primeira faixa livre);
    cor da família (`--cat-*`); a dica com o tempo, o pico e o tamanho; régua em ms/s; clicar leva à caixa.
  - **Avisos** (RF-5125): o texto, o número e a sugestão de cada aviso; clicar leva à caixa.
  - **Histórico** (RF-5126, RF-5154, RF-5155): `GET /api/workflows/{id}/historico`; o minigráfico das durações,
    "esta levou o dobro da anterior" e a comparação com a mediana; a lista (quando, origem, duração, situação, pico,
    perfil); clicar abre a tabela das caixas daquela execução; **Exportar CSV**, **Exportar JSON** (`saveDownload`)
    e **Apagar o histórico** (com confirmação). Fluxo nunca salvo: "o histórico começa quando o fluxo tem nome".
- `api.js`: `programMemory`, `history`, `historyExport`, `clearHistory`.
- `css/perf.css`: a janela, as barras, o minigráfico, as faixas e a pílula, com os tokens do tema.

## T07 em detalhe (2026-12-03)

- `perf_state.js`: `heatMetric()` (`null` desligado, `time`, `memory`, `rows`), lembrada no `localStorage`; evento
  `heat`.
- `canvas_heat.js`:
  - `heatLevels()`: o valor de cada caixa pela métrica (tempo: só as executadas; memória: o tamanho do resultado;
    linhas: as que saem), e o nível de 1 a 5 por quantis dentro do fluxo (a de maior valor no 5; valores iguais, mesmo
    nível). Caixa sem valor (não executada; do cache, no tempo) fica neutra.
  - Na caixa: `data-heat` com o nível (o halo em volta do cartão e a faixa logo abaixo dele, na cor `--heat-N`) e o valor na
    dica do cartão. O nível entra na chave de redesenho da caixa.
  - A legenda no canto de baixo à esquerda do canvas, acima da barra (o minimapa fica embaixo à direita; em cima, cobria a primeira caixa do fluxo):
    a métrica (Tempo, Memória, Linhas, para trocar ali mesmo), os cinco tons do menor ao maior valor, com as unidades,
    e o × para desligar. Sem caixas com valor: "Execute o fluxo para pintar as caixas".
  - O verso (T05) usa o mesmo tom no número da métrica escolhida: o tempo, a barra de memória ou as linhas.
- `tokens.css`: `--heat-1..5` nos dois temas, um tom só (laranja), do claro ao forte no tema claro e do apagado ao
  brilhante no escuro; a diferença entre os níveis não depende de distinguir cores (daltonismo).
- Exibir → **Mapa de calor** (submenu: Desligado, Tempo, Memória, Linhas) e a busca de comandos.

## Medição

- `scripts/medir_motor.py`: gera os dados em `<scratch>/medicao/` (CSV e Parquet), monta os fluxos por código,
  executa com o `WorkflowRunner` e grava `docs/desempenho/0.9.7-base.json`.

## Conferências

- `tests/test_metrics.py`: métricas no relatório, pico aproximado e exato, origem do cache, custo menor que 3% (medido
  com repetição e margem), lugar dos resultados.
- `tests/test_perf_warnings.py`: cada aviso no limite e logo abaixo dele.
- `tests/test_run_history.py`: gravar, rotação, nada de colunas nem valores, exportar, apagar, fluxo apagado.
- `scripts/conferir_tela_097.py`: `desempenho_caixa`, `painel_desempenho`, `mapa_calor`, prints nos dois temas.
