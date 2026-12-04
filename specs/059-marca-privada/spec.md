# Spec 059: a marca privada fora do repositório público, publicada só quando pedida

Status: Em andamento · Fora de versão (repositório e publicação; o programa não muda) · Criada: 2026-12-04

## Contexto

Pedido do usuário em 2026-12-04: no repositório público, ocultar tudo o que identifica a organização da marca
PRO.DATA e só publicar essa marca quando um parâmetro for ajustado, para o usuário baixar na organização.

Decisões do usuário (2026-12-04):

1. **Repositório privado:** o pacote da marca PRO.DATA (a "marca privada") sai do repositório público e vai para um
   repositório privado.
2. **Anexo temporário:** os arquivos da PRO.DATA (instalador, portátil e guia) só entram na release pública com um
   comando, quando o usuário precisa baixar; outro comando tira os arquivos.
3. **O que já está público:** tirar os anexos da PRO.DATA das releases 0.8 a 0.9.7 e apagar as releases antigas da
   PRO.DATA. O histórico do git fica como está.

Situação em 2026-12-04:

- A pasta da marca privada em `src/prodata/marcas/` tem o `marca.toml` (nome, organização, site, identificador do
  instalador, cores), os logos e os ícones.
- O README, as specs 011, 014, 036 e 057, o `marcas/LEIA-ME.md`, duas docstrings, o `conferir_tela.py`, o
  `conferir_exe.py` e os testes `test_brand.py`, `test_flow_files.py`, `test_pdf_sources.py` e `test_team_space.py`
  citam a organização ou dependem da pasta da marca.
- **Releases:** as 34 de 0.2.0 a 0.7.7 são só da PRO.DATA, com a identidade da organização (não só as de 0.5.9 a
  0.7.7, como se disse na conversa). Das 0.8.5 a 0.9.7, dez têm os anexos `PRO.DATA-*`. As notas de 0.8.0 a 0.9.7
  citam a PRO.DATA.

## Princípios

- **O repositório público não identifica a organização:** nenhum arquivo versionado cita o nome dela, o site, o
  identificador do instalador, as cores próprias, os logos ou o id da pasta da marca. O nome técnico `prodata`
  (pacote, `PRODATA_*`, `.prodata.json`) e o nome histórico do projeto, PRO.DATA, continuam: são do programa, não da
  organização.
- **Sem a marca privada, tudo funciona:** os testes, o CI e o build da Desata nunca dependem da pasta privada.
- **Com a marca privada, nada muda para quem usa:** o PRO.DATA gerado é o mesmo de hoje (mesmo identificador de
  instalador, mesma extensão `.prodata`, mesmo guia).
- **Publicar é sempre uma ação explícita**, confirmada pelo usuário antes de cada uma: criar o repositório, anexar,
  tirar, apagar releases.

## Requisitos

### A. Marcas fora do pacote

| ID | Requisito |
|---|---|
| RF-5901 | O programa procura marcas em `src/prodata/marcas/` e, depois, nas pastas de `PRODATA_MARCAS` (várias, separadas por `;`), cada uma com subpastas `<id>/marca.toml`. Uma marca com o mesmo id da do pacote não a substitui: a do pacote vale e o programa avisa no log. |
| RF-5902 | `Brand.dir` aponta para a pasta real da marca (do pacote ou externa); logos, ícones, fontes e o ícone do arquivo vêm de lá. |
| RF-5903 | O build aceita `--marcas <pasta>` (ou usa `PRODATA_MARCAS`) e empacota a marca escolhida em `prodata/marcas/<id>` dentro do programa, como hoje: o programa instalado não precisa da pasta externa. |
| RF-5904 | `gerar_imagens.py`, `gerar_pdf.py`, `verificar_pdf.py`, `conferir_tela_097.py` e `conferir_exe.py` acham a marca externa pelo mesmo caminho (`PRODATA_MARCAS`). O `conferir_exe.py` descobre a marca pelo nome curto do pacote lendo os `marca.toml` disponíveis, sem lista fixa no código. |
| RF-5905 | Marca não encontrada: a mensagem lista as marcas disponíveis e lembra `PRODATA_MARCAS` / `--marcas`. |

### B. Repositório privado

