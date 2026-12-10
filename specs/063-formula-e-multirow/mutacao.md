# Prova por mutação da spec 063

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original. Todos em
`tests/test_formula_chain.py`.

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
