# Prova de mutação da spec 072

Cada mutação muda um ponto do código e roda `test_date_style.py`, `test_time_format_js.py`, `test_catalog_holiday_editor.py`, `test_catalog_holidays.py` e `test_scheduling.py`. Morta: algum teste falhou.

| # | Arquivo | Mutação | Resultado | Teste que pegou |
|---|---|---|---|---|
| 1 | `date_style.js` | tela: dia e mês sem trocar | morta | `test_estados_unidos` |
| 2 | `date_style.js` | tela: sem 12 horas | morta | `test_estados_unidos` |
| 3 | `date_style.js` | tela: meia-noite vira 0 | morta | `test_estados_unidos` |
| 4 | `date_style.js` | tela: meio-dia vira AM | morta | `test_estados_unidos` |
| 5 | `date_style.js` | escolha inválida aceita | morta | `test_escolha_invalida_vira_brasil` |
| 6 | `date_style.js` | coluna Date como veio | morta | `test_brasil` |
| 7 | `date_style.js` | segundos somem | morta | `test_brasil` |
| 8 | `date_style.js` | por extenso com hora fixa | morta | `test_estados_unidos` |
| 9 | `time_format.js` | grade: Date sem o modelo | morta | `test_brasil` |
| 10 | `time_format.js` | grade: Time sem o modelo | morta | `test_brasil` |
| 11 | `date_hints.js` | calendário: hora fora do modelo | morta | `test_brasil` |
| 12 | `api.js` | pedido sem o modelo | morta | `test_a_escolha_vai_ao_servidor_e_ao_html_exportado` |
| 13 | `dash_html.js` | HTML exportado sem a escolha | morta | `test_a_escolha_vai_ao_servidor_e_ao_html_exportado` |
| 14 | `dash_viewer.js` | HTML exportado ignora a escolha | morta | `test_a_escolha_vai_ao_servidor_e_ao_html_exportado` |
| 15 | `dom.js` | fmt.date sem o modelo | morta | `test_a_escolha_vai_ao_servidor_e_ao_html_exportado` |
| 16 | `date_style.py` | servidor aceita modelo inválido | morta | `test_modelo_desconhecido_vira_brasil` |
| 17 | `date_style.py` | servidor: dia e mês sem trocar | morta | `test_textos_do_servidor` |
| 18 | `date_style.py` | servidor: sem 12 horas | morta | `test_textos_do_servidor` |
| 19 | `main.py` | middleware não lê o cabeçalho | morta | `test_cabecalho_do_pedido` |
| 20 | `model.py` | agendamento com hora fixa | morta | `test_textos_do_servidor` |
| 21 | `model.py` | agendamento com dia fixo | morta | `test_textos_do_servidor` |
| 22 | `__init__.py` | feriado fixo sem o modelo | morta | `test_cabecalho_do_pedido` |
| 23 | `viewer.py` | HTML exportado sem o módulo | morta | `test_o_html_exportado_leva_o_modulo` |

23 de 23 mortas. A 16 (o servidor guardar um modelo desconhecido) ficou viva na primeira rodada: o texto já saía no modelo do Brasil para qualquer valor que não fosse `us`. O teste `test_modelo_desconhecido_vira_brasil` passou a conferir o modelo guardado, e ela morreu.

A conferência de tela (`scripts/conferir_tela_072.py`, 16 de 16 nas duas marcas) cobre o que o teste não vê: o submenu, a escolha guardada ao recarregar, a grade redesenhada sem executar de novo e o cabeçalho em cada pedido.

## Adendo ISO (RF-7208)

| # | Arquivo | Mutação | Resultado | Teste que pegou |
|---|---|---|---|---|
| 24 | `date_style.js` | tela: ISO sai como Brasil | morta | `test_iso` |
| 25 | `date_style.js` | tela: ISO sem ano troca dia e mês | morta | `test_iso` |
| 26 | `date_style.js` | tela: ISO não é aceito | morta | `test_iso` |
| 27 | `date_style.js` | feriado: dica errada em ISO | morta | `test_iso` |
| 28 | `date_style.js` | feriado: ISO lido como Brasil | morta | `test_iso` |
| 29 | `date_style.js` | feriado: não aceita hífen | morta | `test_brasil` |
| 30 | `date_style.py` | servidor: ISO não é aceito | morta | `test_modelo_desconhecido_vira_brasil` |
| 31 | `date_style.py` | servidor: ISO sem ano troca dia e mês | morta | `test_textos_do_servidor` |
| 32 | `date_style.py` | servidor: ISO sai como Brasil | morta | `test_textos_do_servidor` |

9 de 9 mortas. A conferência de tela passou a ter 19 conferências (menu com três opções, a grade em ISO e o pedido com `iso`), 19 de 19 nas duas marcas.

## Eixos, indicadores e filtros dos painéis (RF-7205)

Os rótulos de tempo eram montados no motor num modelo só e não seguiam a escolha. Agora o motor e o HTML exportado avisam qual eixo e qual série são de tempo, e o cartão troca só o texto mostrado; o rótulo continua sendo o valor dos filtros. Testes: `test_date_style.py` e `test_bi_time.py`.

| # | Arquivo | Mutação | Resultado | Teste que pegou |
|---|---|---|---|---|
| 33 | `date_style.js` | eixo de Date fica como veio | morta | `test_brasil` |
| 34 | `date_style.js` | eixo: dia e mês trocados | morta | `test_brasil` |
| 35 | `date_style.js` | eixo por hora sem o modelo | morta | `test_estados_unidos` |
| 36 | `date_style.js` | semana sem o modelo | morta | `test_estados_unidos` |
| 37 | `date_style.js` | hora do dia sem o modelo | morta | `test_estados_unidos` |
| 38 | `date_style.js` | duração lida como hora | morta | `test_estados_unidos` |
| 39 | `col_format.js` | cartão ignora o eixo de tempo | morta | `test_estados_unidos` |
| 40 | `col_format.js` | cartão ignora a série de tempo | morta | `test_estados_unidos` |
| 41 | `dash_time.js` | HTML exportado sem o aviso do eixo | morta | `test_html_exportado_calcula_igual_ao_motor` |
| 42 | `dash_compute.js` | indicador do HTML diferente do motor | morta | `test_html_exportado_calcula_igual_ao_motor` |
| 43 | `bi_time.py` | motor sem o aviso do eixo | morta | `test_o_eixo_e_a_serie_de_tempo_avisam_a_tela` |
| 44 | `bi_time.py` | motor sem o aviso da série | morta | `test_o_eixo_e_a_serie_de_tempo_avisam_a_tela` |
| 45 | `filters.py` | filtro de hora sem o aviso | morta | `test_o_eixo_e_a_serie_de_tempo_avisam_a_tela` |

13 de 13 mortas. As 39 a 42 ficaram vivas na primeira rodada, porque só a conferência de tela via o cartão. Entraram um teste do cartão no Node (`autoLabels` nos três modelos) e a comparação do indicador por período entre o motor e o HTML exportado; as quatro morreram.
