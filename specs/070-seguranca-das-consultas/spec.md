# Spec 070: Segurança das consultas de banco

Status: Aprovada · Versão 1.0.1 · Criada: 2026-12-14

## Contexto

Retorno de uso da 1.0.0, em 2026-12-14:

> 4) Eu deveria ter uma ferramenta de segurança em querys para banco de dados para garantir que as querys não vão
> quebrar bancos de dados

Uma consulta pode prejudicar um banco de dois jeitos: **alterando** alguma coisa ou **pesando** demais (ler uma tabela
enorme sem filtro, cruzar tudo com tudo, segurar travas).

Situação conferida em 2026-12-14:

- A trava de hoje procura palavras proibidas depois de apagar textos e comentários, nessa ordem. Uma aspa dentro de um
  comentário engana a limpeza e esconde o que vem depois: `SELECT 1 -- '` seguido, na outra linha, de
  `; DROP TABLE x -- '` **passa**. Cinco variações passaram (aspas em comentário de linha e de bloco, `$$` do Postgres,
  `E'\''` e o comentário executável do MySQL).
- Também passam, sem esconder nada: `KILL`, `DBCC`, `WAITFOR`, `pg_terminate_backend`, `nextval`, `OPENQUERY` com um
  `DELETE` dentro e as travas `TABLOCKX` e `FOR SHARE`.
- No Postgres há uma segunda barreira (a sessão é somente leitura). No SQL Server não há nenhuma, e no ODBC depende do
  driver.
- Nada avisa sobre peso, e nada limita tempo ou linhas.

## Requisitos

### A. A trava

| ID | Requisito |
|---|---|
| RF-7001 | A consulta é lida por um analisador que entende textos, nomes entre aspas e comentários do banco da conexão. O que está dentro deles nunca é confundido com comando, e um comando nunca se esconde neles. No ODBC, em que o banco pode ser qualquer um, a consulta precisa ser segura em **todas** as leituras possíveis. |
| RF-7002 | Barra: mais de uma instrução; começo que não seja `SELECT` ou `WITH`; comando de escrita, de estrutura, de permissão, de servidor (`KILL`, `DBCC`, `WAITFOR`…) e de transação; comentário executável do MySQL. |
| RF-7003 | Barra funções conhecidas que agem mesmo dentro de um `SELECT`: encerrar sessões, mudar sequência, gravar arquivo, esperar de propósito, travas de aplicação. `OPENQUERY`, `OPENROWSET` e `dblink` são aceitos só quando a consulta de dentro também é de leitura. |
| RF-7004 | Barra pedido de trava exclusiva ou de linha: `FOR UPDATE`, `FOR SHARE`, `TABLOCKX`, `XLOCK`, `UPDLOCK`. |
| RF-7005 | Um nome de coluna igual a um comando não é barrado quando está entre aspas ou depois de um ponto (`t.lock`). A mensagem de erro diz isso. |
| RF-7006 | A mesma trava vale em todo lugar que lê banco: consulta da vista Dados, Database Input, prévia, grande volume, agendamento, linha de comando e Microsoft Fabric. Não há como desligar. |

### B. O peso

| ID | Requisito |
|---|---|
| RF-7011 | O verificador avisa, sem barrar: leitura sem filtro nem limite; tabelas cruzadas sem condição (`CROSS JOIN`, vírgula no `FROM` sem `WHERE`); `SELECT *`; busca com curinga no começo (`LIKE '%x'`); função em volta da coluna no filtro; ordenação sem limite; recursão sem limite; travas compartilhadas longas; leitura suja (`NOLOCK`). Cada aviso traz a linha, o porquê e como resolver. |
| RF-7012 | A conexão ganha **Limites de segurança**: tempo máximo, máximo de linhas e **Exigir filtro ou limite**. Conexão nova já vem com 10 minutos. Conexão que já existe continua sem limite até a pessoa escolher: nenhum agendamento quebra sozinho ao atualizar. |
| RF-7013 | Passar do máximo de linhas é **erro**, nunca resultado cortado em silêncio. A leitura para ali, sem trazer o resto. |
| RF-7014 | Com **Exigir filtro ou limite**, a leitura da tabela inteira e o cruzamento sem condição são barrados antes de chegar ao banco. |
| RF-7015 | A prévia tem tempo máximo de 60 segundos onde o banco permite. |
| RF-7016 | A tela diz o que cada banco aceita: no Postgres o tempo é encerrado no servidor; no ODBC depende do driver; no SQL Server o driver não oferece tempo máximo. |

### C. A ferramenta

