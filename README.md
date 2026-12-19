<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/marca-desata/desata-horizontal-fundo-escuro.png">
    <img src="docs/marca-desata/desata-horizontal.png" alt="Desata" width="360">
  </picture>
</p>

<p align="center"><em>Desate a complexidade. Conecte possibilidades.</em></p>

<p align="center">
  <strong>Fluxos de dados visuais, no seu computador, sem programar.</strong><br>
  Arraste caixas, ligue com fios, clique em Executar e veja o resultado de cada etapa.
</p>

<p align="center">
  <a href="https://github.com/Iquitim/Desata/releases/latest"><strong>⬇ Baixar para Windows</strong></a>
  &nbsp;·&nbsp;
  <a href="docs/guia/Desata-Guia-do-Produto.pdf">📘 Guia do Produto (PDF)</a>
  &nbsp;·&nbsp;
  <a href="#início-rápido">⚙ Rodar a partir do código</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="src/prodata/web/manual/img-escuro/overview.png">
  <img src="src/prodata/web/manual/img/overview.png" alt="O Designer da Desata: o fluxo no centro, as ferramentas à esquerda, o resultado da caixa à direita e os gráficos embaixo">
</picture>

## O problema

Todo mês é a mesma coisa. Alguém exporta três planilhas do sistema, cola numa quarta, arruma as colunas na mão,
arrasta um PROCV, ajusta o filtro e monta o gráfico para a reunião. Na reunião, aparece a pergunta: *"de onde veio
esse número?"* E ninguém sabe dizer direito, porque a lógica ficou espalhada por abas, fórmulas e na cabeça de quem fez.

O PROCV não avisa quando perde linhas. Um espaço invisível faz o cliente sumir do total. No mês seguinte, tudo de
novo, do zero. As saídas de costume também têm custo: programar em Python ou SQL exige quem saiba; ferramentas de
pipeline profissionais são caras e muitas vezes mandam os dados para a nuvem.

## Como a Desata resolve

Em vez de fórmulas espalhadas, você monta um **fluxo**: caixas ligadas por fios, cada uma fazendo uma coisa. Uma lê o
arquivo, outra limpa, outra cruza, outra resume, outra desenha o gráfico. O fluxo fica salvo e, no mês seguinte, é
trocar o arquivo e clicar em **Executar**.

| Na planilha | Com a Desata |
|---|---|
| Refazer o mesmo relatório todo mês, copiando e colando | Trocar o arquivo e clicar em Executar |
| PROCV que quebra ou some com linhas sem avisar | Join que mostra o que casou e o que ficou sem par |
| "De onde veio esse número?" | Clicar na caixa e ver os dados daquela etapa |
| Espaço invisível e vazio descobertos na reunião | Perfil de qualidade que aponta o problema antes |
| A lógica fica na cabeça de quem fez | Um desenho que qualquer um lê, e o mesmo processo em SQL para o time de dados |
| Enviar um print do gráfico | Dashboard em imagem ou em HTML, com filtros que funcionam no arquivo |

<table>
  <tr>
    <td align="center" width="25%"><h3>49</h3>ferramentas prontas, da leitura de dados ao Machine Learning</td>
    <td align="center" width="25%"><h3>0</h3>linhas de código no uso do dia a dia</td>
    <td align="center" width="25%"><h3>1</h3>clique para refazer o processo inteiro com dados novos</td>
    <td align="center" width="25%"><h3>100%</h3>do processamento no seu computador, sem nuvem</td>
  </tr>
</table>

### 1 · Traga os dados

CSV, Excel, Parquet, JSON, pastas inteiras de arquivos, bancos de dados (para leitura), APIs, Jira, dados públicos do
Brasil e até PDFs. A vista **Dados** mostra cada fonte com a prévia, a qualidade das colunas e onde ela é usada.
CSV brasileiro (`;` e vírgula decimal) funciona sem configurar nada.

<img src="src/prodata/web/manual/img/dados-vista.png" alt="A vista Dados: as fontes à esquerda; a prévia e a qualidade das colunas à direita">

**PDF vira tabela:** marque no documento o valor ou a tabela, e a coluna nasce na hora. A Desata aprende onde achar
o dado ("à direita de 'Total líquido'") e testa nos outros PDFs da pasta.

<img src="src/prodata/web/manual/img/pdf-editor.png" alt="O leitor de PDF: os campos marcados no documento e o resultado em tabela ao lado">

### 2 · Monte o fluxo e entenda cada passo

Cada caixa explica o que faz com os seus dados de verdade. O Join mostra quantas linhas casaram e quantas ficaram
sem par; nada some em silêncio. E dá para ver onde está o peso: tempo, memória e linhas de cada caixa, com o aviso
quando um cruzamento multiplica as linhas.

<table>
  <tr>
    <td width="30%" valign="top"><img src="src/prodata/web/manual/img/explain-join.png" alt="Como funciona o Join: 40 só na esquerda, 368 casaram, 136 só na direita"></td>
    <td valign="middle"><img src="src/prodata/web/manual/img/desempenho-caixa.png" alt="Desempenho nas caixas: tempo, memória e linhas de cada etapa, com o ×3 em vermelho onde o Join multiplicou as linhas"></td>
  </tr>
</table>

### 3 · Mostre e repita

O resultado vira um **dashboard** com KPIs, gráficos, Pareto e diagramas, exportado em imagem, GIF ou HTML com filtros
que funcionam no arquivo. O fluxo pode ser agendado no Windows, compartilhado com amostra dos dados (com as colunas
pessoais mascaradas) ou guardado numa pasta da equipe, com versões e papéis.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="src/prodata/web/manual/img-escuro/dash-edit.png">
  <img src="src/prodata/web/manual/img/dash-edit.png" alt="O Dashboard em edição: KPIs, Pareto, rosca, Venn e barras">
</picture>

### Feito para confiar

- **Tudo local:** os dados não saem do computador; os conectores de banco só leem e as senhas ficam no cofre do Windows.
- **Nada some sem aviso:** leitura que nunca vira vazio em silêncio, Join com o que ficou sem par, avisos de qualidade.
- **Aguenta o tamanho:** motor colunar (Polars, DuckDB e Apache Arrow), tabelas maiores que a memória e caixas
  rodando ao mesmo tempo, com limites de tempo e memória e o **Continuar de onde parou**.
- **Para quem é:** analistas, controladoria, comercial e operações, gente que quer sair da planilha frágil sem virar
  programador. E o time de dados recebe o mesmo processo em SQL.

## Tudo o que ele faz

<details>
<summary><strong>A lista completa de recursos</strong> (clique para abrir)</summary>

A Desata é uma plataforma visual de pipelines de dados: monte fluxos arrastando ferramentas em um canvas, conecte
entradas e saídas, execute e inspecione o resultado de cada etapa. O motor é colunar (Polars + DuckDB + Apache Arrow)
e roda localmente.

- **Ingestão** de CSV, Excel (inclusive `.xlsb`), Parquet, JSON/JSON Lines e Arrow, com detecção
  automática de formato, encoding (UTF-8, Windows-1252…), delimitador e
  separador decimal — CSVs brasileiros (`;` e vírgula decimal) funcionam sem
  configuração. Em planilhas, a prévia mostra as **abas** como guias e permite
  **pular linhas e colunas** quando a tabela não começa em A1.
- **Manual dentro do programa** (`?` ou `F1`): o guia ao lado do trabalho, com busca, imagens no tema da tela,
  "Mostrar onde fica" e exemplos para experimentar. **Ctrl+K** acha ferramenta, ação, caixa, fonte ou capítulo.
- **Modo foco** (`F11`), painéis recolhidos em faixa e editor de fórmula em janela larga (**Expandir**).
- **Vista Dados**: a primeira tela reúne arquivos, pastas de arquivos, dados públicos do Brasil, leitores de PDF,
  consultas, APIs, Jira, conexões e constantes (sem nada aberto, **Comece por aqui** mostra as sete origens), com situação, prévia, qualidade das colunas e o **mapa de onde cada fonte é usada** nos
  fluxos da biblioteca. Antes de excluir uma fonte em uso, a tela lista o que deixa de funcionar.
- **Organização das fontes**: pastas por assunto (arrastar; marcar várias com Ctrl, Shift ou o retângulo do
  mouse), nome de exibição sem quebrar os fluxos, descrição e responsável, fixadas no topo, filtros "Com problema" e
  "Sem uso" e o agrupamento por fluxo.
- **Pasta de arquivos**: todos os arquivos de um padrão (`vendas_*.xlsx`) numa tabela só, que inclui
  sozinha os arquivos novos, ou cada arquivo como uma fonte separada. A pasta é lida onde está. Dá para **soltar a
  pasta** do Explorer na vista Dados ou no Designer, e o quadro **Na pasta** mostra os tipos e os nomes parecidos que
  há nela, com o padrão já ajustado e um clique para usar.
- **Várias fontes de uma vez**: marque fontes no painel ou na janela Escolher a fonte do Input Data (Ctrl, Shift, Shift+↓ ou segurando e arrastando o mouse) e insira ou arraste todas juntas; **Como
  colocar no fluxo?** mostra o desenho de cada forma (caixas separadas numa etapa, Union, Join ou Multiple Join), com
  a ordem e a chave sugerida.
