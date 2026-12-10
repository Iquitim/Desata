# Spec 064: ler dados do Microsoft Fabric de forma simples

Status: Em andamento · Versão 1.0.0 · Criada: 2026-12-09 · Emendada: 2026-12-10 (plano)

## Contexto

Pedido do usuário em 2026-12-09, para a 1.0.0:

> 5) Permitir leitura simplificada de uma forma inteligente de dados do fabric.

Decisão do usuário (2026-12-09): os **dois** acessos.
- O **SQL endpoint** do Lakehouse ou do Warehouse, para as tabelas.
- Os **arquivos do OneLake**: as tabelas Delta e os arquivos soltos da área Files do Lakehouse.

Os dois usam a conta corporativa da Microsoft (Entra ID).

Situação conferida em 2026-12-09:
- O Fabric aparece no programa só como **destino** do SQL gerado (dialetos T-SQL e Spark SQL, spec 027).
- Para ler do Fabric hoje, é preciso criar uma conexão SQL Server (ou ODBC) com o endereço do SQL endpoint. Isso pede
  saber o endereço, o nome do banco e a autenticação certa, e só funciona com usuário e senha, o que o Fabric não usa:
  ele usa a conta da Microsoft com o login no navegador.
- Os arquivos do OneLake só podem ser lidos se a pessoa sincronizar a pasta no computador, por fora do programa.

## Princípios desta spec

- **Entrar uma vez, achar sem saber o endereço.** A pessoa entra com a conta da Microsoft e navega pelo que já
  enxerga no Fabric: workspaces, Lakehouses, Warehouses, tabelas e arquivos. Ela não digita servidor, banco nem
  caminho.
- **Colar o que tiver na mão.** Um link do portal do Fabric, a cadeia do SQL endpoint ou um caminho do OneLake
  (`abfss://…`, `https://onelake…`) leva direto à tabela ou ao arquivo.
- **Ler pouco.** Ler só as colunas e as linhas que o fluxo usa, estimar o tamanho antes e não baixar de novo o que não
  mudou.
- **Só leitura e segredo no cofre**, como todo conector (constituição, princípio IV). Nada é gravado no Fabric. O
  token de acesso fica no cofre do Windows e nunca vai para o fluxo, para um arquivo ou para o log.

## Requisitos

### A. Entrar com a conta

| ID | Requisito |
|---|---|
| RF-6401 | **Conectar ao Fabric** (na vista Dados e no Database Input) abre o login da Microsoft no navegador, com a conta corporativa. O programa descobre sozinho o tenant pela conta. Depois do login, a tela mostra o nome da conta e da organização (o domínio da conta, como `exemplo.com.br`). O login usa, por padrão, o aplicativo público que as bibliotecas da Microsoft usam; a organização que o bloqueia informa o ID do próprio aplicativo. |
| RF-6402 | O acesso fica guardado no cofre do Windows, para não pedir login a cada execução. **Sair da conta** apaga o acesso guardado. Quando o acesso expira, a próxima leitura pede o login de novo e diz por quê, sem quebrar o fluxo com um erro técnico. |
| RF-6403 | Para **agendamentos**, que rodam sem ninguém na frente, há a opção de entrar com um **aplicativo da organização** (ID do aplicativo, ID do tenant e segredo, com o segredo no cofre). Um agendamento com acesso de pessoa que vai expirar avisa antes, no painel dos agendamentos: a Microsoft não informa a data, então o aviso vem quando o último uso do acesso passa de 75 dias (ele cai por volta dos 90 dias sem uso) e sempre que uma execução agendada parou por login vencido. |
| RF-6404 | A conexão do Fabric pode ser compartilhada no espaço da equipe como as outras conexões (spec 048): vai sem token e sem segredo, e cada pessoa entra com a própria conta. |

### B. Navegar e achar

| ID | Requisito |
|---|---|
| RF-6411 | O navegador do Fabric mostra os **workspaces** da pessoa e, em cada um, os **Lakehouses** e **Warehouses**. Em cada item, mostra as **tabelas** (com esquema, número de linhas e data da última atualização, quando o Fabric informa) e, no Lakehouse, a área **Files** com pastas e arquivos. |
| RF-6412 | Uma busca acha tabelas e arquivos pelo nome em todos os workspaces abertos, com o caminho ("Vendas › lh_vendas › dbo.pedidos"). Os últimos itens usados ficam no topo. |
| RF-6413 | Escolher uma tabela mostra a **prévia**: as colunas com o tipo em português e as primeiras 100 linhas, lidas sem trazer a tabela inteira. |
| RF-6414 | **Colar um endereço:** um campo aceita o link do portal (`app.fabric.microsoft.com/groups/…/lakehouses/…`), a cadeia do SQL endpoint (`….datawarehouse.fabric.microsoft.com`), um caminho `abfss://…@onelake.dfs.fabric.microsoft.com/…` ou `https://onelake.dfs.fabric.microsoft.com/…`. O programa leva ao workspace, item, tabela ou arquivo certo. Se o endereço não for do Fabric, diz o que esperava. |

### C. Ler tabelas

