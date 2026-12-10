# Prova por mutação da spec 065

Cada mutante foi aplicado no arquivo, o teste indicado rodou, e o arquivo voltou ao original. Servidor em
`tests/test_python_approval.py`, `tests/test_python_try.py`, `tests/test_python_libs.py`, `tests/test_python_box.py`,
`tests/test_text_modes.py` e `tests/test_scheduling.py`; a tela em `scripts/conferir_tela_065.py` (a conferência
indicada).

| Tarefa | Mutante | Teste que falhou |
|---|---|---|
| T04 | Aprovação vale para qualquer caixa do fluxo | `test_paste_of_an_approved_box_carries_approval` |
| T04 | Retocar um código que chegou de fora já o aprova | `test_code_that_arrived_does_not_chain` |
| T04 | Colar uma caixa aprovada não leva a aprovação | `test_paste_of_an_approved_box_carries_approval` |
| T04 | O código inicial da caixa nova pede aprovação | `test_new_box_with_starter_code_is_not_waiting` |
| T04 | Revogar não apaga o último código guardado para a diferença | `test_last_approved_code_kept_for_the_diff` |
| T04 | `subprocess` não é ponto de atenção | `test_attention_points_read_without_running` |
| T04 | `os.environ` não é ponto de atenção | `test_attention_points_read_without_running` |
| T04 | O runner não confere a aprovação | `test_waiting_for_approval_stops_there` |
| T04 | Sem a lista de aprovações, a caixa roda. Escapou na primeira rodada: o mutante caía em outro erro (`None.check`); o teste passou a exigir a mensagem Aguardando aprovação e a caixa | `test_runner_without_approval_list_runs_nothing` |
| T04 | O agendamento não guarda qual caixa espera aprovação | `test_python_box_waiting_is_recorded` |
| T05 | Testar sem conferir a aprovação | `test_try_needs_the_run_above_and_the_approval` |
| T05 | Texto do arquivo lê qualquer arquivo, não só os da caixa | `test_file_text_only_for_the_box_files` |
| T05 | Testar sem cortar a amostra | `test_try_with_sample_counts_what_became_records` |
| T06 | Biblioteca faltando não para antes do processo | `test_runner_stops_before_the_process` |
| T06 | Uma biblioteca do pacote pode ser trocada | `test_package_libraries_cannot_be_replaced` |
| T06 | O plano roda sem as restrições do pacote. Escapou na primeira rodada: não havia numpy<1 para o pip achar; o teste passou a deixar um ao lado, e só as restrições o barram | `test_dependency_on_other_numpy_is_refused` |
| T06 | As bibliotecas do pacote não contam como presentes. Escapou na primeira rodada: a busca pelo módulo cobria quase todas; o teste passou a usar uma do pacote cujo módulo tem outro nome (como python-dateutil → dateutil) | `test_box_stops_when_a_library_is_missing` |
| T02 | Um segredo chega ao processo da caixa | `test_secrets_do_not_reach_the_process` |
| T07 | Comentário não é ignorado em Uma linha por registro | `test_lines_skip_blank_first_and_comments` |
| T07 | Leiaute colado sempre conta do 1 | `test_pasted_layout_counts_from_zero_or_one` |
| T07 | Cortes sugeridos sem conferir todas as linhas | `test_fixed_width_suggested_cuts` |
| T07 | Chave repetida no bloco não é numerada (o teste nunca termina: laço sem fim) | `test_blocks_by_blank_line_with_repeated_keys` |
| T07 | XML com DOCTYPE aceito | `test_xml_with_entities_is_refused` |
| T07 | XML sugere a raiz em vez do elemento que se repete | `test_xml_repeated_element_becomes_rows` |
| T08 | O selo Aguardando aprovação nunca aparece na caixa | conferência `aprovar` |
| T09 | A diferença troca a linha que entrou pela que saiu | conferência `aprovar` |
| T09 | Revogar na janela Python não atualiza o selo da caixa | conferência `janela` |
| T10 | Clicar na régua não põe corte | conferência `regua` |
| T10 | Colar leiaute não usa o leiaute colado | conferência `regua` |
| T10 | Escolher outro elemento na árvore do XML não muda as linhas | conferência `xml` |
