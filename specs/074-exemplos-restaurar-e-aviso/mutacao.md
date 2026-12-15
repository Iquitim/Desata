# Prova de mutação da spec 074

Cada mutação estraga uma regra de propósito; `test_exemplos_074.py` (servidor) ou `scripts/conferir_tela_074.py`
(tela) precisam falhar. Resultado em 2026-12-15: **12 de 12 mortas**.

| # | Onde | Mutação | Pega por |
|---|---|---|---|
| 1 | samples/pdfs.py | outra fonte também é "exemplo" | teste: outra fonte não restaura |
| 2 | samples/pdfs.py | a extração sempre "igual" à de fábrica | teste |
| 3 | samples/pdfs.py | a lista do que sai sempre vazia | teste |
| 4 | store.py | nunca guarda a extração de antes | teste |
| 5 | store.py | guarda cópia mesmo igual à de fábrica | teste |
| 6 | store.py | não grava a de fábrica | teste |
| 7 | routes/pdfs.py | a rota restaura qualquer fonte | teste |
| 8 | routes/pdfs.py | a resposta não diz onde ficou a cópia | teste |
| 9 | example_intro.js | a janela volta ao reabrir as abas | conferência: "ao reabrir o programa, não volta" |
| 10 | example_intro.js | Não mostrar de novo ignorado | conferência |
| 11 | example_intro.js | a lição também mostra a janela | conferência |
| 12 | pdf_example.js | o exemplo nunca aparece como igual ao de fábrica | conferência: "o item do menu desligado" |
