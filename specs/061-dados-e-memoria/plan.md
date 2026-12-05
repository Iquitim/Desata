# Plano da spec 061

## A/B. Excluir em grupo e marcar na vista Dados

- `data_remove.js` (novo): `removeMany(sources, { folder = null })` monta a janela única dos RF-6101/6102/6112/6113:
  agrupa por tipo com o que acontece com cada um (enviado apagado, vinculado desvinculado, pasta de arquivos
  esquecida, consulta/API/PDF/constante/conexão/Jira excluídos), junta os fluxos afetados (`usesOf`) e as notas do
  cofre (`vaultNote`), separa as da equipe e as públicas. Executa uma por vez com a mesma ação do detalhe
  (`removeDataset`, `removeQuery`, `removeApi`, `removeFolderSource`, `deletePdfSource`, `deleteConstant`,
  `removeJiraQuery`, `removeJiraConnection`, `removeConnection`), mostra "Excluindo k de N…", junta as falhas e no fim
  chama `forgetSources` e `afterChange`. A tabela tipo → ação sai de `data_detail.js` para um lugar só (`removeAction`),
  usado pelo detalhe e pelo lote.
- `data_folders.js`: `removeFolder` com a escolha "Só a pasta" / "A pasta e as N fontes" (radio, a primeira marcada);
  a segunda chama `removeMany(fontes, { folder })`, que exclui a pasta só se todas saírem (RF-6103). A barra das
  marcadas ganha **Excluir**. A marcação passa a usar `lasso.js` (spec 060) e `rangeFrom` para Shift+clique,
  Shift+↓/↑ e o retângulo (começa fora do nome: espaço entre cartões e ícone; `stopNative` para não começar o
  arrastar para a pasta), Ctrl+A e espaço; caixa de seleção no ícone do cartão, como no painel.

## C/D. Memória por fluxo e Limpar

- `engine/cache.py`: `breakdown() -> list[dict]`: por fluxo (id antes do `~`, que é laço/subfluxo), a RAM de cada
  caixa (`_sizes`), o disco (os `.arrow` da pasta do fluxo, por caixa, e a pasta `frozen` à parte) e se é ponto de
  cache. Lê o disco sem carregar tabelas (só `stat`). A pasta `agendado` (cache das execuções agendadas, outro processo) vira o item `agendado`, só
  para ver, e `clear_results` não a toca (RF-6134). `clear_results(keep_frozen: bool) -> dict` apaga RAM e disco
  de todos os fluxos (mantendo `frozen` se pedido) e devolve o que liberou; `clear_all` continua para a API antiga.
- `routes/performance.py`: `GET /api/performance/breakdown` → os fluxos, com nome e nomes das caixas quando o fluxo
  está salvo na biblioteca (`services.workflows.get`), sem ler resultados; `POST /api/performance/clear
  {keep_frozen}` → recusa com 409 durante execução (`services.cache._active_runs` via método público
  `running()`); devolve RAM do programa antes/depois (`process_memory`, depois de `gc.collect()`; a RAM do programa é a memória
  privada, que o EmptyWorkingSet não reduz, então não se usa) e o que saiu (RAM e disco).
- `perf_memory.js` (novo, para o painel não passar de 800 linhas): seção **Onde está a memória** (RF-6121..6124): junta
  a resposta com as abas (`tabStates`, `tabInfo`) para classificar Este fluxo / Outra aba / Fechado e achar os nomes
  das caixas no fluxo da aba; ações ir à caixa, trocar de aba (`switchTab`) e abrir da biblioteca. `clearAll()`
  (RF-6131..6134) com a confirmação, a caixa dos pontos de cache, a linha do que não muda e o aviso das abas
  com `canResume` (run_settings.js); depois, `store.execution = null` e o mesmo das
  abas (`setTabExecution`), e a mensagem com o liberado.
- `perf_panel.js`: botão Limpar no cabeçalho do "Programa", seção nova, títulos com o nome do fluxo (RF-6123),
  **Pôr na barra de status**.

## E. Resumo na barra de status

- `perf_status.js` (novo): `mountStatusSummary(host)` no `#statusbar` (montado em `main.js`), lê
  `api.programMemory()` a cada 2 s com o resumo à vista e a janela visível (`document.hidden`), cores pelo RF-6142,
  botão Limpar (`clearAll`) e ×; preferência `prodata.perfStatus` (`storage`/`persist`). Item no menu Exibir
  (`top_menus.js`).

## F. Por fluxo

- **Rota** `POST /api/usage/workflows` (revisão de 2026-12-05): recebe os fluxos das abas abertas, do jeito que estão,
  e devolve o uso de cada um com a **mesma função** do índice da biblioteca (`_uses`: Input Data pelo `dataset`, API
  Loop pela `source`, dados públicos, subfluxos e as constantes `[#nome]` de qualquer configuração). Copiar a regra
  para o navegador deixaria as constantes de fora ou divergindo; a rota não grava nada.
- `flow_usage.js` (novo): `flowGroups(sources, query)` junta o índice da biblioteca com o uso das abas (a aba
  substitui o que o índice dizia daquele fluxo) e usa `usesOf(source, mapa)` para cada fluxo, com a mesma regra de
  conexões (pelas consultas), abas do Excel e saídas do PDF. Ordem: aba ativa, outras abas, depois biblioteca por
  nome; "Sem uso" no fim. A busca acha também pelo nome do fluxo.
- `data_folders.js`: modo `flows` no seletor (Pastas · Tipos · Fluxos); grupos com o nome, as marcas **aberto** /
  **não salvo**, a contagem e **Abrir o fluxo** / **Ir para a aba**; o cartão mostra as caixas que leem (RF-6153).

## G. Conferência

- Testes: `test_cache_breakdown.py` (soma, fechado, `~`, frozen, limpar com e sem frozen, 409 em execução),
  `test_data_remove` não existe em Python (a exclusão chama as rotas que já têm testes): a conferência de tela cobre o
  lote com falha simulada (rota interceptada).
- `scripts/conferir_tela_061.py`: as conferências do RF-6162, nas duas marcas.
- Guia (`docs/guia/guia.html`) e `docs/guia/imagens/novas_061.py` com os prints; manual e PDFs.
