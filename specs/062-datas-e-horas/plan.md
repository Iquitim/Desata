# Plano da spec 062

## O que a auditoria de 2026-12-09 achou, além do que a spec já lista

Testado com um CSV e um Excel de exemplo, no scratchpad da sessão:

- **`profiling.simple_type`** chama a Hora e a Duração de "Date", porque usa `is_temporal()`. Toda a tela trata essas
  colunas como data: rótulo, calendário do Filter, operações da Summarize e formatos. É o ponto central da correção.
- **Excel:**
  - a coluna só de datas chega como `Datetime`, com 00:00;
  - a célula de hora chega como **31/12/1899 14:30**;
  - a duração ("[h]:mm:ss") chega certa, como `Duration`.
- **Gravar:**
  - o `write_excel` do polars grava a Duração como número comum e a Hora como data e hora;
  - o `write_csv` **falha** com Duração ("cannot be written to CSV"), ou seja, o Output Data em CSV quebra.
- **Fórmula com duração:** o DuckDB devolve INTERVAL, e o polars não importa INTERVAL ("could not import from
  month_day_nano_interval"). Uma fórmula que subtrai duas datas e horas, ou que repassa uma coluna Duração, quebra com
  esse erro técnico.

## A. Tipos e leitura

- **`engine/profiling.py`:**
  - `simple_type` passa a dar "Time" para `pl.Time` e "Duration" para `pl.Duration`;
  - "Datetime" e "Date" continuam;
  - os usos (`large_mode`, `runner`, `schema_drift`, `transform`) são revistos um a um: o que hoje cai em "Date" por
    acidente ganha o caso certo ou uma recusa clara.
- **`ingestion/temporal.py` (novo).** Uma função `refine(df, column_names) -> (df, decisions, notes)` aplicada depois
  da leitura de CSV, texto e Excel:
  - **Hora ou Duração (RF-6202):**
    - a coluna `Time` cujo nome casa com a lista de nomes de tempo gasto vira `Duration`;
    - a coluna de texto em que todo valor não vazio casa com `^-?\d{1,}:\d{2}(:\d{2})?$` e algum passa de 23:59:59
      vira `Duration` (convertida de "26:30:00" para 26 h 30 min);
    - as outras ficam `Time`.
  - **Formatos de data e hora (RF-6203):** "14h30", "2:30 PM", milissegundos e ISO com fuso (com `str.to_datetime`
    com fuso e depois `convert_time_zone` para o fuso local, `tzlocal` pela biblioteca padrão:
    `datetime.now().astimezone().tzinfo`, e `replace_time_zone(None)`). A nota diz de onde para onde converteu.
  - **Excel (RF-6204):**
    - `Datetime` com todas as horas 00:00 vira `Date`;
    - `Datetime` com todos os dias em 1899-12-30 ou 1899-12-31 vira `Time`.
- **Partes, no modo grande volume.** `csv_parts` e `arrow_parts` recebem as `decisions` tomadas no primeiro bloco
  (coluna → tipo) e aplicam a mesma conversão em cada parte, com `temporal.apply(frame, decisions)`. Isso garante o
  mesmo tipo em todas as partes. A coluna de Duração vinda de texto é lida como texto no esquema do bloco e convertida
  depois.
- **`engine/convert.py`:** `convert` ganha os alvos `Datetime`, `Time` e `Duration` (RF-6205):
  - texto nos formatos do RF-6203;
  - duração de "1:30", "1:30:00", "90 min", "1,5 h" e de número com a unidade escolhida (opção nova `duration_unit`
    no `SelectField`, só para número → Duração);
  - o relatório de falhas e os exemplos são os de hoje.
  - `Datetime` → `Date` conta as linhas com hora diferente de 00:00, para o aviso do RF-6206.
- **`nodes/prep.py`:** `_TYPE_LABELS` ganha "Datetime" ("Data e hora"), "Time" ("Hora") e "Duration" ("Duração"),
  para o Select, a Formula e a Multi-Row. O SQL do Select (`prep_sql.cast_sql`) ganha as macros `pd_para_data_hora`,
  `pd_para_hora` e `pd_para_duracao` em `sql/macros.py`, com as mesmas listas de formatos do `convert` (o teste de
  equivalência compara os dois).

## B. Mostrar

- **`web/js/types.js`:** "Datetime" → "data/hora", "Time" → "hora", "Duration" → "duração", com o nome por extenso.
- **`web/js/time_format.js` (novo):** `temporalText(type, value, { seconds })`.
  - Data e hora como dd/mm/aaaa hh:mm, e ss quando a coluna tem segundos (decidido por página de resultados, pela
    própria página: algum valor com segundos diferente de 0).
  - Hora como hh:mm(:ss).
  - Duração, que a API manda em segundos (`serialize.json_value`), como h:mm:ss, passando de 24 h, com o sinal.
  - `durationWords(seconds)` dá "1 dia, 2 h 30 min" para a dica.
  - É usado em `results.js` (célula sem formato), `explore.js`, na prévia da vista Dados, no Browse e nos detalhes da
    coluna.
- **`col_format.js` e `col_format_ui.js` (spec 038):**
  - os tipos `time` e `duration` com os padrões do RF-6212;
  - `kindsFor("Time")` → `['time']` e `kindsFor("Duration")` → `['duration']`;
  - padrões novos de data e hora: "seg 08/12 14:30" e "há 3 horas" (relativo ao momento da tela, com dica da data
    exata).
- **`nodes/excel_output.py` (RF-6213).** Antes de `write_excel`:
  - a Duração vira fração de dia (`total_seconds / 86400`, Float64), com formato `[h]:mm:ss`;
  - a Hora vira fração de dia, com formato `hh:mm` ou `hh:mm:ss`;
  - a data e hora recebe `dd/mm/yyyy hh:mm` e a data, `dd/mm/yyyy`, quando a pessoa não escolheu outro formato
    (`excel_formats`).
- **CSV e texto (`nodes/io.py`).** Antes de `write_csv`, a Duração vira texto h:mm:ss, porque o polars não grava
  Duration em CSV. A opção nova `datetime_style` ("ISO", o padrão, ou "Brasileiro") define a data e hora e a data.
  Parquet e banco ficam com o tipo nativo.
- **Gráficos e dashboard (RF-6214).**
  - `dash_compute.js` reconhece "HH:MM:SS" e a duração em segundos pelo tipo da coluna;
  - o eixo de data e hora ganha o agrupamento por **hora**, além de dia, semana e mês;
  - a Duração entra em soma e média e é formatada com `temporalText`.

## C. Fórmulas

- **Unidades (RF-6221).** `_UNIT` ganha 'hour' (hora, horas, h), 'minute' (minuto, minutos, min), 'second' (segundo,
  segundos, s) e '15 minutos' e '30 minutos' (só para `DateTrunc`, que usa `time_bucket`). Uma unidade fora da lista
  vira `error('Unidade "x" desconhecida. Use: segundo, minuto, hora, dia, semana, mês, trimestre ou ano.')`, com a
  função `error()` do DuckDB, em vez do texto técnico.
- **Tipo pelo argumento (RF-6222, RF-6223)**, com `typed_sql(expression, columns) -> str` (novo, em `formula.py`):
  1. faz o `transpile` de hoje;
  2. para cada `ax_dateadd(…)` e `ax_datetrunc(…)`, de dentro para fora, descobre o tipo do argumento de data com
     `DESCRIBE SELECT <arg> FROM t`, sobre uma relação vazia com os tipos das colunas (a mesma de `validate`);
  3. troca pela variante: `ax_dateadd_d` (Date, com unidade de dia para cima e literal), que devolve DATE, ou
     `ax_dateadd_ts`, que devolve TIMESTAMP. O `DateTrunc` segue a mesma regra.
  - O `DateParse` escolhe pela string do formato quando ela é literal (tem %H, %M, %S ou %I → TIMESTAMP), e
    TIMESTAMP quando não é literal.
  - As variantes ficam num dicionário `TYPED_VARIANTS`, criado em `connect()` e incluído em `sql/macros.macros_used`,
    para o SQL copiado rodar sozinho.
  - `evaluate_columns`, `validate`, `evaluate_mask` e o SQL da Formula, do Filter e da Multi-Row (`prep_sql`) passam a
    chamar `typed_sql`, com os tipos que cada um já conhece (o `df.schema`, as colunas da validação, os
    `source.kinds`).
- **INTERVAL (RF-6226).** Em `evaluate_columns`, se o `DESCRIBE` do resultado dá INTERVAL, o SELECT devolve
  `CAST(round(epoch(v) * 1e6) AS BIGINT)`, e o polars converte para `pl.Duration("us")`. O mesmo vale para a máscara
  e para a Multi-Row (`multirow._evaluate`). As colunas Duration de entrada já chegam ao DuckDB como INTERVAL, e as
  contas do RF-6226 saem naturais no DuckDB (TIMESTAMP − TIMESTAMP, TIMESTAMP + INTERVAL, INTERVAL × número). O teste
  confere cada uma, e as que o DuckDB não faz (INTERVAL × DOUBLE em algumas versões) ganham macro.
- **Funções novas (RF-6224)** em `ALTERYX_FUNCTIONS` e `FUNCTION_DOCS`, com exemplo:
  - `ToTime` (`TRY_CAST AS TIME`, com "14h30" pelo `regexp_replace`);
  - `ToDuration(x, u)`;
  - `Second`, `DateOf`, `TimeOf`;
  - `DateTime(d, t)` (`d + t`);
  - `DurationBetween`;
  - `TotalHours`, `TotalMinutes` e `TotalSeconds` (`epoch(x) / 3600`…).
  - O assistente (spec 010) lista as funções novas na categoria Datas.
- **`CASTS` e `_DUCK_TYPES`** ganham "Datetime", "Time" e "Duration" (RF-6225). O tipo "Automático" de uma expressão
  TIMESTAMP continua TIMESTAMP: hoje já continua. O erro era o `CAST(... AS DATE)` dentro das macros, que sai.

## D. Filter, Summarize, Join

- **`nodes/filter_time.py` (novo, porque o `prep.py` não pode passar de 800 linhas):** `time_condition(schema, cfg)`
  para os operadores novos do Filter básico. O `Operator` ganha:
  - `between` (`value` e o campo novo `value2`);
  - `last_n` (`value` como número e o campo novo `unit`: horas, dias, meses);
  - `today`, `yesterday` e `this_month`;
  - `time_between` (hora do dia, `value` e `value2` como hh:mm, atravessando a meia-noite quando o início é maior que
    o fim).
- **Operadores por tipo.** O Inspector mostra só os operadores do tipo da coluna, com o mecanismo `options_by_type`,
  que a Summarize já usa:
  - Hora: `==`, `<`, `>`, `between`;
  - Duração: `<`, `>`, `between`, com o valor em "1:30" ou "90 min", lido por `convert`;
  - Data e hora: os de data mais os do RF-6231.
- **O mesmo no SQL** do Filter (`prep_sql.simple_sql`) e no grande volume (`simple_condition`, que já é a expressão
  dos dois modos, spec 053).
- **`web/js/fields.js` (widget `filter_value`).** O calendário ganha o campo de hora quando a coluna é data e hora ou
  o operador é `time_between`, e aparece o segundo valor para `between`.
- **Summarize (`transform.py`):**
  - `AGG_BY_TYPE` ganha "Time" (mín., máx., contar) e "Duration" (soma, média, mediana, mín., máx.);
  - `_check_operation` recusa, com o nome em português, o que não faz sentido (soma de Hora).
- **Join.** Ao conferir as chaves, Data contra Data e hora gera o aviso, já existente para tipos diferentes, com a
  ação **Juntar pelo dia**, que grava `day_match: true` na chave. O motor e o SQL usam `CAST(x AS DATE)` do lado com
  hora.

## E. Caixa DateTime

- **`nodes/datetime_tool.py` (novo):** `@tool(type="prep.datetime", name="DateTime", category="prep")`, com
  `DateTimeConfig`:
  - `recipe` (os 8 cartões, widget `recipe_cards` com a lista própria `DATETIME_RECIPES` em `datetime_recipes.js`) e os
    campos de cada cartão, com `show_if` por receita;
  - **convert**: `column`, `format` ("auto" ou o texto), `result_type`;
  - **parts**: `column` e `parts`, uma lista de `{part, name}`;
  - **diff**: `start`, `end` ("agora" = vazio com `end_now`), `unit` (minutos, horas, dias, duração) e `business_days`;
  - **shift**: `column`, `amount`, `amount_column`, `unit`;
  - **round**: `column`, `period`, `mode` (início ou mais próximo);
  - **combine**: `date_column`, `time_column`, `empty_time`;
  - **bands**: `column` e `bands`, uma lista de `{name, start}` com o fim implícito no próximo início. A validação
    recusa a sobreposição e o buraco no Pydantic;
  - **business**: `start`, `end` (opcional), `schedule` (por dia da semana `{day, start, end, lunch_start, lunch_end,
    on}`), `place` (BR, UF ou município, como nos feriados) e `output` (dentro ou fora, tempo útil);
  - `target` (o nome da coluna nova).
- **Motor:** expressões polars para tudo, menos o tempo útil. **`engine/business_time.py` (novo)**,
  `business_seconds(start, end, schedule, holidays) -> pl.Series`:
  - por linha, soma, dia a dia, a interseção de `[início, fim]` com o expediente do dia, menos o almoço, pulando os
    feriados;
  - vetorizado por dia: explode as linhas em dias com `pl.date_ranges`, calcula a interseção de cada dia por
    expressão e soma por linha;
  - os feriados vêm de `catalog.holidays.table(ano_ini, ano_fim, place, edits=…)`, com as edições da pessoa (pela pasta
    do catálogo do `ctx`) e da equipe (`ctx.team_holidays`), como na caixa Dados públicos;
  - os dias úteis do `diff` usam a mesma tabela.
- **SQL (RF-6250)** em `prep_sql`, com uma função por receita:
  - o tempo útil vira CTEs: os feriados como `VALUES`, o expediente como `VALUES` por dia da semana,
    `generate_series` dos dias de cada linha e a soma da interseção;
  - o resultado é conferido com o motor no teste de equivalência.
- **Tela:**
  - os cartões e a prévia, com o mecanismo da Multi-Row (`multirow_recipes.js` serve de modelo, e a prévia usa a
    prévia da caixa que existe);
  - a régua das 24 horas para as faixas e o editor do expediente, em `datetime_ui.js` (novo);
  - o explicador em `explainers_window.js` ou num arquivo novo, se passar de 800 linhas;
  - o verso (contagens: convertidas, falhas, negativas, fora do expediente);
  - o ícone.

## F. Conferência e guia

- **Testes:**
  - `tests/test_temporal_read.py`: CSV, Excel, partes, fuso, nomes de duração;
  - `tests/test_convert_time.py`;
  - `tests/test_formula_time.py`: unidades, variantes por tipo, INTERVAL, funções novas e equivalência com o SQL;
  - `tests/test_filter_time.py`: a meia-noite, últimas N horas, SQL e grande volume;
  - `tests/test_datetime_tool.py`: os 8 cartões e o tempo útil com almoço, feriado, fim antes do início e virada de
    ano;
  - `tests/test_output_time.py`: Excel `[h]:mm:ss` relido e CSV com Duração;
  - prova por mutação nos pontos do RF-6261, feita como nas specs anteriores: o mutante é aplicado num arquivo
    temporário, o teste certo precisa falhar, e o resultado é registrado em `specs/062-datas-e-horas/mutacao.md`.
- `scripts/conferir_tela_062.py`, nas duas marcas.
- `docs/guia/imagens/novas_062.py`, com os prints; a seção nova no guia; o manual, os PDFs e o `contexto-ia.md`.

## Riscos

- **Mudar `simple_type` mexe em tudo o que lê o tipo.** A suíte inteira é a rede de proteção, e cada uso é revisto à
  mão (seção A).
- **Fluxos antigos com coluna Hora tratada como "Date"** no Filter (calendário de data) passam a ver os operadores de
  hora. Um valor de data salvo num filtro de coluna Hora dá erro claro, e não resultado errado.
- **O `DESCRIBE` por chamada custa uma consulta a mais por fórmula.** Ele é feito só quando a expressão tem
  `DateAdd`, `DateTrunc` ou `DateParse`, e o resultado fica guardado por (expressão, tipos).
