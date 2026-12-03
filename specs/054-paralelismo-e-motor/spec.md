# Spec 054: paralelismo e motor (ramos ao mesmo tempo, cache compartilhado, DuckDB, perfil de execução)

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

Quinta e última spec da 0.9.7 a ser implementada. Mexe na ordem de execução: entra com a base das specs 051 a 053
pronta e medida.

## Contexto

Pedido do usuário (listas "Paralelismo e pipeline mais inteligentes" e "Backend de execução configurável"):

> Paralelismo entre ramos independentes do fluxo; execução de caixas em paralelo quando não há dependência; melhor
> uso de múltiplos núcleos em operações que o Polars/DuckDB já suportam bem; cache mais granular e reutilização entre
> execuções.

> Manter o motor atual como padrão (leve e rápido), mas permitir opções mais pesadas: DuckDB como motor principal em
> mais operações; modo "alta performance" vs "baixo consumo de memória".

Decisão do usuário (2026-11-28): **sem motor externo** (Spark ou serviço): a constituição continua mantendo tudo
neste computador.

Situação conferida no código:

- O runner percorre a ordem topológica **uma caixa por vez** (`for node_id in order`), mesmo quando dois ramos não
  dependem um do outro (o exemplo do programa tem sete etapas quase independentes).
- O Polars já usa vários núcleos **dentro** de cada caixa; entre caixas, nada roda junto.
- O cache é por caixa e por fluxo: duas caixas (ou dois fluxos) que leem o mesmo arquivo com as mesmas opções leem
  duas vezes.
- O DuckDB já executa a caixa SQL, partes do Join (ASOF) e a verificação do SQL gerado; Join, Summarize e Sort comuns
  usam o Polars na memória.

## Princípios

- **O mesmo resultado em qualquer ordem:** paralelo, sequencial, Polars ou DuckDB dão a mesma tabela (testes).
- **Não estourar a memória para ganhar tempo:** caixa só começa ao mesmo tempo que outra se as duas cabem juntas.
- **Escolha simples:** três perfis com nomes claros, não uma lista de chaves técnicas.

## Requisitos

### A. Ramos ao mesmo tempo

| ID | Requisito |
|----|-----------|
| RF-5401 | Caixas cujas entradas já estão prontas e que não dependem uma da outra **rodam ao mesmo tempo**, até um máximo de execuções simultâneas (padrão: metade dos núcleos, de 2 a 4; perfil, seção D). |
| RF-5402 | **Admissão pela memória:** uma caixa só começa junto com outras se a soma das estimativas (spec 053) cabe no limite; senão, espera a vez, e o painel diz "esperando memória". |
| RF-5403 | **Efeitos fora do programa ficam em ordem:** caixas que gravam no mesmo arquivo ou pasta (Output Data), chamam a mesma API ou o mesmo banco rodam uma de cada vez entre si, na ordem do fluxo; as demais podem rodar junto. |
| RF-5404 | O canvas mostra todas as caixas em execução acesas ao mesmo tempo; o painel de desempenho mostra a linha do tempo em faixas (spec 051, RF-5124). |
| RF-5405 | **Parar** e os **limites** (spec 052) valem para todas as caixas em curso: Parar encerra as isoladas e não começa nenhuma nova. |
| RF-5406 | O relatório, o Log e o histórico continuam em ordem do fluxo (a ordem topológica), não na ordem em que terminaram. |
| RF-5407 | **API Loop rápido sem abusar da API** (decisão do usuário em 2026-12-03): as chamadas dentro do API Loop já podem ser simultâneas ("Chamadas ao mesmo tempo") e seguem o teto de "Chamadas por segundo". Quando a API responde **429** (chamadas demais), a caixa espera o que a API pediu e, até o fim da execução, faz **uma chamada por vez**; o verso da caixa avisa ("A API pediu para ir mais devagar: a caixa passou a fazer uma chamada por vez"). As linhas saem na ordem da tabela de entrada, qualquer que seja o número de chamadas ao mesmo tempo. Duas caixas na mesma API continuam uma de cada vez (RF-5403). O fluxo de exemplo chama o IBGE com 8 chamadas ao mesmo tempo e até 30 por segundo (antes, 4 e 5 por segundo: o API Loop ocupava 5,3 s dos 6,2 s do exemplo). |

### B. Cache compartilhado e mais fino

| ID | Requisito |
|----|-----------|
| RF-5411 | **Mesma leitura, uma vez:** duas caixas (no mesmo fluxo ou em fluxos abertos em abas) que leem a mesma fonte com as mesmas opções e a mesma versão do arquivo reaproveitam a leitura (impressão da fonte + opções). O verso da caixa diz "leitura reaproveitada de Vendas (outra aba)". |
| RF-5412 | **Subfluxo:** o resultado de um subfluxo com as mesmas entradas e a mesma versão é reaproveitado entre os fluxos que o usam. |
| RF-5413 | **Mudar só o nome ou a posição** de uma caixa, ou a anotação, não invalida o resultado dela nem das seguintes (a impressão considera só o que muda o dado). |
| RF-5414 | O reaproveitamento respeita a confidencialidade: leitura de um fluxo protegido (spec 046) ou de um espaço da equipe não é reaproveitada por fluxo de outra origem. |

