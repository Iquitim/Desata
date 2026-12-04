# Plano da spec 059

## Marcas externas (RF-5901..5905)

- `brand.py`: `brand_dirs()` devolve `[MARCAS_DIR, *PRODATA_MARCAS]` (separadas por `;`, pastas que existem);
  `_find(brand_id)` devolve a primeira pasta com `<id>/marca.toml` (a do pacote primeiro; a duplicada externa é
  ignorada com aviso no log). `Brand` ganha o atributo privado `_folder`, preenchido por `load`; `Brand.dir` devolve
  a pasta real. `available()` junta as marcas de todas as pastas, sem repetir; `is_external(brand)` diz se veio de fora.
- `packaging/build.py`: `--marcas <pasta>` grava `PRODATA_MARCAS` antes de carregar a marca. `prodata.spec`: se a
  marca ativa vem de fora do pacote, acrescenta cada arquivo da pasta dela em `prodata/marcas/<id>/` (sem o LEIA-ME
  e sem arquivos ocultos).
- `conferir_exe.py`: a lista fixa sai; o id vem do nome curto, lendo `load(b)` de cada `available()`.

## Repositório privado (RF-5911, RF-5912)

- `gh repo create Iquitim/Desata-marcas --private` (com o ok do usuário), clonado em `D:\Projetos\Desata-marcas`, com
  a pasta da marca copiada do repositório público, o LEIA-ME e `conferir_marca.py` (a identidade da 0.7.7, antes em
  `test_brand.py`, e os termos que o repositório público não pode ter).
- Só depois da conferência (RF-5941): `git rm -r` da pasta no repositório público.

## Repositório público sem a organização (RF-5921..5925)

- Textos: README, `marcas/LEIA-ME.md`, `docs/distribuicao.md`, docstrings de `brand.py` e `desktop.py`, specs. Onde a
  spec antiga descreve a identidade (011, 014, 036), a descrição passa a "identidade da marca privada", sem nome, cores
  ou site.
- Testes: `test_brand.py` (conferência parametrizada por `available()`; o teste da identidade sai; o código sem marca
  fixa confere a cor da barra de cada marca disponível), `test_flow_files.py` (`desata` e `neutra`, extensões
  distintas entre todas), `test_pdf_sources.py` (o logo de outra marca: a `neutra`), `test_team_space.py` (`neutra`).
- `tests/test_sem_marca_privada.py`: percorre `git ls-files` e procura os termos (em base64): nome próprio fora do
  começo de frase com verbo, id em contexto de código ou caminho, site, identificador do instalador e as duas cores
  próprias. Um teste do próprio detector prova que o verbo passa e as menções não.

## Publicação temporária (RF-5931..5934)

- `packaging/marca_privada.py` com `argparse` (`anexar`, `retirar`, `listar`, `--sim`): usa `gh release upload
  --clobber`, `gh release delete-asset -y` e `gh release view --json assets`. A versão vem de `prodata.__version__`;
  os arquivos esperados vêm do nome curto da marca (`<curto>-<versão>-setup.exe`, `-portable.zip`,
  `<curto>-Guia-do-Produto.pdf`). O `listar` acha os anexos pelo nome curto das marcas disponíveis que não estão no
  pacote público.

## O que já está público (RF-5951..5954)

- Cópia local: `gh release download` de cada release afetada em `D:\Projetos\Desata-marcas\releases\<tag>\` (fora do
  git do repositório privado, pelo `.gitignore`), com as notas em `notas.md`.
- Anexos: `marca_privada.py retirar --marca <id>` (com a marca externa carregada).
- Notas: `gh release edit <tag> --notes-file` com o texto sem as menções.
- Releases antigas: `gh release delete <tag> -y` (sem `--cleanup-tag`: as tags ficam).

## Conferência (RF-5941..5943)

- Build das duas marcas com a marca externa, `conferir_exe.py Desata PRO.DATA`, PDF da PRO.DATA com capa, sumário e
  número de páginas iguais aos da 0.9.7.
- Suíte completa sem `PRODATA_MARCAS` e com ela.
