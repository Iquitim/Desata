# Plano da spec 058 (0.9.7)

## Regra do CNPJ (um lugar só)

- `domain/documents.py` (novo): `normalize_cnpj(text)` (tira pontuação e espaços, maiúsculas), `valid_cnpj(text)` e
  `cnpj_check_digits(base12)` com a regra da Receita (valor = ASCII − 48; pesos 5..2,9..2 e 6..2,9..2). O
  `nodes/quality.py` passa a importar daqui; `catalog/cnpj.py` também (o `_dv_ok` numérico sai).
- Os casos de teste (numéricos, alfanuméricos, minúsculas, dígito errado, todos iguais) ficam numa lista única em
  `tests/cnpj_casos.json`, usada pelo teste Python e pelo teste da tela (que chama `validCnpj` no navegador).

## Leitura (RF-5801..5804)

- `ingestion/readers.py`, CSV: os tipos vêm de `pl.scan_csv(...).collect_schema()` (só infere; não analisa o resto),
  como o grande volume já faz. As colunas inteiras são lidas como texto; uma coluna só vira inteiro se todos os
  valores preenchidos forem inteiros (`^\s*-?\d+\s*$`). Se não, fica texto, com a nota e o primeiro exemplo que não
  é número. Decimal e data (RF-5803): se a leitura falhar com "could not parse … at column 'X'", a coluna X entra em
  `schema_overrides` como texto e a leitura tenta de novo (até o número de colunas), com a nota.
- `ingestion/scan.py` (grande volume): a passada de identificadores (`_identifier_stats`) já conta os preenchidos e
  os só com dígitos; passa a contar também os inteiros e a guardar o primeiro exemplo que não é; a coluna só vira
  inteiro se todos forem; senão, texto com a mesma nota. Decimal e data: o mesmo novo-teste que o modo memória, na
  amostra e na leitura em blocos (o erro de um bloco refaz o plano com a coluna como texto).
- Excel (`_read_excel`): `fastexcel` com amostra da planilha inteira para os tipos (`schema_sample_rows=None`); uma
  coluna com números e texto é lida como texto (`dtypes`), os números inteiros escritos sem `.0`, com a nota.

## Ferramentas (RF-5811..5815)

- `nodes/regex_pieces.py`: base `[A-Za-z0-9]{2}\.?[A-Za-z0-9]{3}\.?[A-Za-z0-9]{3}/?[A-Za-z0-9]{4}-?\d{2}`, exemplo
  novo; a tela (`regex_builder.js`, `infer`) usa a base que vem do servidor, sem mudança.
- `web/js/col_format.js`: para a máscara `cnpj`, os caracteres são letras e números em maiúsculas (os dois últimos
  dígitos); a mensagem de tamanho diz "caracteres". `col_format_ui.js`: o exemplo da opção mostra o alfanumérico.
- `web/js/quality_rules.js`: exemplos do cartão com o alfanumérico; `validCnpj` igual ao Python (já é).
- `nodes/textual.py`: `mask_cnpj` em maiúsculas.
- `engine/formula.py`: `AlnumOnly` (macro DuckDB `upper(regexp_replace(CAST(s AS VARCHAR), '[^A-Za-z0-9]', '', 'g'))`
  e a versão Polars, como as demais) e a documentação; descrição de `DigitsOnly`.

## CNPJ da Receita (RF-5821, RF-5822)

- `catalog/cnpj.py`: `read_cnpj` com `normalize_cnpj`; 14 caracteres conferidos por `valid_cnpj`; 8 caracteres =
  raiz; só com números e menos de 14, completa com zeros como hoje. `check_filter`: `[A-Z0-9]{8}` ou `[A-Z0-9]{14}`.
  O filtro aplicado na leitura compara em maiúsculas. Dicionário de colunas atualizado.

## Conferências

- `tests/test_cnpj_alfa.py`: a regra, a leitura (CSV nos dois modos com a mesma tabela, Excel), as ferramentas, a
  fórmula e o filtro; mutações nos pontos principais.
- `scripts/conferir_tela_097.py`: `cnpj_alfa` (Regex, Formatação, Data Quality, filtro), nas duas marcas.
