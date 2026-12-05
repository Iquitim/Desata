# Spec 061: fontes em grupo na vista Dados e a memória sob controle

Status: Em andamento · Versão 0.9.8 · Criada: 2026-12-05

## Contexto

Pedido do usuário em 2026-12-05, depois da 0.9.7 publicada:

> 1) Ao deletar uma pasta na aba de dados, questionar se quer deletar/desvincular todas as fontes dentro dela.
> 2) Permitir selecionar mais de uma fonte ao mesmo tempo para poder deletar/desvincular na aba de dados.
> 3) No painel de desempenho, verificar com cuidado se as caixinhas apontadas estão no fluxo aberto, em outro fluxo ou
> em um fluxo fechado em cache, para o usuário saber de onde vem.
> 4) No painel de desempenho ter um botão para limpar a RAM.
> 5) No painel de desempenho ter a opção de colocá-lo em uma caixinha de resumo na barra, só com os indicadores
> críticos e o botão de limpar, podendo fechar/tirar também.
> 6) Na aba Dados, permitir agrupar as fontes por fluxo, de forma que fique fácil saber o que está sendo usado no fluxo.

Decisões do usuário (2026-12-05): a caixinha de resumo fica na **barra de status do programa** (o rodapé da janela);
**Limpar** apaga os resultados guardados (não só tira da RAM): as caixas executam de novo na próxima vez. Versão nova
(0.9.8): a 0.9.7 já foi publicada e substituída várias vezes, e estes são recursos novos.

Situação conferida em 2026-12-05:

- **Excluir pasta** (vista Dados) só tira a pasta: as fontes voltam para "Sem pasta". Não há como levar as fontes junto.
- A vista Dados marca várias fontes com Ctrl+clique, mas a barra das marcadas só tem **Mover para** e **Fixar**. Excluir
  e Remover vínculo existem só no detalhe de uma fonte (com o aviso dos fluxos que usam e da credencial no cofre).
- O painel de desempenho mostra "Resultados na RAM" do **programa inteiro** (todos os fluxos), mas a seção Fluxo e as
  listas "Mais lentas" e "Mais ocupam" são só da última execução do fluxo aberto. Um resultado de outra aba ou de um
  fluxo já fechado ocupa a RAM sem aparecer em lugar nenhum, e o nome de uma caixa de outro fluxo não é achado.
- Limpar o cache existe por fluxo (Executar → Limpar o cache deste fluxo) e para tudo pela API, mas não no painel.
- O painel minimizado vira uma pílula flutuante só com a RAM do programa.
- A vista Dados agrupa por pasta ou por tipo. "Usada em N fluxos" vem do índice dos fluxos **salvos na biblioteca**:
  um fluxo aberto de um arquivo, ou com mudanças ainda não salvas, não entra.

## Requisitos

### A. Excluir a pasta com as fontes

| ID | Requisito |
|---|---|
| RF-6101 | **Excluir pasta** com fontes dentro pergunta o que fazer, com duas escolhas: **Só a pasta** (as N fontes voltam para "Sem pasta", como hoje; é a escolha marcada) e **A pasta e as N fontes**. A janela lista as fontes por tipo (arquivos enviados, arquivos vinculados, pastas de arquivos, consultas, APIs, leitores de PDF…) e diz o que acontece com cada tipo: o arquivo enviado é apagado da biblioteca; o vinculado só perde o vínculo (o arquivo no computador fica); a consulta, a API e o leitor de PDF são excluídos; a credencial guardada no cofre do Windows sai junto. |
| RF-6102 | Antes de excluir as fontes, a janela mostra os fluxos que deixam de funcionar (o mesmo aviso de excluir uma fonte), com a contagem e os nomes, e o botão diz o que faz ("Excluir a pasta e 7 fontes"). Pasta vazia continua saindo sem pergunta. |
| RF-6103 | Excluir várias fontes é uma operação só: a tela mostra o andamento ("Excluindo 3 de 7…"), segue nas outras se uma falhar e, no fim, diz quantas saíram e quais não, com o motivo. A pasta só é excluída se todas as fontes saíram; senão, fica com as que sobraram. |

