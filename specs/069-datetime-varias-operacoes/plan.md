# Plano da spec 069

## Motor

- `DateTimeStep` recebe os campos que hoje são de `DateTimeConfig`. `DateTimeConfig` passa a ter `steps`.
- `domain/config_upgrades.py` e `web/js/config_upgrades.js`: a configuração solta vira `{steps: [config]}`. O validador
  da configuração usa a mesma função.
- `engine/datetime_recipes.apply_many`: aplica `apply` em fila sobre o plano. Cada passo conta sobre a tabela que chegou
  nele. `extra.datetime` vira uma lista, um item por operação; a tela continua lendo o formato antigo do cache.
- `_shift`: direção, base de duração, quantidade de duração (coluna ou escrita).

## SQL

- A primeira operação lê o bloco anterior, como hoje; as outras leem a consulta da operação de cima.
- Os tipos e a amostra entre uma operação e a próxima vêm do próprio motor, aplicado a uma tabela vazia (tipos) e à
  amostra da última execução (formatos e anos de feriado). Assim, a regra de tipos fica num lugar só.

## Tela

- `datetime_steps.js`: a lista, com o corpo de cada operação (cartões e campos), e as colunas previstas de cada uma.
- `list_field.js` recebe de fora quem sabe encadear (`hooks.chain`); sem ele, vale a regra das fórmulas.
- `popover.js`: posição de um painel ao lado de um botão, com o tamanho medido, usada pelo seletor **Outra linha** e pelo
  catálogo de funções.
- Previsão das colunas em `store.upstreamColumns`, onde já está a das fórmulas.

## Riscos

- Cache: a assinatura da caixa muda com o formato novo, e a primeira execução depois de atualizar refaz a DateTime.
- A leitura das primeiras linhas (formato) da operação 2 roda a 1 só nessas linhas.
