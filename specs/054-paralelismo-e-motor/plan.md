# Plano da spec 054 (0.9.7)

## Ramos ao mesmo tempo (RF-5401..5406)

- `engine/scheduler.py` (novo): agenda as caixas pela disponibilidade das entradas (grau de entrada), com um
  `ThreadPoolExecutor` do tamanho do perfil; as isoladas (052) usam processos e contam no mesmo limite.
- Admissão: soma das estimativas (053) das caixas em curso + a próxima ≤ limite; senão a caixa espera e o `progress`
  diz `waiting_memory`.
- Recursos exclusivos: `resource_keys(node)` (caminho de saída normalizado, `api:<id>`, `db:<conexão>`); caixas com a
  mesma chave entram numa fila por chave, na ordem topológica.
- `results` passa a ser preenchido por uma estrutura com trava; relatório, Log e histórico montados na ordem
  topológica no fim. Laços (spec 041) continuam rodando o corpo em sequência dentro do Fim.
- `progress.running` vira lista (`running: [ids]`); a tela acende todas.
- **T01 em detalhe (2026-12-03):**
  - O corpo do laço de hoje sai do runner para `engine/run_step.py` (`step(runner, estado, caixa)`), com o estado da
    execução num objeto (`RunState`: resultados, impressões, os pedaços do Log e os widgets por caixa, o motivo de
    parada). `engine/scheduler.py` dispara cada caixa quando as anteriores dela (no grafo, fora dos corpos de laço)
    terminaram, até `max_parallel` ao mesmo tempo, sempre pegando a primeira pronta na ordem do fluxo: com
    `max_parallel = 1`, a sequência é exatamente a de hoje.
  - Rodam sozinhas (nada começa junto com elas): o Fim de um laço, o subfluxo e a caixa com limite de memória medido
    no processo principal (a medida da 052 seria a soma das caixas). No grande volume, e com limite de memória no
    fluxo, a execução inteira é em sequência. A caixa isolada (052) usa um processo só, com trava: duas isoladas
    esperam a vez entre si.
  - Sem ninguém olhando, nenhuma caixa começa antes de todas as fontes terminarem (a parada pelo formato da 046).
  - Cada caixa mede a própria memória com um amostrador próprio (o pico vem do programa inteiro, aproximado "~",
    como na 051).
  - `max_parallel` pelo perfil (T06): Equilibrado, a metade dos núcleos, de 2 a 4; Alta performance, todos menos um;
    Baixo consumo, 1. Até a T06, o Equilibrado.
  - Relatório, Log e widgets montados na ordem do fluxo no fim (RF-5406). `progress()` ganha `running_all`; o
    `running` continua sendo a última que começou (a barra de status e o Parar).
- **T02 em detalhe (2026-12-03):**
  - Admissão: o `scheduler` pergunta o custo de cada caixa na hora de começar (`cost_of`: o tamanho das entradas, que
    já estão no cache; numa fonte, a estimativa da 053 guardada na execução) e o que cabe (`budget`: o limite da
    memória dos resultados menos o que ela usa, como na 053). Com outras em curso, a caixa só começa se a soma cabe;
    sozinha, começa sempre. As que esperam vão para `progress["waiting_memory"]`: a barra de status diz "esperando
    memória" e o cartão fica marcado.
  - Recursos (`parallel.resource_keys`): o arquivo de saída do Output Data (o caminho, sem diferença de maiúsculas),
    `api:<id>` (Input Data de API e API Loop), `db:<conexão>` (consulta e Database Input) e `jira`. Com a mesma chave,
    uma de cada vez, na ordem do fluxo: a de depois espera a de antes começar e terminar.
- **T03 em detalhe (2026-12-03):** Parar já não começa nenhuma caixa nova e encerra a isolada no meio (052); o tempo
  máximo do fluxo vale para cada caixa pelo que sobra. Falta: (1) a mensagem de Parar com várias em curso: "Parando:
  esperando 3 caixas em curso terminarem (Vendas, Clientes, Resumo)"; (2) `NodeMetrics.started_ms`, quando a caixa
  começou desde o início do fluxo, para a linha do tempo em faixas do painel (RF-5404, telas da 051) mostrar as que
  rodaram juntas lado a lado.

## Cache compartilhado (RF-5411..5414)

- `ResultCache` ganha um índice de leituras por `(impressão da fonte, opções, assinatura do arquivo)` →
  `(fluxo, caixa, porta)`; a caixa de leitura consulta antes de ler e referencia o mesmo Arrow (sem copiar).
