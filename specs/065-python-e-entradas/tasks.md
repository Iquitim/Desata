# Tarefas da spec 065

Cada tarefa fecha com ruff, mypy, a suíte rápida e o commit. As de tela fecham com a conferência nas duas marcas.

- [x] T01 Pacote: `pandas` e `pip` nas dependências; biblioteca padrão, pandas e pip no `prodata.spec`; tamanho medido
  antes e depois (seção F do plano; RF-6507)
- [x] T02 Processo da caixa: `engine/python_child.py` e `engine/python_run.py` (pedido, Arrow, ambiente limpo,
  `entrada`/`saida`/`constantes`, conversões, mensagens, erros com a linha, por arquivo, limites e Parar) e os testes
  do motor (RF-6502, RF-6506, RF-6508, RF-6521..6523, RF-6532)
- [x] T03 Ferramenta `code.python`: portas (grupo de entradas, saídas com `when` e `label_from`), `PythonConfig`,
  esquema da última execução, aviso na exportação para SQL (RF-6501, RF-6509, RF-6524)
- [x] T04 Aprovação: `services/python_approvals.py`, rotas, bloqueio no runner (executar, Testar, agendamento, linha
  de comando), colar caixa aprovada, pontos de atenção por `ast`, abertura protegida e testes (RF-6511..6516, RF-6536,
  RF-6557)
- [ ] T05 Texto para o script: `ler_texto`/`ler_linhas`/`ler_bytes`, arquivos e pasta, rota do Texto do arquivo e
  rota do Testar com amostra (RF-6505, RF-6531..6534)
- [ ] T06 Bibliotecas extras: `services/python_libs.py` (instalar de índice e de `.whl`, simulação com relatório,
  recusas, listar, remover, atualizar, índice interno com senha no cofre), `bibliotecas` da caixa pela análise dos
  `import`, Precisa de (RF-6551..6558)
- [ ] T07 Input Data com texto: modos Uma linha por registro, Largura fixa (cortes sugeridos e leiaute colado), Blocos,
  XML e Texto bruto; extensões novas e texto de extensão desconhecida; sugestão do modo; Input Folder e grande volume
  (RF-6535, RF-6541..6546)
- [ ] T08 Tela da caixa: editor Python, painel, modelos com os arquivos de exemplo, Testar, Mensagens do script, Texto
  do arquivo com Copiar como exemplo e Criar expressão regular, selo Aguardando aprovação (RF-6503..6506, RF-6533)
- [ ] T09 Tela da aprovação e da janela Python…: Aprovar o código (diferença, origem, pontos, bibliotecas, arquivos),
  abas Bibliotecas e Códigos aprovados, faixa da abertura protegida, agendamento parado com Revisar e aprovar
  (RF-6512, RF-6514..6516, RF-6551, RF-6556)
- [ ] T10 Tela do Como ler: os modos de texto, a régua da largura fixa, Colar leiaute, a árvore do XML (RF-6541..6545)
- [ ] T11 Testes que faltarem, prova por mutação, conferência de tela com `scripts/conferir_tela_065.py` nas duas marcas
  e suíte completa (RF-6561..6563)
- [ ] T12 Guia ("Caixa Python" e "Arquivos de texto fora do comum") com prints; manual e `contexto-ia.md` (RF-6564).
  PDFs no fechamento da 1.0.0
