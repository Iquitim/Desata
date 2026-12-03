# Spec 058: CNPJ alfanumérico em todo o programa, e leitura que não perde valor em silêncio

Status: Em andamento · Versão 0.9.7 · Criada: 2026-12-03

## Contexto

Pedido do usuário em 2026-12-03:

> Essas ferramentas já comportam o CNPJ alfanumérico que foi lançado esse ano? Ou melhor, o programa como um todo já
> comporta? — Pode fazer a 058 agora, aceite minúsculas.

A Receita Federal emite o CNPJ alfanumérico desde julho de 2026: as 12 primeiras posições aceitam letras maiúsculas e
números; os 2 dígitos verificadores continuam numéricos, calculados por módulo 11 com o valor de cada caractere igual
ao código ASCII menos 48 (o número vale ele mesmo; A vale 17, B 18…). Exemplo publicado: `12.ABC.345/01DE-35`. Os
CNPJs só com números continuam válidos.

Situação conferida com testes reais (2026-12-03):

- **Data Quality**, regra CNPJ válido: aceita o alfanumérico (motor e prévia da tela), em maiúsculas e minúsculas.
- **Mascarar** (LGPD): aceita (`**.ABC.345/****-**`).
- **Leitura de CSV**, nos dois modos: uma coluna de CNPJs só com números (sem zero à esquerda) nas primeiras 10 mil
  linhas e um CNPJ com letras depois **faz a leitura falhar** ("could not parse `12ABC34501DE35` as dtype i64"): a
  amostra que descobre os tipos (`read_csv` com `n_rows`) analisa além das linhas pedidas.
- **Leitura que perde valor em silêncio** (não é só do CNPJ): uma coluna de inteiros com um texto depois da amostra
  vira número e o texto vira vazio, sem aviso (`cast(..., strict=False)`), no modo memória e no grande volume. No
  Excel, uma célula de texto numa coluna de números também vira vazia, sem aviso.
- **Regex**, peça CNPJ: só casa dígitos.
- **Formatação de dados**, máscara CNPJ: tira tudo o que não é dígito; o alfanumérico aparece como "tem 7 dígitos".
- **Fonte de pasta do CNPJ da Receita**: a lista colada e o filtro na leitura recusam letras; o leiaute diz "os 8
  primeiros dígitos".
- **Fórmula** `DigitsOnly`: a descrição diz que serve para CNPJ, mas apaga as letras.

## Princípios

- **O CNPJ novo é CNPJ:** onde o programa reconhece, valida, formata, filtra ou mascara CNPJ, o alfanumérico vale
  igual ao numérico.
- **Minúsculas aceitas** (decisão do usuário): `12abc34501de35` é o mesmo CNPJ que `12ABC34501DE35`; o programa
  mostra sempre em maiúsculas.
- **Nada some sem aviso:** a leitura nunca transforma um valor em vazio em silêncio; quando a coluna tem valores de
  tipos diferentes, ela fica como texto e a leitura diz por quê, com um exemplo.
- **Um cálculo só:** a regra do dígito verificador fica num lugar (Python) e numa cópia fiel na tela (JavaScript),
  com os mesmos casos de teste.

## Requisitos

### A. Leitura

| ID | Requisito |
|---|---|
| RF-5801 | **CSV, a amostra dos tipos lê só a amostra:** descobrir os tipos pelas primeiras linhas (Linhas para inferir tipos) nunca analisa o resto do arquivo nem falha por um valor de depois. |
| RF-5802 | **Inteiro com texto vira texto, com nota:** uma coluna que parece de inteiros pelas primeiras linhas, mas tem algum valor que não é número inteiro (um CNPJ com letras, "N/A"), fica como texto, com a nota "Lida como texto: a coluna tem valores que não são números (ex.: 12ABC34501DE35)". Nunca vira vazio em silêncio. Vale no modo memória e no grande volume, com a mesma tabela. |
| RF-5803 | **Decimal ou data com valor diferente depois da amostra:** em vez de falhar a leitura, a coluna é lida como texto, com a nota e o exemplo. As demais colunas mantêm os tipos. |
| RF-5804 | **Excel:** coluna com números e algum texto fica como texto, com a nota e o exemplo; os números aparecem como foram digitados (`11222333000181`, não `11222333000181.0`). |

