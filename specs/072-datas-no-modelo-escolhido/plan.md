# Plano da spec 072

- `date_style.js` (novo): a escolha (`getDateStyle`, `setDateStyle`, guardada como `prodata.datas`) e os formatadores:
  `dayText`, `stampText`, `clockText` (de ISO, sem fuso) e `whenText` (de um instante, no horário do computador).
  `dom.js` (`fmt.date`) e `time_format.js` (`temporalText`) passam a usá-lo.
- `top_menus.js`: Exibir › Datas, ao lado de Números; troca emite `numbers`, que já redesenha a grade e os painéis.
- As cerca de 58 chamadas com `pt-BR` fixo passam para os formatadores. Teste em `test_code_quality.py` barra a volta.
- `api.js`: o cabeçalho `X-Prodata-Datas: br|us` em cada pedido. No servidor, `prodata/date_style.py` lê o cabeçalho
  por um `ContextVar` posto num middleware e formata nos textos do agendamento, do catálogo e dos feriados.
- `dash_html.js` e `dash_viewer.js`: `date_style` junto de `number_style`. Eixos de data em `dash_time.js`.
- Conferência de tela `conferir_tela_072.py` nas duas marcas.
