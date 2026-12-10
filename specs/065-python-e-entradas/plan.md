# Plano da spec 065: caixa Python e entradas fora do comum

Versão 1.0.0 · 2026-12-10 · Constituição 1.9.0 (emenda do princípio IV em 1bc889f)

## Situação de partida

- O programa sai em PyInstaller (`packaging/prodata.spec`). O Python que roda o código da caixa é o do próprio
  executável, no processo filho do `multiprocessing` (o mesmo caminho do Rodar isolada, `engine/isolated.py`, com o
  `freeze_support` do `launcher.py`). Não há outro Python no computador da pessoa, e não deve haver.
- O PyInstaller só leva os módulos que acha nos `import`. A biblioteca padrão inteira (RF-6507) precisa entrar à mão.
- **O pandas não está no pacote** (`pyproject.toml`): entra como dependência. O `pip` também não: entra como
  dependência e no pacote, para instalar bibliotecas extras (seção F).
- Não existe uma tela "Configurações". Os ajustes do programa ficam em janelas do menu **Arquivo** (Execução do fluxo,
  Agendamentos, Espaços da equipe) e do **Exibir** (Desempenho do programa). Emenda da spec, neste commit: as telas
  "Configurações › Python › Bibliotecas" e "Configurações › Segurança" viram a janela **Python…** do menu Arquivo, com
  as abas **Bibliotecas** e **Códigos aprovados**. O comportamento pedido não muda.
- A abertura protegida (spec 028, `services/trust.py`) já bloqueia um fluxo de fora até a pessoa confiar, pela
  impressão digital do fluxo. A aprovação da caixa Python é uma camada a mais, por caixa, e vale mesmo num fluxo
  confiável (constituição IV).

## A. A caixa (`nodes/python_box.py`, `engine/python_run.py`, `engine/python_child.py`)

- **Ferramenta `code.python`**, categoria Avançado, declarativa (constituição III):
  - entradas: `group_ports("in", 5)` (spec 060): um ponto, cada fio na próxima porta livre, `entrada[1]` a
    `entrada[5]` na ordem do número; `entrada["nome"]` usa o nome da caixa de cima (o rótulo, ou o tipo);
  - saídas: `out1` a `out5`; `out1` sempre, `outN` com `when={"saidas": [N..5]}` (o mecanismo da spec 021). O rótulo
    de cada saída vem de `config.nomes[N-1]`: um campo novo `label_from` em `Port`, lido pela tela no lugar do
    número quando preenchido;
  - `PythonConfig`: `codigo`, `saidas` (1–5), `nomes` (até 5), `formato` (`polars` | `pandas`), `arquivos`
    (caminhos), `por_arquivo` (bool), `bibliotecas` (`[{nome, versao}]`, preenchida pela análise do código) e
    `amostra` (linhas do Testar, 1.000).
- **Nunca isola pela regra da spec 052; sempre roda no processo próprio** (RF-6521): `NON_ISOLATABLE` não serve, porque
  o caminho é outro. Um processo **novo a cada execução** (não o aquecido do Rodar isolada): o estado de um script não
  passa para outro, e as variáveis de ambiente são limpas antes do código.
- **Contrato com o processo filho:** as entradas vão como Arrow numa pasta temporária do cache (como em
  `isolated.py`), com um `pedido.json` (código, formato, saídas, nomes, constantes do fluxo, caminhos dos arquivos,
  pasta das bibliotecas extras). O filho:
  1. apaga de `os.environ` toda variável cujo nome tenha `PASS`, `SENHA`, `TOKEN`, `SECRET`, `KEY`, `CRED` ou `AUTH`
     (e as `PRODATA_*` internas), antes de qualquer `import` do usuário (RF-6523);
  2. põe a pasta das bibliotecas extras no fim do `sys.path` (não substitui as do pacote, RF-6552);
  3. monta `entrada`, `saida`, `constantes`, `arquivos`, `ler_texto`, `ler_linhas`, `ler_bytes` e roda o código com
     `exec` num dicionário próprio, com o nome de arquivo `<caixa Python>` para o rastro apontar a linha;
  4. converte cada saída (polars, pandas ou pyarrow) para polars, com as correções do RF-6508 (lista e dicionário
     viram JSON, objeto vira texto, nomes repetidos ou vazios renomeados), grava em Arrow e devolve as notas;
  5. `print` vai para um arquivo de mensagens, com a hora de cada linha (RF-6506).
