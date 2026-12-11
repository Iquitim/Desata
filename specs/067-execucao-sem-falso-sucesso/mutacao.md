# Prova por mutação da spec 067

2026-12-11, `src/prodata/cli.py` contra `tests/test_cli_run.py`: cada mutante foi aplicado sozinho e a suíte rodou com
`-x`. Morto = algum teste falhou.

| Mutante | Resultado |
|---|---|
| `bad` só com os erros (`bool(failed)`) | morto |
| `blocked` ignora as marcas (`and` vira `or`) | morto |
| `any` das marcas vira `all` | morto |
| Sem a marca `held` (ponto de cache adiante) | morto |
| Sem a marca `stopped` (Parar) | morto |
| Sem a marca `api_waiting` | morto |
| Sem a marca `export_waiting` | morto |
| `--silencioso` esconde as caixas bloqueadas | morto |
| A contagem das bloqueadas some | morto |
| O resumo perde "N caixa(s) não executaram" | morto |
| A mensagem do histórico perde a caixa bloqueada | morto |
| Código de saída só com os erros | morto |
| Histórico do agendamento grava `ok` | morto |
| `FALHOU` só com os erros | morto |

**14 de 14 mortos.**
