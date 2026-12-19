# Constituição do PRO.DATA

Princípios não negociáveis do projeto. Toda spec, plano e PR deve ser compatível
com eles; quando um princípio precisar mudar, altere este arquivo primeiro, em PR
separado, com justificativa.

Versão: 1.11.0 · Ratificada: 2026-10-28 · Emendada: 2026-12-19 (princípio IV: cofre do SO, conectores somente leitura; destinos escolhidos pelo usuário — spec 009; imagens PNG do dashboard — spec 014; arquivos de origem vinculados — spec 017; pasta lida, modelo de Excel e estado das caixas — spec 033; pasta de um espaço da equipe e princípio VIII, colaboração opcional e verificável — spec 047; definições compartilhadas da equipe — spec 048; acesso à internet só pelo catálogo de dados públicos — spec 049; caixa Python com código aprovado e bibliotecas extras — spec 065; leitura do Microsoft Fabric com a conta da pessoa — spec 064; atualização do programa a pedido — spec 075)

## I. Spec antes do código (SDD)

Mudanças de comportamento começam em `specs/NNN-nome/`:

1. `spec.md` — o **quê** e o **porquê**: histórias de usuário, requisitos
   funcionais numerados (`RF-xxx`), critérios de aceite verificáveis.
   Sem decisões de implementação.
2. `plan.md` — o **como**: arquitetura, contratos (API, formatos), riscos.
3. `tasks.md` — tarefas pequenas e ordenadas, cada uma ligada a um `RF`.

Correções de bug e refatorações sem mudança de comportamento dispensam spec,
mas não dispensam teste.

## II. Motor desacoplado da interface

- O motor (`prodata.engine`, `prodata.nodes`, `prodata.ingestion`) não importa
  FastAPI nem conhece HTTP. Deve ser utilizável a partir de um script Python.
- A API (`prodata.api`) é uma camada fina: valida entrada, chama serviços,
  serializa saída.
- O frontend fala apenas com a API REST documentada em `/docs`.

## III. Ferramentas são declarativas

Cada ferramenta (nó) declara em um único lugar: metadados, portas, modelo de
configuração Pydantic e função de execução. O formulário do Inspector é gerado
a partir desse modelo — não existe formulário escrito à mão por ferramenta,
exceto widgets especializados reutilizáveis.

## IV. Segurança por padrão

- Nenhum caminho de arquivo vindo do cliente é usado sem ser resolvido e
  confinado ao diretório de dados (`resolve_inside`). Exceção única: destinos
  escolhidos explicitamente pelo usuário — a pasta do Output Data, arquivos de
  fluxo com a extensão de uma marca do pacote (`.desata`, `.prodata`…, spec 057) ou `.prodata.json`, e imagens `.png`
  exportadas do dashboard — desde que o caminho seja absoluto, o diretório já exista, a extensão seja de uma lista fixa
  e o nome do arquivo seja saneado. O programa de desktop pode registrar, só para o usuário, a extensão da própria
  marca no Windows (spec 057): nunca outra extensão, nunca para todos os usuários.
- Arquivos de origem **vinculados** pelo usuário (spec 017) podem ser lidos fora do diretório de
  dados: caminho absoluto, arquivo existente no momento do vínculo, extensão da lista permitida.
  São somente leitura: o PRO.DATA nunca grava, move ou apaga o arquivo vinculado.
- A pasta do Input Folder e o modelo de Excel do Output Data (spec 033) seguem a mesma regra dos arquivos
  vinculados: caminho absoluto escolhido pelo usuário, existente, extensão da lista permitida, somente
  leitura. A abertura protegida mostra os dois a quem recebe o fluxo.
- O que uma caixa guarda entre execuções (modelos de ML, tabelas do Compare Runs) fica na pasta de dados do
  computador, num caminho montado com o ID do fluxo e da caixa. Nunca vai no arquivo do fluxo, e um arquivo
  de modelo só é lido dali, depois de conferido o seu SHA-256.