- **Limites (RF-6522):** os da caixa (spec 052, `limits.node_time_limit` e `node_memory_limit`), aplicados ao processo
  filho com o mesmo Job Object do Rodar isolada; o padrão de tempo da caixa Python é 10 minutos. O Parar encerra o
  processo. Estourar o tempo ou a memória vira erro da caixa com o motivo (`limits.time_error` e `memory_error`), e o
  programa segue.
- **Erros (RF-6506):** o filho devolve o tipo, a mensagem, a linha do código (do rastro, só os quadros de
  `<caixa Python>`) e o rastro inteiro. Mensagens em português para os comuns: `ColumnNotFoundError`, `KeyError` de
  coluna, `SchemaError`, saída que não é tabela, `ModuleNotFoundError` (com o nome, para o botão Instalar),
  `SyntaxError` (com a linha, antes de rodar).
- **Por arquivo (RF-6532):** com `por_arquivo`, o filho roda o código uma vez por arquivo (com `arquivo_atual`) e
  empilha cada saída com a coluna `arquivo`.
- **Esquema antes de executar (RF-6509):** o resultado da última execução ou do último teste guarda o esquema de cada
  saída; `annotate` e o esquema da caixa leem dali. Sem nenhum, a nota "as colunas aparecem depois de executar".
- **SQL (RF-6524):** a exportação para SQL (spec 027) ganha `code.python` na lista das que não têm equivalente, com o
  aviso.

## B. Aprovação (`services/python_approvals.py`, `api/routes/python.py`)

- **Resumo:** `sha256` do JSON canônico `{codigo, bibliotecas, arquivos, por_arquivo, formato}` da caixa
  (RF-6513, RF-6536, RF-6557). O código é comparado byte a byte depois de normalizar só as quebras de linha (`\r\n`
  → `\n`): um caractere a mais, inclusive em comentário, muda o resumo.
- **Onde fica:** `python/aprovacoes.json` na pasta de dados do computador (fora do fluxo, da equipe e das versões).
  Cada item: `{fluxo, caixa, resumo, quando, origem: "escrito" | "aprovado", trecho}`. Gravação atômica, como as
  outras lojas do programa.
- **Escrito aqui (RF-6511):** o editor da caixa chama `POST /api/python/aprovacoes` com `origem: "escrito"` a cada
  mudança salva do código (com atraso, como o salvar da configuração). Colar uma caixa Python já aprovada neste
  computador leva a aprovação junto (o servidor confere que o resumo de origem está aprovado). Um fluxo aberto de
  arquivo, da equipe, de uma versão ou importado não passa por aí: chega sem aprovação.
- **Quem decide é o servidor:** o runner pergunta à loja antes de executar uma caixa `code.python`
  (`engine/runner.py`, no mesmo ponto em que confere o fluxo protegido). Sem aprovação, a caixa termina com o estado
  `aguardando_aprovacao` (erro com código próprio, `python_not_approved`) e as de baixo ficam não executadas
  (constituição V). Vale para executar, Testar, agendamentos e a linha de comando (RF-6514), porque todos passam pelo
  runner. A versão oficial assinada (spec 047) não aprova nada sozinha.
- **Janela Aprovar o código (RF-6512):** `GET /api/python/revisao?fluxo&caixa` devolve o código, a origem (quem salvou
  e quando, pelos metadados do fluxo e da versão da equipe, e se a assinatura confere, spec 047), o último código
  aprovado desta caixa (para a diferença linha a linha) e os pontos de atenção. Os pontos vêm de uma análise com `ast`
  (nunca executando): `open`, `pathlib` com escrita ou remoção, `os.remove`, `shutil`, `subprocess`, `os.system`,
  `socket`, `urllib`, `httpx`, `requests`, `eval`, `exec`, `compile`, `__import__`, `importlib`, `os.environ`,
  `ctypes`. Cada ponto com a linha.
