# Plano da spec 064: ler dados do Microsoft Fabric

Versão 1.0.0 · 2026-12-10 · Constituição 1.10.0 (emenda do princípio IV em 6ed1df8)

## Situação de partida (conferida em 2026-12-10)

- O SQL Server hoje vai pelo **connectorx**, que não aceita o token da conta da Microsoft (há só um pedido aberto no
  projeto). O pyodbc aceita o token (`SQL_COPT_SS_ACCESS_TOKEN`), mas precisa do *ODBC Driver 17 ou 18* instalado. Neste
  computador só existe o driver antigo "SQL Server", que não aceita token, e não dá para pedir à pessoa que instale um
  driver.
- O **mssql-python** (driver oficial da Microsoft, versão estável) traz o ODBC 18 dentro do próprio pacote (cerca de
  12 MB), aceita o token em `attrs_before` e devolve o resultado em Arrow, em lotes. Há roda para o Python 3.14.
- O **deltalake** (delta-rs) ocupa **160 MB** instalado; o executável já tem 878 MB. A documentação do Fabric também
  avisa que versões do deltalake não leem tabelas com *deletion vectors*, ligadas por padrão no Fabric novo. Por isso a
  leitura do Delta é do próprio programa (seção D), com polars e pyarrow, que já estão no pacote.
- O **msal** (biblioteca da Microsoft para o login) tem menos de 1 MB e traz `requests`, `PyJWT` e `cryptography` (esta
  já está no pacote).
- O **cofre do Windows** recusa segredos com mais de cerca de 1.200 caracteres (testado: 2.000 já falha). O cache de
  tokens da Microsoft passa disso. Por isso a constituição 1.10.0 deixa o cache cifrado num arquivo da pasta de dados,
  com a chave no cofre (o mesmo desenho da chave do Mask, `connectors/secrets.installation_key`).
- O Jira (spec 030) dá o modelo de um conector de nuvem: cliente `httpx` com transporte trocável nos testes, servidor
  falso que serve tanto aos testes quanto aos prints, fonte da vista Dados com id `jira:…` e leitura no Input Data.

## Emendas da spec neste commit

- RF-6401: a **organização** mostrada é o domínio da conta (`exemplo.com.br`). O nome por extenso da organização exige
  outra permissão (Microsoft Graph), que o programa não pede.
- RF-6401: o login usa, por padrão, o mesmo aplicativo público que as bibliotecas da Microsoft usam quando nada é
  configurado (o da Azure CLI, `04b07795-8ddb-461a-bbee-02f9e1bf7b46`). Uma organização que bloqueia esse aplicativo
  informa o ID do próprio aplicativo na janela **Microsoft Fabric…**.
- RF-6403: a Microsoft não informa quando o acesso de uma pessoa vai vencer; ele cai depois de cerca de 90 dias sem uso
  ou por regra da organização. O aviso do painel dos agendamentos aparece quando o último uso do acesso tem mais de 75
  dias, e sempre que uma execução agendada parou por login vencido.
- RF-6423: no caminho do OneLake, "aplicar o filtro na leitura" quer dizer pular os arquivos e grupos de linhas que não
  podem ter linha que passe (pelas partições e pelas estatísticas mín./máx. do Delta) e filtrar o resto ainda na
  leitura. As colunas são lidas sob demanda, pedaço a pedaço, sem baixar o arquivo inteiro.
- RF-6423: o Filter só é levado para a leitura quando é a **única** caixa ligada ao Input Data e a saída **F** (o que
  não passa) não está ligada a nada. Do contrário a leitura traria só parte do que a saída F precisa.

## A. Conta (`connectors/fabric_auth.py`)

- `FabricAuth` com duas formas:
  - **Pessoa:** `msal.PublicClientApplication`, autoridade `https://login.microsoftonline.com/organizations`,
    `acquire_token_interactive` (navegador do sistema, retorno em `localhost`, PKCE). O tenant vem do próprio login
    (`tid` da identidade). Os escopos: API do Fabric (`https://api.fabric.microsoft.com/.default`), OneLake
    (`https://storage.azure.com/.default`) e SQL (`https://database.windows.net/.default`). O login pede o primeiro;
    os outros vêm em silêncio, pelo mesmo acesso.
  - **Aplicativo da organização:** `msal.ConfidentialClientApplication` com ID do aplicativo, ID do tenant e segredo
    (no cofre, chave `fabric:app`), `acquire_token_for_client`.