### B. Várias fontes de uma vez na vista Dados

| ID | Requisito |
|---|---|
| RF-6111 | A vista Dados marca como o painel Fontes do Designer (spec 060): **Ctrl+clique**, **Shift+clique** (do último marcado até ali, na ordem da tela), **Shift+↓/↑**, **espaço**, a **caixa de seleção** no ícone de cada cartão e **segurar e arrastar o mouse** pelo espaço entre os cartões ou pela coluna dos ícones, desenhando um retângulo. Arrastar pelo nome continua movendo para uma pasta. **Ctrl+A** marca todas as que aparecem (com a busca e o filtro de agora). Esc desmarca. |
| RF-6112 | A barra das marcadas ganha **Excluir** (ou **Excluir / remover vínculo**, quando há vinculados entre elas), com a mesma janela do RF-6101/6102: o que acontece com cada tipo, os fluxos afetados e a credencial no cofre. As abas do Excel não são marcadas sozinhas (saem com o arquivo). Constantes, conexões e consultas do Jira entram como as outras fontes. |
| RF-6113 | Fonte da equipe (espaço compartilhado, spec 047) ou dado público (spec 049) marcada junto: a janela diz que essas não são excluídas daqui e as deixa de fora. |

### C. De onde vem cada resultado na memória

| ID | Requisito |
|---|---|
| RF-6121 | No painel de desempenho, a seção nova **Onde está a memória** lista os resultados guardados por **fluxo**, com a RAM e o disco de cada um, do maior para o menor: **Este fluxo** (a aba aberta), **Aberto em outra aba** (com o nome da aba) e **Fluxo fechado** (o resultado continua guardado depois de fechar a aba: com o nome, se o fluxo está salvo na biblioteca, ou "fluxo não salvo"). A soma bate com "Resultados na RAM" e "Fora da RAM". |
| RF-6122 | Cada fluxo abre a lista das caixas que mais ocupam, com o **nome da caixa** (achado no fluxo aberto, na aba ou no arquivo salvo do fluxo fechado; sem ele, o tipo da caixa) e onde está (RAM, disco). Clicar numa caixa: deste fluxo, mostra no canvas; de outra aba, troca para a aba e mostra; de um fluxo fechado salvo, oferece **Abrir o fluxo**. |
| RF-6123 | "Mais lentas" e "Mais ocupam" da seção Fluxo dizem de qual fluxo são ("última execução de *Vendas*") e somem quando a aba aberta não tem execução, em vez de mostrar caixas de outra aba. Ponto de cache (spec 012) aparece separado, como "ponto de cache", porque fica guardado de propósito. |
| RF-6124 | Cada fluxo da lista tem **Apagar os resultados deste fluxo**, com a mesma confirmação do RF-6131. |

### D. Limpar a memória

| ID | Requisito |
|---|---|
| RF-6131 | O painel tem o botão **Limpar**, que apaga os resultados guardados de todos os fluxos (RAM e disco). Antes, uma confirmação diz quanto libera (RAM e disco) e que as caixas vão executar de novo na próxima vez; a caixa de seleção **Apagar também os pontos de cache** vem desmarcada (eles ficam guardados de propósito e evitam reler fontes lentas). |
| RF-6132 | Durante uma execução, Limpar fica desativado, com o motivo ("Espere a execução terminar"). Depois de limpar, as abas abertas mostram as caixas como não executadas (como depois de "Limpar o cache deste fluxo"), o painel mostra a memória nova, e uma mensagem diz quanto foi liberado ("Liberados 1,2 GB da RAM e 3,4 GB do disco"). |
| RF-6133 | A memória que o programa devolve ao Windows depois de limpar é medida de verdade: a mensagem usa a RAM do programa antes e depois. Se o Windows ainda não pegou a memória de volta, a mensagem diz que ela já está livre para o programa usar. |
| RF-6134 | **O que o Limpar não toca, e o aviso** (revisão de 2026-12-05, pedido do usuário): as versões anteriores dos fluxos, a recuperação de fluxos (spec 055), o histórico de execuções e as fontes ficam em outras pastas e não mudam; a confirmação diz isso numa linha. O cache das **execuções agendadas** (processo à parte, que pode estar rodando) também não é apagado: aparece em Onde está a memória como "Execuções agendadas", só para ver. Quando um fluxo aberto parou no meio (erro ou Parar) e tem **Continuar de onde parou**, a confirmação avisa em destaque, com o nome dos fluxos, que essa opção deixa de existir e ele executa do começo. |