| ID | Requisito |
|---|---|
| RF-6421 | A tabela escolhida vira uma fonte da vista Dados e uma caixa **Input Data** do tipo Fabric. O fluxo guarda o workspace, o item e a tabela pelo ID e pelo nome. Se o item for renomeado no Fabric, o fluxo continua achando pelo ID. |
| RF-6422 | **Caminho escolhido sozinho:** a tabela de Lakehouse é lida direto do OneLake (Delta), que é mais rápido e não depende da sincronização do SQL endpoint. A tabela de Warehouse, ou uma consulta SQL escrita pela pessoa, vai pelo SQL endpoint. A caixa mostra qual caminho usou e por quê, e a pessoa pode forçar o outro. |
| RF-6423 | Lê só as **colunas que o fluxo usa** (a mesma regra de "Colunas lidas sem uso", spec 053). Um **Filter** logo depois da caixa, com condição que o Fabric entende, é aplicado na leitura: cláusula WHERE no SQL endpoint, ou partições e estatísticas do Delta. A caixa mostra "filtro aplicado no Fabric". No caminho do OneLake, isso quer dizer pular os arquivos e grupos de linhas que não podem ter linha que passe (partições e estatísticas do Delta) e filtrar o resto ainda na leitura; as colunas são lidas por faixas, sem baixar o arquivo inteiro. O Filter só vai para a leitura quando é a única caixa ligada ao Input Data e a saída F não está ligada. |
| RF-6424 | Antes de ler, a caixa **estima o tamanho**, pelos metadados do Delta ou pela contagem no SQL endpoint, e segue as regras da memória (spec 053): pergunta quando não cabe e lê em partes no modo grande volume. |
| RF-6425 | **Não baixa de novo o que não mudou:** a tabela Delta tem versão. Se a versão é a mesma da última leitura e as colunas e o filtro são os mesmos, a caixa usa o que já leu e diz "sem mudanças desde 08/12 14:30". **Ler de novo** força a leitura. |
| RF-6426 | Há também a opção **Escrever a consulta**, no SQL endpoint, com a mesma trava de só leitura das conexões de banco (só SELECT e WITH) e a lista das tabelas do item para inserir nomes. |
| RF-6427 | Os tipos do Fabric viram os tipos do programa sem perder informação: decimal com escala certa, data, data e hora (spec 062), texto, booleano. Um tipo sem equivalente vira texto, e a nota da leitura diz quais colunas foram convertidas. |

### D. Ler arquivos do OneLake

| ID | Requisito |
|---|---|
| RF-6431 | Um arquivo da área Files (CSV, texto, Excel, Parquet, JSON) é lido como no Input Data, com as mesmas opções: separador, codificação, aba do Excel, linha do cabeçalho e formato de número. |
| RF-6432 | Uma pasta da área Files é lida como no **Input Folder** (spec 033): todos os arquivos do mesmo tipo empilhados, com a coluna do nome do arquivo opcional e o aviso das colunas diferentes. |
| RF-6433 | Um arquivo que não mudou (mesma data e tamanho no OneLake) não é baixado de novo. Um arquivo grande é baixado em partes, com o progresso. |

### E. Falhas claras

| ID | Requisito |
|---|---|
| RF-6441 | Os erros comuns têm mensagem em português e o que fazer: sem permissão no workspace ou na tabela; **capacidade pausada**; tabela que não existe mais; SQL endpoint ainda **sincronizando** (a tabela nova não aparece por alguns minutos); sem internet; e login expirado. Nenhum erro mostra o token, nem o texto técnico cru como mensagem principal (o texto técnico fica em "Detalhes"). |
| RF-6442 | Mudar o workspace, o item ou a tabela de uma fonte do Fabric compartilhada pela equipe é **mudança sensível** (constituição, princípio VIII): quem usa confere antes de executar. |

### F. Conferência e guia

| ID | Requisito |
|---|---|
| RF-6451 | Os testes usam um **Fabric falso** local (REST, SQL endpoint e OneLake simulados), como o Jira falso dos prints, e nenhum teste acessa a internet. Cobrem: navegar, colar endereço, os dois caminhos de leitura, colunas e filtro aplicados na leitura, a versão Delta repetida, arquivos e pasta, e cada erro do RF-6441. |
| RF-6452 | Um roteiro manual de conferência com um Fabric de verdade (com a conta do usuário, fora dos testes automáticos) fica em `specs/064-fabric/conferencia.md`, com o que olhar em cada passo. |
| RF-6453 | O guia ganha a seção "Microsoft Fabric": entrar, navegar, colar um link, o caminho escolhido, o filtro aplicado no Fabric e os arquivos do OneLake, com prints gerados com o Fabric falso. Os prints não mostram nome de organização, tenant nem e-mail real. |

## Fora do escopo

- Gravar no Fabric (tabelas, arquivos ou notebooks). O conector é só leitura.
- Modelos semânticos do Power BI (DAX) e KQL (Eventhouse). Podem vir numa spec futura.
- Atalhos (shortcuts) do OneLake para outras nuvens. São lidos se o Fabric os servir como tabela ou pasta comum, mas
  sem tratamento próprio.

## Critérios de aceite

1. Com o Fabric falso, entrar, abrir um workspace, escolher a tabela de um Lakehouse e ver a prévia, sem digitar
   endereço nenhum.
2. Colar o link do portal de uma tabela leva à mesma tabela.
3. Num fluxo com Input Data do Fabric → Select (3 de 20 colunas) → Filter `uf = 'SP'`, a leitura pede só 3 colunas e
   aplica o filtro no Fabric. A caixa mostra os dois fatos.
4. Executar duas vezes sem mudar a tabela não baixa de novo na segunda vez.
5. Nenhum token aparece no arquivo do fluxo, nos logs ou nas respostas da API (teste automatizado procura).
