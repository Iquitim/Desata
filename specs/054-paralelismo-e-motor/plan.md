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

## Cache compartilhado (RF-5411..5414)

- `ResultCache` ganha um índice de leituras por `(impressão da fonte, opções, assinatura do arquivo)` →
  `(fluxo, caixa, porta)`; a caixa de leitura consulta antes de ler e referencia o mesmo Arrow (sem copiar).
- Subfluxo: chave pela versão do subfluxo e pelas impressões das entradas.
- `graph.upstream_signature`: tira nome, posição, anotação e `collapsed` da impressão (hoje parte entra pela
  configuração serializada); teste garante que mudar o rótulo não invalida.
- Origem (protegido, espaço, biblioteca) entra na chave: leituras não cruzam origens diferentes.

## DuckDB (RF-5421..5423)

- `engine/duck.py` (novo): conexão por execução com `memory_limit` e `temp_directory`; recebe as entradas como Arrow
  (sem cópia) e devolve Arrow; implementações de Join, Summarize, Sort e Unique por SQL gerado, com o mesmo
  tratamento de nulos e tipos das versões em Polars.
- Escolha do motor por caixa: perfil, linhas estimadas e a lista do que só o Polars faz igual.
- Testes de equivalência Polars × DuckDB com dados que exercitam nulos, tipos mistos, chaves repetidas, datas.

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

## Conferências

- `tests/test_parallel.py` (mesmo resultado em paralelo e em sequência para todos os fluxos de exemplo e de teste,
  admissão pela memória, recursos exclusivos em ordem, relatório em ordem, Parar com várias caixas em curso),
  `tests/test_shared_cache.py`, `tests/test_duck_equiv.py`, `tests/test_profiles.py`.
- `scripts/medir_motor.py`: os três perfis, comparados com a linha de base (051) e com a medição depois da 053.
- `scripts/conferir_tela_097.py`: `paralelo` (várias caixas acesas, faixas na linha do tempo), `perfis`.
