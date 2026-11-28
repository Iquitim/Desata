# Spec 056: abas do Excel como tabelas (vista Dados, Input Data e várias abas de uma vez)

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

## Contexto

Pedido do usuário ao planejar a 0.9.7:

> Hoje é complexo quando preciso colocar várias planilhas dentro do mesmo Excel, porque a fonte na aba de dados é
> única, aí só consigo trocar em configurações da própria caixa em Design. Conseguimos melhorar isso? Até para
> refletir as tabelas que quero na aba de dados se for mais de uma?

> Se eu só subir um arquivo ele vai perguntar quantas planilhas ou qual eu quero levar? E na hora de colocar no Input
> Data ele vai discriminar?

Situação conferida no código:

- Na vista Dados, um Excel é **uma fonte só** (`DatasetInfo`: nome, formato, tamanho). As abas aparecem apenas
  como guias na prévia do arquivo (`datasets.js`, `sheet-tabs`).
- A aba que o fluxo lê fica em cada **Input Data** (`ReadOptions.sheet`), escolhida no painel Configurar do
  Designer. Arrastar o arquivo para o canvas cria a caixa lendo a primeira aba; para ler três abas, a pessoa cria
  três caixas e troca a aba em cada uma.
- A caixa mostra só o nome do arquivo (`_source_annotation`): duas caixas do mesmo Excel parecem iguais.
- Aba renomeada ou apagada no arquivo vira erro de leitura genérico.
- **Gravar** várias planilhas no mesmo Excel já existe (Output Data, uma planilha por tabela ligada, spec 021); esta
  spec trata da **leitura**.

## Princípios

- **A aba é uma tabela de verdade:** aparece na vista Dados, no painel de fontes do Designer, no seletor de fonte e
  no subtítulo da caixa, sempre como `arquivo › aba`.
- **Perguntar só quando há o que escolher:** arquivo de uma aba entra como hoje, sem nenhuma pergunta.
- **Nada some sem aviso:** aba deixada de fora continua no arquivo e volta com um clique; aba que sumiu do arquivo é
  dita pelo nome, com as que existem.
- **Identidade visual impecável:** esquema **Como funciona**, prévia antes de criar, dois temas, duas marcas, print
  no guia.

## Histórias de usuário

- Como analista, ao subir um Excel com várias abas, quero escolher quais delas viram tabelas na vista Dados.
- Como quem monta o fluxo, quero arrastar a aba `Fev` direto para o canvas, e ver na caixa que ela lê `Fev`.
- Como quem tem uma aba por mês com as mesmas colunas, quero juntar todas numa tabela só, sabendo de que aba veio
  cada linha.
- Como quem recebe uma planilha nova, quero ser avisado se a aba que o fluxo lia mudou de nome.

## Requisitos

### A. Escolher as abas ao subir ou vincular

| ID | Requisito |
|----|-----------|
| RF-5601 | **Uma aba:** o arquivo entra como hoje, sem pergunta. |
| RF-5602 | **Várias abas:** logo depois de enviar (ou vincular) um Excel com mais de uma aba, abre **Este arquivo tem N abas. Quais você quer usar?** Cada aba numa linha com caixa de marcar, o nome, linhas e colunas e uma prévia das primeiras linhas ao passar o mouse (ou com o foco do teclado). Todas vêm marcadas; aba **vazia** vem desmarcada e marcada como "vazia"; aba **oculta** no Excel aparece por último, desmarcada, com "oculta no Excel". Botões: **Marcar todas**, **Desmarcar todas**, **Usar as marcadas** (desabilitado sem nenhuma, com o motivo). |
| RF-5603 | Fechar a janela sem escolher (Esc, ×, clicar fora) mantém **todas** as abas não vazias, e o cartão do arquivo mostra "N abas" com **Escolher abas…**. |
| RF-5604 | Vários arquivos enviados de uma vez: uma janela por arquivo com várias abas, em sequência, com "arquivo 2 de 3" no título. |
| RF-5605 | A escolha fica guardada neste computador, por fonte, na pasta de dados (`datasets_abas.json`), com nomes fixos e saneados. Nunca vai no arquivo do fluxo. |
| RF-5606 | **Escolher abas…** no cartão do arquivo, na vista Dados, abre a mesma janela a qualquer momento, com as abas usadas em fluxos marcadas e travadas ("usada em 2 fluxos"), para nada quebrar sem aviso. |

### B. As abas na vista Dados e no painel de fontes