### C. DuckDB em mais operações

| ID | Requisito |
|----|-----------|
| RF-5421 | No perfil **Alta performance**, ou quando a estimativa da caixa não cabe na memória, **Join**, **Summarize**, **Sort** e **Unique** com mais de 1 mi de linhas executam no DuckDB, com transbordo para o disco na pasta de dados (`<dados>/duckdb_tmp/`) e o limite de memória do DuckDB igual ao da caixa. |
| RF-5422 | O resultado é o mesmo do Polars (tipos, nulos, ordem quando a caixa ordena); o que o DuckDB não faz igual fica no Polars (a lista está no Manual de cada ferramenta). |
| RF-5423 | O verso da caixa e o painel dizem qual motor rodou a caixa ("DuckDB, com 1,2 GB no disco"). |

### D. Perfil de execução e memória para os resultados

| ID | Requisito |
|----|-----------|
| RF-5431 | **Perfil** em **Execução do fluxo…** (spec 052) e como padrão do programa (Exibir → **Desempenho do programa**): **Equilibrado** (padrão: paralelo até a metade dos núcleos, modo automático da 053), **Alta performance** (todos os núcleos menos um, DuckDB nas caixas grandes, limite de memória dos resultados em 1/2 da RAM) e **Baixo consumo** (uma caixa por vez, limite em 1/8 da RAM, grande volume sempre que a fonte passar de 100 MB). Cada um com um desenho, a frase do que muda e o efeito estimado neste computador. No fluxo, o padrão é **O do programa** (decisão do usuário em 2026-12-03): usa o perfil escolhido em Desempenho do programa e mostra qual vale hoje ("hoje: Baixo consumo"); Equilibrado, Alta performance e Baixo consumo no fluxo valem só quando escolhidos. |
| RF-5432 | O perfil escolhido no fluxo vale mais que o do programa. Com **O do programa**, a execução na tela, a agendada e a da linha de comando usam o perfil do programa, gravado em `<dados>/desempenho.json` (é o mesmo computador); sem o arquivo, **Equilibrado**. |
| RF-5433 | O perfil aparece no histórico de cada execução (051), para comparar o tempo e o pico entre perfis. |
| RF-5434 | **Memória para os resultados** (pedido do usuário em 2026-11-28): em **Desempenho do programa → Avançado**, quanto o programa usa da RAM para os resultados antes de mandá-los para o disco. Controle deslizante em GB, de 512 MB a 75% da RAM, com a memória do computador e o valor do perfil marcados; acima de 50%, o aviso de que o Windows pode usar o disco como memória e deixar tudo lento. **Voltar ao do perfil** desfaz. |
| RF-5435 | O valor personalizado vale mais que o do perfil, passa a valer na hora, sem reiniciar, e fica na pasta de dados deste computador (`<dados>/desempenho.json`), para a linha de comando e os agendamentos respeitarem também. A variável `PRODATA_CACHE_MEMORY_MB`, que existe hoje, continua valendo mais que tudo (para testes e servidores). O painel de desempenho mostra "personalizado: 6 GB". Não existe por fluxo: a memória do computador é uma só, e o limite por caixa já existe (spec 052). |

### E. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5441 | Guia: paralelismo (com a linha do tempo em faixas), reaproveitamento, DuckDB e os perfis, com esquema e prints nos dois temas e nas duas marcas. Notas da versão 0.9.7 com a medição antes e depois (051, RF-5161). |

## Critérios de aceite

- CA-01: no fluxo de exemplo (com o ritmo do API Loop de RF-5407), as etapas independentes rodam ao mesmo tempo e
  o tempo total cai pelo menos 30% em relação a uma caixa por vez, num computador de 4 núcleos ou mais, com a mesma
  saída.
- CA-02: dois ramos que juntos não cabem na memória rodam um depois do outro, com "esperando memória" no painel.
- CA-03: dois Output Data no mesmo arquivo rodam em ordem; duas APIs diferentes rodam juntas.
- CA-04: dois fluxos em abas que leem o mesmo CSV leem uma vez só.
- CA-05: Join de 5 mi × 5 mi no perfil Alta performance roda no DuckDB com transbordo e dá a mesma tabela do Polars.
- CA-06: no perfil Baixo consumo, o pico do fluxo de referência fica abaixo de 1/8 da RAM.
- CA-07: mudar a memória para os resultados para 2 GB vale na hora (o cache solta resultados até caber), aparece no
  painel e é respeitado por um agendamento; voltar ao do perfil desfaz.
- CA-08: uma API que responde 429 faz o API Loop passar a uma chamada por vez até o fim, com o aviso no verso da
  caixa, e a tabela sai na ordem da entrada.
- CA-09: com o programa em Baixo consumo, um fluxo em O do programa roda em Baixo consumo na tela, no agendado e na
  linha de comando; um fluxo em Equilibrado roda em Equilibrado.