| ID | Requisito |
|---|---|
| RF-7021 | No editor de consulta, o resultado aparece enquanto se escreve: **Segura**, **Atenção** ou **Barrada**, com a lista do que foi achado. Clicar num item leva o cursor à linha. Barrada, a prévia e o salvar ficam indisponíveis, com o motivo à vista. |
| RF-7022 | **Segurança das consultas** é uma janela própria, aberta pela vista Dados e pela busca de comandos. Ela lista todas as consultas salvas com o selo de cada uma e tem um espaço para colar e conferir uma consulta avulsa, escolhendo o banco. Conferir nunca acessa o banco. |
| RF-7023 | Numa consulta avulsa de escrita, a janela explica o risco além de barrar: `UPDATE` ou `DELETE` sem `WHERE` atinge **todas** as linhas. |
| RF-7024 | A janela diz o que o verificador **não** garante: uma função ou view criada no seu banco pode fazer algo que o texto não mostra. A proteção completa é um usuário com permissão só de leitura. |
| RF-7025 | Guia: capítulo com a trava, os avisos, os limites, a janela e os prints. |

### D. Trava nativa contra sobrecarga (pedida em 2026-12-14, depois da revisão)

> "temos uma trava nativa de segurança para que as querys não sobrecarreguem bancos? [...] quero a opção mais segura"

A revisão achou que quase tudo que protege o banco de **peso** dependia de a pessoa ligar: conexões antigas sem tempo
máximo, SQL Server sem tempo máximo pelo driver, nenhuma fila e o Parar sem cancelar a consulta no servidor.

| ID | Requisito |
|---|---|
| RF-7031 | **Toda** conexão tem tempo máximo. Conexão nova e conexão que já existia ficam com 10 minutos. Ao atualizar, um aviso único diz quais conexões ganharam o limite e onde mudar. "Sem limite" continua possível, escolhido de propósito, e a tela avisa o risco. |
| RF-7032 | O SQL Server é lido por um driver que aceita tempo máximo encerrado no servidor, com a conexão aberta em modo de leitura (`ApplicationIntent=ReadOnly`). |
| RF-7033 | **Fila por banco**: no máximo 2 consultas ao mesmo tempo na mesma conexão (de 1 a 8, por conexão). As outras esperam a vez, e o andamento diz "esperando a vez no banco X". |
| RF-7034 | **Parar cancela no servidor**: a consulta em curso é interrompida no banco, não só no programa. PostgreSQL pelo cancelamento da própria sessão; SQL Server, Fabric e ODBC pelo cancelamento do driver. |
| RF-7035 | Consulta com **Atenção** ganha o aviso também na caixa, ao executar, e não só no editor. |

### E. Microsoft Fabric

| ID | Requisito |
|---|---|
| RF-7041 | Toda consulta que vai ao SQL endpoint passa pela trava, inclusive a que o programa monta (tabela, colunas e o filtro traduzido do Filter). |
| RF-7042 | O Fabric tem os mesmos limites: tempo máximo (10 minutos), máximo de linhas e Exigir filtro ou limite, valendo para todas as fontes do Fabric, e a mesma fila e o mesmo Parar. |
| RF-7043 | Escrever a consulta, no navegador do Fabric, tem o selo ao vivo, e Barrada desliga a prévia e o adicionar. |
| RF-7044 | A janela Segurança das consultas lista também as consultas do Fabric. |

## Fora do escopo

- Corrigir a consulta sozinho.
- Plano de execução do banco (`EXPLAIN`): a ferramenta confere o texto sem acessar o banco.

## Critérios de aceite

1. As consultas do Contexto que passavam são barradas, com a linha e o motivo.
2. `SELECT 'DELETE FROM x' AS texto`, `SELECT "update" FROM t`, `SELECT t.lock FROM t` e `SELECT 1 -- DROP TABLE x`
   continuam aceitas.
3. Uma conexão com máximo de 10 linhas e uma tabela de 11 dá erro; com 10, lê.
4. `SELECT * FROM vendas` aparece como **Atenção** e, com a opção de exigir filtro, como **Barrada**.
5. Uma conexão salva antes da 1.0.1, sem os campos novos, abre com 10 minutos e o aviso aparece uma vez.
6. Com a fila em 2, a terceira leitura simultânea na mesma conexão espera a primeira acabar.
7. Parar durante a leitura chama o cancelamento do driver (ou o da sessão, no PostgreSQL) da consulta em curso.
8. A consulta do Fabric montada com um filtro passa pela trava; uma consulta escrita barrada não chega ao SQL endpoint.
