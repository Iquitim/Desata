# Spec 055: apoio na tela (caixa perdida, fios do mapa SQL, recuperação depois de uma queda)

Status: Em andamento · Versão 0.9.7 · Criada: 2026-11-28

Primeira das cinco specs da 0.9.7 (051 observabilidade, 052 execução robusta, 053 maior que a memória, 054
paralelismo e motor, 055 esta). Vem primeiro porque corrige um defeito visível e protege o trabalho da pessoa
antes das mudanças no motor.

## Contexto

Pedidos do usuário ao planejar a 0.9.7:

> Às vezes, ao colocar uma caixa, por acidente o usuário pode jogar a caixa muito longe no canvas, de forma que
> fique quase impossível retornar ao fluxo principal.

> Na aba SQL, ao mostrar no fluxo, ele mostra os fios desorganizados, não respeitando a visualização que o
> usuário já escolheu.

> Permitir que o programa tenha uma memória temporária para salvar: se a pessoa por acidente fecha o programa,
> ou teve queda de energia, ao abrir de novo não perde o que fez. Opcional, ligar ou desligar nas opções.
> (Decisão: vem ligada; desligar mostra um aviso.)

Situação conferida no código:

- **Caixa longe.** Ao arrastar uma caixa até a borda, a tela anda sozinha (`autoPanTick`) e leva a caixa junto,
  sem limite: segurar o cursor na borda por alguns segundos joga a caixa milhares de pixels para longe. Só o
  gesto de puxar uma ligação tem limite (`limitToContent`). **Ajustar à tela** (F) enquadra tudo, então uma caixa
  distante deixa o fluxo do tamanho de um ponto. Não há minimapa nem indicação de caixas fora da tela.
- **Mapa da aba SQL.** O "fluxo completo" (`sql_view.js`, `drawMap`) desenha os próprios fios: uma curva do
  centro da lateral de uma caixa ao centro da outra. Ignora a posição das portas, o estilo de fio escolhido em
  **Exibir → Fios** (organizados ou curvos, spec 041) e as etapas recolhidas, que no canvas viram um cartão.
- **Recuperação.** O **salvamento automático** (`save_flow.js`) grava por cima do arquivo, só em fluxo já salvo
  uma vez, e vem desligado. Um fluxo novo, ou as mudanças dos últimos segundos, somem se o programa fecha. As
  abas abertas são lembradas, mas só pela origem (arquivo, biblioteca ou espaço), nunca pelo conteúdo.

## Princípios

- **Nada se perde em silêncio.** Toda caixa tem um caminho visível de volta; todo trabalho não salvo tem cópia.
- **A recuperação nunca mexe no arquivo da pessoa.** Ela guarda uma cópia à parte; quem decide gravar é a pessoa.
- **Identidade visual impecável.** Tudo usa os tokens e componentes do tema, funciona nos dois temas e nas duas
  marcas (Desata e PRO.DATA), e entra no guia com print.

## Histórias de usuário

- Como quem monta fluxos grandes, quero ver o fluxo inteiro num minimapa e ir a qualquer parte com um clique.
- Como quem arrastou uma caixa para longe sem querer, quero ser avisado e trazê-la de volta com um clique.
- Como quem usa a aba SQL, quero que o fluxo completo tenha os mesmos fios que eu vejo no canvas.
- Como quem perdeu energia no meio do trabalho, quero abrir o programa e recuperar o que eu estava fazendo,
  inclusive um fluxo que eu nunca salvei.

## Requisitos

### A. Minimapa

| ID | Requisito |
|----|-----------|
| RF-5501 | **Minimapa** no canto inferior direito do canvas do Designer: as caixas como retângulos na cor da família (`--cat-*`), as etapas como áreas na cor delas (recolhidas, pelo cartão), os fios como linhas finas **no estilo de Exibir → Fios**, como no canvas (organizados, com as mesmas rotas que desviam das caixas, ou curvos), e o retângulo da área visível. Trocar o estilo redesenha o minimapa. *(Revisado em 2026-12-04, a pedido do usuário: com os fios organizados, o minimapa ainda ligava as caixas por retas.)* Fundo, borda e sombra seguem os tokens de superfície; nos dois temas. |
| RF-5502 | **Navegar pelo minimapa:** clicar leva o centro da tela àquele ponto; arrastar o retângulo da área visível anda pela tela ao vivo. Rolar a roda sobre o minimapa dá zoom no canvas, centrado no ponto. Teclado: o minimapa recebe foco (Tab) e as setas andam pela tela. |
| RF-5503 | **Quando aparece** (revisado em 2026-11-28, a pedido do usuário: "polui muito"): por padrão, **só quando há caixa distante** (RF-5511), que é quando ele ajuda a voltar; fluxo grande sem caixa longe deixa o canto limpo. **Exibir → Minimapa** liga o modo **sempre**: aparece sempre que o fluxo não cabe na tela. Lembrado neste computador; vem **desligado** (só o automático). O botão × do minimapa esconde até a próxima vez que uma caixa ficar longe (no modo sempre, desliga o modo). |
| RF-5504 | **Tamanho:** até 200 × 140 px, mantendo a proporção do fluxo; não cobre a barra de ferramentas nem os painéis; acompanha painéis abertos e fechados. Caixas selecionadas aparecem destacadas; a caixa em execução pisca suave (desligado com "reduzir movimento"). |
| RF-5505 | **Desempenho:** redesenhar o minimapa ao mover a tela ou uma caixa custa menos de 2 ms com 300 caixas (medido na conferência de tela). |

