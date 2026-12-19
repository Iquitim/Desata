# Spec 075: Marcar fontes com o mouse, modelo guardado na abertura e atualização do Desata

Status: Aprovada · Versão 1.0.2 · Criada: 2026-12-19

## Contexto

Pedido do usuário, em 2026-12-19:

> 1) na caixa input data quando vou selecionar mais de uma fonte ele não permite clicar no input box com o mouse e
> fica caótico arrastando o mouse também. Só funciona bem com o shift
> 2) Quando o programa atualiza a caixa de treinamento de modelo que carrega um modelo salvo fica bugada
>
> Fora isso, tem algo que quero somente para o Desata, sem replicar para o PRO.DATA:
> 1) Botão de atualizar com a release mais atual do git;
> 2) Quando trouxer a atualização do git trazer em uma caixinha estilizada as mudanças que foram registradas lá

O que a investigação achou:

- **Caixinha de marcar.** O clique marca a fonte, mas a tela cancela a ação padrão do clique. O navegador então
  devolve a caixinha ao estado de antes: a fonte fica marcada e a caixinha aparece vazia. A caixinha também só
  aparece com o mouse em cima, no lugar do ícone.
- **Arrastar.** A faixa "N fontes marcadas" aparece no meio do arrasto e encolhe a lista. A borda de baixo sobe até o
  mouse e a lista passa a rolar sozinha. Arrastar sem Ctrl também apaga o que já estava marcado, e soltar o botão
  fora da janela antes de o retângulo aparecer deixa o arrasto preso ao mouse.
- **Modelo guardado.** O erro "O modelo guardado é de outra versão do programa" é falso. Ao abrir, o programa carrega
  a biblioteca de modelos (scikit-learn) em segundo plano. Se o fluxo executa nesse instante, o modelo é lido com a
  biblioteca pela metade (`KeyError: 'sklearn.ensemble'`) e a leitura falha. Depois de uma atualização o fluxo executa
  logo na abertura, e é aí que aparece. O modelo está bom: na execução seguinte ele carrega.

## Requisitos

### Marcar várias fontes com o mouse

| ID | Requisito |
|---|---|
| RF-7501 | Em Escolher a fonte, a caixinha de marcar fica sempre à vista, numa coluna própria, ao lado do ícone. Clicar nela marca e desmarca, e ela mostra o estado certo. No painel esquerdo, mais estreito, ela continua no lugar do ícone, mas também mostra o estado certo. |
| RF-7502 | Em Escolher a fonte, arrastar o mouse soma às marcadas. Encolher o retângulo tira só o que o próprio arrasto tinha marcado. |
| RF-7503 | A faixa das marcadas tem lugar fixo na janela: marcar não muda a altura da lista. Sem nada marcado, ela diz como marcar. |
| RF-7504 | O arrasto não seleciona texto e termina quando o botão é solto, mesmo fora da janela. |
| RF-7505 | Ctrl+clique, Shift+clique, Shift+setas, espaço e o duplo clique continuam como antes. |

### Modelo guardado

| ID | Requisito |
|---|---|
| RF-7511 | Treinar e ler um modelo esperam a biblioteca de modelos terminar de carregar. Executar o fluxo na abertura usa o modelo guardado, sem erro e sem treinar de novo. |
| RF-7512 | A falha ao ler um modelo guardado vai para o log com o motivo técnico. |

### Atualização, só no Desata

| ID | Requisito |
|---|---|
| RF-7521 | A atualização pertence à marca: só existe quando o `marca.toml` tem `[atualizacao] repositorio`. Só o Desata tem. Nas outras marcas não há botão, item de menu nem comando, e o servidor recusa os pedidos. |
| RF-7522 | O topo tem o botão **Buscar atualização**, também no menu Arquivo e no Ctrl+K. O programa só acessa o GitHub depois desse clique: nunca sozinho. |
| RF-7523 | A janela diz a versão instalada e a mais nova publicada, com data e tamanho. Rascunhos e pré-lançamentos não contam. Sem versão nova, ela diz que o programa está em dia e mostra as mudanças da versão instalada. |
| RF-7524 | As mudanças vêm das notas da release no GitHub, em cartões por assunto. Quem pulou versões vê as mudanças de todas elas, da mais nova para a mais antiga. O texto das notas nunca entra como HTML. A seção de arquivos não aparece. |
| RF-7525 | **Atualizar agora** baixa o instalador, com progresso e **Cancelar**. O arquivo só é aceito se o tamanho e o SHA-256 conferirem com os publicados pelo GitHub. Sem SHA-256 publicado, o programa não instala e oferece a página da versão. |
| RF-7526 | **Instalar e reabrir** pergunta pelos fluxos não salvos (Salvar, Fechar sem salvar ou Cancelar), fecha o programa, confere o SHA-256 outra vez, instala e abre a versão nova. Cancelar não instala nada. Os dados da pessoa não mudam. |
| RF-7527 | Na versão portátil e no navegador, o programa não se troca sozinho: a janela mostra as mudanças e abre o download no navegador. |
| RF-7528 | Os endereços são fixos: a API do GitHub e os servidores de arquivos dele, só por HTTPS. Um redirecionamento para fora dessa lista é recusado. Nada da pessoa é enviado. |
| RF-7529 | Sem internet, com o GitHub fora do ar ou com o limite de consultas atingido, a janela diz o motivo e oferece **Tentar de novo**. |

## Fora do escopo

- Conferir sozinho se há versão nova, ao abrir ou de tempos em tempos.
- Perceber que uma versão foi republicada com o mesmo número: a comparação é pelo número da versão.
- Voltar a uma versão anterior.
- Assinatura digital do instalador. O SHA-256 garante que o arquivo é o publicado no GitHub; não substitui uma
  assinatura.

## Critérios de aceite

1. Clicar em três caixinhas marca as três, e as três aparecem marcadas. Clicar de novo desmarca.
2. Com uma fonte marcada, arrastar sobre outras duas deixa três marcadas. A altura da lista não muda.
3. Com um modelo guardado, executar enquanto a biblioteca ainda carrega usa o modelo guardado, sem erro.
4. No Desata, o botão abre a janela. Com uma versão nova publicada, ela mostra as mudanças em cartões.
5. Um instalador com SHA-256 diferente do publicado é apagado e não instala.
6. Na outra marca não aparece nada da atualização, e o servidor recusa o pedido.
7. Abrir e usar o programa sem clicar no botão não acessa o GitHub.