- **Revogar (RF-6515):** a aba Códigos aprovados lista os itens e apaga um.
- **Abertura protegida (RF-6516):** `trust.summary` ganha o tipo `python`, com as caixas que vão pedir aprovação; a
  faixa da abertura protegida mostra "roda código Python (pede aprovação)".
- **Agendamentos (RF-6514):** o painel dos agendamentos mostra "Parou: caixa Python aguardando aprovação" com o botão
  **Revisar e aprovar**, que abre o fluxo e a janela.

## C. Texto para o script (`engine/python_text.py`)

- `ler_texto(nome)`: lê os bytes, tira o BOM, tenta UTF-8 estrito; se falhar, Windows-1252 quando há bytes
  0x80–0x9F, senão Latin-1. Normaliza `\r\n` e `\r` para `\n`. `ler_linhas` usa o mesmo. Roda no filho (vai junto do
  pedido) e no servidor (painel Texto do arquivo).
- **Arquivos (RF-6531):** a mesma validação dos vinculados (spec 017: absoluto, existente, escolhido), sem a lista de
  extensões. Uma pasta lista os arquivos dela (sem subpastas), com o limite de 5.000 arquivos.
- **Painel Texto do arquivo (RF-6533):** `GET /api/python/texto?caminho&linhas` devolve as primeiras linhas (até
  2.000), a codificação detectada e o tamanho. Só para caminhos que estão em `arquivos` da caixa no fluxo enviado.
  Seleção → **Copiar como exemplo** e **Criar expressão regular a partir disto** (abre `regex_builder.js`, spec 044).
- **Testar (RF-6505, RF-6534):** `POST /api/python/testar` lê as entradas da última execução (como a prévia da
  Formula, spec 063), corta em `amostra` linhas, roda no processo filho com os mesmos limites e a mesma regra de
  aprovação, e devolve as saídas (primeiras 200 linhas de cada), o esquema, as mensagens e, com arquivos, quantas
  linhas viraram registro: a soma das linhas das saídas que não se chamam `nao_entendidas`, e as desta.

## D. Input Data com texto (`ingestion/text_modes.py`, `ingestion/xml_read.py`)

- `FileFormat` ganha `lines`, `fixed`, `blocks`, `xml` e `raw`. `EXTENSIONS` ganha `.log`, `.dat`, `.prn`, `.xml`; e
  um arquivo de extensão desconhecida é aceito como texto quando os primeiros 64 KB decodificam e não têm bytes nulos
  (RF-6541). Upload: as mesmas extensões novas.
- **Sugestão do modo (RF-6541):** `detect.suggest_text_mode` olha a amostra: `<` inicial → XML; delimitador
  consistente → Separado por; colunas de espaço alinhadas em 80% das linhas → Largura fixa; linhas `chave: valor`
  separadas por linhas em branco → Blocos; senão → Uma linha por registro.
- **Uma linha por registro (RF-6542):** `linha` (texto) e `numero` (opcional); pular em branco, pular N primeiras,
  ignorar as que começam com um texto.
- **Largura fixa (RF-6543):** `cortes: [{inicio, fim, nome, tipo}]`. Sugestão: posições em que a coluna é espaço em
  todas as linhas não vazias da amostra e vira texto logo depois. **Colar leiaute:** "nome, início, tamanho" por linha
  (início 1 ou 0, detectado). Tipo por coluna com a conversão já existente (números do jeito brasileiro, spec 038).
- **Blocos (RF-6544):** separador "linha em branco" ou "começa com <texto>"; `chave: valor` ou `chave = valor`;
  chaves repetidas viram `chave_2`, `chave_3`.
- **XML (RF-6545):** `xml.etree.ElementTree.iterparse` com a recusa de `<!DOCTYPE` e `<!ENTITY` (nenhuma entidade
  externa nem expansão), elemento repetido sugerido pela contagem e árvore dos 3 primeiros níveis para escolher.
  Atributos e filhos simples viram colunas; filhos repetidos viram JSON.
