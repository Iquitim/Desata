# Prova por mutação da spec 066

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original. Servidor em
`tests/test_organization_066.py` e `tests/test_source_catalog.py`; as contas da tela em `tests/test_data_view_js.py` e
`tests/test_data_model_js.py`, no Node; a tela em `scripts/conferir_tela_066.py` (a conferência indicada).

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
| T04–T08 | Uma série aparece de novo a cada arquivo dela | `test_narrowed_hides_empty_groups_and_scope_shows_only_the_folder` |
| T04–T08 | As fontes da pasta antes das subpastas | `test_narrowed_hides_empty_groups_and_scope_shows_only_the_folder` |
| T04–T08 | A contagem da pasta sem as subpastas | `test_folders_with_subfolders_pinned_series_and_loose` |
| T04–T08 | Com busca ou filtro, a pasta vazia continua | `test_narrowed_hides_empty_groups_and_scope_shows_only_the_folder` |
| T04–T08 | A fixada aparece também na pasta | `test_closed_groups_hide_their_rows_and_empty_folders_offer_the_drop` |
| T04–T08 | Arquivadas nasce aberta | `test_archived_group_at_the_end_closed_by_default` |
| T04–T08 | Grupo fechado mostra o que tem dentro | `test_closed_groups_hide_their_rows_and_empty_folders_offer_the_drop` |
| T04–T08 | Recolher tudo também mexe nas séries | `test_series_take_the_place_of_their_first_file_and_open_in_calendar_order` |
| T04–T08 | A ordem ignora a direção | `test_comparator_by_column_and_direction` |
| T04–T08 | Ver só esta pasta sem subir o nível das filhas | `test_narrowed_hides_empty_groups_and_scope_shows_only_the_folder` |
| T04–T08 | Por fluxo sem o grupo Sem uso | `test_flows_mode_groups_by_flow_with_unused_last` |
| T04–T08 | Pasta vazia sem "Arraste fontes para cá" | `test_closed_groups_hide_their_rows_and_empty_folders_offer_the_drop` |
| T04–T08 | Excel junto dos outros arquivos no filtro Tipo | `test_filter_kind_puts_excel_apart_and_database_together` |
| T04–T08 | O filtro Tipo ignora o agrupamento (Banco, Excel) | `test_filter_kind_puts_excel_apart_and_database_together` |
| T05 | A Lista desenha todas as linhas. Escapou na primeira rodada: as 2.000 fontes falsas tinham número no nome e viravam séries recolhidas; os nomes passaram a ser letras, e a conferência confere o total de linhas | `rolagem` |
| T05 | O retângulo do mouse na Lista só olha as linhas desenhadas | `marcar` |
| T05 | Nunca amplia sozinha (sem fonte aberta, com 20 ou mais) | `lista` |
| T05 | Esc não sai da Lista ampliada. Escapou na primeira rodada: havia dois tratadores do Esc; ficou um só, o da vista | `lista` |
| T05 | A largura da divisória não é lembrada | `lista` |
| T05 | O cabeçalho não muda a ordem | `lista` |
| T04 | Sem o destaque do trecho achado no nome | `filtros` |
| T06 | Soltar a pasta em outra não a põe dentro | `subpastas` |
| T06 | Ver só esta pasta: a busca e os filtros valem para todas. Escapou na primeira rodada; entrou a contagem de Todas | `subpastas` |
| T06 | Na janela Escolher a fonte, a pasta sem as subpastas. Escapou na primeira rodada; entrou o clique na pasta | `seletor` |
| T06 | O painel Fontes mostra as arquivadas | `seletor` |
| T06 | Nos Cartões, a subpasta não fica dentro da pasta | `cartoes` |
| T07 | Separar não separa a série | `series` |
| T08 | Abrir uma fonte não a põe nas Recentes | `recentes` |
| T08 | Sugestão de arquivar só com 100 paradas | `sugestao` |
| T08 | Arquivada também na pasta, com Incluir arquivadas. Escapou na primeira rodada; entrou a busca com Incluir arquivadas, que agora abre o grupo Arquivadas sozinho | `arquivadas` |
| T08 | Com Incluir arquivadas, o grupo Arquivadas continua fechado na busca | `arquivadas` |
| T10 | A vista não pede a leitura quando os arquivos mudam: o arquivo enviado com o programa aberto fica sem colunas e sem linhas. Achado ao gerar os prints do guia; a conferência nova escapava porque esperava a leitura de abertura com uma promessa (que passa na hora) e o arquivo pegava carona nela; corrigida | `catalogo` |
| T10 | A leitura só é pedida uma vez por sessão (como era antes da correção) | `catalogo` |
| T10 | Para depois da primeira volta, sem buscar o catálogo de novo quando a leitura termina | `catalogo` |