- Subfluxo: chave pela versão do subfluxo e pelas impressões das entradas.
- `graph.upstream_signature`: tira nome, posição, anotação e `collapsed` da impressão (hoje parte entra pela
  configuração serializada); teste garante que mudar o rótulo não invalida.
- Origem (protegido, espaço, biblioteca) entra na chave: leituras não cruzam origens diferentes.
- **T04 em detalhe (2026-12-03):**
  - A impressão da caixa (`runner._fingerprint`) já não tem nome, posição nem anotação (ficam fora da configuração);
    passa a deixar de fora também o tempo máximo, a memória máxima e o "rodar isolada" (`ToolConfig`), que mudam como
    a caixa roda e não o dado (RF-5413).
  - `engine/shared_reads.py`: índice `(origem, impressão) → (fluxo, caixa)` das leituras feitas (Input Data e
    subfluxo, RF-5411, RF-5412). A impressão de uma fonte já junta a configuração (fonte e opções) e a versão do
    arquivo; a do subfluxo, a versão dele e as entradas. Antes de executar (depois de não achar o próprio resultado),
    a caixa procura a mesma leitura: achando, usa as mesmas tabelas (a da memória, sem copiar; a do disco, lida do
    Arrow já pronto), grava no próprio cache e diz no relatório de onde veio (`extra["leitura_reaproveitada"]`).
  - Origem (RF-5414): o runner do espaço da equipe (`runner_for`) marca `origin = "espaco:<id>"`; o do computador,
    `"local"`. Um fluxo em modo protegido (spec 028) nem executa, então não tem leitura para dar.

## DuckDB (RF-5421..5423)

- `engine/duck.py` (novo): conexão por execução com `memory_limit` e `temp_directory`; recebe as entradas como Arrow
  (sem cópia) e devolve Arrow; implementações de Join, Summarize, Sort e Unique por SQL gerado, com o mesmo
  tratamento de nulos e tipos das versões em Polars.
- Escolha do motor por caixa: perfil, linhas estimadas e a lista do que só o Polars faz igual.
- Testes de equivalência Polars × DuckDB com dados que exercitam nulos, tipos mistos, chaves repetidas, datas.
- **T05 em detalhe (2026-12-03):**
  - Quando: perfil Alta performance, ou a caixa não cabe (o tamanho das entradas passa do que cabe para os
    resultados, como na 053), e mais de 1 mi de linhas na entrada. A escolha fica antes do `spec.run` no processo
    principal (`isolated.run_node`); a caixa isolada continua como está.
  - Conexão por caixa com `memory_limit` (o limite da caixa ou do fluxo; sem ele, o que cabe para os resultados) e
    `temp_directory = <dados>/duckdb_tmp`. As tabelas entram como Arrow, com o número da linha para a ordem.
  - **Sort:** `ORDER BY` com nulos no fim e o número da linha no desempate (a ordem estável do Polars).
  - **Unique:** `ROW_NUMBER()` por chave, pela ordem de chegada; [U] e [D] na ordem de chegada.
  - **Summarize:** soma (`COALESCE(SUM, 0)`, como o Polars), média, mediana (só números), desvio amostral, mínimo,
    máximo, contagem, contagem de linhas, valores diferentes (o vazio conta como um, como no Polars), primeiro e
    último (respeitando nulos e a ordem); grupos na ordem em que aparecem. Moda, concatenação e mediana de data ou
    texto ficam no Polars.
  - **Join:** a junção interna e as linhas sem par de cada lado ([L], [R]) no DuckDB, na ordem do Polars (a da
    esquerda, depois a da direita); o resto (as chaves no J, o Select, empilhar, o aviso da multiplicação) é o código
    de sempre sobre esses resultados. Data anterior mais próxima e chaves de tipos diferentes ficam no Polars.
  - Tipos: o resultado do DuckDB é convertido para o esquema que o Polars daria (o da mesma caixa rodando numa tabela
    vazia). Colunas de lista, estrutura, categoria ou duração deixam a caixa no Polars.
  - O relatório diz o motor (`extra["motor"]`: "DuckDB", o limite de memória e o quanto usou de disco, medido na
    pasta temporária durante a caixa).

## Memória para os resultados (RF-5434, RF-5435)

- `services/perf_settings.py` (novo): `<dados>/desempenho.json` com `results_memory_mb` (ou ausente = do perfil),
  validado entre 512 MB e 75% da RAM; `GET/PUT /api/desempenho`. Ordem: `PRODATA_CACHE_MEMORY_MB` > personalizado >
  perfil.