- O cache (`msal.SerializableTokenCache`) é gravado cifrado (Fernet) em `<dados>/fabric/acesso.bin`, com a chave no
  cofre (`fabric:chave`). **Sair da conta** apaga o arquivo, a chave e o que estiver na memória.
- `account()` devolve nome, e-mail, domínio, forma (pessoa ou aplicativo) e a data do último uso. Nada de token.
- Erros de login viram `FabricLoginNeeded` ("O acesso ao Fabric venceu. Entre de novo na vista Dados ›
  Microsoft Fabric."), nunca o texto cru do msal.
- Teste e prints: `FabricAuth` é um protocolo; os testes usam um falso. Fora do executável, a variável de ambiente do
  Fabric falso (como a do Jira) troca o login por um login falso que não abre navegador.

## B. Cliente do Fabric e do OneLake (`connectors/fabric.py`, `connectors/fabric_address.py`)

- `httpx` com transporte trocável (`_transport`), como no Jira. Só `GET` e `HEAD` (`assert_read_only`); qualquer
  outro método é recusado antes de sair.
- API do Fabric: `GET /v1/workspaces`, `/v1/workspaces/{ws}/items?type=Lakehouse|Warehouse`,
  `/lakehouses/{id}` (endereço do SQL endpoint e se o Lakehouse tem esquemas), `/lakehouses/{id}/tables`,
  `/warehouses/{id}`. Paginação por `continuationToken`; `429` espera o `Retry-After`.
- OneLake (API DFS do ADLS): listar `GET https://onelake.dfs.fabric.microsoft.com/{ws}?resource=filesystem&directory=…`
  (com `x-ms-continuation`), ler `GET …/{ws}/{item}/{caminho}` com `Range`, e `HEAD` para tamanho, data e ETag. IDs nos
  endereços, não nomes, para sobreviver a renomear.
- `fabric_address.parse(texto)` (RF-6414), função pura: link do portal (`/groups/{ws}/lakehouses/{id}` e
  `/warehouses/{id}`, com tabela ou arquivo quando o link tiver), cadeia do SQL endpoint, `abfss://ws@onelake…/item/…`
  e `https://onelake.dfs…/ws/item/…` (com nomes ou IDs, `Tables/esquema/tabela` ou `Files/…`). Endereço de fora do
  Fabric: mensagem com os formatos aceitos.
- Erros (RF-6441), em `FabricError` com `detalhes` sem token: 401 → login; 403 → sem permissão (no workspace ou na
  tabela); 404 → não existe mais; `CapacityNotActive`/capacidade pausada → "A capacidade do Fabric deste workspace
  está pausada. Peça a quem administra para retomá-la."; tabela que o SQL endpoint ainda não mostra → sincronizando;
  falha de rede → sem internet.

## C. Navegar e achar (`api/routes/fabric.py`, `connectors/fabric_browse.py`)

- Rotas: conta (ver, entrar, sair, aplicativo da organização), workspaces, itens de um workspace, tabelas de um item,
  pasta da área Files, colar endereço, busca, recentes e prévia.
- Tabelas de Lakehouse: pela API (`/tables`); Lakehouse com esquemas: pela listagem do OneLake (`Tables/esquema/tabela`).
  Tabelas de Warehouse: pelo SQL endpoint (`INFORMATION_SCHEMA.TABLES` e linhas por `sys.partitions`). Número de linhas
  e última atualização: do log do Delta quando a tabela é Delta, do SQL quando é Warehouse.
- Busca (RF-6412): nos workspaces já abertos nesta sessão (o que foi listado fica na memória), por nome, com o caminho.
  Recentes em `<dados>/fabric/recentes.json` (IDs e nomes, nunca dados).
- Prévia (RF-6413): 100 linhas e as colunas com o tipo em português, pelo caminho que a leitura usaria.

## D. Leitura do Delta (`connectors/delta_log.py`, `connectors/delta_read.py`)

- Fonte de arquivos abstrata (`listar`, `ler(caminho, início, fim)`, `tamanho`): OneLake na vida real, pasta local nos
  testes. O leitor não sabe de onde vêm os bytes.
- **Log:** `_delta_log/_last_checkpoint`, checkpoint em Parquet (inteiro ou em partes) e os JSON depois dele; aplica
  `add`/`remove`, `metaData` e `protocol`. Versão e data da tabela vêm do último commit.
- **Recursos do leitor:** aceita `deletionVectors`, `columnMapping` (nome e id) e `timestampNtz`. Tabela com recurso que
  o programa não lê (por exemplo, checkpoint v2) não falha: a fonte vai pelo SQL endpoint e a caixa diz por quê.
- **Deletion vectors:** bitmap "roaring" no formato do Delta (embutido, por UUID em Z85 ou por caminho), lido pelo
  próprio programa; as linhas apagadas saem pela posição.
- **Colunas sob demanda:** cada Parquet é aberto pelo `pyarrow` sobre um arquivo virtual que lê por faixas (`Range`),
  com blocos de 1 MB guardados na memória da leitura. Só o rodapé e os pedaços das colunas pedidas são baixados.
  Arquivo pequeno (até 8 MB) vai num pedido só.
- **Pular o que não serve:** partições e estatísticas mín./máx./nulos do `add.stats` pulam arquivos; as do rodapé do
  Parquet pulam grupos de linhas. O que sobra é filtrado com polars ainda na leitura.
- **Tipos** (RF-6427): `decimal(p,s)` → Decimal(p,s); `date` → Date; `timestamp` → Datetime(µs, UTC); `timestamp_ntz`
  → Datetime(µs); inteiros, `float`/`double`, `boolean`, `string` e `binary` diretos; `struct`, `array` e `map` → texto
  em JSON, com a nota "colunas convertidas em texto: …".

## E. SQL endpoint (`connectors/fabric_sql.py`)

- `mssql_python.connect` com o servidor do item, o banco (nome do item), `Encrypt=yes`, `ApplicationIntent=ReadOnly` e o
  token em `attrs_before[1256]` (UTF-16-LE com o tamanho na frente). Nada de usuário e senha.
- Consultas montadas com o `sqlglot` em T-SQL: colunas pedidas, `WHERE` com o Filter levado (a mesma tradução da
  exportação para SQL, spec 027), `TOP 100` na prévia, `COUNT_BIG(*)` na estimativa. A consulta escrita pela pessoa
  passa por `ensure_read_only` (só `SELECT` e `WITH`) e roda sem mudança.
- Resultado em lotes Arrow, gravados em Parquet no cache (grande volume) ou juntados na memória.
- Nos testes, o mesmo protocolo é atendido por um SQL endpoint falso com DuckDB: a consulta T-SQL é traduzida pelo
  `sqlglot` e roda sobre as tabelas do Fabric falso. O que o teste confere é a consulta que sairia (colunas, `WHERE`,
  `TOP`).

## F. Fontes do Fabric e o fluxo (`connectors/fabric_model.py`, `connectors/fabric_store.py`, `nodes/fabric_read.py`)

- `FabricSource`: `id`, `nome`, `tipo` (`tabela`, `arquivo`, `pasta`, `consulta`), `workspace` e `item` (ID, nome e
  tipo), `tabela` (esquema e nome), `caminho` (Files), `consulta`, `caminho_leitura` (`auto`, `onelake`, `sql`) e as
  opções de leitura de arquivo e de pasta (as do Input Data e do Input Folder). Fonte da vista Dados com id `fabric:…`.
- Renomear no Fabric (RF-6421): a leitura acha pelo ID; o nome novo é gravado na fonte e a nota da leitura diz o nome
  antigo e o novo.
- **Caminho escolhido** (RF-6422): tabela de Lakehouse → OneLake; tabela de Warehouse e consulta → SQL endpoint;
  recurso do Delta que o programa não lê → SQL endpoint. A caixa mostra o caminho e o motivo; `caminho_leitura` força
  o outro.
- **Colunas e filtro na leitura** (RF-6423): `engine/fabric_pushdown.py` usa `unused_columns.used_columns` (spec 053)
  para as colunas e olha a caixa de baixo para o Filter (regras na emenda acima). O Filter básico e o de expressão
  que a exportação para SQL entende vão; os outros ficam na caixa Filter, e a nota diz por quê.
- **Estimativa** (RF-6424): Delta pela soma do tamanho dos arquivos que sobram, na proporção das colunas pedidas;
  SQL pela contagem. Entra no `estimate_input` do Input Data e segue as regras da memória (spec 053). No grande volume,
  a leitura grava Parquet no cache e segue em partes.
- **Sem mudanças** (RF-6425): o resultado fica em `<cache>/fabric/<resumo>.parquet`, com o resumo da fonte, da versão
  do Delta, das colunas e do filtro. Mesma versão: usa o que já leu e diz "sem mudanças desde 08/12 14:30". **Ler de
  novo** apaga o resumo daquela fonte.
- **Arquivos e pastas** (RF-6431..6433): o arquivo é baixado para `<cache>/fabric/arquivos/…` com ETag, data e tamanho;
  igual ao que já está lá, não baixa de novo. Arquivo grande vai em partes, com o andamento na caixa. A leitura usa os
  mesmos leitores do Input Data e do Input Folder sobre a cópia local.
- **Equipe** (RF-6404, RF-6442): a fonte do Fabric vira definição compartilhada (spec 048), sem token e sem segredo;
  `fabric` entra nas partes sensíveis (`team/trust_diff.py`): mudar workspace, item, tabela, caminho ou consulta pede
  conferência.
- **Agendamentos** (RF-6403): a execução sem ninguém na frente não abre navegador; com acesso de pessoa vencido, para
  com "acesso vencido" e o painel mostra **Entrar de novo**. O aviso dos 75 dias vem da data do último uso.

## G. Tela

- Vista Dados › **Adicionar › Microsoft Fabric** e Database Input › **Conectar ao Fabric** abrem o **navegador do
  Fabric** (`fabric_browser.js`):
  - conta no topo (**Entrar com a conta Microsoft**, nome, e-mail, domínio, **Sair**);
  - campo **Colar endereço** e busca;
  - árvore à esquerda: workspaces › Lakehouses e Warehouses › Tabelas e Files;
  - prévia à direita: colunas com o tipo em português e 100 linhas;
  - botão **Adicionar como fonte**. Na tabela, a opção **Escrever a consulta** abre o editor de SQL com a lista de
    tabelas para inserir.
- No painel da caixa Input Data de uma fonte do Fabric: o caminho e o motivo, "3 de 20 colunas lidas", "filtro aplicado
  no Fabric", "sem mudanças desde…", **Ler de novo** e o seletor do caminho (Automático, OneLake, SQL endpoint).
- Janela **Microsoft Fabric…** no menu Arquivo: a conta, o aplicativo da organização (ID do aplicativo, ID do tenant e
  segredo) e o ID de aplicativo próprio para o login de pessoa.
- Agendamentos: o aviso do RF-6403 e **Entrar de novo**.
- CSS novo em `css/fabric.css`.

## H. Pacote

- Dependências: `msal` e `mssql-python`. PyInstaller: as bibliotecas binárias do `mssql_python` e do
  `mssql_python_odbc` (o driver ODBC 18 vai junto) e os certificados. Tamanho medido antes e depois.
- Teste do congelado: importar, carregar o driver e tentar conectar num endereço que não responde (o erro tem de ser
  de rede, não de driver faltando); ler um Delta do Fabric falso.

## Riscos

| Risco | O que fazer |
|---|---|
| A organização bloqueia o aplicativo público padrão | ID de aplicativo próprio na janela Microsoft Fabric…; a mensagem do erro diz isso |
| O driver do mssql-python não sobe no executável | Teste do congelado na T01, antes de construir em cima dele |
| Recurso do Delta que o programa não lê | Cai no SQL endpoint com o motivo (seção D); o roteiro da conferência traz uma tabela com deletion vectors |
| Muitos pedidos pequenos na leitura por faixas | Blocos de 1 MB, arquivo pequeno num pedido só, pedidos em paralelo (até 8) |
| O SQL endpoint atrasado em relação ao Lakehouse | Lakehouse vai pelo OneLake; a nota "sincronizando" quando o SQL ainda não vê a tabela |

## Testes (RF-6451..6453)

- `tests/fabric_fake.py`: API do Fabric, OneLake (listar, `HEAD`, `GET` com `Range`) e o login falso; serve aos testes
  pelo transporte do `httpx` e aos prints como servidor local. Recusa qualquer método de escrita (o teste confere).
- `tests/delta_build.py`: monta tabelas Delta de verdade (Parquet + log), com checkpoint, partições, estatísticas,
  column mapping e deletion vectors, para o leitor e para o falso.
- Cobertura: navegar, colar endereço (cada formato e o erro), os dois caminhos, colunas e filtro na leitura (com a
  consulta que sairia e os arquivos pulados), versão repetida, arquivo e pasta sem baixar de novo, cada erro do
  RF-6441, renomear, e o **teste do token**: executa os fluxos, a prévia e as rotas e procura o token em arquivos de
  fluxo, logs, respostas da API e na pasta de dados (só o `acesso.bin` cifrado pode conter o acesso).
- `scripts/conferir_tela_064.py` nas duas marcas; `specs/064-fabric/conferencia.md` com o roteiro para um Fabric de
  verdade.