### B. Ferramentas

| ID | Requisito |
|---|---|
| RF-5811 | **Regex, peça CNPJ:** casa o numérico e o alfanumérico, com ou sem pontuação, em maiúsculas e minúsculas; os dois últimos são sempre números. O exemplo da peça passa a ser `12.ABC.345/01DE-35`, e a tela reconhece o trecho marcado como CNPJ. |
| RF-5812 | **Formatação de dados, máscara CNPJ:** aceita letras nas 12 primeiras posições e mostra em maiúsculas (`12.ABC.345/01DE-35`); o aviso de tamanho diz "tem N caracteres; CNPJ tem 14". As máscaras CPF, CEP, telefone e as personalizadas continuam só com dígitos. |
| RF-5813 | **Data Quality:** continua aceitando os dois formatos e as minúsculas; o cartão da regra mostra um exemplo alfanumérico que passa e um que falha. |
| RF-5814 | **Mascarar:** o trecho que fica à vista sai em maiúsculas. |
| RF-5815 | **Fórmula:** nova função `AlnumOnly(texto)`, que deixa só letras e números, em maiúsculas (para CNPJ); a descrição de `DigitsOnly` passa a dizer CPF, CEP e telefone e aponta `AlnumOnly` para o CNPJ. |

### C. CNPJ da Receita (dados abertos)

| ID | Requisito |
|---|---|
| RF-5821 | A lista colada no filtro aceita o CNPJ alfanumérico (14 caracteres, com os dígitos verificadores conferidos pela regra nova; ou a raiz de 8), em minúsculas também; zeros à esquerda perdidos no Excel só são completados nos só com números. O filtro guardado aceita letras e números. |
| RF-5822 | O dicionário de colunas diz "os 8 primeiros caracteres do CNPJ (números ou, nos CNPJs novos, letras e números)", e o mesmo para a ordem. |

### D. Conferência

| ID | Requisito |
|---|---|
| RF-5831 | Testes reais: leitura nos dois modos (mesma tabela), Excel, as ferramentas e o filtro; os mesmos casos do dígito verificador em Python e na tela. Conferência de tela nas duas marcas: Regex, Formatação, Data Quality e o filtro do CNPJ. |
| RF-5832 | Guia: uma seção curta "CNPJ alfanumérico", com o que o programa reconhece e um print *(no fechamento da 0.9.7)*. |

## Fora do escopo

- Exportar para Excel com a máscara numa coluna de texto: o Excel não aplica formato de número a texto; a coluna sai
  como está (como hoje com os CNPJs só com números lidos como texto).

## Critérios de aceite

- CA-01: um CSV com 20 mil CNPJs só com números e um alfanumérico na última linha lê nos dois modos, com a coluna
  como texto, a nota e a mesma tabela.
- CA-02: uma coluna de inteiros com "ABC" depois da amostra fica como texto, com a nota; nenhum valor some.
- CA-03: um Excel com números e um CNPJ em texto na mesma coluna lê como texto, sem `.0` e sem vazio.
- CA-04: `12.ABC.345/01DE-35` e `12abc34501de35` passam no Data Quality e casam na peça CNPJ do Regex;
  `12.ABC.345/01DE-36` falha.
- CA-05: a Formatação de dados mostra `12abc34501de35` como `12.ABC.345/01DE-35`.
- CA-06: o filtro do CNPJ da Receita aceita `12.ABC.345/01DE-35` e `12abc345` (raiz) e recusa o dígito errado.
