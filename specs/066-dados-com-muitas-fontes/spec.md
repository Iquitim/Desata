# Spec 066: a vista Dados com muitas fontes

Status: Rascunho · Versão 1.0.0 · Criada: 2026-12-09

## Contexto

Pedido do usuário em 2026-12-09, para a 1.0.0:

> 8) A tabela dados, mesmo organizando por pastas, quando tem muito arquivo fica mega poluido, pensar em algo para
> melhorar a UX no uso.

Decisão do usuário (2026-12-09): **tudo junto**:
- uma lista compacta com colunas ordenáveis, como alternativa aos cartões;
- pastas que abrem e fecham, e que o programa lembra como ficaram;
- filtros rápidos;
- Fixadas e Recentes no topo.

Situação conferida em 2026-12-09, nos prints da 0.9.8:

- **A lista é estreita e os cartões, altos.** A lista fica numa coluna de largura fixa (cerca de um quinto da tela),
  com um cartão de três linhas por fonte (nome; tipo e tamanho; uso). Numa tela cheia, cabem umas 7 fontes. Com 200,
  é rolar muito.
- **Acima da lista**, um bloco de dica ("Organize por assunto") e os controles (busca, Pastas · Tipos · Fluxos,
  ordenação, filtros) ocupam quase metade da altura antes da primeira fonte.
- **Séries de arquivos** do mesmo tipo (fechamento_jan, fechamento_fev… fechamento_dez; vendas_2026-01…) ocupam um
  cartão cada e enchem a pasta.
- **As pastas são de um nível só.** Não há subpastas (Financeiro › Fechamento › 2026).
- **O que já existe e fica:**
  - os filtros **Todas**, **Com problema**, **Sem uso** e **Fixadas**, com a contagem;
  - a ordenação por Nome, Mais usadas e Mais recentes;
  - o grupo **Fixadas** no topo;
  - as pastas recolhidas lembradas entre as sessões;
  - marcar várias fontes e excluir em grupo (spec 061).
- Não há como **tirar da vista** uma fonte velha sem excluí-la.

## Requisitos

### A. Lista compacta

| ID | Requisito |
|---|---|
| RF-6601 | A vista Dados tem dois jeitos de mostrar: **Cartões** (como hoje) e **Lista**. A escolha fica num botão ao lado da busca e é lembrada. Na Lista, cada fonte ocupa **uma linha** de altura fixa, com o ícone do tipo, o nome, o estado (ok, problema, vinculado) e o uso em poucas palavras. Numa tela cheia, cabem pelo menos 25 fontes. |
| RF-6602 | A divisória entre a lista e o detalhe pode ser **arrastada**, e a largura é lembrada. Quando a lista fica larga o bastante, a Lista mostra **colunas**: Nome, Tipo, Tamanho, Linhas, Usada por, Atualizada e Pasta. As colunas podem ser **ordenadas** pelo clique no cabeçalho (de novo inverte) e escolhidas num menu (mostrar ou esconder). |
| RF-6603 | **Lista em tela cheia:** pelo botão **Ampliar a lista** (sempre à mão), a lista ocupa a área do detalhe, com todas as colunas. Com nenhuma fonte aberta, ela já abre ampliada quando há **20 fontes ou mais**; com menos, a área do detalhe continua com as boas-vindas, que ensinam a começar. Clicar numa fonte volta ao detalhe com a lista estreita. Esc volta também. *(Emenda de 2026-12-10: ampliar sozinha com poucas fontes escondia as boas-vindas de quem está começando.)* |
| RF-6604 | Tudo o que funciona nos cartões funciona na Lista: marcar (Ctrl, Shift, Shift+setas, Ctrl+A, caixa de seleção, laço), arrastar para uma pasta, menu de contexto, Fixar, Excluir, abrir com Enter e as setas para andar entre as fontes. |
| RF-6605 | Com centenas de fontes, a lista continua leve: só desenha as linhas visíveis. Rolar e buscar em 2.000 fontes não trava a tela (conferido por teste com 2.000 fontes falsas). |

### B. Pastas e subpastas

| ID | Requisito |
|---|---|
| RF-6611 | As pastas aceitam **subpastas**, até 3 níveis (Financeiro › Fechamento › 2026). Cria-se uma subpasta pelo menu da pasta ou arrastando uma pasta para dentro de outra. Mover uma pasta leva as subpastas e as fontes. Excluir uma pasta com subpastas segue a janela da spec 061, contando as fontes de todos os níveis. |
| RF-6612 | **Recolher tudo** e **Abrir tudo** ficam no menu da lista. Uma pasta recolhida mostra a contagem das fontes (com as das subpastas) e um ponto de alerta quando alguma fonte dentro tem problema. As pastas abertas e fechadas continuam lembradas. |
| RF-6613 | Uma pasta pode ser **aberta sozinha** ("Ver só esta pasta"). A lista mostra o caminho no topo (Financeiro › Fechamento), com **Voltar**. A busca e os filtros passam a valer só dentro dela. |
| RF-6614 | As subpastas existem também no agrupamento por Fluxos e na janela Escolher a fonte do Input Data (spec 060), que mostra as pastas como árvore. |

