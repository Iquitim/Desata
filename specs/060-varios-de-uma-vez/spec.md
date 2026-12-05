# Spec 060: vários arquivos, várias fontes e várias entradas de uma vez

Status: Em andamento · Versão 0.9.7 (substitui os arquivos da release) · Criada: 2026-12-04

## Contexto

Pedido do usuário em 2026-12-04, ainda na 0.9.7:

> 1) A aba Dados ou Design reconhecer quando se arrasta uma pasta com os arquivos compatíveis.
> 2) Ao ir para o método selecionar pasta em Dados, mostrar uma prévia dos arquivos compatíveis nela.
> 3) Em Design, no Input Data, permitir selecionar segurando Shift ou com o mouse mais de uma fonte, e quando mandar
> inserir no fluxo perguntar se quer colocar cada caixinha separadamente, fazer Union ou fazer Join.

E, na mesma conversa:

> Vamos modificar o Union para aceitar várias entradas. Ele não precisa criar um ponto de entrada visual para cada
> entrada como no Output Data: todas as linhas podem ligar no mesmo ponto. […] Criar uma caixinha nova, a de Multiple
> Join, que permite fazer join de várias tabelas, mas com cuidados também. […] Se selecionar apenas duas, vai o Join
> normal; se selecionar mais de duas, vai o Multiple Join. E o Multiple Join deve ser didático como as demais
> caixinhas. A entrada do Multiple Join deve ser esse mesmo esquema visual que quero para o Union.

Decisões do usuário (2026-12-04): a janela "Selecionar pasta" do Windows continua (ela nunca mostra arquivos); a prévia
fica na tela do programa. Com duas fontes marcadas, o Join; com três ou mais, o Multiple Join.

Situação conferida em 2026-12-04:

- Soltar arquivos no canvas cria Input Data; soltar uma **pasta** não faz nada útil (a pasta chega como um envio vazio).
  A vista Dados não recebe nada arrastado.
- O programa de desktop (instalado e portátil, o mesmo executável) recebe o caminho completo de cada item solto na
  janela (`pywebviewFullPath`); o navegador não diz onde a pasta está.
- **Nova pasta de arquivos** começa com o padrão `*.xlsx`: numa pasta de CSVs, a prévia diz "nenhum arquivo casa" até
  a pessoa adivinhar o padrão. Não há visão do que existe na pasta.
- O painel Fontes do Designer adiciona uma fonte por vez.
- O **Union** tem duas entradas (`in1`, `in2`): três tabelas pedem dois Unions em corrente. O **Join** junta duas
  (`L`, `R`); três tabelas pedem dois Joins, e o aviso de chave repetida (spec 033) olha um par por vez.
- O executor já aceita várias entradas numa caixa, uma por fio (o Output Data em Excel tem as planilhas 1, 2, 3…, cada
  uma com o seu ponto, que aparece quando a anterior é ligada, spec 021).
- Antes de executar, só arquivos e pastas de arquivos dão as colunas (prévia); consultas, APIs e PDFs não.

## Requisitos

### A. Soltar uma pasta