| ID | Requisito |
|---|---|
| RF-5911 | Um repositório privado no GitHub (`Iquitim/Desata-marcas`) guarda a pasta da marca com o conteúdo de hoje, um LEIA-ME com o uso (`PRODATA_MARCAS`, `--marcas`, os comandos de publicação) e a conferência da identidade da marca. Clonado localmente em `D:\Projetos\Desata-marcas`. |
| RF-5912 | A pasta da marca privada sai do repositório público no mesmo commit em que o código passa a achar a marca externa, e só depois de conferido que o PRO.DATA gerado da pasta externa é o mesmo (RF-5941). |

### C. Repositório público sem a organização

| ID | Requisito |
|---|---|
| RF-5921 | README, `marcas/LEIA-ME.md`, `docs/distribuicao.md`, as docstrings e as specs deixam de citar a organização: "a marca privada" no lugar. O README diz que a Desata é a marca pública e que outras marcas ficam fora do repositório, carregadas por `PRODATA_MARCAS`. |
| RF-5922 | O `demo_logo.py` mantém as impressões SHA-256 dos logos antigos (o exemplo de quem veio da PRO.DATA continua trocando o logo), com o comentário "marca privada". |
| RF-5923 | Os testes que usavam a marca privada passam a usar `desata` e `neutra`; a conferência de cada marca roda em todas as marcas disponíveis, então confere também a privada quando `PRODATA_MARCAS` está definido. O teste da identidade da 0.7.7 vai para o repositório privado. |
| RF-5924 | Um teste falha se um arquivo versionado contiver o nome da organização, o site, o identificador do instalador, as cores próprias da marca ou o id da marca em contexto de código ou caminho; o verbo, numa frase como "a trava protege o índice", não conta. Os termos ficam no teste em base64. |
| RF-5925 | Os scripts de geração e conferência não têm a marca escrita: a lista de marcas vem de `available()`. |

### D. Publicação temporária

| ID | Requisito |
|---|---|
| RF-5931 | `uv run python packaging/marca_privada.py anexar --marca <id> --tag vX.Y.Z` envia à release `vX.Y.Z` o instalador, o portátil e o guia da marca, que já estão em `dist/`. Antes de enviar, confere que os arquivos existem e são da versão da tag. Não muda as notas da release. |
| RF-5932 | `... marca_privada.py retirar --marca <id> [--tag vX.Y.Z]` apaga da release (ou de todas, sem `--tag`) os anexos cujo nome começa pelo nome curto da marca. `... marca_privada.py listar` mostra em quais releases há anexos de marcas que não estão no pacote público. |
| RF-5933 | Os comandos usam o `gh` já autenticado, nunca guardam credencial e mostram o que vão fazer antes de fazer (`--sim` para só mostrar). |
| RF-5934 | Processo de release (memória `duas-marcas`, README): gerar e conferir as duas marcas sempre; anexar a PRO.DATA só quando o usuário pedir. As notas da release falam só da Desata. |

### E. O que já está público

| ID | Requisito |
|---|---|
| RF-5951 | Tirar os anexos `PRO.DATA-*` das releases 0.8.5 a 0.9.7 (dez releases), depois de guardar uma cópia local fora do repositório público. |
| RF-5952 | Tirar das notas das releases 0.8.0 a 0.9.7 as menções à PRO.DATA e às duas marcas. |
| RF-5953 | Apagar as releases só da PRO.DATA (0.2.0 a 0.7.7, 34 releases), depois de guardar os anexos e as notas localmente. As tags do git ficam (decisão 3). |
| RF-5954 | Cada passo de E só roda depois do ok do usuário, com a lista exata do que vai sair. |

### F. Conferência

| ID | Requisito |
|---|---|
| RF-5941 | O PRO.DATA gerado com a marca na pasta externa é igual ao de antes: `conferir_exe.py Desata PRO.DATA` passa (40 conferências), o instalador mantém o identificador e a extensão `.prodata`, e o guia em PDF tem a mesma capa e as mesmas páginas. |
| RF-5942 | Sem `PRODATA_MARCAS`, a suíte completa e o CI passam; com ela, a conferência de marcas inclui a privada. |
| RF-5943 | Prova por mutação: voltar a escrever o nome da organização num arquivo versionado faz o teste do RF-5924 falhar; tirar a pasta externa faz o build da marca privada parar com a mensagem do RF-5905. |

## Fora do escopo

- Reescrever o histórico do git, apagar tags ou os arquivos de código-fonte que o GitHub gera para cada tag (decisão
  3: o histórico fica).
- Trocar o nome técnico `prodata` (pacote, variáveis, `.prodata.json`) ou o nome histórico PRO.DATA.
- Mudar o programa para quem usa: nenhuma tela, nenhum arquivo e nenhuma pasta de dados mudam.