- **Texto bruto (RF-6535):** uma linha, `arquivo` e `conteudo`.
- **Grande volume e Input Folder (RF-6546):** `lines` e `fixed` leem com `pl.scan_csv` com separador `\x1f`, sem
  aspas e sem cabeçalho (uma coluna com a linha), e os cortes viram `str.slice`. `blocks` e `xml` leem inteiros; no
  modo grande volume a caixa diz que esses dois não leem em partes (`lazy_refuse`). O Input Folder usa o mesmo
  leitor por arquivo.
- **Tela:** o Como ler ganha os modos; a largura fixa ganha a **régua** (`fixed_ruler.js`: clicar põe ou tira um
  corte, arrastar move, o campo do nome e do tipo de cada faixa, Colar leiaute); XML ganha a árvore com o elemento
  escolhido.

## E. Bibliotecas extras (`services/python_libs.py`)

- **Pasta:** `python/bibliotecas` na pasta de dados (na portátil, dentro da pasta dela, RF-6558).
- **Instalar (RF-6551, RF-6553, RF-6555):** o `pip` vendorizado roda num processo novo do próprio executável, pelo
  mesmo mecanismo da caixa (`multiprocessing` com `spawn`, que o executável congelado já atende), com o ambiente
  limpo de segredos. Como esse processo é o mesmo Python do programa, o `pip` só escolhe rodas compatíveis com ele;
  `--only-binary=:all:` e `--no-compile` garantem que nada é compilado nem executado na instalação. Antes, um
  `pip install --dry-run --report` lista o que vem (nome e versão de cada uma, com as dependências, e o tamanho
  quando o servidor informa) para a confirmação; uma biblioteca sem roda para esta versão do Python ou para o
  Windows é recusada aí, com o motivo e a versão do Python do programa. A instalação baixa só a lista conferida
  (`--no-deps`, versões exatas) numa pasta de preparo, e só depois move para a pasta das bibliotecas. O índice vem da
  escolha da pessoa (`--index-url`); usuário e senha do índice interno ficam no cofre e vão ao `pip` por variável de
  ambiente só do processo filho. Um `.whl` do computador instala com `--no-index` (e `--find-links` da pasta dele,
  para as dependências que estiverem ao lado).
- **As do pacote (RF-6552):** as bibliotecas do pacote (numpy, polars, pandas, pyarrow e as do programa) entram no
  `pip` como restrição de versão (`-c`, a versão do pacote). Uma biblioteca que precisa de outra versão delas é
  recusada com o motivo; uma que aceita a do pacote instala sem ela, porque o processo da caixa já a tem. Pedir
  diretamente uma do pacote (`pandas`) é recusado antes de chamar o `pip`.
- **Listar, Remover, Atualizar:** pelos `*.dist-info` da pasta (`importlib.metadata` com o caminho da pasta, sem
  importar nada).
- **O que o código pede (RF-6556):** análise `ast` dos `import`; o que não é da biblioteca padrão
  (`sys.stdlib_module_names`) nem do pacote vira `bibliotecas` da caixa, com a versão instalada aqui. No fluxo, sem a
  biblioteca: a caixa mostra "Precisa de: nome versão" com **Instalar** (abre a janela com o nome preenchido) e a
  execução para nela, antes do processo filho.
- **Rede:** só dentro do processo do `pip`, a pedido da pessoa. O programa não acessa o índice em nenhum outro
  momento.

## F. Pacote

- `pyproject.toml`: `pandas` e `pip`.
- `prodata.spec`: `hiddenimports` com a biblioteca padrão inteira (`sys.stdlib_module_names`, menos `tkinter`,
  `idlelib`, `turtledemo`, `test`, `lib2to3` e `ensurepip`), `collect_submodules("pandas")` e
  `collect_submodules("pip")` com os dados do `pip` (certificados). O tamanho do pacote é medido antes e depois e
  anotado no fechamento.
- Medido na T01 (Desata, sem instalador): a pasta do programa foi de 809 MB para 876 MB e o zip portátil de 371 MB
  para 433 MB.
