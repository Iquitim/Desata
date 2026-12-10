# Prova por mutação da spec 066

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original. Servidor em
`tests/test_organization_066.py` e `tests/test_source_catalog.py`; as contas da tela em `tests/test_data_view_js.py`,
no Node.

| Tarefa | Mutante | Teste que falhou |
|---|---|---|
| T01 | Mover recusa só ir para dentro de si mesma (não de uma descendente) | `test_move_refuses_cycles_and_a_fourth_level` |
| T01 | Mover ignora a altura das subpastas (passa de 3 níveis) | `test_move_refuses_cycles_and_a_fourth_level` |
| T01 | Excluir a pasta leva só ela (as subpastas ficam órfãs) | `test_deleting_a_folder_takes_every_level_and_keeps_the_sources` |
| T01 | Nome único na lista inteira, não entre as irmãs | `test_moving_into_a_parent_with_the_same_name_is_refused` |
| T01 | Ciclo gravado no disco não é desfeito. Escapou na primeira rodada: a profundidade já se protegia do ciclo; o teste passou a conferir qual ponta foi para a raiz | `test_missing_parent_or_cycle_on_disk_goes_to_root` |
| T01 | Mover para outra mãe sem conferir o nome. Escapou na primeira rodada; entrou o caso | `test_moving_into_a_parent_with_the_same_name_is_refused` |
| T02 | Arquivo relido sempre | `test_files_are_read_once_and_again_only_when_they_change` |
| T02 | Sem o carimbo de tamanho e data | `test_files_are_read_once_and_again_only_when_they_change` |
| T02 | Arquivo que não abre derruba a leitura dos outros | `test_a_file_that_does_not_open_is_skipped` |
| T02 | A execução não anota o que o Input Data leu | `test_each_run_records_what_the_input_read` |
| T03 | Destinos de "mover para" ignoram a altura da pasta | `test_tree_paths_counts_and_where_a_folder_can_go` |
| T03 | Contagem da pasta sem as subpastas | `test_tree_paths_counts_and_where_a_folder_can_go` |
| T03 | Série em ordem alfabética (abr, ago, dez…) | `test_a_month_series_in_calendar_order_with_the_gap` |
| T03 | O formato do arquivo fora do modelo da série (CSV e Excel juntos) | `test_a_month_series_in_calendar_order_with_the_gap` |
| T03 | Duas partes formam série. Escapou na primeira rodada: era uma guarda repetida (a contagem de partes diferentes já cobria); a repetida saiu | `test_two_files_are_not_a_series_and_separating_or_turning_off_works` |
| T03 | Arquivadas entram nos filtros | `test_filters_combine_and_archived_stay_out` |
| T03 | "Há mais de 30 dias" com 3 dias. Escapou na primeira rodada; entrou o caso de 10 dias | `test_filters_combine_and_archived_stay_out` |
| T03 | A busca sem "coluna:" não olha as colunas | `test_search_finds_by_column_folder_and_flow` |
