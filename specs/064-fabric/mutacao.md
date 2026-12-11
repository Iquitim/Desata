# Prova por mutação da spec 064

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original. Servidor em
`tests/test_fabric_*.py` e `tests/test_delta.py`, todos com o Fabric falso (`tests/fabric_fake.py`), sem internet; a
tela em `scripts/conferir_tela_064.py` (a conferência indicada), que sobe o Fabric falso numa porta local.

33 mutantes, 33 mortos; nenhum escapou. Seis deles (os de várias linhas) só foram aplicados numa segunda rodada,
depois de o executor aceitar o fim de linha CRLF dos arquivos.

| Tarefa | Mutante | Teste que falhou |
|---|---|---|
| T01 | O cliente aceita escrita (POST, PUT, DELETE) | `test_only_reads` |
| T01 | 403 não vira 'sem permissão' | `test_common_errors_in_portuguese` |
| T01 | Capacidade pausada não é reconhecida | `test_fabric_client.py` (o arquivo) |
| T01 | 429 não espera o Retry-After | `test_busy_waits_for_retry_after` |
| T01 | A lista para na primeira página | `test_workspaces_items_and_tables_through_the_pages` |
| T01 | Faixa de bytes com um byte a mais | `test_fabric_client.py` (o arquivo), `test_delta.py` (o arquivo) |
| T02 | Acesso guardado sem cifra | `test_cache_is_encrypted_with_the_key_in_the_vault` |
| T02 | Sair deixa a chave no cofre | `test_logout_removes_the_file_and_the_key` |
| T02 | Aviso só com 95 dias sem uso | `test_last_use_and_the_75_day_warning` |
| T02 | O token entra no arquivo da conta | `test_token_never_in_the_flow_files_logs_or_answers` |
| T03 | O link do portal ignora a tabela aberta | `test_portal_link_of_a_lakehouse_and_of_a_table` |
| T04 | Remove do log não tira o arquivo | `test_delta.py` (o arquivo) |
| T04 | Estatística de == com limite aberto embaixo | `test_delta.py` (o arquivo) |
| T04 | Todos os arquivos lidos, sem pular pelas estatísticas | `test_delta.py` (o arquivo) |
| T05 | Consulta escrita sem a trava de só leitura | `test_written_query_is_read_only_and_gets_a_top` |
| T05 | Texto sem escapar o apóstrofo | `test_fabric_sql.py` (o arquivo) |
| T05 | Tabela nova não vira 'sincronizando' | `test_driver_errors_in_portuguese` |
| T05 | Tamanho do token em caracteres, não em bytes | `test_token_goes_as_utf16_with_the_length_in_front` |
| T06 | Recentes guarda 16 | `test_recent_on_top_without_repeating` |
| T06 | Trocar a tabela da fonte da equipe não pede conferência | `test_changing_where_a_team_source_reads_asks_for_review` |
| T07 | Filter com a saída F ligada vai para a leitura | `test_filter_with_f_connected_stays_in_the_box` |
| T07 | Filter que não é a única caixa ligada vai para a leitura | `test_fabric_read.py` (o arquivo) |
| T07 | Inteiro comparado com 2,5 vira 2 | `test_fabric_read.py` (o arquivo) |
| T07 | A saída F solta conta nas colunas usadas | `test_reads_only_used_columns_and_filters_in_the_read` |
| T07 | O que já foi lido vale para outra versão do Delta | `test_same_version_uses_what_was_read_until_read_again` |
| T07 | Arquivo da área Files baixado sempre | `test_files_and_folders_download_only_what_changed` |
| T08 | Execução parada por acesso vencido não entra no aviso | `test_stopped_run_is_recorded_and_shown` |
| T08 | A linha de comando não grava que parou por acesso | `test_stopped_run_is_recorded_and_shown` |
| T08 | Nenhum fluxo conta como leitor do Fabric | `test_notice_after_75_days_without_use` |
| T09–T10 | O painel não diz que o filtro foi aplicado no Fabric | `conferir_tela_064.py caixa` |
| T09–T10 | Trocar o caminho no painel não grava na fonte | `conferir_tela_064.py caixa` |
| T09–T10 | Agendamento parado por acesso sem o Entrar de novo | `conferir_tela_064.py agendamentos` |
| T09–T10 | Colar o endereço não abre a árvore até a tabela | `conferir_tela_064.py endereco` |
