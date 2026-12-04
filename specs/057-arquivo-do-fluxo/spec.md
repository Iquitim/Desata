# Spec 057: arquivo do fluxo com a marca (extensão, ícone, dois cliques) e acabamentos da leitura

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

## Contexto

Pedidos do usuário ao conferir a 0.9.7:

> O arquivo salvo do fluxo deveria ter o logo do programa para facilitar e, ao dar dois cliques, ele deveria abrir
> com o programa. — Pode ser as duas extensões diferentes, e a extensão deveria fazer parte da marca
> (modularizável), bem como o ícone do arquivo.

> Deveria sumir essa numeração/código estranho do fluxo ao colocar a caixa ("Input Data · n_7l8f50").

> As abas ainda vão aparecer também conforme o primeiro print? Dessa forma é muito bonito. (A prévia de Opções de
> leitura, com as abas em guias.) — e, na mesma prévia, a primeira linha da planilha era um título ("Lista de jogos
> PC"), e as colunas viraram `__UNNAMED__1`, `__UNNAMED__2`…: pode incluir a percepção automática.

Situação conferida no código:

- O arquivo do fluxo termina em `.prodata.json` (`services/workflows.py`, `SUFFIX`). O Windows escolhe o programa
  pela última parte do nome: associar `.json` tomaria todos os arquivos JSON do computador. O instalador
  (`packaging/installer.iss`) não registra nenhum tipo de arquivo, e o programa de desktop não abre um arquivo
  recebido na linha de comando.
- Abrir o programa de novo com ele aberto cria outra janela, noutra porta (`choose_port`), sem as preferências.
- A marca (spec 036) é uma pasta `marcas/<id>/` com `marca.toml` e os arquivos visuais; o ícone do programa sai de
  `icone.png` (`packaging/make_icon.py`). A marca não diz nada sobre o arquivo do fluxo.
- O cabeçalho do Configurar mostra `Input Data · n_7l8f50`: o identificador interno da caixa.
- A prévia com as abas em guias (`openPreview`) continua existindo, mas, desde a 056, não abre mais sozinha depois de
  subir um Excel com várias abas (abre a janela **Quais abas usar**).
- A leitura não percebe linhas de título acima da tabela: a pessoa precisa achar **Pular linhas iniciais**.

## Princípios

- **O arquivo é da marca:** extensão, nome do tipo e ícone vêm da pasta da marca, como o logo e as cores.
- **Nada se perde:** todo arquivo antigo (`.prodata.json`) e da outra marca continua abrindo, para sempre.
- **Abrir de fora é abrir com cuidado:** fluxo aberto com dois cliques passa pela abertura protegida (spec 046).
- **Sugerir, não mudar sozinho:** a percepção do título oferece; quem aplica é a pessoa.

## Requisitos

### A. A extensão e o ícone na marca

| ID | Requisito |
|----|-----------|
| RF-5701 | O `marca.toml` ganha `[arquivo]` com `extensao` (3 a 12 letras minúsculas e números, começando por letra; sem as reservadas: json, csv, txt, xlsx, xls, xml, exe, zip, pdf, png e afins), `descricao` ("Fluxo do PRO.DATA") e o ícone do arquivo em `icone-arquivo.png` (opcional: sem ele, o build desenha o ícone do arquivo a partir do `icone.png`, numa folha com a dobra no canto, nas cores da marca). |
| RF-5702 | **Desata:** `.desata`; **PRO.DATA:** `.prodata`; **neutra:** `.fluxo`. Marca sem `[arquivo]` usa o nome curto em minúsculas, validado; extensão inválida para o build com a regra dita em português (`BrandError`). |
| RF-5703 | **Abrir:** o programa abre a extensão da própria marca, a de qualquer outra marca do pacote e o `.prodata.json` antigo. Os diálogos de abrir mostram todas ("Fluxos (*.desata, *.prodata, *.prodata.json)"). |
| RF-5704 | **Salvar** e **Salvar como** gravam com a extensão da marca ativa. Um fluxo aberto de um `.prodata.json` antigo continua gravando no mesmo arquivo; **Salvar como** sugere a extensão nova. O conteúdo do arquivo é o mesmo JSON de sempre (só muda o nome). |
| RF-5705 | **Constituição IV:** a regra dos destinos escolhidos pela pessoa passa a dizer "arquivos de fluxo com a extensão da marca ou `.prodata.json`", num commit separado, antes do código. |

### B. Dois cliques no arquivo

| ID | Requisito |
|----|-----------|
| RF-5711 | O instalador registra a extensão da marca para o usuário (sem pedir administrador), com a descrição e o ícone do arquivo, e o comando **Abrir** apontando para o programa; **Desinstalar** remove o registro. O Windows passa a mostrar o arquivo com o ícone da marca. |
| RF-5712 | **Programa fechado:** dois cliques abrem o programa já com o fluxo numa aba, em vez das abas da sessão anterior em primeiro plano (elas continuam abertas atrás). |
| RF-5713 | **Programa aberto:** dois cliques abrem o fluxo numa **aba nova da janela que já está aberta**, que vem para a frente; não abre um segundo programa. Fluxo que já está aberto numa aba só ativa a aba. |
| RF-5714 | O segundo processo entrega o caminho ao primeiro por um pedido local autenticado: um segredo aleatório gravado na pasta de dados pela janela aberta, conferido a cada pedido (uma página da internet aberta no navegador não consegue mandar o programa abrir arquivos). |
| RF-5715 | O fluxo aberto assim passa pela **abertura protegida** (spec 046) quando é de fora, como qualquer arquivo aberto pelo menu; arquivo que não é um fluxo válido aparece com a mensagem de erro de sempre, numa aba nenhuma. |
| RF-5716 | Arrastar um arquivo de fluxo do Windows Explorer para a janela também abre numa aba nova. |

### B2. Versão portátil (decisão do usuário em 2026-11-28: "a portátil vai ser uma das mais usadas")

Sem instalador, ninguém registra a extensão. A portátil se registra sozinha, de um jeito simples e seguro:

| ID | Requisito |
|----|-----------|
| RF-5717 | **A portátil se registra a cada abertura:** grava a extensão da marca para o usuário (sem administrador), com a descrição, o ícone do arquivo (`arquivo.ico` da pasta dela) e o comando Abrir apontando para o executável dela. Na primeira vez, um aviso uma vez só: "Os arquivos .prodata agora abrem com esta cópia". O programa avisa o Windows da mudança (`SHChangeNotify`), e os ícones dos arquivos (inclusive os salvos antes) mudam na hora. |
| RF-5718 | **Pasta movida, pendrive em outra letra:** a próxima abertura atualiza o endereço sozinha. Enquanto isso, os arquivos aparecem com o ícone genérico e dois cliques perguntam com qual programa abrir; nada quebra. |
| RF-5719 | **Quem manda:** a versão **instalada** tem prioridade: a portátil não toma o registro enquanto o executável da instalada existir. Entre cópias portáteis, vale a última aberta. Instalada removida: a portátil assume na próxima abertura. |
| RF-5720 | **A portátil sabe que é portátil:** não há desinstalador (`unins*.exe`) ao lado do executável. **Arquivo → Desfazer a associação** apaga o registro (para quem quer limpar; ninguém precisa usar). Fora do Windows, nada disso roda. |

### C. Sem o identificador interno na tela

| ID | Requisito |
|----|-----------|
| RF-5721 | O cabeçalho do Configurar mostra só o nome da ferramenta ("Input Data"), sem o identificador da caixa. |
| RF-5722 | O identificador fica no menu da caixa, em **Copiar o identificador** (para suporte e para quem escreve fórmulas que citam caixas), e na dica do nome no Configurar. Nenhum outro lugar da tela mostra identificadores internos (conferido por teste de tela: nenhum texto visível casa com `n_[a-z0-9]{6}`). |

### D. Prévia com as abas e percepção do título

| ID | Requisito |
|----|-----------|
| RF-5731 | Depois de **Quais abas usar** (spec 056), quando um arquivo só foi enviado, a prévia de **Opções de leitura** abre sozinha na primeira aba escolhida, com as guias das abas, como antes da 056. As guias das abas deixadas de fora aparecem esmaecidas, com a dica "deixada de fora em Dados". |
| RF-5732 | **Percepção do título** (CSV e Excel): quando as primeiras linhas parecem título ou observação acima da tabela (a linha tem até 2 células preenchidas numa tabela com 4 colunas ou mais, e a linha seguinte preenche pelo menos 60% das colunas com texto, como um cabeçalho), a prévia mostra uma faixa: "A linha 1 parece um título (Lista de jogos PC). A tabela começa na linha 2 · **Usar**". **Usar** muda **Pular linhas iniciais** e a prévia se refaz na hora. |
| RF-5733 | A mesma faixa aparece no Configurar do Input Data e no detalhe da fonte na vista Dados, quando a leitura atual tem colunas `__UNNAMED__` e a percepção acha o cabeçalho. Nada muda sozinho: só com **Usar**; **Dispensar** esconde a faixa para aquela fonte. |
| RF-5734 | A percepção vale por aba: cada aba do Excel tem a sua sugestão. |

### E. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5741 | Guia: o arquivo do fluxo com o ícone e os dois cliques, e a faixa do título na prévia, com prints nas duas marcas e nos dois temas. `docs/distribuicao.md` e o LEIA-ME das marcas com o `[arquivo]`. |

### F. Salvar e abrir como JSON (pedido do usuário em 2026-12-04)

Quem quer o fluxo como `.json` (para um assistente de IA, um editor de texto, outra ferramenta ou o controle de versão)
escolhe o tipo no próprio Salvar como. O conteúdo é o mesmo do arquivo da marca: só muda a extensão.

| ID | Requisito |
|----|-----------|
| RF-5751 | **Salvar como…** oferece dois tipos no diálogo do Windows: **Fluxo do {produto} (*{extensão})**, o padrão, e **JSON (*.json)**. Com JSON, o arquivo é gravado como `nome.json`, com o mesmo conteúdo; daí em diante, Ctrl+S salva nele, como em qualquer arquivo aberto. Digitar um nome terminado em `.json` vale o mesmo. Sem o diálogo do Windows (navegador), o campo do caminho aceita `.json` e diz isso na dica. |
| RF-5752 | **Abrir arquivo…** abre `.json`: o filtro dos fluxos inclui `*.json`. Arrastar um `.json` do Explorer para a janela, a linha de comando e o agendamento por arquivo também aceitam. Um `.json` que não é um fluxo mostra "Este arquivo .json não é um fluxo do {produto}", numa aba nenhuma. |
| RF-5753 | O `.json` aberto de fora passa pela **abertura protegida** (spec 046), como o arquivo da marca. O Windows **não** associa o `.json` ao programa (ele pertence a outros programas): dois cliques num `.json` continuam com o programa de sempre. |
| RF-5754 | A biblioteca e o espaço da equipe não mudam (`<id>.prodata.json`); a cópia portátil com a amostra (**Levar o fluxo com a amostra**) também oferece os dois tipos. |
| RF-5755 | Guia: o Salvar como com o tipo JSON, e a pergunta "Posso pedir ajuda a uma IA sobre um fluxo?" com o arquivo da marca ou o `.json`. O `contexto-ia.md` diz a extensão da marca e o `.json`. |

## Critérios de aceite

- CA-01: a marca PRO.DATA grava `Vendas.prodata`; a Desata grava `Vendas.desata`; as duas abrem os dois e o
  `.prodata.json` antigo.
- CA-02: depois de instalar, o arquivo aparece no Explorer com o ícone da marca; dois cliques com o programa fechado
  abrem o fluxo; com o programa aberto, abrem numa aba nova da mesma janela.
- CA-03: um pedido de abrir sem o segredo é recusado.
- CA-03b: a portátil aberta pela primeira vez registra a extensão e avisa uma vez; movida para outra pasta, a abertura
  seguinte atualiza o endereço; com a instalada presente, não toma o registro.
- CA-04: o Configurar não mostra `n_…`; **Copiar o identificador** copia.
- CA-05: um Excel com "Lista de jogos PC" na linha 1 mostra a faixa; **Usar** deixa as colunas Número, Jogo, Status…
- CA-06: marca com extensão inválida (`json`) para o build com a mensagem.
- CA-07: Salvar como com o tipo JSON grava `Vendas.json`; Ctrl+S grava nele; **Abrir arquivo…** e arrastar abrem o
  `Vendas.json` (de fora, com a abertura protegida); um `.json` qualquer, que não é fluxo, mostra a mensagem.
