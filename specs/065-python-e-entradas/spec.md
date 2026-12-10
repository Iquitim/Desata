# Spec 065: caixa Python e entradas fora do comum

Status: Aprovada · Versão 1.1.0 · Criada: 2026-12-09 · Emendada: 2026-12-10 (o lugar das telas: não há Configurações)

## Contexto

Pedido do usuário em 2026-12-09, para a 1.0.0:

> 6) Permitir colocar uma caixinha onde seja possível colocar códigos pythons para gerar tabelas e permita até 5 saidas
> de tabelas (dfs).
> 7) Conectado ao ponto 6, permitir entradas de dados menos convencionais como txt ou algo que possa via script ser
> convertido para tabela.

Decisão do usuário (2026-12-09), sobre a segurança, com base no risco explicado (um fluxo recebido executa ao abrir, e
um código Python pode ler ou apagar arquivos do computador):

- O código só roda depois de **aprovado** neste computador.
- Se outra pessoa mudar o código, a caixa para e pede nova aprovação, mostrando o código.
- Roda num **processo separado**, com limite de tempo e de memória.

Ajuste do usuário (2026-12-09), na revisão da spec:

> Tem que ter possibilidade de expansão de libs, incluir numpy e o que vem nativo do python. E o formato para txt tem
> que ser mais maleável, nem sempre vai estar bonito como tabela o txt, pode ser por exemplo cartão de ponto todo
> desestruturado e por isso o python para tratar.

Isso leva a duas mudanças na spec:
- **Bibliotecas:** o pacote traz a biblioteca padrão do Python, numpy, polars, pandas e pyarrow, e a pessoa pode
  **instalar outras** (seção F).
- **Texto:** o texto desestruturado é o caso principal da caixa Python, e não um caso de canto. A caixa recebe o
  arquivo como entrada, mostra o texto bruto ao lado do código e tem modelos para os casos comuns (seção D).

Situação conferida em 2026-12-09:

- Não há caixa que rode Python. A caixa SQL (DuckDB) roda numa base fechada, sem acesso a arquivos nem à internet
  (`engine/sandbox.py`), e as fórmulas também.
- O Input Data lê `.txt`, `.tsv` e `.tab` **sempre como CSV**. Um TXT de largura fixa (comum em arquivos de banco, de
  folha de pagamento e de sistemas antigos), um log ou um texto com um registro por bloco de linhas viram uma coluna
  só, ou dão erro.
- XML não é lido. Os leitores de PDF (spec 031) e o JSON já existem.
- Já existe o processo separado do **Rodar isolada** (spec 054, `engine/isolated.py`), com o pico de memória medido e o
  Parar na hora.

## Princípios desta spec

- **Aprovar é confiar, e a tela diz isso.** O programa não promete que um código Python é seguro, porque não tem como
  garantir. Ele garante três coisas:
  - nenhum código roda sem que a pessoa o tenha visto e aprovado neste computador;
  - qualquer mudança no código pede nova aprovação;
  - o código roda separado do programa, com limites.
- **Texto do jeito que vier.** O texto que já é quase uma tabela (largura fixa, uma linha por registro, blocos, XML)
  ganha leitura guiada no Input Data, sem código. O texto sem forma de tabela vai para a caixa Python, que o recebe
  como arquivo e com o texto bruto à vista. Exemplos: cartão de ponto exportado do relógio, relatório com cabeçalho
  repetido a cada página, extrato colado de um sistema, log com mensagens de várias linhas.
- **Bibliotecas extras só por decisão da pessoa.** Instalar uma biblioteca é sempre uma ação explícita, feita na
  janela Python… do menu Arquivo, com confirmação. Um fluxo nunca instala nada sozinho: ele só diz do que precisa.
- **O código digitado aqui é seu.** Quem escreve ou cola o código neste computador já o está aprovando. A aprovação
  explícita é pedida para o código que **chegou** de outro lugar: um fluxo recebido, a pasta da equipe, uma versão
  antiga de outra pessoa ou um arquivo de fluxo aberto.

## Emenda da constituição

Antes do código, a constituição ganha, no princípio IV, a regra da caixa Python (commit próprio, conforme a seção I).
A regra tem quatro partes:

- **Aprovação por computador**, pelo resumo SHA-256 do código. A aprovação fica na pasta de dados do computador e
  nunca vai no arquivo do fluxo nem na pasta da equipe.
