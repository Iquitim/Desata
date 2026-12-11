# Conferência com um Fabric de verdade (spec 064, RF-6452)

Roteiro manual, fora dos testes automáticos, com a conta Microsoft de quem confere. Os testes e o
`scripts/conferir_tela_064.py` usam o Fabric falso (`tests/fabric_fake.py`). Aqui o objetivo é ver o que o falso não
reproduz: o login de verdade, o tempo de resposta, a sincronização do SQL endpoint e os erros reais da Microsoft.

Anote em cada passo: **ok**, ou o que apareceu na tela (print) e o texto de "Detalhes", quando houver.

## Antes de começar

- Uma conta da organização com acesso de **leitura** a pelo menos um workspace que tenha:
  - um Lakehouse com uma tabela Delta de alguns milhares de linhas (com uma coluna de texto boa para filtrar, como
    UF ou status);
  - uma pasta na área Files com dois ou três CSV;
  - um Warehouse com uma tabela.
- De preferência, um segundo workspace **sem** acesso, ou um item que outra pessoa possa tirar o seu acesso durante
  o teste.
- O programa instalado pelo instalador (não pelo código), para valer o cofre do Windows e o executável.
- Não use dados sigilosos: os prints desta conferência não vão para o guia.

## 1. Entrar e sair (RF-6401, RF-6402)

1. Vista Dados › Adicionar › **Microsoft Fabric**. Sem conta, a janela pede para entrar e não mostra árvore.
2. **Entrar com a conta Microsoft**. O navegador abre a página da Microsoft. Escolha a conta e conclua.
   - Olhe: o programa volta sozinho, mostra o nome, o e-mail e o domínio da organização. Nenhum token na tela.
3. Feche e abra o programa. Abra o navegador do Fabric de novo.
   - Olhe: não pede login de novo.
4. Abra `%LOCALAPPDATA%` (pasta de dados do programa) e procure o arquivo do acesso do Fabric.
   - Olhe: o conteúdo é ilegível (cifrado). No Gerenciador de Credenciais do Windows há a chave do Fabric.
5. **Sair**. Olhe: a janela volta a pedir login; o arquivo e a chave somem.
6. Se a organização bloquear o aplicativo público, a mensagem do login diz para usar o ID do aplicativo próprio em
   Arquivo › Microsoft Fabric…. Confira o texto.

## 2. Navegar, buscar e colar (RF-6411..6414)

1. Entre de novo. Olhe: aparecem os workspaces que a conta vê, e nada do workspace sem acesso.
2. Abra o workspace › Lakehouse › **Tabelas**. Olhe: as tabelas aparecem; com Lakehouse com esquemas, aparece
   `esquema.tabela`.
3. Clique numa tabela. Olhe: a prévia mostra as colunas e até 100 linhas, com "OneLake · …" e o número de colunas.
   Anote quanto tempo levou.
4. Abra **Files** e a pasta com os CSV. Olhe: tamanhos e datas; ao clicar na pasta, aparece o padrão dos arquivos.
5. No portal do Fabric, abra a mesma tabela e copie o link do navegador. Cole em **Colar endereço**.
   - Olhe: vai direto à tabela, com a árvore aberta até ela.
6. Repita com a cadeia do SQL endpoint (Configurações do item › SQL endpoint) e com um caminho `abfss://…` ou
   `https://onelake.dfs.fabric.microsoft.com/…` de um arquivo.
7. Escreva parte do nome da tabela na **busca**. Olhe: acha a tabela, com o caminho.
8. Feche e abra o navegador. Olhe: a tabela usada está em **Recentes**.

## 3. Adicionar e ler no fluxo (RF-6421..6425)

1. Na tabela do Lakehouse, **Adicionar como fonte**. Olhe: a fonte abre na vista Dados com "Caminho de leitura:
   Automático" e as informações da tabela (linhas, colunas, atualizada em, versão do Delta).
2. Adicionar ao fluxo. Ligue um **Filter** básico (ex.: `uf == SP`) e depois um **Select** que deixe duas colunas.
3. Executar. No painel da caixa Input Data, olhe:
   - "OneLake · tabela de Lakehouse lida direto do OneLake";
   - "2 colunas lidas (só as usadas)" e "filtro aplicado no Fabric";
   - o número de linhas do Filter é o mesmo que no portal (`SELECT COUNT(*) … WHERE uf = 'SP'`).
