# Rascunho do guia — Spec 054: paralelismo e motor (0.9.7)

> Rascunho acumulado durante as tarefas da spec 054. Vai para o capítulo **Desempenho** de `docs/guia/guia.html` e
> para o Manual no fechamento da versão 0.9.7, depois de concluídas todas as specs (051 a 057).

## Caixas ao mesmo tempo (T01 — RF-5401, RF-5406)

### Para que serve
Ramos do fluxo que não dependem um do outro (ler os clientes enquanto lê as vendas, por exemplo) rodam juntos, e o
fluxo termina antes.

### Como funciona
- Cada caixa começa assim que as caixas antes dela terminam. No desenho, todas as que estão rodando ficam acesas ao
  mesmo tempo.
- **Quantas ao mesmo tempo:** no perfil Equilibrado (padrão), a metade dos núcleos do computador, de 2 a 4.
- **Rodam sozinhas** (nada roda junto): o Fim de um laço, o subfluxo e a caixa com limite de memória próprio que fica
  no processo principal (a medida da memória seria a do programa inteiro). No grande volume e com limite de memória
  no fluxo, as caixas rodam uma de cada vez.
- **Agendado e linha de comando:** as fontes leem primeiro, todas; se o formato de uma mudou de um jeito perigoso,
  nada mais roda (como antes).
- O relatório, o Log e o histórico continuam na ordem do fluxo, não na ordem em que as caixas terminaram.
- **O resultado é o mesmo** em paralelo e em sequência.

### Quanto ganha
- No fluxo de exemplo, 6,2 s viram 5,5 s: quase todo o tempo está numa caixa só (o API Loop dos municípios, 5,3 s),
  e uma caixa não fica mais rápida rodando junto com outras. Fluxos com vários ramos pesados ganham mais.

### Dica
- Ramos independentes lado a lado no desenho aproveitam o paralelismo; uma corrente longa de caixas, uma depois da
  outra, não.

## Memória e recursos (T02 — RF-5402, RF-5403)

### Como funciona
- **Esperando memória:** uma caixa só começa junto com as que já estão rodando se, somadas, cabem na memória para os
  resultados. Se não cabem, ela espera uma terminar: o cartão fica com o selo "esperando memória" e a barra de status
  diz quantas esperam. Sozinha, a caixa começa sempre.
- **Uma de cada vez onde precisa:** caixas que gravam no mesmo arquivo, chamam a mesma API, leem do mesmo banco ou
  do Jira rodam uma depois da outra, na ordem do fluxo. Caixas de arquivos, APIs ou bancos diferentes rodam juntas.

### Dica
- Se muitas caixas ficam "esperando memória", o perfil Baixo consumo (uma de cada vez) ou o grande volume deixam a
  execução mais previsível.

- **Print:** um ramo esperando memória (selo no cartão) ao lado de outro rodando.

## Parar e a linha do tempo (T03 — RF-5404, RF-5405)

### Como funciona
- **Várias caixas acesas:** no desenho, todas as caixas que estão rodando brilham ao mesmo tempo.
- **Parar** com várias em curso: nenhuma caixa nova começa, a caixa isolada é encerrada no meio, e a barra de status
  diz quem falta terminar: "Parando: esperando 2 caixas em curso terminarem (Vendas norte, Vendas sul)".
- **Linha do tempo em faixas** (painel de desempenho, telas da 051): cada caixa sabe quando começou, então as que
  rodaram juntas aparecem lado a lado, cada uma na sua faixa.

- **Prints:** `paralelo-acesas.png` (dois ramos acesos ao mesmo tempo); a linha do tempo em faixas vem com as telas da
  051.

## Mesma leitura, uma vez (T04 — RF-5411..5414)

### Como funciona
- Duas caixas que leem o mesmo arquivo com as mesmas opções, no mesmo fluxo ou em fluxos abertos em abas, leem uma
  vez só: a segunda usa a tabela que a primeira leu. O relatório diz "leitura reaproveitada de Vendas (outra aba)".
- Se o arquivo mudou, ou se as opções são outras, lê de novo.
- **Subfluxo:** com as mesmas entradas e a mesma versão do subfluxo, o resultado é reaproveitado entre os fluxos que
  o usam.
- **Renomear, mover ou mudar os limites** de uma caixa (tempo máximo, memória máxima, rodar isolada) não faz ela nem
  as seguintes rodarem de novo: só o que muda o dado conta.
- **Espaço da equipe:** o que foi lido num espaço não serve a um fluxo deste computador, nem o contrário.

## DuckDB nas caixas grandes (T05 — RF-5421..5423)

