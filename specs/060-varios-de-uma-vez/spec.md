# Spec 060: vários arquivos e várias fontes de uma vez

Status: Em andamento · Versão 0.9.7 (substitui os arquivos da release) · Criada: 2026-12-04

## Contexto

Pedido do usuário em 2026-12-04, ainda na 0.9.7:

> 1) A aba Dados ou Design reconhecer quando se arrasta uma pasta com os arquivos compatíveis.
> 2) Ao ir para o método selecionar pasta em Dados, mostrar uma prévia dos arquivos compatíveis nela.
> 3) Em Design, no Input Data, permitir selecionar segurando Shift ou com o mouse mais de uma fonte, e quando mandar
> inserir no fluxo perguntar se quer colocar cada caixinha separadamente, fazer Union ou fazer Join.

Decisões do usuário (2026-12-04): o Join só aparece com exatamente duas fontes; com três ou mais, as opções são caixas
separadas ou Union. A janela "Selecionar pasta" do Windows continua (ela nunca mostra arquivos); a prévia fica na tela
do programa, como proposto.

Situação conferida em 2026-12-04:

- Soltar arquivos no canvas cria Input Data; soltar uma **pasta** não faz nada útil (o arquivo vazio da pasta chega como
  envio). A vista Dados não recebe nada arrastado.
- O programa de desktop (instalado e portátil, o mesmo executável) recebe o caminho completo de cada item solto na
  janela (`pywebviewFullPath`); o navegador não diz onde a pasta está.
- **Nova pasta de arquivos** começa com o padrão `*.xlsx`: numa pasta de CSVs, a prévia diz "nenhum arquivo casa" até
  a pessoa adivinhar o padrão. Não há visão do que existe na pasta.
- O painel Fontes do Designer adiciona uma fonte por vez. O Union tem duas entradas (`in1`, `in2`); o Join, `L` e `R`.
- Antes de executar, só arquivos e pastas de arquivos dão as colunas (prévia); consultas, APIs e PDFs não.

## Requisitos

### A. Soltar uma pasta

| ID | Requisito |
|---|---|
| RF-6001 | No programa de desktop (instalado ou portátil), soltar uma pasta na **vista Dados** abre **Nova pasta de arquivos** já com a pasta, o nome (o da pasta) e o padrão sugerido (RF-6012). |
| RF-6002 | Soltar uma pasta no **Designer** abre a mesma tela numa janela; ao cadastrar, a caixa Input Data nasce onde a pasta foi solta (no centro, se foi fora do canvas). Em **Um por arquivo**, nasce uma caixa por arquivo vinculado, numa etapa com o nome da pasta. |
| RF-6003 | Soltar várias pastas abre a tela para a primeira e avisa que as outras ficaram de fora ("uma pasta por vez"). Pasta com arquivos e pastas soltos juntos: os arquivos seguem como hoje; a pasta abre a tela. |
| RF-6004 | No navegador, soltar uma pasta não envia nada e explica: "Soltar uma pasta funciona no programa instalado ou portátil. Aqui, use Nova pasta de arquivos e cole o caminho." A pasta nunca vira um envio vazio. |
| RF-6005 | Uma pasta solta nunca é aberta como fluxo, mesmo com nome terminado na extensão do fluxo. |

### B. O que tem na pasta

| ID | Requisito |
|---|---|
| RF-6011 | Assim que a pasta é escolhida (botão Escolher…, caminho colado ou pasta solta), a tela mostra **Na pasta**: quantos arquivos compatíveis há, por tipo (CSV, Excel, Parquet, JSON…), e os grupos de nomes parecidos com o padrão de cada um (`vendas_filial_*.csv` · 4). Cada grupo e cada tipo vira o padrão com um clique; o que está em uso fica marcado. |
| RF-6012 | Se o padrão atual não casa com nenhum arquivo e a pasta tem arquivos compatíveis, o padrão passa a ser o do tipo que mais aparece (`*.csv`), com a nota "Padrão ajustado para *.csv, o tipo que mais aparece na pasta". Um padrão que a pessoa digitou e casa com algo nunca muda sozinho. |
| RF-6013 | Os arquivos que não entram aparecem apagados, com o motivo: tipo que o programa não lê (`.docx`), arquivo temporário do Excel (`~$`). As subpastas aparecem contadas ("2 subpastas: não entram"). |
| RF-6014 | Pasta vazia, sem arquivos compatíveis, inexistente ou caminho incompleto: a mensagem diz o que fazer. A leitura da pasta só lista nomes, tamanhos e datas (nada é aberto, copiado ou alterado) e para em 2.000 itens, avisando. |

### C. Várias fontes de uma vez no Designer

| ID | Requisito |
|---|---|
| RF-6021 | No painel Fontes do Designer, **Ctrl+clique** marca e desmarca uma fonte, **Shift+clique** marca do último marcado até ela, e a **caixa de seleção** de cada linha marca com o mouse. Clique simples continua abrindo em Dados. Esc desmarca tudo. |
| RF-6022 | Com fontes marcadas, aparece a barra "**N fontes marcadas** · Inserir no fluxo · Desmarcar". Arrastar uma fonte marcada para o canvas leva todas as marcadas. Só entram fontes que viram caixa sozinhas (o API Loop, que precisa de entrada, não pode ser marcado). |
| RF-6023 | Inserir duas ou mais fontes pergunta **Como colocar no fluxo?**, com o desenho de cada forma: **Caixas separadas** (uma caixa por fonte, numa etapa), **Union** (empilha numa tabela só) e, só com **exatamente duas**, **Join** (cruza pela chave). |
| RF-6024 | **Union:** as fontes ligadas a Unions em corrente (o Union tem duas entradas), alinhando pelo nome, numa etapa "Empilhar N fontes". Quando as colunas são conhecidas (arquivos e pastas), a tela mostra as colunas de todas, com as que faltam em alguma em destaque, antes de criar. |
| RF-6025 | **Join:** as duas fontes nas entradas L e R. Quando as colunas são conhecidas, a tela sugere a chave pelas colunas com o mesmo nome (a primeira que parece identificador: `id`, `codigo`, `cpf`, `cnpj`…), com a escolha entre as comuns; sem coluna em comum ou sem colunas conhecidas, o Join nasce sem chave, selecionado, para escolher na caixa, e a tela diz isso. |
| RF-6026 | Tudo o que é criado entra num passo só do desfazer (Ctrl+Z desfaz a inserção inteira). Aba do Excel marcada vira a caixa da aba. |

### D. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6031 | Testes reais: leitura da pasta (grupos, tipos, motivos, limites, caminhos ruins), a pasta solta nunca aberta como fluxo, e no navegador a seleção, a pergunta e o que cada forma cria (caixas, fios, etapa, desfazer). Prova por mutação nos pontos principais. |
| RF-6032 | Conferência de tela nas duas marcas (soltar uma pasta simulado pelo caminho do desktop, Na pasta, seleção e as três formas). Arrastar uma pasta de verdade do Explorer é conferido pelo usuário no programa instalado e na portátil. |
| RF-6033 | Guia: "Soltar uma pasta" e "Na pasta" no capítulo de Arquivos e pastas; "Várias fontes de uma vez" em Montando o fluxo, com prints nas duas marcas. |

## Fora do escopo

- Ler subpastas.
- Join com três ou mais fontes (decisão do usuário).
- Mudar o Union para mais de duas entradas.
