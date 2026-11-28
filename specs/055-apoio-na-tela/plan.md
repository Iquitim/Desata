# Plano da spec 055 (0.9.7)

## Fios do mapa SQL (RF-5521..5524)

`drawMap` (`sql_view.js`) deixa de calcular a curva por conta própria. Os fios vêm das mesmas funções do canvas:

- `edgeEnds(e, byId, hidden)` (`canvas_collapse.js`): pontas nas portas e no cartão da etapa recolhida;
- `wireRoutes()` (`canvas_wires.js`): rotas do modo organizado (vazio no modo curvo), com `roundedPath`;
- `curve` e `edgeArrow` / `arrowInto` para o modo curvo e as setas.

As caixas escondidas por etapa recolhida saem do mapa, e o cartão da etapa entra no lugar, com o mesmo tamanho
(`CARD_W`, `CARD_H`). O destaque do caminho (`lit`, `nosql`) continua por fio. O mapa escuta `wires` (troca de
estilo) e redesenha. As rotas são contas puras sobre `store.workflow`: o mapa não depende do canvas estar visível.
Se `wireRoutes` usar algum estado só do canvas, ele passa a receber o fluxo por parâmetro.

## Recuperação (RF-5531..5540)

**Motor:** `services/recovery.py` e `api/routes/recovery.py` (`/api/recovery`).

| Rota | O que faz |
|---|---|
| `GET /api/recovery` | lista as cópias: `{key, name, origin, saved_at, base, size}`, sem o fluxo |
| `GET /api/recovery/{key}` | devolve a cópia inteira |
| `PUT /api/recovery/{key}` | grava a cópia (fluxo validado pelo `Workflow`, tamanho máximo 10 MB) |
| `DELETE /api/recovery/{key}` | apaga uma cópia |
| `DELETE /api/recovery` | apaga todas (ao desligar) |

- Pasta: `config.storage_dir / "recuperacao"`. Nome do arquivo: `key` saneada (`[A-Za-z0-9_-]{1,64}`), extensão
  fixa `.json`. A `key` é o id da aba (gerado pela tela, `uid`), não o caminho do arquivo: caminho nenhum vindo do
  cliente vira caminho em disco (constituição IV).
- Gravação atômica: `tempfile` na mesma pasta, `flush`, `os.fsync` e `os.replace`.
- Conteúdo: `{version: 1, key, name, origin: {kind, path?, id?, space?, space_name?}, saved_at, base, workflow}`.
  `base` é o SHA-256 do conteúdo salvo quando a cópia foi feita (vazio em fluxo novo).
- Limites: 20 cópias e 50 MB (as mais antigas saem ao gravar); 14 dias (limpeza ao listar). A lista diz quantas
  foram apagadas pela limpeza, para a tela avisar.
- Log: só a chave e o tamanho, nunca o conteúdo.

**Tela:** `web/js/recovery.js` (gravar e ligar ou desligar) e `web/js/recovery_dialog.js` (tela de recuperar).

- Cada aba ganha `recoveryKey` (uid) no estado da aba (`tabs.js`). Em `dirty`/`workflow:changed`, um `debounce` de
  2 s grava a aba ativa e as outras alteradas; um relógio impede gravar a mesma aba com menos de 2 s.
- Salvar (`settle` em `save_flow.js`) e fechar com **Não salvar** apagam a cópia daquela aba. O `beforeunload` não
  apaga nada.
- `base`: SHA-256 (Web Crypto) do `savedSnapshot` da aba.
- No `boot`, antes de `restoreTabs`, `GET /api/recovery`. Havendo cópias, abre a tela. Para cada cópia, o
  "mudou depois" compara `base` com o SHA-256 do conteúdo atual da origem (arquivo, biblioteca ou espaço); a
  diferença de caixas e fios vem de comparar os ids e as configurações com o conteúdo atual.
- Miniatura: o mesmo desenho do minimapa (função pura `drawOverview(svg, workflow, opts)`), reaproveitada.
- **Recuperar:** abre a aba pela origem (ou como fluxo novo) e troca o conteúdo pelo da cópia, marcando como não
  salvo. Restaurar as abas da sessão anterior pula as que foram recuperadas.
- Ligar e desligar: `prodata.recovery` no `localStorage` do computador (padrão ligado). **Arquivo → Recuperação
  automática** e a busca de comandos.

## Minimapa (RF-5501..5505)

`web/js/canvas_minimap.js`, com `drawOverview` puro (também usado na miniatura da recuperação). SVG com um
retângulo por caixa e por etapa e um `path` só para todos os fios (linhas retas entre as portas), mais o
retângulo da área visível. Redesenha em `zoom` (vista), ao mover caixas (`flushMove`) e em `workflow:changed`,
com `requestAnimationFrame` para juntar pedidos. Ponteiro: clique centraliza, arrasto do retângulo move a vista
(usa `view` do canvas por uma função exportada `setViewCenter`). CSS em `web/css/canvas_extras.css`.

## Caixa distante (RF-5511..5517)

`web/js/canvas_distant.js`, com contas puras:

- `clusters(workflow, hidden)`: grupos de caixas por ligação (fios) e por proximidade (distância entre retângulos
  menor que o limite), com união e busca;
- `distant(workflow, viewportWidth)`: grupos que não são o maior, com menos da metade das caixas e distância até
  o maior grupo maior que `max(2400, 3 × largura da tela)`;
- `nearSpot(workflow, group)`: primeiro espaço livre à direita da caixa mais próxima do maior grupo, numa grade
  de 20 px, sem cobrir caixas nem etapas.

Ligações na tela: o selo da borda (posição pela direção do centro do grupo), o aviso ao soltar (em `onPointerUp`,
para `drag`, `group-drag` e `container-move`, com a posição de antes guardada no início do gesto), o limite do
arrastar até a borda (`limitToContent` passa a valer para os gestos de arrastar, com 1 tela de folga e
desaceleração) e o `fitView` com `includeDistant`.

`canvas.js` está com 683 linhas: as partes novas ficam nos módulos próprios, e `canvas.js` só chama.

## Conferências

- `tests/test_recovery.py`: rotas, chave saneada, gravação atômica, limites, 14 dias, tamanho máximo, fluxo
  inválido recusado, nada fora da pasta.
- `scripts/conferir_tela.py`: `minimapa`, `caixa_distante`, `mapa_sql_fios`, `recuperacao` (inclusive com o
  servidor encerrado à força, CA-06) e prints nos dois temas.