- A pasta de um **espaço da equipe** (spec 047) é a única outra pasta em que o programa grava por conta
  própria: caminho absoluto escolhido explicitamente pela pessoa, já existente. Ali ele grava só os
  arquivos do espaço, em formatos e nomes fixos e saneados (fluxos, versões, assinaturas, membros, marcas
  de edição, comentários, o estado dos agendamentos e as definições compartilhadas: constantes, conexões,
  consultas e APIs, spec 048). Nunca grava ali dados das fontes, resultados de execução, amostras ou
  segredos: uma conexão ou API da equipe vai sem senha, token ou chave, e cada pessoa guarda o seu segredo
  no cofre do próprio computador.
- O **catálogo de dados públicos** (spec 049) é o único acesso à internet que o programa faz por iniciativa
  própria, e só nestes momentos: com o catálogo aberto (conferir se cada órgão está no ar e ler os metadados),
  quando a pessoa pede **Atualizar o catálogo** e quando um fluxo executa uma fonte do catálogo. Só lê, por
  HTTPS, de uma lista fixa de endereços oficiais embutida no programa; nunca envia dados das fontes, dos
  fluxos ou da pessoa, nem usa conta, token ou chave da pessoa (o identificador público de um link de
  compartilhamento oficial, igual para todos e publicado pelo órgão, não é credencial e pode ficar no código). Arquivos grandes baixados do catálogo vão para uma pasta
  escolhida explicitamente pela pessoa (caminho absoluto, já existente, nomes fixos e saneados), nunca para a
  pasta de um espaço da equipe. Sem catálogo aberto e sem fonte do catálogo, o programa não acessa a rede.
- A **atualização do programa** (spec 075) só existe na marca que declara o próprio repositório, e só acessa a rede
  quando a pessoa clica em **Buscar atualização** ou **Atualizar agora**. Os endereços são fixos (a API do GitHub e os
  servidores de arquivos dele), por HTTPS, e nada da pessoa é enviado. O instalador só executa a pedido da pessoa e
  depois de conferido com o SHA-256 publicado, na pasta de dados do computador.
- A **caixa Python** (spec 065) é o único lugar em que o programa executa código Python escrito por uma pessoa
  (fórmulas e SQL seguem fechados). Regras:
  - **Aprovação por computador.** O código só roda aprovado neste computador. A aprovação vale para o resumo
    SHA-256 do código, das bibliotecas que ele pede e dos arquivos que ele lê, naquela caixa, e fica na pasta de
    dados do computador: nunca vai no arquivo do fluxo, na pasta da equipe nem numa versão. O código escrito ou
    editado aqui fica aprovado por quem o escreveu; o que chegou de outro lugar (arquivo, equipe, versão de outra
    pessoa) espera a aprovação de quem vai rodar, depois de ver o código. Mudar um caractere pede nova aprovação.
    Agendamentos e a versão oficial assinada só executam código aprovado aqui.
  - **Processo separado**, com limite de tempo e de memória e Parar na hora. O processo não recebe os segredos do
    cofre nem variáveis de ambiente com senha, token ou chave.
  - Os **arquivos lidos pelo script** seguem a regra dos arquivos vinculados (caminho absoluto, existente,
    escolhido pela pessoa; o programa não grava neles), mas aceitam qualquer extensão, porque o script é que
    entende o formato.
  - **Bibliotecas extras** ficam numa pasta própria da pasta de dados do computador e são instaladas só pela ação
    explícita da pessoa em Configurações, com confirmação. Só rodas prontas (`.whl`): nada é compilado nem
    executado na instalação. A internet é usada só nesse momento, a pedido da pessoa, e só do índice escolhido (o
    PyPI, por padrão, ou o índice interno da organização, com a senha no cofre); um `.whl` do computador instala
    sem rede. Um fluxo nunca instala nada: ele só diz do que precisa. As bibliotecas extras são carregadas só pelo
    processo da caixa Python, nunca pelo programa, e não substituem as do pacote.
  - **Honestidade sobre o limite** (princípio VI): o programa não impede que um código aprovado leia ou grave
    arquivos, acesse a rede ou rode programas, e não garante que uma biblioteca baixada é segura. A janela de
    aprovação e a tela de instalação dizem isso com todas as letras.
