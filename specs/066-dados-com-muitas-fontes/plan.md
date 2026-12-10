# Plano da spec 066

## O que a leitura do código de 2026-12-10 achou, além do que a spec já lista

- **A organização** (`services/organization.py`) guarda as pastas numa lista plana (`Folder`: id, nome, cor) e, por
  fonte, `SourceInfo` (pasta, nome de exibição, descrição, responsável, fixada). Não há pasta-mãe nem arquivamento.
  O nome da pasta é único na lista inteira.
- **A lista da tela** é `web/js/data_folders.js` (437 linhas): barra, filtros, grupos, cartões, menus, marcar várias
  e o laço, tudo num módulo. As preferências (agrupamento, ordem, pastas recolhidas, dica dispensada) ficam no
  `localStorage` (`prodata.dados.lista`); "Mais recentes" usa as aberturas guardadas em `prodata.dados.abertas`.
- **Nenhuma fonte sabe as próprias colunas nem as linhas.** A lista de arquivos traz nome, formato, tamanho e data
  do arquivo; só as abas do Excel trazem linhas e colunas. A busca "coluna:cnpj" (RF-6632) e a coluna Linhas
  (RF-6602) precisam de um catálogo.
- **"Atualizada"** só existe para arquivos (data do arquivo). Consultas, APIs, Jira e PDFs não guardam quando foram
  lidos pela última vez.
- **O detalhe da fonte** ocupa o resto da tela; a lista tem largura fixa no CSS. Sem fonte aberta, o detalhe mostra
  as boas-vindas ("De onde vêm os seus dados?").
- **O seletor de fonte do Input Data** (`source_picker.js`) e o painel Fontes do Designer (`data_panel.js`) listam as
  pastas como lista plana.
- **Cada execução** passa por `services.history.record` (tela e agendador): é o ponto para anotar o que cada Input
  Data leu.

## A. Servidor

- **Subpastas** (`services/organization.py`):
  - `Folder.parent: str = ""` (a pasta-mãe). Uma organização gravada sem `parent` abre igual: tudo na raiz (CA-5);
  - no máximo 3 níveis; o nome é único **entre as irmãs**, não na lista inteira;
  - `move_folder(id, position, parent=None)`: com `parent`, a pasta vai para dentro de outra, com as subpastas e as
    fontes. Recusa mover para dentro de si mesma ou de uma descendente, e passar de 3 níveis, com a mensagem em
    português;
  - `add_folder(name, color, parent="")`;
  - `delete_folder` apaga a pasta e as subpastas. As fontes de todos os níveis voltam para "Sem pasta" (ou são
    excluídas pela janela da spec 061, que recebe a contagem de todos os níveis).
- **Arquivar:** `SourceInfo.archived: bool` e `archived_at` (data). `SourceChanges` aceita `archived`. Arquivar não
  mexe na fonte nem nos fluxos: é só a tela.
- **Catálogo das fontes** (`services/source_catalog.py`, arquivo `catalogo_fontes.json` ao lado da organização):
  - por chave de uso (o valor que o Input Data grava: `vendas.csv`, `consulta:abc`…): colunas, linhas e
    `lida_em`;
  - preenchido **depois de cada execução**: para cada Input Data executado, as colunas e as linhas da saída. Só
    nomes de coluna e contagens: nenhum valor dos dados, nenhum segredo;
  - os **arquivos** também são lidos em segundo plano, um por vez, quando a lista pede (esquema e contagem de
    linhas pelo Polars, sem carregar a tabela). Fica guardado pelo tamanho e pela data do arquivo e só é lido de
    novo quando o arquivo muda;
  - `GET /api/sources/catalog` devolve o catálogo; `POST /api/sources/catalog/scan` pede a leitura dos arquivos que
    faltam e responde na hora (o resultado chega no próximo GET).
- **Rotas** (`api/routes/organization.py`): `parent` em criar e mover pasta; `archived` nas mudanças das fontes.

## B. Contas da tela, sem tela (testes no Node)

- **`data_tree.js`:** filhos de uma pasta, caminho ("Financeiro › Fechamento"), profundidade, descendentes, contagem
  das fontes com as das subpastas, se há problema dentro, o que pode ser destino de "mover para" (sem ciclos, até 3
  níveis).