### B. Caixa distante

| ID | Requisito |
|----|-----------|
| RF-5511 | **Caixa distante:** caixa (ou grupo de caixas ligadas entre si) cuja distância até a caixa mais próxima do resto do fluxo passa de **3 larguras de tela** no zoom 100% (mínimo 2.400 px). O critério fica escrito na dica. Fluxos de uma caixa só, ou grupos com mais da metade das caixas, nunca são "distantes". |
| RF-5512 | **Indicador na borda:** com caixas distantes fora da tela, um selo na borda do canvas, na direção delas, com seta, ícone e a contagem ("1 caixa longe"). Clicar leva até elas; o menu do selo oferece **Trazer para perto**. Só as caixas distantes ganham selo: o resto do fluxo fora da tela aparece no minimapa, e a borda não fica poluída. |
| RF-5513 | **Ao soltar longe:** se o arraste de uma caixa, de uma seleção ou de uma etapa termina com ela distante, aparece um aviso com **Desfazer** (volta para onde estava antes do arraste) e **Trazer para perto**. O aviso diz a distância em palavras ("ficou a 4 telas do resto do fluxo"). |
| RF-5514 | **Arrastar até a borda com limite:** ao arrastar caixas ou etapas, a tela anda sozinha até **1 tela além do fim do fluxo** e desacelera até parar; para ir além, a pessoa solta e arrasta de novo. Uma dica curta aparece na primeira vez que o limite é alcançado ("a tela para aqui para a caixa não se perder; solte e arraste de novo para ir além"). |
| RF-5515 | **Trazer para perto:** coloca a caixa (ou o grupo, mantendo o desenho entre elas) no primeiro espaço livre à direita da caixa mais próxima do resto do fluxo, sem cobrir caixas nem etapas, e mostra onde ela ficou (a tela vai até lá e a caixa pisca uma vez). É uma mudança do fluxo: sai com Ctrl+Z. |
| RF-5516 | **Reunir caixas distantes:** em **Exibir → Etapas e caixas** e na busca de comandos (Ctrl+K), traz todas as caixas distantes de uma vez, com um único Ctrl+Z. Desabilitado, com o motivo na dica, quando não há nenhuma. |
| RF-5517 | **Ajustar à tela sem encolher tudo:** com caixas distantes, **Ajustar à tela** (F) enquadra o resto do fluxo e mostra o indicador da borda (RF-5512); um aviso curto oferece **Mostrar tudo** (enquadra também as distantes) e **Reunir**. |

### C. Fios do mapa da aba SQL

| ID | Requisito |
|----|-----------|
| RF-5521 | O **fluxo completo** da aba SQL desenha os fios **iguais aos do canvas**: saem e chegam nas portas certas (L, R, J, T, F…), seguem o estilo de **Exibir → Fios** (organizados, desviando das caixas, ou curvos) e terminam na seta igual à do canvas. |
| RF-5522 | **Etapas recolhidas** aparecem como o cartão do canvas, e os fios chegam no cartão, como no canvas. Etapas abertas, como a área colorida com o título. |
| RF-5523 | O destaque do caminho (fios acesos, apagados e "sem SQL") continua como hoje, sobre os fios novos. |
| RF-5524 | Trocar o estilo de fio com o mapa aberto redesenha o mapa. |

### D. Recuperação depois de fechar ou de uma queda