- O teste `test_python_stdlib_bundle` confere, no executável gerado no fechamento, que `import` de uma amostra da
  biblioteca padrão (`re`, `csv`, `statistics`, `xml.etree`, `zoneinfo`, `sqlite3`, `decimal`, `fractions`) funciona no
  processo da caixa.

## G. Tela

- `python_editor.js`: o editor (textarea com a camada de cores, como o `formula_editor.js`), com número das linhas,
  recuo automático, Tab e Shift+Tab, Ctrl+F, a tela grande, a linha do erro destacada e, ao lado, as entradas com as
  colunas e os tipos (clicar insere `"coluna"`).
- `python_panel.js`: o painel da caixa no Configurar: Entradas, Saídas (quantas e os nomes), Formato, Arquivos, o
  editor, **Modelos**, **Testar com uma amostra**, as abas Saídas do teste e **Mensagens do script**, as Bibliotecas
  usadas e o selo de aprovação.
- `python_approve.js`: a janela Aprovar o código (código com cores, diferença, de onde veio, pontos de atenção,
  bibliotecas pedidas, arquivos, a frase do RF-6512, Aprovar e Agora não).
- `python_settings.js`: a janela Arquivo › Python… (abas Bibliotecas e Códigos aprovados).
- `python_templates.js` com os 9 modelos do RF-6504; os arquivos de exemplo ficam em `web/manual/exemplos/python/`
  (cartão de ponto bagunçado, relatório com cabeçalho por página, log, largura fixa, JSON aninhado).
- CSS novo em `css/python.css` (nada em `app.css` ou `tools.css`).
- Selo **Aguardando aprovação** na caixa do canvas (como o de "falta senha").

## Riscos

- **Tamanho do pacote:** pandas (~40 MB) e a biblioteca padrão inteira. Medir e anotar.
- **Início do processo** no executável: 1 a 2 s por execução da caixa. Aceito, em troca de um processo limpo a cada vez;
  o Testar mostra "Iniciando o Python…".
- **Bibliotecas compiladas** precisam ter roda para a versão do Python do programa (3.14). Recusa clara antes de
  baixar (RF-6555).
- **`exec` de código aprovado** pode fazer qualquer coisa que a pessoa pode. É o limite assumido e dito na tela
  (constituição IV).
- **XML malicioso:** recusa de DTD e entidades antes de ler.

## Testes (RF-6561..6563)

- `tests/test_python_box.py`: 2 entradas e 3 saídas em polars; pandas; saída que não é tabela; erro com a linha;
  `SyntaxError`; conversões do RF-6508; constantes; por arquivo numa pasta; `ler_texto` em Latin-1, Windows-1252 e com
  BOM; o modelo do cartão de ponto com o arquivo de exemplo (marcações e não entendidas); tempo estourado com
  `while True: pass` e o programa respondendo; memória estourada; Parar; variáveis de ambiente com senha que não
  chegam ao filho.
- `tests/test_python_approval.py`: escrito aqui aprovado; chegado bloqueado; um caractere muda o resumo e bloqueia;
  arquivos e bibliotecas entram no resumo; revogar; agendamento bloqueado; colar caixa aprovada; nenhum arquivo do
  fluxo, da equipe ou das versões contém `aprovacoes` ou o resumo (busca nos arquivos gravados); pontos de atenção.
- `tests/test_python_libs.py`: instalar de um `.whl` montado no teste, sem rede, e importar na caixa; recusar uma
  roda chamada `pandas`; caixa que pede biblioteca ausente; listar e remover.
- `tests/test_text_modes.py`: largura fixa com cortes sugeridos e com leiaute colado; blocos; XML (e a recusa de
  DOCTYPE); uma linha por registro; texto bruto; os quatro no Input Folder; largura fixa e linhas no grande volume.
- Prova por mutação (`mutacao.md`): o resumo (trocar a normalização, tirar campos), o bloqueio no runner, a limpeza
  das variáveis de ambiente, a recusa das bibliotecas do pacote e a recusa de DOCTYPE.
- `scripts/conferir_tela_065.py`, nas duas marcas: o editor, os modelos, o Testar, o selo, a janela de aprovação com a
  diferença e os pontos, a janela Python… e a régua da largura fixa.