- **`data_series.js`:** as séries de arquivos (RF-6621..6622):
  - o nome é partido na parte que varia: mês por extenso ou abreviado (jan, janeiro, fev…), ano e mês (2026-01,
    202601, 01-2026), data (2026-01-31), ano (2025) ou número (parte1, 01);
  - mesmo prefixo, mesmo sufixo, mesmo formato e mesmo tipo de parte: uma série, com 3 arquivos ou mais;
  - a ordem é a do calendário ou a numérica; os buracos são os meses (ou números) que faltam entre o primeiro e o
    último; o resumo é "fechamento_*.csv · 12 arquivos · jan a dez".
- **`data_filters.js`:** os filtros combinados (situação, tipo, fluxo, atualizada) e a busca ampliada: nome, nome
  original, descrição, responsável, caminho da pasta, fluxo e `coluna:` (pelo catálogo). Devolve também onde achou,
  para o destaque.

## C. Tela

- **Barra compacta** (RF-6633): busca, Lista ou Cartões, agrupamento e ordem numa linha; os filtros numa segunda linha
  que rola de lado. Os filtros novos abrem um menu com contagem; os ativos viram etiquetas com ×, mais **Limpar
  filtros**. A busca mostra "12 de 340 fontes" e destaca o trecho achado. A dica "Organize por assunto" vira uma
  linha discreta.
- **Lista** (`data_rows.js`): uma linha por fonte, de altura fixa, e só as linhas visíveis desenhadas (a lista vira
  uma sequência plana de cabeçalhos de grupo, séries e fontes, com a altura de cada uma). As colunas aparecem conforme
  a largura; o cabeçalho ordena (de novo inverte); o menu escolhe as colunas. Marcar, arrastar, menu, teclado e laço
  seguem os cartões: as funções de marcar saem de `data_folders.js` para um módulo comum (`data_pick.js`).
- **Divisória arrastável** entre a lista e o detalhe, com a largura lembrada. **Ampliar a lista**: pelo botão, ou sozinha
  quando não há fonte aberta e há 20 fontes ou mais (com menos, ficam as boas-vindas), a lista ocupa a área do
  detalhe, com todas as colunas; Esc ou clicar numa fonte volta.
- **Subpastas na lista:** recuo por nível; "Nova subpasta" no menu da pasta; arrastar o título de uma pasta para outra
  a põe dentro; **Recolher tudo** e **Abrir tudo** no menu da lista; recolhida, a pasta mostra a contagem com as
  subpastas e um ponto de alerta. **Ver só esta pasta** mostra o caminho com Voltar, e a busca e os filtros passam a
  valer só ali.
- **Séries:** uma linha "fechamento_*.csv · 12 arquivos · jan a dez" que abre como pasta, com "falta: jun" quando há
  buraco; menu com Empilhar todos no fluxo (o Union da spec 060), Marcar todos e Separar. As séries separadas e o
  agrupamento desligado ficam nas preferências.
- **Recentes:** faixa no topo com as últimas 8 abertas ou postas num fluxo; recolhível. **Arquivadas:** grupo recolhido
  no fim; fora da busca, a não ser com "incluir arquivadas". **Sugestão** de arquivar uma vez por semana, no máximo,
  com 10 ou mais fontes sem uso e sem abrir há mais de 90 dias.
- **Seletor de fonte e painel Fontes:** as pastas como árvore, com o caminho.

## D. Arquivos e tamanhos

- `data_folders.js` fica com os grupos e os cartões; saem dele a barra e os filtros (`data_toolbar.js`), o marcar
  (`data_pick.js`) e os menus de pasta (`data_folder_menu.js`). Nenhum passa de 800 linhas.
- CSS novo em `css/data_list.css`, ligado no `index.html`, nunca em `app.css` nem em `tools.css`.

## E. Conferência

- Testes de servidor: subpastas (criar, mover, ciclo, 3 níveis, nome repetido entre irmãs, excluir com todos os
  níveis), arquivar, catálogo (gravado depois da execução, arquivo lido em segundo plano e relido só quando muda,
  nenhum valor de dado gravado), organização da 0.9.8 abrindo igual.
- Testes no Node: árvore, séries (meses, anos-meses, datas, números, 2 arquivos não formam série, buracos, formatos
  diferentes não se misturam), filtros e busca.
- Mutação registrada em `mutacao.md`.
- Conferência de tela `scripts/conferir_tela_066.py` com 300 fontes de exemplo e a medida de 2.000 na Lista, nas duas
  marcas e nos dois temas.
- Guia: capítulo Dados, seção "Muitas fontes", com os prints.
