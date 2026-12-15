# Prova de mutação da spec 073

Cada mutação estraga uma regra de propósito; os testes `test_pdf_sem_valores_do_mes.py` e `test_pdf_engine.py`
precisam falhar. Resultado em 2026-12-15: **16 de 16 mortas**.

| # | Onde | Mutação | Resultado |
|---|---|---|---|
| 1 | layout.py | cabeçalho comparado sem curinga | morta |
| 2 | layout.py | fim e exclusões comparados sem curinga | morta |
| 3 | layout.py | número deixa de ser valor do mês | morta |
| 4 | layout.py | "termina em" guarda o valor no fim | morta |
| 5 | layout.py | cabeçalho guarda o valor e a pontuação do começo | morta |
| 6 | layout.py | "JUN/26" e "DEZ/25-JUN/26" deixam de ser data | morta |
| 7 | suggest.py | cabeçalho sugerido com os valores | morta |
| 8 | suggest.py | fim sugerido ignora a linha logo abaixo | morta |
| 9 | suggest.py | o rodapé da página vira fim | morta |
| 10 | suggest.py | total logo abaixo guardado com o valor | morta (depois do teste do total logo abaixo) |
| 11 | pdf_format.js | "termina em" da tela guarda o valor no fim | morta |
| 12 | pdf_format.js | parte do cabeçalho da tela guarda o valor no fim | morta |
| 13 | pdf_format.js | Trocar não mexe no fim | morta |
| 14 | pdf_format.js | Trocar não mexe no cabeçalho | morta |
| 15 | pdf_format.js | mês por extenso deixa de ser valor do mês | morta |
| 16 | pdf_format.js | curinga já escrito conta como valor | morta (depois do teste com `TOTAL [número]`) |
