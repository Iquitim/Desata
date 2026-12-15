# Prova por mutação da spec 069

Cada linha é uma troca no código, feita uma de cada vez, com os testes de `tests/test_datetime_steps.py` e
`tests/test_datetime_js.py`. Todas mataram o teste indicado, menos a 13, que é equivalente (explicado abaixo).

| # | Mutação | Teste que pegou |
|---|---|---|
| 1 | a operação 2 lê a tabela original | `test_soma_e_tira_com_duracao` |
| 2 | Tirar soma | `test_soma_e_tira_com_duracao` |
| 3 | coluna de hora não vale como duração | `test_soma_e_tira_com_duracao` |
| 4 | mês aceito numa duração | `test_conta_que_nao_da_diz_o_que_fazer` |
| 5 | o erro não diz a operação | `test_avisos_e_contagens_dizem_a_operacao` |
| 6 | o número da operação de baixo erra por um | `test_o_erro_diz_a_operacao_e_como_resolver` |
| 7 | o SQL da 2 lê o bloco da entrada | `test_a_fila_no_sql_e_no_grande_volume` |
| 8 | Tirar soma no SQL | `test_soma_e_tira_com_duracao` |
| 9 | os tipos não passam para a 2 no SQL | `test_a_fila_no_sql_e_no_grande_volume` |
| 10 | a amostra da 2 é a da entrada | `test_a_segunda_operacao_ve_a_amostra_ja_transformada` (escrito depois que a primeira rodada mostrou a falta) |
| 11 | o formato antigo não é lido no fluxo | `test_fluxo_da_100_abre_como_uma_operacao` |
| 12 | duração numa data não vira data e hora na previsão | `test_as_colunas_previstas_sao_as_do_motor` |
| 13 | a própria operação conta como quem usa | equivalente: uma operação nunca lê a coluna que só ela cria |
| 14 | o formato antigo não é lido na tela | `test_o_formato_antigo_e_lido_igual_na_tela_e_no_motor` |
| 15 | a altura volta a ser fixa | `test_o_painel_fica_sempre_dentro_da_tela` |
| 16 | não abre para cima | `test_o_painel_fica_sempre_dentro_da_tela` |

A conferência de tela (`scripts/conferir_tela_069.py`) passou nas duas marcas: 21 de 21.
