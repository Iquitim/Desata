# Tarefas da spec 064

Cada tarefa fecha com ruff, mypy, a suíte rápida e o commit. As de tela fecham com a conferência nas duas marcas.

- [x] T01 Pacote: `msal` e `mssql-python` nas dependências; PyInstaller com o driver do mssql-python; tamanho medido;
  teste do congelado (driver carrega, erro de rede e não de driver) (seção H)
- [x] T02 Conta: `connectors/fabric_auth.py` (login de pessoa e aplicativo da organização, cache cifrado com a chave no
  cofre, Sair da conta, último uso, login vencido) e testes (RF-6401..6403)
- [x] T03 Cliente do Fabric e do OneLake, só leitura, erros do RF-6441, `fabric_address` (RF-6414), o Fabric falso e
  os testes (RF-6441, RF-6451)
- [x] T04 Leitor do Delta: log e checkpoints, recursos aceitos, column mapping, deletion vectors, leitura por faixas,
  partições e estatísticas, tipos; `tests/delta_build.py` (RF-6422, RF-6423, RF-6427)
- [x] T05 SQL endpoint: mssql-python com token, só leitura, consultas em T-SQL, lotes Arrow, tabelas do Warehouse; o
  SQL endpoint falso com DuckDB (RF-6422, RF-6426, RF-6427)
- [x] T06 Fontes do Fabric: modelo, cadastro, rotas de navegação, busca, recentes e prévia; definição da equipe e parte
  sensível (RF-6404, RF-6411..6413, RF-6421, RF-6442)
- [x] T07 Leitura no fluxo: Input Data do Fabric (memória e partes), caminho escolhido, colunas e filtro na leitura,
  estimativa, sem mudanças e Ler de novo; arquivos e pastas do OneLake (RF-6421..6425, RF-6431..6433)
- [x] T08 Agendamentos e linha de comando: aplicativo da organização, acesso vencido, aviso dos 75 dias (RF-6403)
- [ ] T09 Tela do navegador do Fabric: conta, colar endereço, busca, árvore, prévia, Adicionar como fonte, Escrever a
  consulta; Database Input › Conectar ao Fabric; janela Microsoft Fabric… (RF-6401, RF-6411..6414, RF-6426)
- [ ] T10 Tela da caixa: caminho e motivo, colunas lidas, filtro aplicado, sem mudanças, Ler de novo, seletor do
  caminho; aviso nos agendamentos (RF-6422..6425, RF-6403)
- [ ] T11 Testes que faltarem (inclui o teste do token), prova por mutação, conferência de tela com
  `scripts/conferir_tela_064.py` nas duas marcas, `conferencia.md` (RF-6452) e suíte completa
- [ ] T12 Guia ("Microsoft Fabric") com prints do Fabric falso; manual e `contexto-ia.md` (RF-6453). PDFs no fechamento
  da 1.0.0