### E. Resumo na barra de status

| ID | Requisito |
|---|---|
| RF-6141 | O painel tem **Pôr na barra de status** (e o menu Exibir tem **Resumo do desempenho na barra de status**): o resumo aparece no rodapé da janela com os indicadores críticos: a RAM do programa (e a parte da memória do computador), os resultados na RAM em relação ao limite, e o botão **Limpar** (o mesmo do RF-6131). Um **×** tira o resumo; o painel e o menu voltam a colocá-lo. A escolha fica guardada neste computador. |
| RF-6142 | O resumo muda de cor quando algo pede atenção: os resultados passam de 80% do limite, ou a memória livre do computador fica abaixo de 10% (âmbar), ou abaixo de 5% (vermelho), com o motivo ao passar o mouse. Clicar no resumo abre o painel. |
| RF-6143 | O resumo lê a memória a cada 2 segundos só enquanto está à vista, e cabe na barra de status sem empurrar o que já está nela (texto curto, com reticências em janela estreita). |

### F. Fontes agrupadas por fluxo

| ID | Requisito |
|---|---|
| RF-6151 | A vista Dados ganha o agrupamento **Por fluxo**, ao lado de Por pasta e Por tipo: um grupo por fluxo que usa fontes, com o nome do fluxo e quantas fontes ele usa, e o grupo **Sem uso** no fim. Uma fonte usada em vários fluxos aparece em cada um. A escolha fica guardada como as outras. |
| RF-6152 | Entram os fluxos salvos na biblioteca **e os abertos nas abas**, do jeito que estão agora (com mudanças não salvas, ou abertos de um arquivo). O fluxo da aba ativa vem primeiro, marcado **aberto**; as outras abas abertas vêm em seguida, e um fluxo com mudanças não salvas tem a marca **não salvo**. Depois, os da biblioteca, por nome. |
| RF-6153 | Em cada grupo, o cartão da fonte diz quais caixas do fluxo a leem ("Input Data · Clientes"), e o grupo tem **Abrir o fluxo** (ou "Ir para a aba", se já está aberto). As ações de sempre (abrir a fonte, marcar, mover, excluir) continuam. A busca acha também pelo nome do fluxo. |

### G. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6161 | Testes reais: exclusão em lote (cada tipo, falha no meio, pasta que fica com as que sobraram, credencial no cofre), o índice de memória por fluxo (soma igual à do programa, fluxo fechado, ponto de cache separado), Limpar (com e sem pontos de cache, recusado durante a execução) e o uso por fluxo com as abas abertas. Prova por mutação nos pontos principais. |
| RF-6162 | Conferência de tela nas duas marcas: excluir pasta com as duas escolhas, marcar com Shift, Ctrl+A e o retângulo, excluir as marcadas, as três origens no painel, Limpar, o resumo na barra (pôr, cores, tirar) e o agrupamento por fluxo com aba aberta não salva. |
| RF-6163 | Guia: exclusão em grupo e por pasta no capítulo da vista Dados; "Por fluxo" na organização das fontes; "Onde está a memória", Limpar e o resumo na barra de status no capítulo de desempenho, com prints nas duas marcas. |

## Fora do escopo

- Desfazer a exclusão de fontes (a janela avisa antes; os arquivos vinculados continuam no computador).
- Ícone na área de notificação do Windows (a escolha foi a barra de status do programa).
- Limpar só a RAM mantendo o disco (a escolha foi apagar os resultados).
