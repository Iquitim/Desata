# Prova por mutação da spec 063

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original. T01–T03 em
`tests/test_formula_chain.py`; as contas da tela (T04–T08) em `tests/test_formula_chain_js.py`, no Node; o que só
existe na tela, na conferência `scripts/conferir_tela_063.py` (marcado com "conferência").

| Tarefa | Mutante | Teste que falhou |
|---|---|---|
| T01 | `later_columns` com `>=` no lugar de `>` (a própria fórmula entra como "de baixo") | `test_later_columns_lists_only_what_the_formulas_below_create` |
| T01 | `later_columns` conta "Coluna a alterar" como coluna criada | `test_formula_changing_a_column_created_below_says_how_to_fix` |
| T01 | `family_of` sem o INTERVAL (a duração vira inteiro) | `test_validation_says_the_type_of_the_result[...Duration]` |
| T01 | Janela (média e soma móvel) segue o "0 ou texto vazio" da caixa | `test_multirow_sql_matches_the_engine[janela_com_zero_na_caixa]` |
| T01 | Distância 0 aceita (`if size > MAX_OFFSET`) | `test_distance_out_of_range_is_caught_before_running[[Row-0:valor]]` |
| T01 | Verso conta só a linha sem **todas** as vizinhas (`all_horizontal`). Escapou na primeira rodada: os testes só tinham uma referência por fórmula; entrou o caso com a de cima e a de baixo | `test_back_side_counts_a_row_missing_either_neighbor` |
| T01 | Fluxo antigo não passa para a lista (`if True: return config`) | `test_old_single_formula_flow_gives_the_same_result` |
| T02 | SQL da janela segue o "0 ou texto vazio" da caixa | `test_multirow_sql_matches_the_engine[janela_com_zero_na_caixa]` |
| T02 | `lag`/`lead` sem o `PARTITION BY` do grupo | `test_multirow_sql_matches_the_engine[janela_com_zero_na_caixa]` |
| T03 | Prévia da Formula roda todas as fórmulas (`stop=None`). Escapou na primeira rodada; entrou o caso da fórmula de baixo quebrada | `test_preview_of_a_formula_ignores_a_broken_formula_below` |
| T03 | Prévia da Multi-Row roda todas as fórmulas. Escapou na primeira rodada; entrou o caso da Multi-Row | `test_multirow_preview_ignores_a_broken_formula_below` |
| T04 | `chainFor` põe a própria fórmula entre as "de baixo" (`c.at > index`) | `test_each_formula_sees_the_columns_above_and_knows_the_ones_below` |
| T04 | `createdBy` conta "Coluna a alterar" como coluna criada. Escapou na primeira rodada: a coluna alterada sempre existia na entrada; entrou o caso da coluna que não existe | `test_changing_a_column_does_not_create_it` |
| T04 | Referências dentro de textos entre aspas viram colunas | `test_users_of_a_column_and_rename_below` |
| T04 | Constante (`[#x]`) conta como coluna | `test_refs_match_the_engine[[#constante] * [valor]]` |
| T04 | Esquema previsto ignora o tipo novo da coluna alterada | `test_changing_a_column_does_not_create_it` |
| T04 | Sem o erro de ordem na tela (`if (false)` no `laterError`) | conferência `formula_colunas`: citar a coluna da fórmula 2 na 1 |
| T04 | Cabeçalho do item sem a coluna ("sem nome"). Escapou na primeira rodada; entrou a checagem do cabeçalho | conferência `formula_colunas`: o cabeçalho diz a coluna |
| T05 | `usersOf` conta a própria fórmula (`j >= index`). Escapou na primeira rodada; entrou a fórmula que altera a própria coluna | `test_users_of_a_column_and_rename_below` |
| T05 | Renomear não leva o nome novo às fórmulas de baixo | conferência `formula_colunas`: renomear troca a referência |
| T05 | Desfazer não volta o nome | conferência `formula_colunas`: Desfazer volta o nome |
| T05 | Remover sem o aviso de quem fica com erro | conferência `formula_colunas`: remover avisa |
| T07 | Config antiga reconvertida mesmo com `formulas` | `test_config_antiga_da_multirow_vira_lista_igual_ao_servidor` |
| T07 | O item padrão sobrescreve a fórmula antiga | `test_config_antiga_ganha_os_campos_do_item_padrao` |
| T07 | `addNode` sem a conversão do formato antigo. Escapou na primeira rodada; entrou a checagem na conferência | conferência `multirow_formulas`: a config antiga criada pela tela vira a lista |
| T07 | Receita ignora "Linhas de baixo" | conferência `multirow_formulas`: 'Linhas de baixo' escreve [Row+2:valor] |
| T08 | Régua sem a linha distante na ponta | conferência `outra_linha`: a régua corta com … e mostra +7 |
| T08 | Limite de distância 1000. Escapou na primeira rodada; entrou o caso de 250 | conferência `outra_linha`: acima de 100 fica em 100 |