4. Executar de novo, sem mudar nada. Olhe: "Sem mudanças desde …: usou o que já tinha lido", e bem mais rápido.
5. No Fabric, acrescente linhas na tabela (notebook ou pipeline). Executar. Olhe: a leitura volta a buscar, e o
   número de linhas muda.
6. Ligue a saída **F** do Filter a outra caixa. Executar. Olhe: o filtro não vai mais para a leitura e o painel diz
   por quê.
7. Troque o **Caminho** no painel para **SQL endpoint**. Executar. Olhe: "SQL endpoint" no painel e o mesmo
   resultado. Teste também um Filter em modo expressão (ex.: `[valor] > 100 AND [uf] = "SP"`).
8. **Ler de novo**. Olhe: a próxima execução lê tudo de novo.
9. Adicione a pasta de CSV como fonte e leia no fluxo. Olhe: os arquivos entram um embaixo do outro; na segunda
   execução, "0 de N arquivos baixados".
10. Uma tabela grande (milhões de linhas), se houver: olhe se a caixa estima o tamanho e pergunta antes de ler
    quando não cabe na memória (spec 053).

## 4. Warehouse e consulta escrita (RF-6426)

1. Warehouse › **Escrever a consulta**. Clique numa tabela da lista para inserir o nome. **Prévia**.
2. Escreva `DELETE FROM …` e tente a prévia. Olhe: recusado antes de ir ao Fabric.
3. Adicione a consulta como fonte e leia no fluxo.

## 5. Erros reais (RF-6441)

Para cada um, olhe a mensagem em português, o que fazer, e o texto técnico só em "Detalhes":

| Situação | Como provocar |
|---|---|
| Sem permissão | Peça para tirarem o seu acesso ao item e execute o fluxo |
| Capacidade pausada | Numa capacidade de teste (F2), pause no portal do Azure e execute |
| Tabela que não existe mais | Renomeie ou apague uma tabela de teste e execute |
| SQL endpoint sincronizando | Crie uma tabela nova no Lakehouse e leia pelo SQL endpoint logo em seguida |
| Sem internet | Desligue a rede e execute |
| Acesso vencido | Em Arquivo › Microsoft Fabric…, troque a forma de entrar e volte (o acesso é apagado); execute |

Depois de um item renomeado no portal: a fonte continua lendo (pelo ID) e o nome novo aparece.

## 6. Agendamentos e aplicativo da organização (RF-6403)

1. Agende o fluxo com a conta da pessoa. Execute pelo Agendador do Windows. Olhe: roda sem pedir nada.
2. Saia da conta e espere a próxima execução. Olhe: a janela Agendamentos mostra o aviso no topo e "Parou: o acesso
   ao Microsoft Fabric venceu…" com **Entrar de novo**.
3. Com a TI: um aplicativo no Entra ID com leitura nos workspaces. Em Arquivo › Microsoft Fabric…, escolha
   **Com o aplicativo da organização**, preencha o ID, o tenant e o segredo. Execute o agendamento.
   - Olhe: roda; o segredo não aparece em nenhum arquivo da pasta de dados nem no fluxo.

## 7. Equipe (RF-6404, RF-6442)

1. Compartilhe a fonte do Fabric num espaço da equipe. Olhe: vai sem token.
2. Outra pessoa, no próprio computador, abre o fluxo do espaço. Olhe: pede o login dela; com acesso, lê; sem acesso,
   "Sem permissão…".
3. Troque a tabela da fonte do espaço. Olhe: a mudança pede conferência (Revisar mudanças).

## 8. Nada de token em lugar nenhum

1. Depois de tudo, procure o começo do token (`eyJ0`) na pasta de dados do programa, nos fluxos salvos e no log:
   `findstr /s /m "eyJ0" "%LOCALAPPDATA%\<pasta do programa>\*"`.
   - Olhe: nenhum arquivo encontrado.

## Resultado

| Passo | Resultado | Observação |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
| 8 | | |