- `ResultCache.set_limit(bytes)`: muda o limite na hora e chama `make_room` (053) se passou.
- `cli.py` lê o mesmo arquivo. Tela: controle deslizante em **Desempenho do programa → Avançado**.

## Perfil (RF-5431..5433)

- `ExecutionSettings.profile` (052) e a preferência do programa (`localStorage` na tela; o servidor recebe o perfil
  em cada pedido de execução, e a linha de comando tem `--perfil`).
- `engine/profile.py`: traduz o perfil em `max_parallel`, limite de memória, regra do grande volume e uso do DuckDB.
- **T06 e T06b em detalhe (2026-12-03):**
  - `engine/profiles.py`: Equilibrado (metade dos núcleos, de 2 a 4; 1/4 da RAM para os resultados), Alta performance
    (todos os núcleos menos um; 1/2 da RAM; DuckDB nas caixas grandes, T05) e Baixo consumo (uma caixa por vez; 1/8 da
    RAM; no modo Automático, grande volume quando uma fonte passa de 100 MB).
  - Perfil efetivo: o do fluxo, quando não é o padrão; senão, na tela, o do programa (a rota de execução troca o perfil
    do fluxo pelo do programa, como faz com o modo da 053). Agendado e linha de comando usam o do fluxo (RF-5432).
    Como hoje o padrão do fluxo é Equilibrado, "Equilibrado" no fluxo quer dizer "o do programa".
  - A memória para os resultados é uma só, do programa (o cache é compartilhado): a variável
    `PRODATA_CACHE_MEMORY_MB` > o valor personalizado > o do perfil do programa. `services/perf_settings.py` guarda o
    perfil do programa e o valor personalizado em `<dados>/desempenho.json` (de 512 MB a 75% da RAM);
    `GET/PUT /api/desempenho` devolve também a RAM, os núcleos e o efeito de cada perfil neste computador.
    `ResultCache.set_limit` muda na hora e solta o que passar (a linha de comando lê o mesmo arquivo ao começar).
  - O perfil efetivo vai no relatório (`run_mode.profile`) e no histórico de cada execução (RF-5433).
  - Tela: a seção Perfil em Execução do fluxo… (três cartões com desenho, frase e o efeito neste computador) e o
    diálogo Exibir → Desempenho do programa (o perfil do programa e, em Avançado, a memória para os resultados num
    controle deslizante, com a RAM e o valor do perfil marcados, o aviso acima de 50% e Voltar ao do perfil).

## Decisões de 2026-12-03 (T09 e T10)

- **T09, API Loop (RF-5407):** `connectors/api.py` avisa o loop quando a API responde 429 (`on_throttle`, antes
  de esperar o `Retry-After`); `connectors/api_loop.py` passa a fazer uma chamada por vez daí em diante (um
  cadeado em volta de cada chamada) e devolve `slowed`; a caixa põe o aviso no verso. A ordem já vem da tabela de
  entrada (índice da chamada). O fluxo de exemplo (`samples/workflows.py`) passa a 8 chamadas ao mesmo tempo e 30
  por segundo. Medição do CA-01 com o script de uma caixa por vez contra o paralelo do perfil.
- **T10, O do programa (RF-5431, RF-5432):** `ExecutionProfile` ganha `program`, o novo padrão (os perfis ainda
  não foram publicados: nenhum fluxo salvo traz `balanced` com o sentido antigo). O executor resolve o perfil no
  começo de `run` com `program_profile` (o `PerfSettings` do programa, ligado em `build_services`), para a tela, o
  agendador e a linha de comando; a rota de execução deixa de trocar o perfil. Equilibrado passa a ser escolha
  explícita. Tela: o quarto cartão "O do programa" em Execução do fluxo…, com "hoje: <perfil>"; o resumo diz
  "perfil do programa (Baixo consumo)". O relatório guarda o perfil que valeu e se veio do programa.

## Conferências

- `tests/test_parallel.py` (mesmo resultado em paralelo e em sequência para todos os fluxos de exemplo e de teste,
  admissão pela memória, recursos exclusivos em ordem, relatório em ordem, Parar com várias caixas em curso),
  `tests/test_shared_cache.py`, `tests/test_duck_equiv.py`, `tests/test_profiles.py`.
- `scripts/medir_motor.py`: os três perfis, comparados com a linha de base (051) e com a medição depois da 053.
- `scripts/conferir_tela_097.py`: `paralelo` (várias caixas acesas, faixas na linha do tempo), `perfis`.