### Como funciona
- **Join, Summarize, Sort e Unique** com mais de 1 milhão de linhas rodam no DuckDB quando o perfil é Alta
  performance ou quando a caixa não caberia na memória para os resultados. O DuckDB usa o disco (na pasta de dados,
  `duckdb_tmp`) quando a memória aperta.
- **O resultado é o mesmo** do motor de sempre: a mesma ordem das linhas, os mesmos vazios, os mesmos tipos.
- **Ficam no motor de sempre:** a moda, a concatenação e a mediana de datas ou textos no Summarize; o Join pela data
  anterior mais próxima; chaves de tipos diferentes; colunas de lista, estrutura, categoria ou duração.
- O relatório da caixa diz o motor: "DuckDB, com 96 MB no disco".
- Se nem usando o disco couber no limite de memória da caixa, a mensagem é a de sempre: "Passou do limite de memória
  de 2 GB".

- **Manual:** no Join, Summarize, Sort e Unique, a lista do que roda no DuckDB e do que fica no motor de sempre.

## Perfis e memória para os resultados (T06, T06b — RF-5431..5435)

### Como funciona
- **Três perfis**, com um desenho e o efeito neste computador:
  - **Equilibrado** (padrão): algumas caixas ao mesmo tempo (metade dos núcleos, de 2 a 4) e um quarto da memória
    para os resultados.
  - **Alta performance:** quase todos os núcleos, metade da memória e o DuckDB nas caixas grandes.
  - **Baixo consumo:** uma caixa por vez, um oitavo da memória e, no modo Automático, o grande volume para fontes acima
    de 100 MB.
- **Onde:** em Exibir → Desempenho do programa (o perfil do programa) e em Execução do fluxo… Ali, o padrão é **O do
  programa**: o fluxo segue o perfil do programa, na tela, nos agendamentos e na linha de comando, e o cartão mostra o
  de hoje ("Hoje: Baixo consumo"). Escolher Equilibrado, Alta performance ou Baixo consumo no fluxo faz ele rodar
  sempre daquele jeito, qualquer que seja o perfil do programa.
- **Memória para os resultados** (Desempenho do programa → Avançado): quanto o programa guarda dos resultados na
  memória antes de mandá-los para o disco, de 512 MB a 75% da memória do computador, com a marca do valor do perfil.
  Acima de metade, um aviso: o Windows pode passar a usar o disco como memória. Vale na hora, sem reiniciar, e também
  para a linha de comando e os agendamentos. **Voltar ao do perfil** desfaz. É do programa todo, não de um fluxo.
- O histórico de cada execução guarda o perfil, para comparar tempo e memória entre perfis.

- **Prints:** `perfil-fluxo.png` (O do programa e os três perfis em Execução do fluxo…), `perfil-do-programa.png`
  (o cartão O do programa com o perfil de hoje) e `desempenho-programa.png` (o perfil do
  programa e a memória para os resultados, com o aviso).

## Medição dos perfis (T07)

- `scripts/medir_motor.py --linhas 5000000 --rotulo 054 --modo perfis`: cada perfil num processo, com as tabelas
  gravadas comparadas. Resultado em `docs/desempenho/054-5000k-perfis.json` (16 núcleos, 61,7 GB).
- **As mesmas tabelas nos três perfis.** O Join de 5 mi × 5 mi roda no DuckDB na Alta performance (CA-05). No Baixo
  consumo, o pico do programa ficou em 2,5 GB, abaixo de 1/8 da memória (7,7 GB) (CA-06), contra 4,4 GB no
  Equilibrado.
- **Tempo, honestamente:** nestes fluxos, a Alta performance não ficou mais rápida que o Equilibrado (o Polars já usa
  todos os núcleos dentro de cada caixa; o DuckDB e as caixas a mais ao mesmo tempo custam um pouco). Ela ajuda quando
  o fluxo tem vários ramos pesados ou caixas que não caberiam na memória. O Baixo consumo é mais lento (uma caixa por
  vez, mais disco) e usa bem menos memória.
- **Fluxo de exemplo (CA-01):** na 0.9.6, 6,2 s, quase todos no API Loop dos municípios (5,3 s: 5 chamadas por
  segundo). Agora o exemplo chama o IBGE com 8 chamadas ao mesmo tempo e até 40 por segundo: 1,85 s com uma caixa por
  vez e 1,13 s com caixas ao mesmo tempo (−39%; medianas de 12 rodadas alternadas). Se uma API responder 429, o API
  Loop passa a uma chamada por vez e avisa no verso da caixa.
