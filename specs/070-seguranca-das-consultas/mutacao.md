# Prova de mutação da spec 070

Cada linha muda uma regra de propósito e roda `tests/test_sql_guard.py` e `tests/test_connectors.py`. Toda mutação precisa fazer um teste falhar.

| # | Arquivo | Mutação | Resultado | Teste que pegou |
|---|---|---|---|---|
| 1 | `sql_text.py` | barra invertida não escapa a aspa | morta | `test_cada_banco_le_do_seu_jeito[SELECT
` |
| 2 | `sql_text.py` | comentário não aninha | morta | `test_comentario_aninhado_do_postgres
` |
| 3 | `sql_text.py` | /*! vira comentário comum | morta | `test_cada_banco_le_do_seu_jeito[SELECT
` |
| 4 | `sql_text.py` | trecho aberto é ignorado | morta | `test_barra_o_que_passava[postgres-sem_fechar]
` |
| 5 | `sql_text.py` | ODBC lê só de um jeito | morta | `test_cada_banco_le_do_seu_jeito[SELECT
` |
| 6 | `sql_guard.py` | várias instruções passam | morta | `test_mensagens_de_sempre[SELECT
` |
| 7 | `sql_guard.py` | KILL sai da lista | morta | `test_barra_o_que_passava[postgres-kill]
` |
| 8 | `sql_guard.py` | funções com efeito passam | morta | `test_barra_o_que_passava[postgres-terminate]
` |
| 9 | `sql_guard.py` | OPENQUERY não confere o de dentro | morta | `test_barra_o_que_passava[postgres-openquery]
` |
| 10 | `sql_guard.py` | TABLOCKX só avisa | morta | `test_barra_o_que_passava[postgres-tablockx]
` |
| 11 | `sql_guard.py` | t.lock vira comando | morta | `test_aceita_o_que_e_leitura[postgres-SELECT
` |
| 12 | `sql_guard.py` | UPDATE sem WHERE não explica | morta | `test_update_sem_where_explica_o_risco
` |
| 13 | `sql_guard.py` | limite não tira o aviso | morta | `test_nao_avisa_o_que_esta_certo[SELECT
` |
| 14 | `sql_guard.py` | ODBC não diz a leitura | morta | `test_odbc_diz_em_que_leitura_barrou
` |
| 15 | `sql.py` | Exigir filtro barra também a prévia | morta | `test_exigir_filtro
` |
| 16 | `sql.py` | máximo de linhas com folga | morta | `test_maximo_de_linhas_e_erro_nunca_corte
` |
| 17 | `sql.py` | prévia sem 60 s | morta | `test_tempo_maximo_no_postgres
` |
| 18 | `sql.py` | Postgres sem tempo | morta | `test_tempo_maximo_no_postgres
` |
| 19 | `odbc.py` | ODBC sem tempo | morta | `test_odbc_tempo_e_linhas[False]
` |

20 de 20 mortas.

## Seções D e E: a trava nativa e o Fabric

Testes: `test_db_session.py`, `test_sql_guard.py`, `test_connectors.py`, `test_stop_atomic.py`, `test_fabric_sources.py` e `test_fabric_sql.py`.

| # | Arquivo | Mutação | Resultado | Teste que pegou |
|---|---|---|---|---|
| 1 | `models.py` | padrão sem tempo máximo | morta | `test_sql_server_pelo_driver_com_tempo_no_servidor` |
| 2 | `store.py` | conexão antiga sem aviso | morta | `test_conexao_antiga_ganha_o_tempo_e_o_aviso_uma_vez` |
| 3 | `store.py` | o aviso nunca sai | morta | `test_conexao_antiga_ganha_o_tempo_e_o_aviso_uma_vez` |
| 4 | `db_session.py` | a espera não avisa | morta | `test_fila_deixa_so_n_ao_mesmo_tempo_e_avisa_a_espera` |
| 5 | `db_session.py` | Parar não tira da fila | morta | `test_parar_durante_a_espera_desiste_sem_ir_ao_banco` |
| 6 | `db_session.py` | a leitura não se registra | morta | `test_parar_chama_o_cancelamento_de_cada_leitura_do_fluxo` |
| 7 | `db_session.py` | erro do cancelamento sem a mensagem de parada | morta | `test_erro_depois_do_parar_vira_mensagem_de_parada` |
| 8 | `sql.py` | a fila ignora o tamanho escolhido | morta | `test_leitura_de_verdade_passa_pela_fila` |
| 9 | `sql.py` | Postgres sem cancelar no servidor | morta | `test_postgres_marca_a_sessao_e_cancela_so_ela` |
| 10 | `sql.py` | Postgres sem marcar a sessão | morta | `test_postgres_marca_a_sessao_e_cancela_so_ela` |
| 11 | `sql.py` | o cancelamento cancela a si mesmo | morta | `test_postgres_marca_a_sessao_e_cancela_so_ela` |
| 12 | `sql.py` | limite na caixa não tira o aviso | morta | `test_caixa_mostra_o_aviso_de_consulta_pesada` |
| 13 | `mssql.py` | SQL Server sem tempo | morta | `test_sql_server_pelo_driver_com_tempo_no_servidor` |
| 14 | `mssql.py` | SQL Server sem Parar | morta | `test_sql_server_pelo_driver_com_tempo_no_servidor` |
| 15 | `odbc.py` | ODBC sem Parar | morta | `test_odbc_registra_o_cancelamento` |
| 16 | `runner.py` | o motor não avisa o Parar | morta | `test_parar_cancela_a_consulta_de_banco_em_curso` |
| 17 | `node_context.py` | a caixa não se apresenta | morta | `test_parar_cancela_a_consulta_de_banco_em_curso` |
| 18 | `fabric_sql.py` | Fabric sem conferência | morta | `test_fabric_confere_ate_a_consulta_montada` |
| 19 | `fabric_sql.py` | Fabric sem máximo de linhas | morta | `test_fabric_maximo_de_linhas_e_erro` |
| 20 | `fabric_sql.py` | contagem barrada pelo máximo | morta | `test_fabric_maximo_de_linhas_e_erro` |
| 21 | `fabric_sql.py` | Fabric sem tempo | morta | `test_fabric_tempo_vai_ao_driver_e_a_previa_nao_passa_de_um_minuto` |
| 22 | `fabric_sql.py` | prévia do Fabric sem 60 s | morta | `test_fabric_tempo_vai_ao_driver_e_a_previa_nao_passa_de_um_minuto` |
| 23 | `fabric_sql.py` | Fabric ignora a fila escolhida | morta | `test_fabric_fila_e_parar` |
| 24 | `fabric_sql.py` | Fabric: tempo esgotado sem mensagem clara | morta | `test_fabric_tempo_esgotado_vira_mensagem_clara` |
| 25 | `fabric_sql.py` | Fabric: Parar vira erro do Fabric | morta | `test_fabric_fila_e_parar` |
| 26 | `fabric_sql.py` | Fabric de verdade sem tempo | morta | `test_fabric_de_verdade_leva_tempo_e_parar_ao_driver` |
| 27 | `fabric_sql.py` | Fabric de verdade sem Parar | morta | `test_fabric_de_verdade_leva_tempo_e_parar_ao_driver` |
| 28 | `fabric_store.py` | limites do Fabric não guardam | morta | `test_fabric_limites_guardados` |
| 29 | `fabric_store.py` | leitura do Fabric sem os limites | morta | `test_fabric_limites_guardados` |
| 30 | `queries.py` | janela sem as consultas do Fabric | morta | `test_consulta_escrita_aparece_na_seguranca_das_consultas` |
| 31 | `queries.py` | selo do Fabric sem Exigir filtro | morta | `test_api_limites_do_fabric_e_selo` |

31 de 31 mortas. A 20 (a contagem do programa barrada pelo máximo) ficou viva na primeira rodada: a contagem devolve uma linha só. O teste passou a conferir também a lista das tabelas com máximo de 1 linha, e ela morreu.