- **Processo separado**, com limite de tempo e de memória.
- **Bibliotecas extras numa pasta própria do computador**, instaladas só pela ação explícita da pessoa. O acesso à
  internet para baixá-las acontece só nesse momento, do índice escolhido: o PyPI, que é o padrão, ou o índice
  interno da organização. Elas são carregadas só pelo processo da caixa Python, nunca pelo programa.
- **Honestidade sobre o limite:** o programa não impede que um código aprovado leia arquivos ou acesse a rede, e a
  tela diz isso na aprovação. Ele também não garante que uma biblioteca baixada é segura, e a tela de instalação diz
  isso.

## Requisitos

### A. A caixa Python

| ID | Requisito |
|---|---|
| RF-6501 | Caixa nova **Python**, categoria Avançado. Tem de **0 a 5 entradas** e de **1 a 5 saídas** de tabela. A pessoa escolhe quantas, e o Designer mostra as portas numeradas (#1 a #5), com o nome que ela der a cada saída ("clientes", "erros"). |
| RF-6502 | No código, as entradas chegam prontas como tabelas: `entrada[1]` a `entrada[5]` (e `entrada["nome"]` pelo nome da porta). A pessoa escolhe receber em **polars** (padrão) ou **pandas**. As saídas são devolvidas com `saida[1] = tabela` (ou pelo nome). Uma tabela polars ou pandas é aceita. Qualquer outro valor é erro claro, com o tipo recebido. |
| RF-6503 | O editor de código tem cores do Python, número das linhas, recuo automático, Tab para recuar, busca e a tela grande (como o editor grande das fórmulas). Mostra, ao lado, as colunas e os tipos de cada entrada, e clicar numa coluna insere o nome. |
| RF-6504 | **Modelos** para começar, cada um com comentários em português e um arquivo de exemplo para testar: "Cartão de ponto desestruturado" (acha o funcionário, o dia e as marcações espalhadas pelo texto e devolve uma tabela de marcações e outra de linhas não entendidas), "Relatório com cabeçalho repetido por página", "Ler um TXT linha a linha", "Log com mensagens de várias linhas", "Texto com largura fixa", "JSON aninhado em tabela", "Dividir em várias saídas por uma condição", "Pivotar com pandas" e "Juntar com uma regra própria". Escolher um modelo com código já escrito pergunta antes de trocar. |
| RF-6505 | **Testar com uma amostra:** roda o código só com as primeiras 1.000 linhas de cada entrada (ou o número escolhido) e mostra cada saída na prévia, sem executar o fluxo inteiro. O teste segue a mesma regra de aprovação. |
| RF-6506 | O que o código escreve com `print` aparece na aba **Mensagens do script** da caixa, com a hora. Um erro mostra a mensagem em português quando é um erro comum (coluna que não existe, tipo errado, saída que não é tabela), a **linha do código** destacada no editor e o rastro completo em "Detalhes". |
| RF-6507 | Bibliotecas disponíveis: a **biblioteca padrão do Python** inteira (re, datetime, json, csv, pathlib, statistics, math…), **numpy**, **polars**, **pandas** e **pyarrow**, que vêm no pacote, mais as **instaladas** neste computador (seção F). A caixa lista todas, com a versão. Um `import` de biblioteca que não está disponível dá erro claro, com o botão **Instalar** (que leva à seção F). |
| RF-6508 | Colunas e tipos que o programa não usa são tratados na saída: lista ou dicionário viram texto JSON, objetos viram texto, e nomes de coluna repetidos ou vazios são renomeados. A nota da caixa diz o que foi convertido. |
| RF-6509 | O esquema das saídas, para as caixas de baixo antes de executar, é o da última execução ou do último teste. Sem nenhum dos dois, a caixa avisa que as colunas aparecem depois de executar. |

### B. Aprovação do código

| ID | Requisito |
|---|---|
| RF-6511 | O código escrito, colado ou editado neste computador fica aprovado para esta pessoa, porque foi ela quem escreveu. O código que **chegou** de outro lugar só roda depois de aprovado: um fluxo aberto de arquivo, um fluxo da pasta da equipe, uma versão de outra pessoa, um fluxo copiado ou importado. Até lá, a caixa aparece com o selo **Aguardando aprovação**, e a execução para nela com o motivo. As caixas de baixo ficam como não executadas (constituição, princípio V). |
| RF-6512 | A janela **Aprovar o código** mostra: o código inteiro com cores; de onde veio (quem salvou, quando, e se a assinatura da equipe confere, spec 047); a **diferença** para o último código aprovado, quando houver; e os pontos de atenção encontrados no código (abre ou apaga arquivos, acessa a rede, roda programas, usa `eval` ou `exec`, lê variáveis de ambiente). Ela diz com clareza: "Aprovar é confiar em quem escreveu: o programa não consegue impedir o que um código Python faz no seu computador". |
| RF-6513 | A aprovação vale para **aquele código exato** (resumo SHA-256), naquela caixa, neste computador e para esta pessoa. Fica guardada na pasta de dados do computador e nunca vai no arquivo do fluxo, na pasta da equipe nem numa versão. Mudar um caractere do código, inclusive um comentário, pede nova aprovação, a não ser que a mudança tenha sido feita aqui (RF-6511). |
| RF-6514 | **Agendamentos** executam só código aprovado. Um agendamento cuja caixa Python ficou sem aprovação (porque o código mudou na pasta da equipe) não executa. O painel dos agendamentos mostra o motivo e o botão para revisar e aprovar. A versão oficial assinada (constituição, princípio VIII) também precisa da aprovação local. |
| RF-6515 | Na janela **Python…** do menu Arquivo, aba **Códigos aprovados**, a lista dos códigos aprovados (fluxo, caixa, data e um trecho do código), com **Revogar**. Revogar faz a caixa voltar a **Aguardando aprovação**. |
| RF-6516 | A abertura protegida de um fluxo recebido (specs 033 e 047) passa a listar também as caixas Python que vão pedir aprovação. |

### C. Execução separada e com limites

| ID | Requisito |
|---|---|
| RF-6521 | O código roda sempre num **processo separado** do programa (o mesmo mecanismo do Rodar isolada, spec 054). Um código que trava, estoura a memória ou derruba o processo não derruba o programa, e a caixa termina com erro e o motivo. |
| RF-6522 | Os limites de **tempo** e de **memória** da caixa (spec 052) valem também aqui. O padrão é de 10 minutos e da memória que o programa calcula como segura. O **Parar** encerra o processo na hora. |
| RF-6523 | O processo começa na pasta de dados do fluxo, recebe só as tabelas de entrada e os arquivos escolhidos (RF-6531), e **não recebe** os segredos do cofre, nem as variáveis de ambiente com senha ou token. As constantes do fluxo (spec 041) chegam como `constantes["nome"]`. |
| RF-6524 | A caixa Python **não gera SQL** (spec 027). Exportar um fluxo com ela avisa que essa caixa não tem equivalente em SQL, em vez de cortar em silêncio. |

### D. Texto desestruturado e arquivos para o script

| ID | Requisito |
|---|---|
| RF-6531 | A caixa Python pode começar **sem tabela de entrada**, só com arquivos. O campo **Arquivos** aceita um ou mais arquivos, ou uma pasta, com a mesma regra dos arquivos vinculados (spec 017): caminho absoluto, existente, escolhido pela pessoa. Qualquer extensão é aceita, inclusive arquivo sem extensão, desde que seja arquivo e não pasta de sistema. Assim, o script lê o formato que for (TXT, LOG, DAT, PRN, XML, HTML, o cartão de ponto exportado do relógio, um relatório de sistema) e devolve tabelas. |
| RF-6532 | No código, os arquivos chegam com ajudas prontas: `arquivos["nome"]` (o caminho); `ler_texto("nome")`, que detecta a codificação (UTF-8, Latin-1, Windows-1252), as quebras de linha e o BOM; `ler_linhas("nome")`, que dá as linhas sem o fim de linha; e `ler_bytes("nome")`. Com uma pasta, `arquivos` traz todos os arquivos dela, e a caixa pode rodar o código **uma vez por arquivo**, empilhando as saídas com a coluna do nome do arquivo. |
| RF-6533 | Com arquivos escolhidos, o editor mostra um painel **Texto do arquivo**, com o texto bruto, o número das linhas e os espaços e tabulações visíveis (opcional). A pessoa seleciona um trecho e usa **Copiar como exemplo** ou **Criar expressão regular a partir disto**, que abre o assistente de expressão regular (spec 044) com o trecho. Assim, quem trata um cartão de ponto vê o texto ao lado do código. |
| RF-6534 | O resultado do **Testar** (RF-6505) mostra, para quem trata texto, quantas linhas do arquivo viraram registro e quantas ficaram de fora. Por convenção, a saída chamada `nao_entendidas` aparece com destaque, para conferir o que o script não reconheceu. |
| RF-6535 | O Input Data pode passar o arquivo de texto **cru** para a caixa Python: no Como ler, a opção **Texto bruto (para tratar com Python)** dá uma tabela com uma linha só, com o nome do arquivo e o conteúdo inteiro. Assim, o arquivo continua sendo uma fonte da vista Dados, com nova versão, vínculo e uso, e o script recebe `entrada[1]`. |
| RF-6536 | Mudar a lista de arquivos de uma caixa Python que chegou de outro lugar também pede nova aprovação, porque o que o código lê faz parte do que se aprova. |

### E. Entradas de texto sem código, no Input Data

| ID | Requisito |
|---|---|
| RF-6541 | O Input Data passa a aceitar também `.log`, `.dat`, `.prn`, `.xml` e qualquer arquivo de texto (com a detecção de que é texto). Para texto, o **Como ler** oferece, além de **Separado por** (o CSV de hoje): **Uma linha por registro**, **Largura fixa** e **Blocos de linhas**. O programa sugere o modo pelo conteúdo e mostra a prévia de cada um. |
| RF-6542 | **Uma linha por registro** dá a coluna `linha` e, opcionalmente, o número da linha. Tem as opções de pular linhas em branco, pular as N primeiras e ignorar as linhas que começam com um texto (como `#`). Serve como ponto de partida para Regex, Text To Columns ou a caixa Python. |
| RF-6543 | **Largura fixa** mostra as primeiras linhas do arquivo com uma **régua** de posições. A pessoa clica para pôr ou tirar um corte e arrasta o corte, e cada faixa vira uma coluna, com nome e tipo editáveis. O programa sugere os cortes pelas colunas de espaço que se repetem em todas as linhas. Também é possível colar o leiaute ("nome, início, tamanho") vindo da documentação do sistema. |
| RF-6544 | **Blocos de linhas** lê registros de várias linhas: "um registro termina na linha em branco" ou "um registro começa na linha que casa com um texto". Cada linha "chave: valor" (ou "chave = valor") vira uma coluna, e chaves repetidas são numeradas. |
| RF-6545 | **XML** é lido escolhendo o elemento que se repete (o programa sugere o mais frequente e mostra a árvore). Cada ocorrência vira uma linha, com os atributos e os filhos simples como colunas, e os filhos repetidos como texto JSON. |
| RF-6546 | Os quatro modos novos funcionam também no **Input Folder** (uma pasta de TXTs de largura fixa, por exemplo) e no modo grande volume quando o arquivo não cabe na memória (largura fixa e uma linha por registro lidas em partes). |

### F. Bibliotecas extras

| ID | Requisito |
|---|---|
| RF-6551 | Na janela **Python…** do menu Arquivo, aba **Bibliotecas**, a lista das bibliotecas do pacote e das instaladas, com a versão. **Instalar** recebe o nome (e a versão, opcional: `openpyxl==3.1.5`), mostra o que será baixado com as dependências e o tamanho, e só instala depois da confirmação, com o andamento. **Remover** e **Atualizar** ficam em cada biblioteca instalada. |
| RF-6552 | As bibliotecas instaladas ficam numa pasta própria, na pasta de dados do computador. Elas valem para todos os fluxos deste computador e são carregadas **só pelo processo da caixa Python**: o programa nunca as importa. Uma biblioteca instalada não substitui as do pacote: pedir `pandas` de outra versão é recusado, com o motivo. |
| RF-6553 | O índice de onde se baixa é o **PyPI**, por padrão, ou o endereço do **índice interno da organização**, configurável. O acesso à internet acontece só ao Instalar, Atualizar ou procurar uma biblioteca nessa tela, nunca numa execução. O usuário e a senha do índice interno, quando houver, ficam no cofre. Também é possível instalar de um **arquivo `.whl`** escolhido no computador, sem internet. |
| RF-6554 | A tela de instalação diz com clareza: "Uma biblioteca baixada roda com as mesmas permissões que você. Instale só bibliotecas que você conhece". Ela mostra a página da biblioteca no índice, para conferir antes. |
| RF-6555 | Uma biblioteca que não tem versão para o Python do programa (biblioteca compilada sem versão para esta versão do Python ou para o Windows) é recusada antes de baixar tudo, com o motivo e a versão do Python do programa. |
| RF-6556 | A caixa Python registra as bibliotecas extras que o código usa (nome e versão), e elas vão no arquivo do fluxo. Abrir o fluxo num computador sem elas mostra, na caixa, "Precisa de: openpyxl 3.1.5", com o botão **Instalar**, que leva ao RF-6551 com o nome preenchido. A execução para na caixa com o mesmo aviso. Nada é instalado sem a confirmação da pessoa. |
| RF-6557 | A lista de bibliotecas extras faz parte do que se aprova (seção B): a janela de aprovação mostra as bibliotecas que o código pede. Mudar a lista pede nova aprovação, como mudar o código. |
| RF-6558 | A versão portátil guarda as bibliotecas instaladas na própria pasta, junto com os dados, como o resto da portátil. |

### G. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6561 | Testes: entradas e até 5 saídas; polars e pandas; erro com a linha; biblioteca que não está disponível; instalar de um `.whl` local e usar (sem internet nos testes); biblioteca que tentaria substituir o pandas, recusada; fluxo que precisa de biblioteca ausente; o modelo do cartão de ponto com um arquivo bagunçado de exemplo (marcações e linhas não entendidas); `ler_texto` em Latin-1 e com BOM; uma vez por arquivo numa pasta; aprovação (o código daqui aprovado, o que chegou bloqueado, uma mudança de um caractere bloqueia, revogar); agendamento bloqueado; segredos e variáveis de ambiente que não chegam ao processo; tempo e memória estourados; Parar. Prova por mutação na conferência do resumo SHA-256 e no bloqueio da execução. |
| RF-6562 | Testes dos modos de texto: largura fixa com cortes sugeridos e com leiaute colado; blocos; XML; uma linha por registro; os quatro no Input Folder e no modo grande volume. |
| RF-6563 | Conferência de tela nas duas marcas: o editor, os modelos, o teste com amostra, o selo **Aguardando aprovação**, a janela de aprovação com a diferença e os pontos de atenção, e a régua da largura fixa. |
| RF-6564 | O guia ganha as seções "Caixa Python" (com o esquema das entradas e saídas, os modelos e a aprovação explicada sem rodeios) e "Arquivos de texto fora do comum" (com a régua da largura fixa, os blocos e o XML). O `contexto-ia.md` é regerado com a caixa Python. |

## Fora do escopo

- Instalar bibliotecas a partir do fluxo ou da execução. Instalar é sempre pela janela Python… do menu Arquivo, com
  confirmação (seção F).
- Ambientes separados por fluxo, com versões diferentes da mesma biblioteca. Há um conjunto de bibliotecas por
  computador.
- Outras linguagens (R, JavaScript).
- Um sandbox que impeça o código aprovado de acessar arquivos ou a rede. O programa é honesto sobre esse limite
  (RF-6512).
- Gravar arquivos a partir da caixa Python como forma de saída. A saída é sempre tabela, e para gravar existe o Output
  Data.

## Critérios de aceite

1. Uma caixa Python com 2 entradas e 3 saídas, em polars, devolve as 3 tabelas nas portas certas, e as caixas de baixo
   veem as colunas.
2. Abrir um arquivo de fluxo recebido com caixa Python mostra **Aguardando aprovação**, e executar para na caixa. Depois
   de aprovar, executa. Trocar um caractere do código no arquivo volta a pedir aprovação.
3. O arquivo do fluxo e a pasta da equipe não contêm nenhuma aprovação (teste automatizado procura).
4. Um código com `while True: pass` termina no limite de tempo, com erro claro, e o programa continua respondendo.
5. Um TXT de largura fixa de folha de pagamento é lido no Input Data com os cortes sugeridos, sem código.
6. Um cartão de ponto desestruturado (cabeçalho por funcionário, marcações espalhadas em linhas de tamanhos diferentes,
   rodapé de página repetido) vira, com o modelo "Cartão de ponto", uma tabela de marcações (funcionário, dia, hora) e
   uma de linhas não entendidas. O texto bruto fica visível ao lado do código.
7. Uma biblioteca instalada de um `.whl` local fica disponível para a caixa. O fluxo que a usa, aberto num computador
   sem ela, mostra "Precisa de" com o botão Instalar e não instala nada sozinho.