### C. Séries de arquivos

| ID | Requisito |
|---|---|
| RF-6621 | Arquivos com o mesmo nome a menos de uma parte que varia (mês, ano, data, número: `fechamento_jan.csv`, `fechamento_fev.csv`; `vendas_2026-01.xlsx`…) e com o mesmo tipo ficam agrupados numa **série**, em uma linha só: "fechamento_*.csv · 12 arquivos · jan a dez". A série abre e fecha como uma pasta. É preciso ter pelo menos 3 arquivos para formar uma série. |
| RF-6622 | A série mostra, ao abrir, cada arquivo na ordem certa da parte que varia (jan, fev, mar…, e não em ordem alfabética), com os buracos indicados ("falta: jun"). |
| RF-6623 | O menu da série tem **Empilhar todos no fluxo**, que insere um Union com os arquivos (spec 060), **Marcar todos** e **Separar** (desfaz o agrupamento dessa série). O agrupamento em séries pode ser desligado no menu da lista. |

### D. Filtros e busca

| ID | Requisito |
|---|---|
| RF-6631 | Aos filtros de hoje (Todas, Com problema, Sem uso, Fixadas) somam-se: **Tipo** (Arquivo, Excel, Banco, API, Jira, PDF, Constante, Fabric…, com contagem), **Usada pelo fluxo** (lista dos fluxos) e **Atualizada** (hoje, nesta semana, há mais de 30 dias, há mais de 90 dias). Os filtros se combinam, e os ativos aparecem como etiquetas com ×, mais **Limpar filtros**. |
| RF-6632 | A busca acha também pelo nome do arquivo original, pela descrição, pelo responsável, pela pasta e pelos nomes das colunas ("coluna:cnpj"). Mostra a contagem ("12 de 340 fontes") e destaca o trecho achado. |
| RF-6633 | A barra de controles ocupa menos altura: busca, Lista ou Cartões, agrupamento e ordenação numa linha; os filtros numa segunda linha que rola na horizontal. A dica "Organize por assunto" vira uma linha discreta, que pode ser fechada, e só aparece de novo se a pessoa pedir. |

### E. Fixadas, Recentes e Arquivadas

| ID | Requisito |
|---|---|
| RF-6641 | No topo da lista, uma faixa **Recentes**, com as últimas 8 fontes abertas ou adicionadas ao fluxo, numa linha de etiquetas ou em linhas compactas, conforme a largura. A faixa pode ser recolhida, e o programa lembra. As **Fixadas** continuam como hoje, logo abaixo. |
| RF-6642 | **Arquivar** tira uma fonte da vista sem excluir: os fluxos que a usam continuam funcionando. As arquivadas ficam num grupo **Arquivadas**, recolhido no fim da lista, e não entram na busca, a não ser que a pessoa marque "incluir arquivadas". **Desarquivar** devolve a fonte ao lugar. |
| RF-6643 | O programa **sugere arquivar**, uma vez por semana no máximo, quando há 10 ou mais fontes sem uso e sem abrir há mais de 90 dias. A sugestão aparece numa linha discreta ("14 fontes paradas há mais de 90 dias: revisar"), e a decisão é sempre da pessoa. |

### F. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6651 | Testes: subpastas (criar, mover, excluir com contagem de todos os níveis); séries (formar, ordenar por mês, buracos, separar, 2 arquivos não formam série); filtros combinados; Arquivar sem quebrar fluxo; busca por coluna; organização antiga (sem subpastas) abre igual. |
| RF-6652 | Conferência de tela nas duas marcas, com 300 fontes de exemplo: a Lista estreita e ampliada, as colunas ordenadas, as subpastas, uma série aberta, os filtros ativos, Recentes e Arquivadas. A rolagem de 2.000 fontes é medida (RF-6605). |
| RF-6653 | O guia atualiza o capítulo Dados com "Muitas fontes", com prints da Lista, das subpastas, das séries, dos filtros e das Arquivadas. |

## Fora do escopo

- Etiquetas livres (tags) nas fontes. As pastas, as subpastas e a busca cobrem isso por agora.
- Pastas automáticas por regra ("tudo que começa com fechamento_ vai para Fechamento"). As séries (seção C) resolvem o
  caso mais comum.

## Critérios de aceite

1. Com 300 fontes, a Lista mostra pelo menos 25 numa tela cheia, e a Lista ampliada ordena por "Atualizada" com um
   clique.
2. Doze arquivos `fechamento_<mês>.csv` aparecem como uma linha de série. Aberta, ela mostra os meses na ordem do
   calendário. Remover junho mostra "falta: jun".
3. Financeiro › Fechamento › 2026 é criada arrastando pastas, e Excluir Financeiro conta as fontes dos três níveis.
4. Arquivar uma fonte usada por um fluxo a tira da lista, e o fluxo executa igual.
5. A organização da 0.9.8 (pastas de um nível, fixadas, recolhidas) abre na 1.0.0 sem mudar nada.