| ID | Requisito |
|---|---|
| RF-6001 | No programa de desktop (instalado ou portátil), soltar uma pasta na **vista Dados** abre **Nova pasta de arquivos** já com a pasta, o nome (o da pasta) e o padrão sugerido (RF-6012). |
| RF-6002 | Soltar uma pasta no **Designer** abre a mesma tela numa janela; ao cadastrar, a caixa Input Data nasce onde a pasta foi solta (no centro, se foi fora do canvas). Em **Um por arquivo**, nasce uma caixa por arquivo vinculado, numa etapa com o nome da pasta. |
| RF-6003 | Soltar várias pastas abre a tela para a primeira e avisa que as outras ficaram de fora ("uma pasta por vez"). Arquivos e pastas soltos juntos: os arquivos seguem como hoje; a pasta abre a tela. |
| RF-6004 | No navegador, soltar uma pasta não envia nada e explica: "Soltar uma pasta funciona no programa instalado ou portátil. Aqui, use Dados → Adicionar → Pasta de arquivos e cole o caminho." A pasta nunca vira um envio vazio. |
| RF-6005 | Uma pasta solta nunca é aberta como fluxo, mesmo com o nome terminado na extensão do fluxo. |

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
| RF-6023 | Inserir duas ou mais fontes pergunta **Como colocar no fluxo?**, com o desenho de cada forma: **Caixas separadas** (uma caixa por fonte, numa etapa), **Union** (empilha numa tabela só) e **Join** (cruza pela chave). Com duas fontes, o Join é o Join de sempre; com três ou mais, é o **Multiple Join** (parte E), e a tela diz isso. |
| RF-6024 | **Union:** uma caixa Union só, com todas as fontes ligadas no mesmo ponto, na ordem da seleção (parte D). Quando as colunas são conhecidas (arquivos e pastas), a tela mostra as colunas de todas, com as que faltam em alguma em destaque, antes de criar. |
| RF-6025 | **Join:** quando as colunas são conhecidas, a tela sugere a chave pela coluna com o mesmo nome em todas as fontes (a primeira que parece identificador: `id`, `codigo`, `cpf`, `cnpj`…), com a escolha entre as comuns e a escolha de qual fonte é a base (L no Join, #1 no Multiple Join). Sem coluna comum a todas, ou sem colunas conhecidas, a caixa nasce sem chave, selecionada, para escolher nela, e a tela diz isso. |
| RF-6026 | Tudo o que é criado entra num passo só do desfazer (Ctrl+Z desfaz a inserção inteira). Aba do Excel marcada vira a caixa da aba. |
| RF-6027 | **Na janela Escolher a fonte do Input Data** (revisão de 2026-12-05, pedido do usuário): a mesma seleção do painel. **Ctrl+clique** marca e desmarca, **Shift+clique** marca do último marcado até ela, e a **caixa de seleção** de cada fonte (na lista e nos ícones) marca com o mouse. **Segurar e arrastar** o mouse desenha um retângulo, como no Explorer do Windows, e marca as fontes que ele toca (com Ctrl, soma às já marcadas; perto da borda, a lista rola sozinha); um clique sem arrastar continua sendo clique. Fonte bloqueada (API que pede valor por linha, leitor em rascunho, fonte com erro) não pode ser marcada. Com duas ou mais marcadas, o rodapé mostra "**N fontes marcadas** · Desmarcar" e o botão vira **Escolher N fontes**, que abre a mesma pergunta **Como colocar no fluxo?** (RF-6023..6025). A caixa de onde a janela foi aberta fica com a #1 (com o nome acompanhando a fonte, como na troca de uma só) e as demais nascem embaixo dela. No Union e no Join, os fios que saíam da caixa passam a sair da caixa que junta, e a tela diz isso antes de criar. Em caixas separadas, a etapa só é criada se a caixa não estiver dentro de outra. Clique simples e Enter seguem escolhendo uma fonte só. A janela "No lugar de…" do fluxo portátil continua com uma por vez. Tudo num passo só do desfazer. |

### D. Union com várias entradas no mesmo ponto

| ID | Requisito |
|---|---|
| RF-6041 | O Union tem **um ponto de entrada** que aceita vários fios (até 32). Cada fio ligado nele ganha o número da ordem, à mostra junto do ponto e no fio (#1, #2, #3…), como no Alteryx. Ligar mais um fio nunca substitui um já ligado; ligar a mesma saída duas vezes no mesmo Union é recusado com o motivo. |
| RF-6042 | A ordem das entradas é a ordem das linhas empilhadas e a da coluna de origem, que grava 1, 2, 3… (ou o nome da caixa de origem, se a pessoa escolher). No painel da caixa, **Entradas** lista os fios na ordem, com o nome e as linhas de cada um, e permite reordenar (arrastar ou ↑ ↓) e desligar. Desligar um fio renumera os seguintes, sem buraco. |
| RF-6043 | **Pelo nome:** as colunas de todas as entradas, na ordem em que aparecem; a que falta numa entrada fica vazia. **Pela posição:** todas precisam ter o mesmo número de colunas, e o erro diz qual entrada difere e por quanto. Tipos diferentes na mesma coluna: o mesmo tratamento de hoje, com a entrada nomeada no aviso. |
| RF-6044 | A explicação do Union (painel didático) mostra as N entradas empilhadas, com as linhas de cada uma em cor própria, e a tabela de colunas por entrada (✓ ou vazio). Fluxos antigos com `in1` e `in2` abrem iguais, viram #1 e #2 e dão o mesmo resultado. |
| RF-6045 | O Union múltiplo roda nos mesmos modos de hoje: memória, grande volume (spec 053) e dentro da consulta no banco. |

### E. Multiple Join

| ID | Requisito |
|---|---|
| RF-6051 | Caixa nova **Multiple Join** (categoria Juntar, ao lado do Join): junta 2 a 10 tabelas pela mesma chave, com a entrada no mesmo esquema do Union (um ponto, fios numerados, a lista **Entradas** para reordenar). A **#1 é a base**: a ordem decide os prefixos e, no modo "tudo da base", quais linhas ficam. |
| RF-6052 | **Chave:** uma ou mais colunas por entrada, numa grade com uma linha por parte da chave e uma coluna por entrada. Ao ligar, a grade se preenche com as colunas de mesmo nome presentes em todas as entradas (a primeira que parece identificador); cada célula pode ser trocada. Tipos que não combinam (texto num lado, número no outro) param a caixa com a entrada e a coluna nomeadas e a sugestão de conversão. |
| RF-6053 | **O que fica:** "Só as chaves que estão em todas" (como joins internos em corrente), "Tudo da base (#1)" (como joins à esquerda a partir da #1) ou "Tudo de todas" (como um full outer). A chave aparece uma vez só no resultado (preenchida pela primeira entrada que tem o valor). |
| RF-6054 | **Colunas repetidas:** coluna com o mesmo nome em mais de uma entrada ganha o prefixo da entrada (por padrão o nome curto da caixa de origem; editável por entrada em Avançado), e o painel mostra a lista do que foi renomeado antes de executar, quando as colunas são conhecidas. Um Select embutido (como no Join) permite manter, renomear e ordenar as colunas do resultado. |
| RF-6055 | **Cuidados:** chave repetida numa entrada que não é a base multiplica as linhas; a caixa avisa, por entrada, quantos valores repetem e quantas linhas viraram quantas, com a sugestão de Unique ou Summarize antes (como o Join, spec 033), e "Repetição da chave é esperada" em Avançado cala o aviso. Chave vazia (nula) nunca casa e é contada no aviso. Entrada sem nenhuma chave em comum com as outras gera aviso com o nome da entrada. |
| RF-6056 | **Didático:** a explicação mostra as tabelas lado a lado ligadas pela chave, uma barra por entrada com "casaram X de Y linhas" e as que ficaram de fora, uma amostra das linhas do resultado com a cor de cada entrada nas colunas, e uma frase com o que o modo escolhido faz. Antes de executar, um exemplo com dados fictícios; depois, os dados reais. Tem página no manual, entrada na busca de caixas (palavras: juntar, cruzar, várias tabelas, join múltiplo) e ícone próprio. |
| RF-6057 | O Multiple Join roda em memória, em grande volume (spec 053) e dentro da consulta no banco. O resultado é o mesmo de Joins em corrente com as mesmas chaves e o mesmo modo, e os testes provam isso. |
| RF-6058 | Na aba SQL, o Union e o Multiple Join geram código que roda também no Fabric (T-SQL e Spark SQL): o Union empilha pelo nome com as colunas escritas (a que falta vira `NULL`), sem o `UNION ALL BY NAME` que só o DuckDB entende, e o Multiple Join liga as tabelas com `ON` (no "tudo de todas", a chave é a primeira preenchida, com `COALESCE`), sem `USING`, que o T-SQL não tem. A mesma regra vale para a saída U do Join e para o laço. O mapa Fluxo completo desenha os fios que chegam no mesmo ponto iguais aos do canvas, e o verso das caixas não acusa multiplicação no Union, que só empilha (revisão de 2026-12-05). |
| RF-6059 | **Quantas linhas vão sair, antes de executar.** O Multiple Join calcula as linhas do resultado pela repetição da chave (as linhas de cada valor da chave em cada entrada, juntadas na ordem #1, #2… no modo escolhido; quem não casa conta 1 no "tudo da base" e no "tudo de todas"; chave vazia nunca casa). A mesma conta serve: (a) para abrir espaço na memória antes de a caixa executar, como o Join já faz (spec 053, RF-5321), com a largura das tabelas; (b) no painel da caixa, antes de executar e com as entradas já executadas: "Vai sair: ~N linhas", e, quando uma entrada repete a chave e o resultado passa de 2× a maior entrada, o aviso em destaque com a entrada que multiplica ("A #3 repete a chave: de 1,2 mil para 14 mil linhas") e Ver os dados dela. Sem as entradas executadas, o painel diz que a conta aparece depois de executá-las. A conta bate com as linhas reais, e os testes provam isso nos três modos. |
| RF-6060 | **Join pela data anterior mais próxima no Fabric** (spec 049). No DuckDB o código continua com o `ASOF JOIN`; no T-SQL e no Spark SQL, que não têm esse comando, a mesma junção sai com `ROW_NUMBER()`: cada linha da esquerda fica com a linha da direita de data mais recente até a dela, nas mesmas chaves, com o mesmo desempate do programa. Essa versão também é conferida no DuckDB contra o resultado do programa, nas saídas L, J, R e U. |

### F. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6061 | Testes reais: leitura da pasta (grupos, tipos, motivos, limites, caminhos ruins), a pasta solta nunca aberta como fluxo, o Union com N entradas (ordem, modos, fluxos antigos, os três modos de execução) e o Multiple Join (os três modos de "o que fica", chaves compostas, tipos, repetição, nulos, prefixos e o mesmo resultado dos Joins em corrente); no navegador, os fios no mesmo ponto, a renumeração, a seleção de fontes, a pergunta e o que cada forma cria (caixas, fios, etapa, desfazer). Prova por mutação nos pontos principais. |
| RF-6062 | Conferência de tela nas duas marcas (pasta solta simulada pelo caminho do desktop, Na pasta, Union com 3 entradas, Multiple Join e explicação, seleção e as três formas). Arrastar uma pasta de verdade do Explorer é conferido pelo usuário no programa instalado e no portátil. |
| RF-6063 | Guia: "Soltar uma pasta" e "Na pasta" no capítulo de Arquivos e pastas; "Várias entradas no Union", "Multiple Join" e "Várias fontes de uma vez" em Montando o fluxo e Cruzando tabelas, com prints nas duas marcas. |

## Fora do escopo

- Ler subpastas.
- Outras caixas com o ponto de várias entradas (fica pronto no código para elas, se pedidas).