- O **Microsoft Fabric** (spec 064) é lido com a conta corporativa da pessoa (Entra ID) ou com um aplicativo da
  organização, e só nestes momentos: quando a pessoa entra, navega ou pede uma prévia, e quando um fluxo executa uma
  fonte do Fabric. A rede vai só aos endereços da Microsoft (o login, a API do Fabric, o OneLake e o SQL endpoint do
  item escolhido). Só lê: nada é gravado no Fabric, e o SQL endpoint aceita só `SELECT` e `WITH`. O acesso guardado
  da pessoa (o cache de tokens da Microsoft, maior que o limite do cofre do Windows) fica cifrado num arquivo da pasta
  de dados do computador, com a chave no cofre; **Sair da conta** apaga os dois. O segredo de um aplicativo da
  organização fica no cofre. Nenhum token ou segredo vai para o fluxo, a pasta da equipe, um log ou a API.
- Uploads têm lista de extensões permitidas e tamanho máximo.
- Segredos (senhas de banco, chaves de API) nunca são salvos em workflows,
  arquivos do projeto ou logs, nem devolvidos pela API. Ficam no cofre do
  sistema operacional (`keyring`) ou em variáveis de ambiente.
- Conectores de banco são somente leitura, salvo spec explícita em contrário.
- CORS restrito às origens configuradas.

## V. Falhas são explícitas

- Nenhum `except Exception: pass`. Erros são registrados em log e devolvidos ao
  usuário com mensagem acionável.
- Um nó com falha marca seus descendentes como `skipped`, nunca os executa com
  entradas faltantes.
- Ciclos no grafo são erro de validação, não comportamento indefinido.

## VI. Honestidade funcional

Recursos simulados são rotulados como tal na interface e na documentação
(ex.: provedor de IA `local-heuristic`). Métricas de modelo são calculadas em
dados de validação, não nos dados de treino.

## VII. Testes e qualidade

- `uv run pytest` e `uv run ruff check` passam antes de qualquer merge (CI).
- Todo requisito funcional do motor tem ao menos um teste automatizado.
- Tipagem estática em todo código Python novo (`mypy` sem erros em `src/`).

## VIII. Colaboração opcional e verificável

O trabalho em equipe acontece numa pasta compartilhada (rede, OneDrive, SharePoint), sem servidor nem nuvem
próprios do programa.

- **Opcional.** Sem um espaço da equipe configurado, a tela, o comportamento e os arquivos gravados são
  idênticos aos do programa usado só no computador. Um teste automatizado garante isso.
- **Identidade por chave pessoal.** Cada pessoa tem um par de chaves (Ed25519) gerado no próprio computador.
  A chave privada fica só no cofre do sistema operacional; nunca vai para a pasta, para um fluxo ou para um log.
- **Tudo o que dá permissão é assinado.** A lista de membros e papéis é assinada por um administrador; cada
  versão salva é assinada por quem salvou; a versão oficial de um fluxo é assinada por quem tem o papel de
  publicar; cada definição compartilhada (constante, conexão, consulta, API) é assinada por quem a salvou.
  Uma mudança feita fora do programa, ou por quem não tinha o papel, não tem assinatura válida.
- **Mudança sensível pede conferência.** Quando um colega muda o que decide onde o fluxo lê ou grava (o
  destino de uma conexão, o endereço de uma API, uma consulta), quem usa confere a mudança antes de executar.
- **O que não confere não executa.** Fluxo, versão ou lista de membros com assinatura ausente ou inválida
  abre em modo protegido, com o motivo, e nada dele executa. Agendamentos executam só a versão oficial com
  assinatura válida.
- **Honestidade sobre o limite.** A permissão que de fato impede gravar é a da própria pasta, definida no
  sistema de arquivos. O programa lê essa permissão e se adapta, mas não promete impedir o que só a pasta
  pode impedir: ele garante detectar e recusar, não bloquear quem tem acesso de escrita.
- **Nada se perde.** Gravações concorrentes e sincronização atrasada nunca sobrescrevem trabalho em silêncio:
  as duas versões ficam guardadas e a pessoa é avisada.
