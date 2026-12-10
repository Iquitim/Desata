# Prova por mutação da spec 062

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original.

| Tarefa | Mutante | Teste que falhou |
|---|---|---|
| T01 | `schema_drift.same_type` sem o caso do "Date" antigo (`return old == new`) | `test_temporal_types::test_esquema_lembrado_na_098_nao_acusa_mudanca` |
| T01 | `simple_type` devolve "Date" para `pl.Time` | `test_temporal_types::test_cada_tipo_de_tempo_tem_nome_proprio` e `test_summarize_recusa_o_que_nao_faz_sentido_com_nome_em_portugues[hora-sum-hora]` |
| T02 | `temporal.decide` aceita hora quando só parte dos valores casa (`> 0` no lugar de `== filled`) | `test_temporal_read::test_grande_volume_confere_o_arquivo_inteiro` |
| T02 | Excel sem o caso da hora com o dia 31/12/1899 | `test_temporal_read::test_excel_data_hora_e_duracao` |
| T02 | `decide` sem `or is_duration_name(name)` no ramo do relógio: escapou por ser equivalente (o ramo da hora já dá duração pelo nome). A condição redundante saiu do código. | — |
| T03 | Número → hora no SQL multiplicando por 3600 em vez de 86400 | `test_convert_time::test_sql_do_numero_para_hora_e_data_hora_igual_ao_motor[Time]` |
| T03 | `pd_duracao_texto` sem completar os minutos com zero | `test_convert_time::test_sql_entre_tipos_de_tempo_igual_ao_motor[duracao-String]` |
| T03 | `pd_ampm_seg` aceita hora 0 ("0:30 AM"): escapou na primeira rodada; o caso entrou nos dados e o mutante passou a ser pego | `test_convert_time::test_sql_do_texto_igual_ao_motor[hora-Time]` |
| T04 | `_variant` sem o caso da data e hora (só a unidade decide) | `test_formula_time::test_conta_de_tempo_da_o_esperado[[ts] - DateAdd([ts], -1, 'dia')]` |
| T04 | `typed_sql` sem a comparação pelo dia | `test_formula_time::test_comparacao_pelo_dia_dentro_do_if` |
| T04 | Microssegundos da duração com fator 1000 | `test_formula_time::test_tipo_do_resultado_com_os_tipos_de_tempo[Duration]` |
| T04 | `DateParse` sempre na variante de Data | `test_formula_time::test_conta_de_tempo_da_o_esperado[DateParse('08/12/2026 14:30', …)]` |
| T04 | Faixa de 15 minutos com 10: escapou na primeira rodada (os horários do teste caíam nas duas marcas); entrou o caso 14:47 → 14:45 | `test_formula_time::test_conta_de_tempo_da_o_esperado[DateTrunc('15 minutos', …)]` |
| T04 | Sem a checagem da unidade escrita na fórmula | `test_formula_time::test_faixa_de_minutos_so_no_date_trunc` |
| T04 | `_by_day` sem `not stamp[other]`: escapou por ser equivalente (um lado "dia" nunca é data e hora). A condição redundante saiu do código. | — |
| T04 | `to_duck` sem trocar a hora para microssegundos | `test_formula_time::test_sql_do_filtro_com_tempo_igual_ao_motor[[h] < ToTime('12:00')]` |
| T02 (achado na T04) | Leitura em memória sem trocar a hora deduzida pela amostra por texto | `test_temporal_read::test_hora_com_e_sem_segundos_na_mesma_coluna[memoria]` e `test_grande_volume_da_o_mesmo_resultado` |
| T02 (achado na T04) | Grande volume sem trocar a hora deduzida por texto | `test_temporal_read::test_hora_com_e_sem_segundos_na_mesma_coluna[grande_volume]` e `test_grande_volume_da_o_mesmo_resultado` |
| T05 | `durationText` sem o sinal de menos | `test_time_format_js::test_duracao_da_tela_e_a_mesma_do_motor[-4500.7]` |
| T05 | `hasSeconds` ignora a fração de segundo | `test_time_format_js::test_data_e_hora_hora_e_duracao_sem_formato` |
| T05 | Hora AM/PM sem o 12 (meio-dia e meia-noite viram 0) | `test_temporal_output::test_formatos_de_hora_duracao_e_data_e_hora_na_tela` |
| T05 | Relativo sempre "há" (o futuro também) | `test_temporal_output::test_formatos_de_hora_duracao_e_data_e_hora_na_tela` |
| T06 | `excel_ready` sem converter a duração | `test_temporal_output::test_excel_com_modelo_faz_o_mesmo` (e as outras duas do Excel) |
| T06 | Formato padrão da data e hora sem os segundos | `test_temporal_output::test_excel_com_modelo_faz_o_mesmo` |
| T06 | CSV do grande volume sem o formato da hora | `test_temporal_output::test_csv_em_partes_grava_o_mesmo_arquivo` |
| T07 | Hora do dia que passa a meia-noite com E no lugar de OU (motor) | `test_filter_time::test_sql_igual_ao_motor[quando-time_between]` (e `test_hora_entre_atravessa_a_meia_noite`) |
| T07 | Fim da hora do dia incluído (06:00 entraria) | `test_filter_time::test_sql_igual_ao_motor[hora-time_between1]` |
| T07 | "Ontem" no SQL igual a hoje | `test_filter_time::test_sql_igual_ao_motor[quando-yesterday]` |
| T07 | Data e hora com valor sem hora comparada pelo instante (motor) | `test_filter_time::test_sql_igual_ao_motor[quando-between0]` |
| T07 | Meia-noite no SQL sem o OU | `test_filter_time::test_sql_igual_ao_motor[quando-time_between]` |
| T07 | "Nas últimas" no SQL sempre em dias | `test_filter_time::test_sql_igual_ao_motor[dia-last_n]` |
| T08 | Pelo dia sem trocar a data e hora pela data | `test_join_time::test_pelo_dia_grande_volume_igual_a_memoria[empilha]` |
| T08 | `check` nunca junta pelo dia | `test_join_time::test_pelo_dia_grande_volume_igual_a_memoria[empilha]` |
| T08 | Tipos que nunca casam passam sem erro | `test_join_time::test_sql_tambem_recusa_tipos_que_nao_casam` |
| T08 | Inteiro com decimal sem coluna de apoio (erro técnico do Polars) | `test_join_time::test_numeros_de_tipos_diferentes_continuam_juntando` |
| T08 | Inteiro com decimal juntado como inteiro: escapou na primeira rodada; entrou o 2,5 que não pode casar com 2 | `test_join_time::test_numeros_de_tipos_diferentes_continuam_juntando` |
| T08 | SQL pelo dia sem o CAST para data | `test_join_time::test_pelo_dia_sql_igual_ao_motor[empilha]` |
| T08 | SQL sem checar os tipos (motor rodava antes e escondia: o teste passou a traduzir só o SQL) | `test_join_time::test_sql_tambem_recusa_tipos_que_nao_casam` |
| T08 | Colunas de apoio ficam nas saídas | `test_join_time::test_pelo_dia_sql_igual_ao_motor[empilha]` |
| T08 | J da memória com as colunas de apoio | `test_join_time::test_pelo_dia_grande_volume_igual_a_memoria[empilha]` |
| T08 | Aviso da multiplicação contado pelas chaves originais | `test_join_time::test_pelo_dia_avisa_a_multiplicacao_contando_pelo_dia` |
| T08 | J e L do grande volume com as colunas de apoio | `test_join_time::test_pelo_dia_grande_volume_igual_a_memoria[empilha]` |
| T08 | Alto desempenho (DuckDB) junta pela hora exata mesmo pelo dia | `test_join_time::test_alto_desempenho_junta_pelo_dia_no_polars` |
| T08 | Pelo dia com a data anterior mais próxima ignorado (memória e SQL) | `test_join_time::test_pelo_dia_com_data_anterior_mais_proxima_diz_o_que_fazer` |
| T08 | Summarize no SQL soma INTERVAL direto (o DuckDB recusa) | `test_join_time::test_resumo_soma_a_duracao_e_tira_a_media_da_hora` |
| T08 | Média da hora no SQL volta como duração | `test_join_time::test_resumo_soma_a_duracao_e_tira_a_media_da_hora` |
| T09 | Tempo útil sem descontar o almoço (motor) | `test_datetime_tool::test_sql_igual_ao_motor[business-abre-fecha-minutes]` |
| T09 | Tempo útil sem pular feriado (motor) | `test_datetime_tool::test_sql_igual_ao_motor[business-abre-fecha-duration]` |
| T09 | Tempo útil com o fim antes do início positivo | `test_datetime_tool::test_sql_igual_ao_motor[business-abre-fecha-duration]` |
| T09 | Dentro do expediente sem tirar o almoço: escapou na primeira rodada (nenhum instante no almoço); entrou a tabela INSTANTES | `test_datetime_tool::test_dentro_do_expediente_no_almoco_na_saida_e_no_feriado` |
| T09 | A hora da saída ainda dentro do expediente | `test_datetime_tool::test_dentro_do_expediente_no_almoco_na_saida_e_no_feriado` |
| T09 | Dias úteis ao contrário como o Polars conta (não simétrico) | `test_datetime_tool::test_sql_igual_ao_motor[diff-dia-fecha-True]` |
| T09 | Somar dias úteis a partir do sábado com o arredondamento para a frente | `test_datetime_tool::test_sql_igual_ao_motor[shift-abre-3-business_days]` |
| T09 | Formato que nada acrescenta entra na lista | `test_datetime_tool::test_formatos_achados_nas_primeiras_linhas[values2-Date-expected2]` |
| T09 | Arredondar para o mais próximo sem o meio período | `test_datetime_tool::test_sql_igual_ao_motor[round-abre-week-nearest]` |
| T09 | Hora vazia não vira 00:00 ao juntar data e hora | `test_datetime_tool::test_sql_igual_ao_motor[combine-dia-hora_txt]` |
| T09 | Faixas de horário testadas na ordem errada | `test_datetime_tool::test_sql_igual_ao_motor[bands-abre]` |
| T09 | Hora somada sem voltar depois da meia-noite | `test_datetime_tool::test_grande_volume_igual_a_memoria[shift-entrada-2-hours]` |
| T09 | SQL do tempo útil sem o almoço | `test_datetime_tool::test_sql_igual_ao_motor[business-abre-fecha-minutes]` |
| T09 | SQL dos dias úteis contando o dia do fim | `test_datetime_tool::test_sql_igual_ao_motor[diff-dia-fecha-True]` |
| T09 | SQL de somar dias úteis contando o próprio dia | `test_datetime_tool::test_sql_igual_ao_motor[shift-abre-3-business_days]` |
| T09 | SQL só com o primeiro formato achado: escapou na primeira rodada; entrou a coluna de horas em formatos misturados | `test_datetime_tool::test_hora_com_formatos_misturados_no_motor_e_no_sql` |
| T09 | SQL do mês mais próximo sempre no início do mês | `test_datetime_tool::test_sql_igual_ao_motor[round-abre-month-nearest]` |
| T09 | SQL do dentro/fora sem o feriado: escapou na primeira rodada; entrou a Sexta-feira Santa | `test_datetime_tool::test_dentro_do_expediente_no_almoco_na_saida_e_no_feriado` |
| T09 | Plano SQL sem as edições de feriados | `test_datetime_tool::test_feriados_editados_valem_no_motor_e_no_sql` |
| T09 | Caixa sem as edições de feriados | `test_datetime_tool::test_feriados_editados_valem_no_motor_e_no_sql` |
| T09 | Edições da equipe ignoradas (só as da pessoa) | `test_datetime_tool::test_feriados_editados_valem_no_motor_e_no_sql` |
| T11 | Rótulo da semana sem o ano (anos diferentes no mesmo rótulo) | `test_bi_time::test_mes_e_semana_ordenam_pelo_tempo_e_nao_pelo_texto` |
| T11 | "Pela categoria" ordena o tempo agrupado pelo texto | `test_bi_time::test_mes_e_semana_ordenam_pelo_tempo_e_nao_pelo_texto` |
| T11 | Duração em milissegundos em vez de segundos | `test_bi_time::test_agrupar_por_hora_soma_a_duracao_em_segundos` |
| T11 | Rótulo da data e hora sem os segundos que existem (valores juntados em silêncio) | `test_bi_time::test_data_e_hora_sem_agrupar_mostra_o_valor_em_portugues` |
| T11 | Filtro da lista com o texto técnico (clique na barra de hora não filtra) | `test_bi_time::test_clicar_na_barra_de_hora_filtra_pelo_mesmo_texto` |
| T11 | Linha do tempo agrupado fora da ordem do tempo | `test_bi_time::test_html_exportado_calcula_igual_ao_motor` |
| T11 | JS: semana começando no domingo | `test_bi_time::test_html_exportado_calcula_igual_ao_motor` |
| T11 | JS: tempo agrupado não segue a série inteira na linha | `test_bi_time::test_html_exportado_calcula_igual_ao_motor` |
| T11 | JS: ordem do eixo pelo texto da chave: escapou na primeira rodada; entrou a linha por hora do dia | `test_bi_time::test_html_exportado_calcula_igual_ao_motor` |
| T11 | JS: hora do dia sem virar segundos no valor | `test_bi_time::test_html_exportado_calcula_igual_ao_motor` |
| T11 | SQL do visual soma a hora sem `epoch` | `test_bi_time::test_sql_do_visual_agrupa_igual_e_roda` |
| T11 | Somar a hora do dia sem avisar | `test_bi_time::test_html_exportado_explica_as_mesmas_combinacoes` |
| T12 | Perfil da coluna converte a duração com `cast` (a aba Resultado dava Erro 500) | `test_duracao_na_tela::test_resultado_busca_e_valores_com_duracao` |
| T12 | Busca da grade converte a duração com `cast` | `test_duracao_na_tela::test_resultado_busca_e_valores_com_duracao` |
| T12 | Lista de valores da coluna de duração com `cast` | `test_duracao_na_tela::test_resultado_busca_e_valores_com_duracao` |
| T12 | Filtro da grade compara hora e duração como texto | `test_duracao_na_tela::test_filtro_da_grade_com_duracao_que_nao_entende_explica` |
| T12 | "Contém" na duração com `cast` | `test_duracao_na_tela::test_filtro_da_grade_compara_hora_e_duracao_como_tempo` |