| ID | Requisito |
|----|-----------|
| RF-5531 | **Cópia de recuperação:** a cada mudança não salva, o programa guarda uma cópia de cada aba alterada na pasta de dados do computador (`<dados>/recuperacao/`), uns 2 segundos depois da última mudança e no máximo a cada 2 segundos. A gravação é atômica (arquivo temporário e troca), para uma queda no meio não estragar a cópia anterior. |
| RF-5532 | **Vale para:** fluxo nunca salvo, fluxo da biblioteca, arquivo aberto do disco e fluxo do espaço da equipe. Não vale para fluxo só de leitura, lição, exemplo e fluxo em **abertura protegida** (spec 046): nada para recuperar ou nada que deva ser guardado. |
| RF-5533 | **O que vai na cópia:** só o fluxo (o mesmo conteúdo do arquivo `.prodata.json`), a origem (arquivo, biblioteca, espaço ou novo), o nome da aba e a hora. Nunca dados das fontes, resultados, amostras ou segredos (o fluxo já não tem segredos, constituição IV). A cópia nunca vai para a pasta de um espaço da equipe nem para a internet. |
| RF-5534 | **Quando a cópia some:** ao salvar a aba (Salvar, Salvar como ou salvamento automático); ao fechar a aba escolhendo **Descartar** de propósito; e depois de 14 dias, com o aviso na tela de recuperação ("cópias com mais de 14 dias são apagadas"). Fechar o programa com mudanças não salvas **mantém** a cópia, para a próxima abertura oferecer. |
| RF-5535 | **Ao abrir de novo:** se houver cópias, o programa abre a tela **Recuperar o que você estava fazendo** antes de restaurar as abas. Cada cópia aparece num cartão com o nome, a origem, a hora ("há 12 minutos", e a data completa na dica), uma miniatura do fluxo e o que mudou em relação ao arquivo salvo ("3 caixas a mais, 1 alterada, 2 fios a mais"; "nunca salvo"). Ações por cartão: **Recuperar** e **Descartar**; no rodapé, **Recuperar tudo** e **Decidir depois** (as cópias continuam guardadas e a tela volta na próxima abertura; **Arquivo → Recuperar trabalho…** abre a tela a qualquer momento). |
| RF-5536 | **Recuperar** abre a cópia numa aba marcada como **não salva**, ligada à mesma origem: salvar grava no arquivo, na biblioteca ou no espaço de sempre. O arquivo original não é tocado até a pessoa salvar. Se a aba já está aberta, a cópia substitui o conteúdo dela, com Ctrl+Z para voltar. |
| RF-5537 | **Arquivo mudou depois da cópia:** se o arquivo, o fluxo da biblioteca ou o do espaço mudou depois da hora da cópia (outra pessoa salvou, ou foi salvo em outro computador), o cartão avisa e **Recuperar** abre a cópia como **fluxo novo, sem origem** ("Cópia recuperada de Vendas"), para nada ser sobrescrito sem a pessoa ver. |
| RF-5538 | **Ligar e desligar:** **Arquivo → Recuperação automática**, com marca de ligado. Vem **ligada**. Desligar abre um aviso que explica o risco ("se o programa fechar ou faltar energia, as mudanças não salvas se perdem") e oferece **Desligar** e **Manter ligada**; desligar apaga as cópias guardadas, e o aviso diz isso. Fica lembrado neste computador. |
| RF-5539 | **À vista:** a dica do indicador de salvo (barra das abas) diz "Cópia de recuperação guardada às 14:32" quando há cópia, ou "Recuperação automática desligada". Falha ao gravar a cópia (disco cheio, sem permissão) aparece uma vez como aviso, com o motivo; o programa tenta de novo na próxima mudança. |
| RF-5540 | **Limites:** no máximo 20 cópias e 50 MB no total; passando disso, as mais antigas saem primeiro, com o aviso na tela de recuperação. Fluxo maior que 10 MB não ganha cópia, com um aviso uma vez por aba. |

### E. Guia e manual

| ID | Requisito |
|----|-----------|
| RF-5551 | Guia: minimapa, caixa distante e **Trazer para perto** no capítulo do Designer; recuperação no capítulo de salvar e abrir; o mapa da aba SQL com fios organizados. Prints nos dois temas e nas duas marcas. Novidades da 0.9.7. |
| RF-5552 | Atalhos (`?`) e busca de comandos (Ctrl+K) com **Minimapa**, **Reunir caixas distantes** e **Recuperar trabalho…**. |

## Critérios de aceite

- CA-01: sem caixa longe, o minimapa não aparece (a não ser no modo sempre); com uma caixa longe, aparece sozinho. Com 60 caixas, o minimapa mostra todas, o retângulo acompanha a tela, clicar e arrastar navegam, e o
  redesenho fica abaixo de 2 ms com 300 caixas.
- CA-02: segurar uma caixa na borda por 10 segundos leva a tela no máximo 1 tela além do fim do fluxo.
- CA-03: uma caixa colocada a 6.000 px do fluxo gera o aviso ao soltar; **Desfazer** volta a caixa ao lugar;
  **Trazer para perto** a coloca num espaço livre sem cobrir nenhuma caixa; Ctrl+Z desfaz.
- CA-04: com uma caixa distante, **Ajustar à tela** enquadra o resto com zoom legível e mostra o selo na borda.
- CA-05: no mapa da aba SQL, os fios de um Join saem das portas L, R e J nas mesmas posições do canvas, nos dois
  estilos de fio; etapa recolhida aparece como cartão.
- CA-06: um fluxo novo, nunca salvo, editado e com o programa encerrado à força (processo morto), volta na tela
  de recuperação e é recuperado igual ao que estava.
- CA-07: uma cópia de um arquivo que mudou depois abre como fluxo novo, sem sobrescrever o arquivo.
- CA-08: desligar a recuperação mostra o aviso, apaga as cópias e nada mais é gravado em `recuperacao/`.
- CA-09: tudo conferido com prints nos dois temas e nas duas marcas.