- **Leitor de PDF**: marque no próprio documento o valor ou a tabela e veja a coluna nascer na hora,
  com o valor convertido e o original ao lado. O Desata aprende onde achar o dado ("à direita de
  'Total líquido'"), testa nos outros PDFs da pasta e mostra o impacto de cada mudança com desfazer.
  Tabelas que vão até onde você marcou, com bordas e guias arrastáveis, em várias páginas, linhas quebradas,
  campos ambíguos (nenhum valor escolhido em silêncio),
  correção só num documento e "de onde veio" em um clique. Extrações salvas: reaproveitar, copiar, exportar,
  importar e excluir. Documentos um a um: tirar um PDF da fonte sem apagar o arquivo, trazer de volta e
  adicionar outros. O PDF é lido num processo separado, com tempo e memória limitados, sem executar
  conteúdo ativo. O exemplo traz três relatórios reais da Receita Federal com a extração pronta.
- **Vírgula ou ponto**: em Exibir → Números, os números aparecem como 1.234,56 ou 1,234.56 em toda
  a tela, no dashboard e no HTML exportado. O Output Data em CSV escolhe o próprio separador decimal.
- **Regex sem expressão regular**: marque o trecho num valor de verdade ("10/2026" em "NF 10/2026") e a caixa
  monta as peças ("2 dígitos, uma barra, 4 dígitos"), mostra onde achou em cada linha e deixa cada peça virar coluna.
  Peças prontas para data, CPF, CNPJ, CEP, e-mail, telefone e valor; a expressão fica no Avançado.
- **Datas do seu jeito**: escreva `07/08/2026`, `'2026-08-07'` ou `jul/26` numa fórmula e aparece "Você quis
  dizer 7 de agosto de 2026?", com a forma certa (`ToDate('2026-08-07')`) a um clique, sem trocar nada sozinho. Com
  hora também (`ToDateTime`), e ano com dois dígitos. O Filter básico ganha calendário (com hora opcional em data e
  hora) e compara data com data, nunca texto com texto.
- **Fluxo em outro computador**: o que falta aparece de cara (selo vermelho na aba Dados, seção "Faltam neste
  computador" e a caixa em vermelho), com a ação para resolver cada fonte. "Salvar com amostra dos dados" leva uma
  amostra de 100, 500 ou 1.000 linhas por fonte (5 MB no total), com as colunas pessoais já marcadas para mascarar e
  prévia mascarada. Onde a fonte não existe, o fluxo roda com a amostra, marcada em laranja na caixa e na vista Dados.
  Fonte que é arquivo vinculado ganha aviso para quem compartilha e para quem recebe (o caminho nunca vai no arquivo).
  Caminhos, senhas e conexões nunca vão no arquivo.
- **Espaço da equipe** (opcional): uma pasta da rede, do OneDrive ou do SharePoint vira o lugar dos fluxos do time,
  sem servidor e sem conta nova. Papéis (Leitor, Editor, Publicador, Administrador), quem está editando e modo só
  leitura, versões com o autor, "Atualizado por" com Recarregar, conflito sem sobrescrever (as duas versões ficam),
  cópias de conflito da sincronização viradas versões, versão oficial assinada por um Publicador e agendamentos que
  rodam só a oficial, visíveis para o time, com Assumir. Cada versão e a lista de membros são assinadas (Ed25519, chave
  no cofre do Windows): fluxo mexido fora do programa não executa, e papel não se forja editando arquivo. Mudanças
  sensíveis de um colega (arquivos, banco, APIs, SQL) pedem conferência só do que mudou. Constantes, conexões,
  consultas e APIs da equipe (sem senha: cada pessoa digita a sua uma vez, no próprio cofre), comentários nas caixas
  com Responder e Resolver, e Juntar as duas caixa por caixa quando duas pessoas salvam o mesmo fluxo. Quem usa só no
  próprio computador não vê nada disso.
- **Recomendações de limpeza**: o Perfil de uma caixa aponta espaço sobrando, número (brasileiro ou estrangeiro, reconhecido
  pela coluna) ou data guardados como texto
  (com os valores que impedem, como "N/D"), maiúsculas diferentes, texto vazio e linhas repetidas; Corrigir mostra o
  antes e depois e insere a ferramenta certa já configurada, com Desfazer. Nada é corrigido sozinho.
- **Atualizar pelo próprio programa** (1.0.2): o botão **Buscar atualização** confere a versão mais nova publicada no
  GitHub, mostra em cartões o que mudou, baixa, confere o arquivo (SHA-256), instala e reabre, e só consulta a internet
  quando você clica. A versão portátil mostra as mudanças e leva à página para baixar.
- **Marcar fontes com o mouse e o modelo guardado na abertura** (1.0.2): na janela **Escolher a fonte**, as caixinhas
  marcam com o mouse e arrastar soma às já marcadas. O modelo treinado e guardado é usado logo na abertura, sem o aviso
  falso de "outra versão do programa".
- **Análise preventiva das consultas e DateTime em fila** (1.0.1): análise preventiva de SQL e limites de execução,
  complementados por permissões de leitura e controles do banco de dados. Cada consulta é lida como o banco dela leria
  (textos, nomes e comentários), e o que a análise reconhece como capaz de mexer no banco não é enviado, inclusive
  num comentário: mais de uma instrução, escrita, funções com efeito, travas de escrita, `OPENQUERY` com escrita. Consulta
  pesada ganha aviso com o jeito de resolver, o selo muda enquanto se escreve, a janela **Segurança das consultas**
  confere as salvas sem acessar o banco, e cada conexão tem **tempo e linhas máximos** e **Exigir filtro ou limite**.
  Trava nativa contra sobrecarga: **10 minutos** de tempo máximo em toda conexão (as antigas também, com aviso), no
  máximo **2 consultas ao mesmo tempo** por banco, e **Parar cancela a consulta no servidor** (PostgreSQL, SQL Server e
  Fabric). O **Microsoft Fabric** segue as mesmas regras, com o selo no editor. A caixa **Python** mostra as
  **bibliotecas** que o código usa, com **Instalar** na que falta, e **Exibir › Datas** mostra datas no modelo do
  **Brasil**, dos **Estados Unidos** ou **ISO** (2026-12-31). A caixa **DateTime** faz várias operações em ordem e **soma ou tira duração**
  (escrita ou de uma coluna); o seletor **Outra linha** da Multi-Row cabe inteiro na tela também no editor expandido.
  No **leitor de PDF**, a tabela marcada não guarda mais os números e as datas do mês ("TOTAL 289.346" vira "TOTAL"),
  aceita curingas no começo e no fim, e o cartão oferece **Trocar** quando uma tabela salva ainda guarda esses valores.
  O exemplo de PDF ganha **Restaurar exemplo** (a extração de antes fica em Extrações salvas), e o fluxo de exemplo se
  apresenta numa janela, com o esquema do que ele faz, **Novo fluxo** e **Não mostrar de novo**.
- **Microsoft Fabric, Python e horas** (1.0.0): **Microsoft Fabric** com a conta da empresa: navegar pelos workspaces,
  colar um link do portal, prévia, e a leitura só das colunas que o fluxo usa, com o filtro já aplicado no Fabric (Delta
  lido direto do OneLake, Warehouse e consultas pelo SQL endpoint, só leitura) e "sem mudanças" quando a tabela não
  mudou. **Caixa Python** para o que nenhuma caixa resolve, rodando separada do programa e só depois de aprovada neste
  computador, com modelos e bibliotecas extras. **Horas e durações** como tipos de verdade (Time e Duration), **Formula
  e Multi-Row** com várias expressões em ordem, arquivos de **largura fixa** e **XML**, e a vista Dados pronta para
  centenas de fontes (Lista, subpastas, séries de arquivos e filtros).
- **Fontes em grupo e a memória sob controle** (0.9.8): na vista Dados, marcar várias fontes (Ctrl, Shift, Shift+setas,
  espaço, Ctrl+A, a caixa no ícone e o retângulo do mouse) e excluir de uma vez, com o que acontece com cada tipo, o
  cofre e os fluxos que param; **Excluir pasta** pergunta se leva as fontes junto; o agrupamento **Fluxos** mostra o
  que cada fluxo lê, inclusive as abas abertas não salvas. No painel de desempenho, **Onde está a memória** separa os
  resultados por fluxo (este, outra aba, fechado), o **Limpar** apaga os resultados guardados (as versões, a
  recuperação e o histórico não mudam) e um resumo pode ficar na barra de status.
- **Execução segura** (0.9.7): limites de tempo e de memória por fluxo e por caixa (a caixa isolada num processo
  separado, com o pico exato), **Parar** que nunca deixa arquivo pela metade, **Continuar de onde parou** (o
  resultado de cada caixa fica no disco), a fila visível entre abas e agendamentos que não se atropelam.
- **Tabelas maiores que a memória** (0.9.7): antes de ler, cada fonte estima quanto vai ocupar e pergunta se não
  couber; o modo **grande volume** lê e calcula em partes, só com as colunas e as linhas que o fluxo usa, com o
  progresso de verdade. Com 30 milhões de linhas, o mesmo resultado com menos de um décimo da memória. O
  **Automático** escolhe sozinho.
- **Caixas ao mesmo tempo e perfis** (0.9.7): ramos independentes rodam juntos (com a memória e os recursos
  respeitados), a mesma leitura é feita uma vez só, Join, Summarize, Sort e Unique grandes rodam no DuckDB usando o
  disco, e os perfis **Equilibrado**, **Alta performance** e **Baixo consumo**, com a memória para os resultados
  ajustável.
- **Desempenho à vista** (0.9.7): cada caixa vira e mostra duas pilhas, tempo e memória relativas à maior do fluxo;
  o **painel de desempenho** traz a memória do programa ao vivo, a linha do tempo, os avisos e o histórico das
  execuções (só neste computador); o **mapa de calor** pinta as caixas pelo tempo, pela memória ou pelas linhas.
- **Apoio na tela** (0.9.7): minimapa, caixas que ficaram longe (com Trazer para perto), recuperação do trabalho
  depois de fechar sem querer ou de uma queda de energia, e os fios do mapa da aba SQL iguais aos do canvas.
- **Excel com várias abas, título e CNPJ com letras** (0.9.7): escolher as abas ao subir, arrastar uma aba ou
  empilhar todas numa tabela; a prévia percebe a linha de título acima da tabela; o CNPJ alfanumérico vale em todo
  o programa, e a leitura nunca transforma um valor de outro tipo em vazio em silêncio.
- **O arquivo do fluxo da marca** (0.9.7): `.desata` ou `.prodata`, com o ícone, abrindo com dois cliques numa aba
  da janela aberta (também na versão portátil).
- **Dados públicos do Brasil** (0.9.6): um catálogo com Selic, IPCA, PTAX, IBGE, feriados e os portais dos órgãos,
  com prévia lida na hora, situação de cada órgão (no ar, lenta, fora do ar) e a fonte guardada na vista Dados. A
  caixa Dados públicos guarda só as escolhas, nunca endereço nem dados; sem internet, usa a última leitura e avisa (ou
  falha, com Exigir dados atuais). O aviso **Dados novos** mostra quando o órgão publicou além da última leitura, e o
  dashboard cita a fonte sozinho, também na imagem e no HTML. A internet só é usada pelo catálogo, com endereços fixos.
- **O Brasil inteiro no catálogo**: os 27 estados e as 27 capitais, cada um com a situação do portal e o motivo quando
  não dá para ler (portal que bloqueia programas, outra plataforma, fora do ar, sem portal); o **Mapa do Brasil**, a
  busca que acha estados e os 5.571 municípios, e os dados federais de qualquer município (população, PIB, Siconfi,
  feriados) já filtrados. Atualizar o catálogo mostra o progresso sem atrapalhar a rolagem nem a busca.
- **CNPJ do Brasil inteiro**: o download dos dados abertos da Receita com retomada, pausa ao fechar e espaço livre
  conferido; a extração vira fontes prontas na vista Dados, com **filtro na leitura** (UF, município, CNAE, situação e
  CNPJs colados em qualquer formato, com dígito conferido) e a pergunta antes de passar de 1/4 da memória.
- **Receitas no menu da coluna**: Corrigir pelo IPCA, Converter pela PTAX e Juntar com municípios do IBGE (com a
  conferência de quantas linhas casam antes de inserir), cada uma numa etapa nomeada, com um Desfazer.
- **Join pela data anterior mais próxima**: a venda do sábado pega a cotação de sexta, com o aviso de quantas linhas
  usaram a data anterior (na aba SQL, um `ASOF JOIN`; no Spark SQL e no T-SQL do Fabric, `ROW_NUMBER()`).
- **Rótulo com curinga no PDF**: `[mês]`, `[ano]`, `[data]`, `[número]` e `[*]` fazem o mesmo rótulo valer no
  relatório de qualquer mês, e a regra pega só as palavras marcadas do valor.
- **Laços**: o Loop cria o Início e o Fim do loop, e as caixas entre eles repetem para cada valor de uma coluna,
  para cada número ou data de uma faixa, ou enquanto uma condição valer. `[#valor]`, `[#volta]` e `[#total]` nas
  fórmulas e no nome do arquivo; saída empilhada, acumulada ou só a última volta; limite de voltas, Parar, resultado
  e cache por volta, laço dentro de laço (até 3 níveis), aviso de desenho antes de executar. Na aba SQL, o laço
  vira um `UNION ALL` por valor, conferido com o resultado (Enquanto e Acumular ficam sem tradução, com o motivo).
- **Parar**: enquanto qualquer fluxo executa, o botão Executar do topo vira Parar; o que falta fica como não executado.
- **Nome dinâmico no Output Data**: `vendas_{regiao}` grava um arquivo por valor da coluna, também dentro de um laço.
- **Canvas organizado**: caixas e etapas que recolhem (a etapa vira um cartão com os ícones e o estado), fios em linhas
  retas que desviam das caixas, com pistas separadas, e Organizar o fluxo em colunas, com desfazer.
- **Listas que recolhem**: fórmulas, regras, agregações, chaves e ordenações do Configurar recolhem num cartão de uma
  linha com o resumo e ganham nome, sem desatualizar o resultado.
- **Seletor de fontes**: o Input Data mostra a fonte num cartão; Trocar abre uma janela com as pastas da vista Dados,
  busca, prévia e cadastro sem sair dela.
- **Dica editável** nos gráficos (categoria, valor, % do total, colunas extras agregadas e texto com campos, também no
  HTML), **tempo nas caixas** com a mais lenta em destaque e **célula em destaque** na tabela, com largura das colunas
  por arrasto e o resumo das colunas que liga e desliga.
- **Salvar no topo** (ícone, com Salvar como, amostra e **Salvar automaticamente** na seta; o primeiro Salvar pergunta o nome, e o automático só fica disponível depois dele): fluxos já salvos gravam sozinhos a cada mudança, com um selo
  discreto no botão (nunca em modo protegido, no exemplo nem nas lições).
- **Dashboard mais fácil de formatar**: painel Formato em abas, paletas prontas (Okabe-Ito para daltonismo, Tableau 10,
  Set2, Viridis, azuis e cinzas), paleta geral do dashboard, rótulos em todos os pontos sem sobreposição, eixos que
  se escondem e imagem de fundo de até 5 MB (também no PNG e no HTML). Prévia do gráfico ao passar o mouse na caixa.
  Paleta personalizada do dashboard, grade com estilo, cor e transparência, escala logarítmica no eixo Y, fontes
  (negrito, itálico, cor, família) e **linha de referência** no Chart (valor, constante, média ou mediana), com as
  barras e pontos acima e abaixo em cores próprias.
- **Join com a saída U**: L + J + R, L + J, J + R ou L + R empilhadas pelo nome, também em SQL; **Como funciona** no
  Union.
- **Várias entradas no mesmo ponto**: o Union recebe até 32 fios num ponto só, numerados #1, #2… (reordenar e
  desligar sem apagar), e o **Multiple Join** junta até 10 tabelas pela mesma chave, com quantas linhas casaram em
  cada uma, a conta de linhas antes de executar e o aviso de qual entrada repete a chave e multiplica as linhas.
- **Rank** (top N por grupo, com três jeitos de tratar o empate), **média e soma móvel** na Multi-Row e **Append
  Fields** com a conta de linhas antes de executar. Nove **lições guiadas** no Manual.
- **Agendador visual no Windows** (Arquivo › Agendar este fluxo…): frequência em botões, frase de resumo com a
  próxima execução, lista de agendamentos com executar agora, pausar, editar e o resultado da última execução, e
  aviso quando uma execução agendada falha. Roda sem janela, com a pessoa conectada, sem guardar a senha do Windows.
  Cada agendamento é uma tarefa do Agendador de Tarefas do Windows, e o comportamento é o dele:
  - **Computador desligado na hora:** com "rodar assim que ligar" (ligado por padrão), o Windows roda a execução
    perdida assim que puder, depois que o computador liga e a pessoa entra. Desligada a opção, espera a próxima hora.
  - **Em suspensão:** só acorda o computador com "acordar o computador para rodar" (e se a energia do Windows
    permitir); senão, conta como execução perdida.
  - **Sessão encerrada (ninguém conectado):** não roda. Rodar sem ninguém conectado exigiria guardar a senha do
    Windows, o que o programa não faz. Com a tela bloqueada, a sessão continua aberta e a execução acontece.
  - **Na bateria:** roda, a menos que "rodar também na bateria" seja desligado.
  - **Credenciais:** senhas de banco e tokens de API vêm do Gerenciador de Credenciais do Windows da própria pessoa,
    disponíveis sempre que ela está conectada. Se uma faltar ou expirar, a caixa falha com a mensagem, o histórico
    registra a falha e o programa avisa ao abrir.
  - **Outros limites:** uma execução para depois de 4 horas; se a anterior ainda estiver rodando, a nova não
    começa. Fluxo de fora ainda não confiado é recusado na hora de rodar. Coluna usada que sumiu da fonte para tudo
    antes de gravar (spec 046).
- **Aviso ao terminar a execução**, com as cores da marca (desliga em Exibir).
- **Fonte que muda de formato**: cada entrada lembra as colunas e os tipos (nunca os valores). Quando mudam, ganha o
  selo "formato mudou", lista o que entrou, saiu e mudou de tipo, acende as caixas atingidas e oferece **Trocar
  por…**, que troca a coluna em todas as caixas de uma vez (um Desfazer volta), com a sugestão do mesmo tipo.
  Agendado ou pela linha de comando, uma coluna usada que sumiu para tudo antes de gravar qualquer arquivo. O Output
  avisa (ou para, se pedido) quando o arquivo vai sair com outro formato.
- **Versões anteriores** (Arquivo › Versões anteriores…): cada Salvar guarda uma versão (o automático, uma a cada
  10 minutos), com prévia do canvas e Restaurar; até 30 por fluxo, só neste computador, cada arquivo com o seu histórico.
- **Fio inteligente**: o fio gruda na entrada mais próxima, liga ao soltar em cima da caixa (com seletor quando há
  várias entradas), mostra antes de soltar o que vai acontecer, ignora a faixa logo em volta das caixas e, no vazio,
  abre a lista com as ferramentas sugeridas pelo que você costuma usar.
- **Erros em português**, com as colunas parecidas (um clique troca), **Escolher outra coluna** e o texto técnico
  recolhido em Detalhes técnicos.
- **Constantes**: um valor com nome, escrito `[#nome]`, nas fórmulas, no Filter básico, no
  nome do arquivo do Output Data e nos parâmetros fixos de API. Do fluxo (vão no arquivo) ou
  compartilhadas (vista Dados). Mudar o valor refaz só as caixas que usam a constante.
- **Data Quality**: regras prontas (não vazio, sem duplicados, CPF, CNPJ alfanumérico, e-mail,
  faixa de número, data, lista de valores e fórmula livre), escolhidas por cartões. Saídas
  P (passou) e F (falhou, com `regra` e `motivo`), e selo no canvas com as falhas.
- **Abertura protegida**: um fluxo que veio de fora não executa nada até a pessoa conferir o
  que ele lê, calcula e grava e confiar.
- **Bancos de dados**: conexões com PostgreSQL, SQL Server e, por ODBC, Oracle, MySQL e ERPs
  (feitas para ler: só consultas de leitura, com análise preventiva e limites; a garantia de que nada muda vem de um
  usuário do banco só com permissão de leitura).
  Na vista Dados, **consultas de banco** (uma tabela ou SQL livre, com prévia)
  ficam ao lado dos arquivos, e o mesmo **Input Data** lê qualquer uma dessas
  fontes. A senha fica no Gerenciador de Credenciais do Windows, nunca em
  arquivos do projeto.
- **APIs**: cadastre uma API na vista Dados (GET ou POST, JSON, CSV ou XML, com
  paginação e novas tentativas) e leia no Input Data. Token, chave, senha e OAuth 2
  ficam no cofre do sistema. API de endereço fixo vira tabela direto no Input Data; com
  variável (`{sigla}`), entra como **API Loop**: você escolhe a coluna que preenche
  cada variável, e ele chama uma vez por valor, juntando as respostas. O cadastro guarda
  o link da documentação da API e uma anotação do que faz cada parâmetro. A tabela pode
  ser a saída de outra API. O cadastro tem
  exemplos prontos e mostra a resposta ao lado da tabela, e o fluxo de demonstração
  consome a API pública do IBGE, só depois do clique em Executar.
- **Destinos à sua escolha**: o Output Data grava em qualquer pasta, e o fluxo
  pode ser salvo e aberto de qualquer pasta (*Salvar como…* / *Abrir arquivo…*).
- **Jira Cloud, só leitura**: conexão guiada com token de leitura, consulta sem escrever
  JQL, demandas, histórico e comentários como tabelas, atualização só do que mudou e retomada.
- **Replay analítico**: linha do tempo no dashboard, corrida de barras, bolhas, Sankey,
  destaques com critério, história em cenas, GIF por gráfico e HTML com tudo isso.
- **Lições guiadas** no Manual, cada uma num fluxo próprio.
- **49 ferramentas** na paleta, em 6 famílias: entrada/saída, preparação (com
  Text To Columns, Record ID, Running Total, Multi-Row Formula, Rank e Data Quality), combinação e transformação (Join
  com saídas L/J/R, Multiple Join, Cross Tab, Transpose, Append Fields, Summarize, Union, SQL via
  DuckDB, Fuzzy Match, Caixa Python), conferência e reúso (Reconcile, Compare Runs, Subflow), BI (Chart, KPI Card,
  Venn e Table) e Machine Learning (scikit-learn). Entradas sem fonte cadastrada: Text Input e Generate Rows.
- **Conferência**: Data Quality, Reconcile (linhas, somas e distintos entre duas tabelas) e
  Compare Runs (o que mudou desde a execução anterior) podem interromper o fluxo em vez de
  gravar um número errado; o Join avisa quando a chave repetida multiplica linhas.
- **Modelos de ML guardados**: o Model Trainer guarda cada versão do modelo em disco, e a
  biblioteca de modelos leva um modelo a qualquer fluxo (Model Input). O arquivo `.modelo`
  exporta e importa entre computadores sem pickle: nada dele é executado ao abrir.
- **Execução sem abrir o programa**: `prodata-cli.exe run <fluxo>` executa um fluxo salvo e
  termina com código 0 ou 1, para o Agendador do Windows; o programa mostra o comando pronto.
- **Ponto de cache** (como o "Cache and Run" do Alteryx): congela o resultado de
  uma caixa — inclusive em disco — e dispensa tudo o que vem antes dela até alguma
  caixa anterior mudar. Ideal para consultas a banco e arquivos grandes.
- **Seleção múltipla**: `Shift`/`Ctrl` + clique, `Shift` + arrastar (retângulo) e
  `Ctrl+A`; mover, alinhar, distribuir, agrupar numa etapa ou tirar
  dela, copiar e excluir várias caixas de uma vez.
- **Dados de cada porta**: clicar numa saída mostra o que sai; clicar numa
  entrada mostra o que chega por ela.
- **Execução incremental**: só recalcula as caixas cuja configuração, entradas ou
  arquivo de origem mudaram.
- **Perfil de dados** em toda saída: barra de qualidade (preenchido/vazio/nulo),
  histogramas e estatísticas por coluna.
- **Dashboard em canvas**: página de tamanho fixo (16:9, A4 ou altura livre) onde
  os visuais se arrastam e redimensionam com encaixe e guias; **Organizar** com
  layout automático e 5 layouts prontos; painel **Formato** (cores, rótulos,
  eixos, cartão); textos, imagens, logo e formas; **filtros na página**, sem executar
  o fluxo de novo; **imagem PNG** da página ou de um visual e **HTML** num arquivo só,
  que abre sem o programa e sem internet, com os filtros funcionando. O layout fica
  gravado no arquivo do fluxo.
- **Visuais**: colunas, barras, linhas, rosca, empilhado, agrupado, 100%, área,
  Pareto, funil, dispersão, Venn (2 conjuntos proporcionais ou 3), medidor, tabela
  com cores por faixa e big number com variação contra meta ou período anterior e
  minigráfico de tendência. Um painel de **gráficos e resumos** abaixo do canvas
  mostra os mesmos visuais e um gráfico automático de cada Summarize.
- **Exploração sem mexer no fluxo**: filtros por coluna na tabela de resultados
  (texto, número, data, nulos), com perfil recalculado e opção de virar uma caixa Filter.
- **Organização**: caixas de etapa com nome, descrição, cor e interruptor
  liga/desliga (desligada, as caixas de dentro não executam).
- **Edição rápida**: lixeira em cada caixa, copiar/recortar/colar caixas ou
  etapas inteiras (inclusive entre fluxos) e menu de botão direito com as ações
  mais comuns.
- **Abas**: vários fluxos abertos ao mesmo tempo, cada um com seu resultado e
  seu desfazer; as abas voltam ao reabrir o programa. Fechar uma aba ou a janela
  com alterações pergunta *Salvar / Não salvar / Cancelar*.
- **Editor de fórmulas**: cores por tipo (coluna, função, controle, operador
  lógico, comparação, texto, número), autocompletar de funções e colunas
  (`Ctrl+Espaço`), dica da assinatura da função e assistente com 85 funções
  documentadas (inclusive números e datas no padrão brasileiro, CPF/CNPJ,
  expressões regulares) e botões de operadores. Diferente é `!=` (`<>` também
  vale). A Formula cria colunas novas ou altera colunas existentes, e calcula
  entre colunas da mesma linha com `Average`, `Sum`, `Median`, `Mode`, `StdDev`, `Max` e `Min`.
- **Esquemas visuais** ("Como funciona") no Configurar das ferramentas: o antes e o depois
  com uma amostra dos seus dados, depois de executar.
- **Aba SQL**: o fluxo escrito em SQL do DuckDB, com um código por saída (só o
  que existe entre as entradas e ela) ou um código unificado de várias saídas,
  sem repetir etapas. Cada etapa é rodada e comparada com o resultado do fluxo:
  o estado da saída diz se o código deu o mesmo resultado, e caixas sem tradução
  ficam em vermelho. Copie ou baixe `.sql` ou `.zip` para o time de dados. O código também
  sai em Spark SQL e T-SQL (Microsoft Fabric), marcado como não conferido: o Union, o Multiple Join, a saída U
  do Join e o laço escrevem as colunas em vez do `UNION ALL BY NAME` e do `USING`, que só o DuckDB tem, e o Join
  pela data anterior usa `ROW_NUMBER()` no lugar do `ASOF JOIN`. Fontes de banco, API,
  Jira, pasta e PDF viram uma tabela de origem, com a ressalva de criá-la no destino. Regex e Generate
  Rows também têm tradução. A Multi-Row Formula, inclusive as receitas de média e soma móvel, e o Rank viram
  funções de janela (`LAG` e `LEAD` na Multi-Row; `ROW_NUMBER`, `RANK` e `DENSE_RANK` no Rank), conferidas com o resultado; a
  Multi-Row que usa a própria coluna na fórmula vira uma consulta recursiva. Machine Learning, API Loop, Subflow, Fuzzy Match, Mask, Multi-Field Formula,
  Compare Runs, Reconcile e Estado por período ficam como "sem SQL".
- **Join como no Alteryx**: escolha se o J mantém as chaves dos dois lados, só
  da esquerda ou só da direita, e selecione, renomeie, converta e reordene as
  colunas do J sem precisar de um Select depois.
- **Summarize** com moda e desvio padrão, além de soma, média, mediana,
  contagens, mínimo, máximo e concatenação.
- **Excel por padrão** no Output Data: ligue várias tabelas na mesma caixa e cada
  uma vira uma planilha do arquivo, ou junte planilhas de caixas diferentes. Se o arquivo de saída já existe, o
  Desata pergunta ao executar: substituir, criar um novo (data e hora no nome)
  ou adicionar a planilha. Também grava num **modelo de Excel** já formatado, numa cópia.
- **Fontes que se atualizam**: *Vincular arquivo* lê a planilha original (pasta
  da rede, OneDrive) sem copiar, e a pasta de arquivos percebe arquivo novo, removido ou
  alterado; as mudanças são percebidas a cada execução e também invalidam o ponto de
  cache, que pode ainda renovar todo dia ou a cada hora (para bancos de dados).
- **Dashboard que responde ao clique**: faixa de filtros com valores à mostra e controle
  deslizante; clicar numa barra ou fatia filtra a página, também no HTML.
- **Multi-Row com receitas**: preencher para baixo, diferença, variação %, valor anterior,
  próximo valor e "mudou?", com esquema visual do antes e depois.
- **Fluxos recebidos sob controle**: fórmulas e a caixa SQL não acessam arquivos nem a
  internet, e a interface e o HTML exportado têm política de conteúdo.
- **Segurança**: rótulos de confidencialidade na exportação e no dashboard, com dica do que
  cada um faz, HTML com senha, registro local das exportações e destinos de API controlados: públicas livres,
  rede interna só com a lista da TI (`%ProgramData%\Desata\politica.json`).
- **Conectores e animações**: os fios levam a cor de uma família de ferramentas à
  outra, com seta na chegada. Ao executar, o dado corre pelo fio até a caixa da vez;
  com o programa parado, nada se move, e as animações respeitam a opção do Windows.
- **Interface ajustável**: painéis de ferramentas/configuração, resultados e
  gráficos podem ser arrastados para esquerda, direita ou embaixo, ou ocultados.
- **Aplicativo de desktop** para Windows: instalador `.exe` ou `.zip` portátil,
  sem exigir Python na máquina do usuário.
- **Marca configurável**: nome, cores, fontes e logo vêm de um pacote de marca (veja o fim deste
  arquivo).

</details>

## Início rápido

Requer [uv](https://docs.astral.sh/uv/) (instala o Python 3.14 se preciso).

```powershell
uv sync
uv run prodata
```

Abra http://127.0.0.1:8765. Na primeira execução são gerados datasets de
exemplo e o fluxo de demonstração *Pipeline 360° de clientes*.

Para executar um fluxo salvo sem abrir a interface: `uv run prodata run "Pipeline 360° de clientes"`
(`uv run prodata list` lista a biblioteca).

| Atalho | Ação |
|--------|------|
| `Ctrl+Enter` | Executar (com `Shift`: até a caixa selecionada) |
| `Ctrl+S` / `Ctrl+Shift+S` / `Ctrl+O` | Salvar / salvar como / abrir fluxo |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Desfazer / refazer |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Copiar / recortar / colar caixa ou etapa |
| `Ctrl+D` / `Delete` | Duplicar / excluir seleção |
| `F` | Ajustar à tela |
| `G` | Nova etapa |
| `?` | Todos os atalhos |

## Aplicativo de desktop (Windows)

O Desata também roda como programa instalável, em janela própria e offline:

```powershell
uv sync --extra desktop --group build
uv run prodata-desktop                 # testar a janela a partir do código
uv run python packaging/build.py       # gera dist/: instalador .exe, .zip portátil e a pasta do app
uv run python packaging/build.py --marca <id> --marcas <pasta>   # uma marca que fica fora do repositório
```

A Desata é a marca pública. Outras marcas ficam fora do repositório e entram pela pasta delas, em `--marcas` ou em
`PRODATA_MARCAS` (spec 059). A release pública leva só a Desata; os arquivos de outra marca entram só quando é preciso
baixar e saem depois (`packaging/marca_privada.py anexar | retirar | listar`, com `--sim` para ver antes).

Os dados do usuário ficam em `%LOCALAPPDATA%\Desata`. Detalhes, requisitos e
diagnóstico em [docs/distribuicao.md](docs/distribuicao.md).

## Desenvolvimento

```powershell
uv run python scripts/testar.py            # testes afetados pela mudança, sem os lentos (dia a dia, antes do commit)
uv run python scripts/testar.py completo   # todos, em paralelo (antes da release; o CI roda o mesmo)
uv run ruff check src tests && uv run ruff format src tests
uv run mypy              # tipos
$env:PRODATA_RELOAD="true"; uv run prodata   # servidor com reload
```

A CI (`.github/workflows/ci.yml`) roda lint, tipos e testes em todo push e PR.
Para hooks locais: `uvx pre-commit install`.

### Testes

São mais de 3.600 testes automáticos (`pytest`, em `tests/`), em camadas:

| Camada | O que garante | Onde |
|---|---|---|
| Motor e ferramentas | Cada ferramenta, o executor, o cache, os laços, as fórmulas e a ingestão dão o resultado esperado | `test_nodes.py`, `test_runner.py`, `test_formula.py`, `test_loop.py`… |
| Equivalência SQL | O SQL gerado na aba SQL, rodado no DuckDB, dá o mesmo resultado que o fluxo | `test_sql_equivalence.py`, `test_sql_plan.py` |
| API | Rotas, validação e erros em português | `test_api*.py`, `test_errors_pt.py` |
| Segurança | Abertura protegida, conectores que só enviam leitura, senhas fora do disco e a API recusando outros sites e endereços | `test_trust.py`, `test_api_protection.py`, `test_connectors.py` |
| Confiança (0.9.3) | Formato das fontes, troca de coluna, parada sem ninguém olhando, versões anteriores | `test_schema_drift.py`, `test_versions.py` |
| Equipe (0.9.4) | Assinaturas e papéis (inclusive as tentativas de burlar), marcas de edição, versões com autor, conflito, cópias de conflito, envio adiado, versão oficial e agendamentos do time, com um simulador de sincronização | `test_team_*.py`, `test_sync_sim.py` |
| Equipe e limpeza (0.9.5) | Definições da equipe sem segredo e assinadas, comentários como eventos assinados, juntar caixa por caixa, recomendações de limpeza (cada Corrigir insere uma caixa que existe e tira o problema) e o benchmark | `test_team_definitions.py`, `test_team_comments.py`, `test_team_merge.py`, `test_cleaning.py`, `test_benchmark.py` |
| Dados públicos (0.9.6) | Catálogo e hosts fixos, cache e leitura guardada sem rede, download do CNPJ com retomada, extração segura (zip slip, bomba, CRC), filtro na leitura, orçamento de memória, receitas e Join pela data anterior conferidos com o SQL | `test_catalog_*.py`, `test_sql_equivalence.py` |
| Desempenho e telas (0.9.7) | Limites e caixa isolada, retomar, fila, estimativa antes de ler, grande volume equivalente ao modo memória, transbordo, paralelismo com o mesmo resultado, DuckDB conferido com o Polars, perfis, métricas e histórico sem dados, CNPJ alfanumérico e leitura que não perde valor | `test_limits*.py`, `test_resume*.py`, `test_big_volume.py`, `test_parallel.py`, `test_duck_equiv.py`, `test_profiles.py`, `test_metrics.py`, `test_run_history.py`, `test_cnpj_alfa.py` |
| Dados e memória (0.9.8) | A memória por fluxo soma o total do programa (fluxo fechado, laços, ponto de cache separado), o Limpar mantém os pontos de cache e nunca toca no cache das agendadas, recusado durante a execução; o uso das abas abertas com a mesma regra da biblioteca | `test_cache_breakdown.py`, `test_usage.py` |
| 1.0.0 | Horas e durações sem perder valor; Formula e Multi-Row com várias expressões; caixa Python isolada e aprovada; Fabric com um simulador local (REST, OneLake e SQL endpoint): colunas e filtro na leitura, versão do Delta, erros em português e o token em lugar nenhum | `test_temporal_types.py`, `test_python_*.py`, `test_fabric_*.py`, `test_delta.py` |
| 1.0.1 | A análise preventiva acha comandos escondidos em comentários e textos em cada leitura de banco (ODBC em todas), avisos de peso, tempo e linhas máximos por conexão sem cortar em silêncio; fila por banco, Parar que cancela no servidor e o Fabric com as mesmas regras; DateTime em fila igual a caixas empilhadas, no Polars, no SQL e no grande volume, e a soma e a subtração de duração; as datas da tela no modelo escolhido; a tabela de PDF sem os valores do mês; Restaurar exemplo e a janela do fluxo de exemplo | `test_sql_guard.py`, `test_db_session.py`, `test_datetime_steps.py`, `test_datetime_js.py`, `test_date_style.py`, `test_pdf_sem_valores_do_mes.py`, `test_exemplos_074.py` |
| Atualização (1.0.2) | A busca por versão nova só a pedido, só nos endereços do GitHub, com tamanho e SHA-256 conferidos antes de instalar, e ausente na marca sem repositório, inclusive no guia | `test_atualizacao.py`, `test_manual.py` |
| 1.0.2 | O modelo guardado aberto enquanto o programa ainda carrega as bibliotecas | `test_modelo_na_abertura.py` |
| Qualidade do código | Nenhum arquivo passa de 800 linhas, todo nome de caixa escrito no código existe, o JavaScript não tem importações circulares e o dashboard exportado não depende do programa (a complexidade das funções é limitada pelo ruff) | `test_code_quality.py`, `test_tool_names.py` |
| Interface e documentação | Cores e tamanhos de letra pela escala de tokens; Manual e `contexto-ia.md` em dia com o código; todos os prints do Manual e do guia da versão atual, feitos na mesma geração | `test_theme.py`, `test_manual.py`, `test_ai_context.py` |

- **No dia a dia**, `scripts/testar.py` roda só os testes afetados pela mudança (pytest-testmon), sem os lentos, em
  paralelo: poucos segundos. Mudou algo em `src/prodata/web/`? Ele roda também os testes que leem a interface.
- **Antes de uma versão**, `scripts/testar.py completo` roda todos, em paralelo, como o CI.
- **O CI não roda** quando o commit muda só `docs/`, `specs/` ou arquivos `.md` (`paths-ignore`): uma correção só de
  documentação não reabre a execução. Nesse caso, confira localmente com `scripts/testar.py completo`.

Antes de publicar uma versão, além da suíte completa:

```powershell
uv run --with playwright python scripts/conferir_tela.py   # a tela no navegador: cliques, arrastos, diálogos, animações
uv run --with playwright --with pillow python docs/guia/imagens/gerar_imagens.py   # todos os prints, nos dois temas
uv run python packaging/build.py                           # instalador e portátil (--marca <id> para outra marca)
uv run python scripts/conferir_exe.py                      # os executáveis gerados, como quem instalou o programa
uv run --no-project --with pypdfium2 --with pillow python docs/guia/verificar_pdf.py docs/guia/Desata-Guia-do-Produto.pdf
```

- `conferir_tela.py` sobe o próprio servidor com uma pasta de dados temporária e confere de ponta a ponta o primeiro
  Salvar, as versões anteriores, o fio inteligente, a fonte que muda de formato, os erros e a pílula deslizante (também
  com "reduzir movimento"), e o espaço da equipe com duas pessoas (dois servidores, a mesma pasta). Falha se a página
  tiver erro de JavaScript.
- `scripts/sincronizacao/simular.py` (com o Docker aberto) leva Ana e Bruno por uma pasta sincronizada de verdade
  (dois Syncthing), com conflito; o `LEIAME.md` da pasta traz o Samba e o roteiro manual para OneDrive e SharePoint.
- `conferir_exe.py` roda o `prodata-cli.exe` de cada marca: versão, biblioteca, o fluxo de exemplo inteiro (PDFs e
  laço), código de saída e a tarefa agendada gravando o histórico.
- `verificar_pdf.py` procura texto cortado e páginas com problema nos guias; os prints dos guias saem de
  `docs/guia/imagens/gerar_imagens.py`, também com servidor e dados temporários. Só a geração completa (sem
  `IMAGENS_SO`, os dois temas, sem erro na página) grava a versão em `prints.json`; o teste do Manual, o PDF e o build
  recusam prints de outra versão, para o guia nunca juntar telas de versões diferentes.

### Spec-Driven Development

O projeto segue SDD no formato do [GitHub Spec Kit](https://github.com/github/spec-kit):

- `.specify/memory/constitution.md` — princípios não negociáveis (motor
  desacoplado da UI, ferramentas declarativas, segurança por padrão, falhas
  explícitas, testes).
- `specs/NNN-nome/` — `spec.md` (o quê e por quê, requisitos `RF-xxx`),
  `plan.md` (como) e `tasks.md` (passos ligados aos requisitos).

| Spec | Escopo |
|------|--------|
| [001](specs/001-arquitetura-modular/spec.md) | Arquitetura modular do motor e da API |
| [002](specs/002-motor-ingestao/spec.md) | Motor de ingestão de dados |
| [003](specs/003-workbench-ui/spec.md) | Interface de trabalho |
| [004](specs/004-layout-insights/spec.md) | Layout revisado: configuração à esquerda, dados à direita, gráficos e resumos abaixo do canvas |
| [005](specs/005-conexoes-banco/spec.md) | Conexões com PostgreSQL e SQL Server (somente leitura, senha no cofre do SO) |
| [006](specs/006-paineis-conteineres/spec.md) | Painéis reposicionáveis/ocultáveis e contêineres de etapa editáveis |
| [007](specs/007-organizacao-filtros/spec.md) | Caixa de organização na paleta e no Configurar; filtros exploratórios nos resultados |
| [008](specs/008-app-desktop/spec.md) | Aplicativo de desktop instalável (janela própria, instalador e portátil) |
| [009](specs/009-edicao-fontes-destinos/spec.md) | Lixeira, copiar/colar e menus no canvas; consultas na aba Dados lidas pelo Input Data; pasta do Output Data e do fluxo |
| [010](specs/010-abas-formulas-fechamento/spec.md) | Abas de fluxos, editor de fórmulas com cores e autocompletar, fechamento seguro; corrige o Salvar como no executável |
| [011](specs/011-planilhas-identidade/spec.md) | Abas e recorte de planilhas (pular linhas/colunas); identidade visual da marca |
| [012](specs/012-selecao-cache-portas/spec.md) | Seleção múltipla, ponto de cache e dados de entrada por porta; remove o assistente de fluxo |
| [013](specs/013-ferramentas-desempenho/spec.md) | Select com Todas/Nenhuma/Inverter, 6 ferramentas novas (Cross Tab, Transpose, Text To Columns, Record ID, Running Total, Append Fields), remove a IA generativa, canvas mais responsivo |
| [014](specs/014-dashboard-canvas/spec.md) | Dashboard em canvas (arrastar, redimensionar, guias, Organizar com layouts prontos), painel Formato, textos/imagens/formas, PNG, big number com variação e tendência, empilhados, Pareto, Venn, funil, dispersão, medidor e Table |
| [015](specs/015-ajustes-035/spec.md) | Subtítulo e nomes de legenda no dashboard, grupos do Venn escolhidos na lista, esquemas visuais (Cross Tab, Transpose, Join), Excel com várias planilhas, Formula alterando colunas, 42 funções novas, preferências lembradas no programa instalado |
| [016](specs/016-telas-menores-cache/spec.md) | Painéis proporcionais e densidade compacta em telas menores; caixas puladas pelo ponto de cache em destaque, com contagem e "mostrar as puladas" |
| [017](specs/017-fontes-vivas-exportacao/spec.md) | Arquivos vinculados (fonte sempre atualizada), cache que percebe a fonte e renova por prazo, exportação que pergunta antes de sobrescrever, Venn seguro com colunas grandes |
| [018](specs/018-versao-04/spec.md) | Tela de abertura, `.xlsb`, Select que reordena colunas e converte tipos com tolerância e aviso, Formula em coluna existente corrigida, média/soma entre colunas, Join que mantém as duas chaves, aviso de espaços em branco, caixa em execução brilhando |
| [019](specs/019-join-select-summarize/spec.md) | Join com lado das chaves e Select embutido, esquema visual do Summarize, moda e desvio padrão (Summarize e Formula), compatibilidade com fluxos da 0.3.8 |
| [020](specs/020-aba-sql/spec.md) | Aba SQL: código por saída e unificado, caminho por porta, trilha do fluxo, conferência com o motor por etapa e de ponta a ponta, entrega em `.sql` e `.zip` |
| [021](specs/021-versao-055/spec.md) | APIs, filtros e HTML no dashboard, Multi-Row e tema Dracula |
| [022](specs/022-api-didatica/spec.md) | API didática, com exemplos visuais |
| [023](specs/023-parametros-api/spec.md) | API com e sem parâmetro; variáveis e parâmetros fixos |
| [024](specs/024-documentacao-api/spec.md) | Documentação e anotações de cada API |
| [025](specs/025-conectores-e-guia/spec.md) | Conectores, animações e guia reorganizado |
| [026](specs/026-seguranca-e-rotulos/spec.md) | Ordenação, Summarize por tipo, rótulos, segurança de API e HTML; Multi-Row com receitas e clique no gráfico |
| [027](specs/027-qualidade-do-codigo/spec.md) | Código dividido, limites verificados por teste e fórmulas sem acesso externo |
| [028](specs/028-dados-e-confianca/spec.md) | Vista Dados com mapa de uso, abertura protegida, Data Quality e constantes |
| [029](specs/029-experiencia-e-idioma/spec.md) | Espaço para o fluxo, um nome para cada coisa, letra e contraste, busca Ctrl+K, `[#hoje]` e Manual dentro do programa |
| [030](specs/030-jira-e-replay/spec.md) | Conector do Jira (só leitura), Estado por período, linha do tempo, corrida de barras, bolhas, Sankey, destaques, história, GIF por gráfico e lições guiadas |
| [031](specs/031-ajustes-pos-0-7/spec.md) | Ajustes depois da 0.7 |
| [032](specs/032-polimento-dash-e-design/spec.md) | Polimento do dashboard, do designer e das fórmulas |
| [033](specs/033-fechamento-sem-clique/spec.md) | Execução sem abrir o programa, pasta inteira, conferência (Reconcile, Compare Runs), Fuzzy Match, Regex, Mask, Subflow, Excel com modelo, ODBC, SQL para o Fabric e biblioteca de modelos |
| [034](specs/034-organizar-dados/spec.md) | Vista Dados organizada: pastas, nome de exibição, descrição, filtros, ordem e fixadas |
| [035](specs/035-pasta-na-aba-dados/spec.md) | Pasta de arquivos como fonte da vista Dados: uma tabela só ou um por arquivo |
| [036](specs/036-marca-configuravel/spec.md) | Marca 100% configurável e marca Desata |
| [037](specs/037-leitor-visual-pdf/spec.md) | Leitor visual de PDF: marcar no documento, ver o dado nascer e rastrear a origem |
| [038](specs/038-separador-decimal/spec.md) | Separador decimal escolhido pela pessoa: vírgula ou ponto |
| [039](specs/039-regex-didatico/spec.md) | Regex sem escrever expressão regular: marcar o trecho no exemplo e ajustar as peças |
| [040](specs/040-datas-e-fluxo-portatil/spec.md) | Datas sem formato certo ("Você quis dizer…", calendário) e fluxo que viaja entre computadores (o que falta e amostra) |
| [041](specs/041-canvas-organizado-e-loop/spec.md) | Laço (Início e Fim do loop), canvas organizado (recolher, fios que desviam, organizar), listas que recolhem, seletor de fontes, dica editável, tempo nas caixas e célula em destaque |
| [042](specs/042-licoes-autosave-dashboard/spec.md) | Lições em dia (oito), salvar automático, prévia dos gráficos no Designer, Dashboard em abas com paletas, rótulos, eixos e fundo, saída U do Join e Como funciona do Union |
| [043](specs/043-testes-rapidos/spec.md) | Testes rápidos (afetados, sem os lentos) no dia a dia e a suíte completa em paralelo antes da release |
| [044](specs/044-rank-agendador-aviso/spec.md) | Rank e médias móveis, Append Fields com a conta de linhas, agendador visual no Windows e aviso de fim de execução |
| [045](specs/045-correcoes-092/spec.md) | Correções na 0.9.2: laço em etapa recolhida, salvar automático só em fluxo já salvo e o primeiro Salvar pedindo o nome |
| [046](specs/046-confianca/spec.md) | Confiança: fonte que muda de formato, erros em português com conserto, versões anteriores, fio inteligente e pílula deslizante |
| [047](specs/047-espaco-da-equipe/spec.md) | Espaço da equipe: pasta compartilhada com papéis e assinaturas, quem está editando, versões com autor, conflito, versão oficial e agendamentos do time |
| [048](specs/048-equipe-completa/spec.md) | Equipe completa e dados mais limpos: definições da equipe, comentários, juntar caixa por caixa, recomendações de limpeza e benchmark |
| [049](specs/049-dados-publicos/spec.md) | Dados públicos do Brasil: catálogo nativo, situação de cada órgão e downloads grandes |
| [050](specs/050-formato-de-exibicao/spec.md) | Formato de exibição da coluna (moeda, documento, data) |
| [051](specs/051-observabilidade/spec.md) | Observabilidade do motor: desempenho nas caixas, painel, mapa de calor, avisos e histórico |
| [052](specs/052-execucao-robusta/spec.md) | Execução robusta: fila, caixa isolada, cancelar no meio, limites, retomar e agendador |
| [053](specs/053-maior-que-a-memoria/spec.md) | Maior que a memória: estimativa em todas as fontes, modo grande volume e progresso real |
| [054](specs/054-paralelismo-e-motor/spec.md) | Paralelismo e motor: ramos ao mesmo tempo, cache compartilhado, DuckDB e perfil de execução |
| [055](specs/055-apoio-na-tela/spec.md) | Apoio na tela: caixa perdida, fios do mapa SQL e recuperação depois de uma queda |
| [056](specs/056-abas-do-excel/spec.md) | Abas do Excel como tabelas: vista Dados, Input Data e várias abas de uma vez |
| [057](specs/057-arquivo-do-fluxo/spec.md) | Arquivo do fluxo com a marca (extensão, ícone, dois cliques) e acabamentos da leitura |
| [058](specs/058-cnpj-alfanumerico/spec.md) | CNPJ alfanumérico em todo o programa e leitura que não perde valor em silêncio |
| [059](specs/059-marca-privada/spec.md) | Marca privada fora do repositório público, publicada só quando pedida |
| [060](specs/060-varios-de-uma-vez/spec.md) | Vários de uma vez: soltar uma pasta, Na pasta, várias fontes marcadas (no painel e na janela Escolher a fonte, também arrastando o mouse), Union com várias entradas e Multiple Join (com a conta de linhas antes de executar), e o SQL dessas caixas que roda também no Fabric |
| [061](specs/061-dados-e-memoria/spec.md) | Fontes em grupo na vista Dados (marcar, excluir e desvincular várias, excluir a pasta com as fontes, agrupar por fluxo) e a memória à vista por fluxo, com Limpar e o resumo na barra de status |
| [062](specs/062-datas-e-horas/spec.md) | Datas com hora, horas e durações como tipos de verdade: leitura, tela, fórmulas, filtros, junções e a caixa DateTime |
| [063](specs/063-formula-e-multirow/spec.md) | Formula que enxerga as colunas criadas acima, e Multi-Row com várias colunas e qualquer distância de linha |
| [064](specs/064-fabric/spec.md) | Microsoft Fabric: entrar com a conta da empresa, navegar e buscar, ler tabelas e arquivos do OneLake só para leitura |
| [065](specs/065-python-e-entradas/spec.md) | Caixa Python aprovada neste computador e executada à parte, com bibliotecas extras, e entradas de largura fixa e XML |
| [066](specs/066-dados-com-muitas-fontes/spec.md) | A vista Dados com muitas fontes: lista compacta, subpastas, séries de arquivos, filtros, recentes e arquivadas |
| [067](specs/067-execucao-sem-falso-sucesso/spec.md) | Execução pela linha de comando sem falso sucesso |
| [068](specs/068-nome-da-marca-na-tela/spec.md) | O nome da marca em todos os textos da tela |
| [069](specs/069-datetime-varias-operacoes/spec.md) | DateTime com várias operações em ordem e conta com duração |
| [070](specs/070-seguranca-das-consultas/spec.md) | Segurança das consultas de banco: análise antes de enviar, aviso de peso, tempo e linhas máximos, fila por banco e Parar que cancela no servidor |
| [071](specs/071-bibliotecas-python-a-vista/spec.md) | As bibliotecas que o código Python usa à vista, com Instalar na que falta |
| [072](specs/072-datas-no-modelo-escolhido/spec.md) | As datas da tela no modelo escolhido: Brasil, Estados Unidos ou ISO |
| [073](specs/073-tabela-de-pdf-sem-valores-do-mes/spec.md) | Tabela de PDF que não guarda os valores do mês, para a extração valer nos meses seguintes |
| [074](specs/074-exemplos-restaurar-e-aviso/spec.md) | Restaurar exemplo no PDF e a janela que apresenta o fluxo de exemplo |
| [075](specs/075-selecao-modelo-e-atualizacao/spec.md) | Caixinhas em Escolher a fonte, modelo guardado na abertura e atualização pelo GitHub |

Para adicionar uma ferramenta, veja [docs/nova-ferramenta.md](docs/nova-ferramenta.md).

Para pedir ajuda a um assistente de IA sobre um fluxo, envie junto o [docs/contexto-ia.md](docs/contexto-ia.md): ele
explica o formato do arquivo e todas as ferramentas. É gerado do código por `docs/gerar_contexto_ia.py`.

## Arquitetura

```text
src/prodata/
├── config.py          configurações (variáveis PRODATA_*)
├── brand.py           marca ativa: leitura, paleta, conferência e CSS (spec 036)
├── marcas/            um pacote por marca: marca.toml, logos, ícone e fontes
├── main.py            create_app(): FastAPI + serviços + arquivos estáticos
├── cli.py             linha de comando: prodata run / list (Agendador do Windows)
├── api/               rotas HTTP finas e tradução de erros
├── domain/            modelos Pydantic do workflow e do relatório de execução
├── engine/            grafo, executor incremental, cache Arrow, perfil, fórmulas
├── nodes/             ferramentas (uma família por módulo) + registro declarativo
├── ingestion/         detecção e leitura de arquivos, arquivos vinculados e pastas de arquivos
├── documents/         leitor de PDF: leitura isolada, palavras com posição, extração, saídas e correções
├── connectors/        bancos (connectorx e ODBC), APIs, Jira e senhas no cofre do SO
├── services/          workflows, uso das fontes, constantes, organização e abertura protegida
├── catalog/           dados públicos do Brasil (catálogo, municípios, feriados e CNPJ)
├── dashboard/         layout, filtros e formatos do dashboard
├── scheduling/        agendamentos e as tarefas do Agendador do Windows
├── team/              espaço da equipe: assinaturas, papéis, versões e conflitos
├── samples/           datasets e fluxo de demonstração
├── desktop.py         app de desktop (servidor local + janela WebView2)
└── web/               frontend (ES modules nativos, sem build)
tests/                 pytest: motor, ferramentas, equivalência SQL, API, segurança, qualidade do código (ver Testes)
scripts/               testes no ritmo certo, conferências da tela e dos executáveis antes de cada versão
specs/                 especificações (SDD)
storage/               datasets, workflows, cache e exportações (configurável)
```

O motor (`engine`, `nodes`, `ingestion`) não depende de FastAPI e pode ser
usado em scripts:

```python
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.domain.workflow import Workflow

runner = WorkflowRunner(ResultCache(cache_dir), DatasetStore(data_dir, 200 * 2**20), exports_dir)
report = runner.run(Workflow.model_validate_json(path.read_text()))
```

Cada ferramenta declara um modelo de configuração Pydantic; o catálogo
(`GET /api/catalog`) descreve os campos e o Inspector gera o formulário a
partir dele. O frontend não tem código específico por ferramenta.

## API

Documentação interativa em http://127.0.0.1:8765/docs.

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/api/catalog` | Ferramentas, portas e campos de configuração |
| GET · POST | `/api/datasets` | Listar · enviar arquivo (`multipart`, `overwrite`) |
| POST | `/api/datasets/{nome}/preview` | Pré-visualizar com opções de leitura (`auto` é resolvido) |
| DELETE | `/api/datasets/{nome}` | Excluir arquivo |
| GET | `/api/workflows` · `/api/workflows/{id}` | Listar · obter fluxo |
| PUT · DELETE | `/api/workflows/{id}` | Salvar (`origem`: `manual` ou `auto`, para as versões) · excluir fluxo |
| GET · POST | `/api/workflows/{id}/versions[/{versão}]` · `/versions/compare` | Versões anteriores: listar, abrir, guardar e comparar com o fluxo aberto (`arquivo` para fluxo salvo em pasta) |
| POST | `/api/schema/impact` · `/api/schema/rename` | Caixas que usam uma coluna · trocar a coluna em todas elas (spec 046) |
| POST | `/api/execute` · `/execute/{fluxo}/cancel` | Executar (opcional `target_node_id`) · parar na próxima volta do laço |
| GET | `/api/results/{wf}/{nó}/{porta}` | Página de resultados com perfil (`offset`, `limit`, `search`, `sort_col`, `filters` em JSON; `loop_end` e `turn` mostram uma volta do laço) |
| GET | `/api/exports/{arquivo}` | Baixar arquivo gerado pelo Output Data |
| POST | `/api/formula/validate` | Validar expressão contra um esquema |
| GET · PUT · DELETE | `/api/connections[/{id}]` | Conexões com bancos (a senha só entra no PUT, nunca sai) |
| POST · GET · POST | `/api/connections/{id}/test` · `/tables` · `/preview` | Testar, listar tabelas, pré-visualizar |
| GET · PUT · DELETE | `/api/queries[/{id}]` | Consultas de banco da vista Dados (sem senha) |
| POST | `/api/queries/preview` | Prévia de uma consulta ainda não salva |
| GET · PUT · DELETE | `/api/apis[/{id}]` | Fontes de API da vista Dados (segredos entram no PUT, nunca saem) |
| POST | `/api/apis/preview` | Chamada de teste de uma API, só a primeira página, com amostra da resposta |
| GET | `/api/apis/examples` | APIs públicas de exemplo para começar um cadastro (nada é chamado) |
| POST | `/api/dashboard/filter-options` · `/filtered` | Valores dos filtros · visuais recalculados, sem executar o fluxo |
| POST · GET | `/api/dashboard/export-data` · `/viewer.js` | Dados e script do dashboard em HTML |
| POST | `/api/dashboard/export-log` | Registra uma exportação feita na tela (sem os dados) |
| POST | `/api/files/workflow/save` · `/open` | Salvar / abrir fluxo num caminho escolhido (extensão da marca, como `.desata`, ou `.json`) |
| GET | `/api/usage` | Onde cada fonte e cada constante é usada nos fluxos da biblioteca |
| GET · POST · DELETE | `/api/constants[/{nome}]` | Constantes compartilhadas (`previous` no POST renomeia) |
| POST | `/api/trust/state` · `/confirm` | Abertura protegida: situação do fluxo e confirmação de confiança |
| POST | `/api/portable/sources` | Fontes do fluxo neste computador: ok, faltando ou com amostra |
| POST | `/api/portable/share/preview` · `/mask-preview` · `/save` | Salvar com amostra: fontes e tamanhos, prévia mascarada e gravação |
| GET · POST · PUT · DELETE | `/api/folders[/{id}]` · `/preview` · `/link-each` | Pastas de arquivos: cadastro, prévia empilhada e "um por arquivo" |
| GET · POST · PUT · DELETE | `/api/pdfs[/{id}]` · `/upload` · `/example` · `/duplicate` | Leitores de PDF: cadastro, cópia enviada, exemplo e duplicar |
| GET · POST · PUT | `/api/pdfs/{id}/docs` · `/recipe` · `/suggest/*` · `/evaluate` · `/outputs/{saida}` · `/corrections` | Editor do PDF: palavras, páginas, extração, sugestões, impacto, saídas e correções |
| POST | `/api/pdfs/{id}/docs/add` · `/docs/leave` · `/docs/back` | Documentos um a um: adicionar PDFs (cópia guardada), tirar da fonte e trazer de volta |
| GET · POST · DELETE | `/api/pdfs/recipes[/{id}]` · `/export` · `/import` · `/{id}/recipe/use` · `/fork` | Extrações salvas: listar, exportar, importar, excluir, usar e copiar |
| GET · POST · PUT · DELETE | `/api/organization[...]` | Pastas, nomes de exibição, descrições e fixadas da vista Dados |
| GET · PUT · DELETE | `/api/jira/connections` · `/queries` | Conexões e consultas do Jira (o token entra no PUT, nunca sai) |
| GET · POST · DELETE | `/api/models[...]` | Biblioteca de modelos: listar, importar e exportar `.modelo`, versões |
| POST · GET | `/api/sql/generate` · `/verify` · `/download` | Aba SQL: gerar, conferir e baixar o código |
| GET · POST | `/api/fabric/[...]` | Microsoft Fabric: conta, workspaces, itens, tabelas, arquivos, prévia e fontes salvas (só leitura) |
| GET · POST · PUT | `/api/python/[...]` | Caixa Python: revisão e aprovação do código, teste, modelos e bibliotecas |
| GET · POST · PUT · DELETE | `/api/catalogo[/...]` | Dados públicos do Brasil: busca, prévia, feriados, CNPJ e buscas salvas |
| GET · POST · PUT · DELETE | `/api/equipe[/...]` | Espaço da equipe: membros, fluxos, versões, versão oficial e agendamentos |
| GET · POST · PUT · DELETE | `/api/schedules[/{id}]` | Agendamentos: cadastro, pausar, retomar, executar agora e falhas |
| GET · POST | `/api/performance` · `/breakdown` · `/clear` | Memória e desempenho: uso, divisão por fluxo e limpar resultados |
| GET · PUT · DELETE | `/api/recovery[/{chave}]` | Recuperação do trabalho não salvo |
| POST · GET · DELETE | `/api/atualizacao/buscar` · `/download` · `/instalar` | Versão nova no GitHub: buscar, baixar e instalar (só na marca com repositório) |
| GET | `/api/marca` · `/marca/cores.css` · `/marca/{logo}` | Marca ativa: nome, cores e logos |

Fluxos são salvos na biblioteca `storage/workflows/<id>.prodata.json` ou, com
*Salvar como…*, em qualquer pasta (JSON legível, versionável em Git). O Input
Data aponta para um arquivo da vista Dados pelo nome, para uma pasta de arquivos como `folder:<id>`,
para uma saída de um leitor de PDF como `pdf:<id>/campos` (ou `itens_<tabela>`, `falhas`, `origem`),
para uma consulta como `sql:<id>`, para uma API como `api:<id>` ou para o Jira como `jira:<id>`. As
consultas ficam em `storage/queries.json`, as APIs, sem segredos, em `storage/apis.json`, os arquivos
vinculados e as pastas de arquivos em `storage/datasets_vinculos.json` e `storage/datasets_pastas.json`,
os leitores de PDF, as extrações e as correções em `storage/datasets_pdfs.json`, `storage/datasets_extracoes.json`
e `storage/datasets_pdf_correcoes.json`,
a organização da vista Dados em `storage/organizacao.json`, as constantes compartilhadas em
`storage/constantes.json` e os fluxos confirmados na abertura protegida em `storage/confianca.json`.

## Desempenho

Os números do motor saem de `scripts/benchmark.py`, que gera dados com semente fixa e executa fluxos típicos pelo
mesmo motor do CLI (mediana de três repetições, cada uma sem resultado guardado):

```powershell
uv run --with psutil python scripts/benchmark.py              # 100 mil, 1 milhão e 5 milhões de linhas
uv run --with psutil python scripts/benchmark.py --comparar resultado-anterior.json   # aponta mudanças acima de 20%
```

Na máquina de desenvolvimento (Windows 11, AMD de 16 núcleos, 62 GB de memória, Polars 2.1), em 22/11/2026, com o arquivo
recém-gerado (já no cache do Windows):

| Fluxo | 1 milhão de linhas | 5 milhões de linhas | Memória a mais (5 milhões) |
|---|---:|---:|---:|
| Ler CSV | 0,11 s | 0,18 s | 115 MB |
| Filter | 0,14 s | 0,27 s | 478 MB |
| Join | 0,14 s | 0,31 s | 609 MB |
| Summarize | 0,13 s | 0,26 s | 275 MB |
| Sort | 0,14 s | 0,30 s | 575 MB |
| Fechamento inteiro (Filter, Formula, Join, Summarize e Output em CSV) | 0,19 s | 0,39 s | 715 MB |
| Abrir o servidor do programa até responder (a janela não entra) | 1,6 s | | |

Outras decisões foram medidas pontualmente, na época de cada uma (detalhes nos comentários do código):

- Bibliotecas pesadas carregam sob demanda: scikit-learn só ao treinar e
  connectorx só ao consultar um banco; o scikit-learn é pré-carregado em segundo
  plano logo após o servidor subir. Na 0.2.0, quando a mudança entrou, a inicialização caiu de 1,6 s para 0,8 s; o
  programa cresceu desde então, e a medida de hoje é a da tabela acima (1,6 s, em 22/11/2026).
- O motor de fórmulas reaproveita uma base DuckDB com as macros já criadas e usa
  um cursor isolado por execução: 30–60 ms → 6 ms por nó Formula/Filter.
- Random Forest só usa vários núcleos acima de 20 mil linhas; abaixo disso o
  paralelismo deixava o treino mais lento (270 ms contra 203 ms).
- Conexões com banco fazem uma checagem TCP de 5 s antes do driver: servidor
  inacessível falha em ~2 s em vez de ~30 s.
- Execução incremental: reexecutar um fluxo sem mudanças leva ~9 ms.
- Os resultados de cada caixa ficam na memória até um quarto da RAM (o perfil e Desempenho do programa ajustam; a
  variável `PRODATA_CACHE_MEMORY_MB` vale mais que tudo); acima disso, os usados há mais tempo ficam só no disco, em
  Arrow, e voltam quando pedidos.
- A medição de cada spec de desempenho fica em `docs/desempenho/` (`scripts/medir_motor.py`): com 30 milhões de
  linhas, ler, filtrar, resumir e gravar sobe 0,3 GB no grande volume contra 3,6 GB no modo memória; o fluxo de
  exemplo caiu de 6,2 s (0.9.6) para 1,1 s, com caixas ao mesmo tempo e o API Loop do IBGE com 8 chamadas juntas.

## Configuração

Variáveis de ambiente (ou `.env`, ver `.env.example`): `PRODATA_HOST`,
`PRODATA_PORT`, `PRODATA_STORAGE_DIR`, `PRODATA_MAX_UPLOAD_MB`,
`PRODATA_CORS_ORIGINS`, `PRODATA_LOG_LEVEL`, `PRODATA_SEED_SAMPLES`,
`PRODATA_RELOAD`, `PRODATA_SECRETS_BACKEND` (`keyring` ou `memory`), `PRODATA_CACHE_MEMORY_MB`
(limite de resultados na memória; 0 = um quarto da RAM) e `PRODATA_MARCA` (marca em desenvolvimento).
Os nomes `PRODATA_*` são identificadores técnicos e valem para qualquer marca.

## Limitações conhecidas

- Aplicação local: não há login. No espaço da equipe, quem é quem vem das assinaturas, e as permissões da pasta (rede,
  OneDrive, SharePoint) continuam sendo a primeira barreira: quem pode gravar na pasta pode apagar arquivos dela.
- No modo grande volume, as caixas compatíveis leem em partes (medido com 30 milhões de linhas); as que precisam da
  tabela inteira recebem a tabela já reduzida, e Excel, JSON em lista e o CNPJ são lidos inteiros. A pasta de
  arquivos aceita até 500 arquivos.
- O leitor de PDF lê a camada de texto: PDF escaneado (só imagem) aparece como Não suportado, porque
  ainda não há OCR. Uma extração vale para um layout; layouts diferentes pedem fontes diferentes.
- ODBC, SQL para o Fabric e o Jira Cloud foram conferidos com drivers e serviços de teste: no
  primeiro uso num sistema real, confira a primeira leitura com um resultado que você conhece.

## Identidade visual e marcas

O nome, a organização, as cores, as fontes e o logo vêm de uma **marca**, em `src/prodata/marcas/<id>/` (spec 036).
O mesmo código gera o programa com qualquer marca, e um fluxo feito numa abre em todas:

```powershell
uv run python packaging/build.py --marca neutra   # instalador, portátil e executável com a marca neutra
$env:PRODATA_MARCA = "neutra"; uv run prodata     # em desenvolvimento
```

- `desata`: a marca padrão desde a 0.8.0 (Petróleo `#003F46`, Teal `#007E7D`, Verde fluxo `#21C7A4`, Manrope e Inter).
- `neutra`: sem empresa, para testar a troca de ponta a ponta.

Cada marca tem a sua pasta de dados, o seu serviço no cofre do Windows e o seu identificador de instalador, então
duas marcas convivem no mesmo computador. Uma marca que não fica no repositório público vem de uma pasta à parte:
`PRODATA_MARCAS=<pasta>` no desenvolvimento e `--marcas <pasta>` no build, que a coloca dentro do programa. Como criar uma marca: [src/prodata/marcas/LEIA-ME.md](src/prodata/marcas/LEIA-ME.md).