| ID | Requisito |
|----|-----------|
| RF-5611 | Um Excel com mais de uma aba escolhida aparece como a fonte do arquivo com as abas **embaixo dele**, recuadas, cada uma com ícone de tabela, nome, linhas e colunas. Com uma aba só escolhida, a fonte mostra `arquivo › aba` numa linha. |
| RF-5612 | Clicar numa aba abre o detalhe dela: prévia, colunas com tipo, perfil e **onde é usada** (só as caixas que leem aquela aba). O detalhe do arquivo mostra o resumo de todas as abas. |
| RF-5613 | O painel **Fontes** do Designer mostra as mesmas abas, com o mesmo recuo; cada aba tem **+** (adicionar ao fluxo) e é arrastável. A busca encontra pelo nome da aba. |
| RF-5614 | Abas deixadas de fora não aparecem nas listas; o cartão do arquivo diz "3 de 5 abas" e **Escolher abas…** as traz de volta. |

### C. Do arquivo ao Input Data

| ID | Requisito |
|----|-----------|
| RF-5621 | **Arrastar uma aba** para o canvas (ou clicar no **+** dela) cria o Input Data já lendo aquela aba, com o rótulo `aba` (ou `arquivo · aba` quando o nome da aba é genérico, como `Planilha1`). |
| RF-5622 | **Arrastar o arquivo** com várias abas escolhidas abre **Como trazer as abas de vendas.xlsx?**, com as abas marcadas e três opções desenhadas: **Uma caixa por aba** (lado a lado, numa etapa com o nome do arquivo), **Empilhar numa tabela só** (uma caixa) e **Só uma aba** (escolhida na lista). Prévia do resultado ao lado, com as colunas e a contagem de linhas. |
| RF-5623 | **Subtítulo da caixa** com a aba: "vendas.xlsx · aba Fev". O seletor de fonte do Configurar lista cada aba como item (`vendas.xlsx › Fev`); a escolha de aba mostra primeiro as escolhidas e, separadas, as deixadas de fora. |
| RF-5624 | **Trocar a aba** pelo botão direito na caixa: submenu com as abas do arquivo, a atual marcada. É uma mudança do fluxo, com Ctrl+Z. |

### D. Empilhar abas

| ID | Requisito |
|----|-----------|
| RF-5631 | O Input Data ganha **Abas empilhadas** (Excel): uma lista de abas lidas e juntadas numa tabela só, na ordem da lista, com a coluna `aba` (nome configurável, padrão `aba`) dizendo de onde veio cada linha. Vazia = uma aba só, como hoje. |
| RF-5632 | Colunas são casadas **pelo nome**. Coluna que falta numa aba fica vazia nas linhas dela; tipos diferentes na mesma coluna viram o tipo que comporta os dois (inteiro com decimal vira decimal; número com texto vira texto), como no Union. A caixa avisa, nas notas da execução, o que diferia ("Mar não tem a coluna desconto; valor era número em Jan e texto em Fev"). |
| RF-5633 | A janela de RF-5622 confere as colunas antes de criar e mostra as diferenças em destaque; empilhar continua possível, com o aviso. |
| RF-5634 | A leitura de cada aba usa as mesmas opções da caixa (linha de cabeçalho, colunas a pular, tipos). O resultado é o mesmo da caixa Union em modo "por nome" sobre caixas de uma aba cada (teste de equivalência). |

### E. Aba que mudou no arquivo

| ID | Requisito |
|----|-----------|
| RF-5641 | Se a aba lida não existe mais, a caixa falha com "A aba Fev não existe mais em vendas.xlsx. Abas do arquivo: Jan, Mar, Abr." e o Configurar destaca a escolha de aba com as que existem. Nas abas empilhadas, o erro lista todas as que sumiram. |
| RF-5642 | Na vista Dados, a aba escolhida que sumiu do arquivo aparece riscada, com "não está mais no arquivo" e os fluxos que a usam. |

### F. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5651 | Guia: seção "Excel com várias abas" no capítulo de Dados (escolher, arrastar, empilhar), com o esquema e prints nos dois temas e nas duas marcas. Manual da caixa Input Data com **Abas empilhadas**. Contexto para IA atualizado. |

## Critérios de aceite

- CA-01: subir um Excel de 4 abas (uma vazia) abre a janela com 3 marcadas; escolher 2 deixa só essas 2 embaixo do
  arquivo na vista Dados e no painel Fontes.
- CA-02: subir um CSV ou um Excel de uma aba não pergunta nada.
- CA-03: arrastar a aba `Fev` cria um Input Data com `sheet = Fev` e subtítulo "aba Fev".
- CA-04: arrastar o arquivo e escolher **Uma caixa por aba** cria uma caixa por aba numa etapa com o nome do arquivo;
  **Empilhar** cria uma caixa com a coluna `aba` e o total de linhas igual à soma das abas.
- CA-05: empilhar abas com colunas diferentes casa pelo nome, completa com vazio e avisa o que diferia; o resultado é
  igual ao Union por nome.
- CA-06: renomear a aba no arquivo faz a caixa falhar com o nome da aba e as abas existentes.
- CA-07: tudo conferido com prints nos dois temas e nas duas marcas.
