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
