# Plano da spec 070

- `connectors/sql_text.py`: o leitor. Recebe o texto e as regras de um banco (barra invertida, `$$`, `#`, colchetes,
  crases, comentário aninhado) e devolve as peças com linha e coluna. Não interpreta SQL.
- `connectors/sql_guard.py`: as regras. `check(query, kind)` → `Report(level, findings)`. Para ODBC, junta o resultado
  das leituras padrão, MySQL e SQL Server.
- `connectors/sql.ensure_read_only(query, kind)`: usa o `check` e levanta o primeiro motivo. As mensagens que os testes
  de hoje conferem continuam.
- `connectors/models.Connection`: `timeout_seconds`, `max_rows` e `require_filter`, todos desligados por padrão; o
  formulário de conexão nova propõe 600 s. Os campos vão junto na conexão da equipe, porque não são segredo.
- Tempo: `statement_timeout` no Postgres; `connection.timeout` no pyodbc (se o driver recusar, fica no log).
- Linhas: com máximo, a leitura é em lotes e para no primeiro lote que passa; no ODBC, `fetchmany(máximo + 1)`.
- `POST /api/queries/check` (consulta avulsa) e `GET /api/queries/check` (todas as salvas). Nenhum dos dois abre conexão.
- Tela: `query_guard.js` (selo, lista e janela) e `query_guard.css`.

## Trava nativa e Fabric (seções D e E)

- `connectors/db_session.py`: o que a leitura precisa saber da execução, sem depender dela. Um `ContextVar` com o
  fluxo, o andamento e o "foi pedido para parar", posto pelo `node_context.build` (a caixa roda na mesma thread). A
  fila é um semáforo por conexão. Cada leitura registra como se cancela; `Runner.cancel` chama `db_session.cancel`.
- PostgreSQL: a conexão leva `application_name=prodata-<marca>` para cancelar com `pg_cancel_backend` numa sessão
  separada, só a da própria leitura.
- SQL Server: `mssql-python` (o mesmo do Fabric), com `connection.timeout` e `cursor.cancel()`.
- `Connection`: o padrão do tempo passa a 600; conexão salva sem o campo ganha 600 ao ler o arquivo, e uma marca
  `limits_notice` guarda que o aviso já foi dado. `max_parallel` de 1 a 8, padrão 2.
- Fabric: `FabricSql.frame`/`to_file` sempre conferem (kind `fabric`); limites do Fabric guardados em
  `fabric/limites.json`, com a mesma forma; o selo do editor do Fabric usa o `liveSeal`.

## Riscos

- Sem PostgreSQL nem SQL Server de verdade nesta máquina: o cancelamento e o driver novo do SQL Server são conferidos
  com drivers simulados e com a montagem da conexão; a primeira leitura real deve ser acompanhada.

- Barrar uma consulta que hoje funciona. A lista de funções é fechada e nominal; palavra nova só barra como palavra
  solta, nunca entre aspas nem depois de ponto.
- O ODBC junta leituras: um texto terminado em barra invertida pode ser lido diferente no MySQL. Na dúvida, barra e
  explica.
