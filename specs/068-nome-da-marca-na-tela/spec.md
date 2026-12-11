# Spec 068: o nome da marca em todos os textos da tela

Status: Rascunho · Versão 1.0.1 · Criada: 2026-12-11

## Contexto

Achado em 2026-12-11, ao preparar o pacote do código-fonte de uma marca: seis textos da tela escrevem "Desata" à
mão, em vez do nome da marca ativa. No programa de outra marca, a tela mostra, por exemplo, "o Desata não escolhe
sozinho" no leitor de PDF. A regra da spec 036 diz que só `brand.js` escreve o nome do produto.

Os seis textos (conferidos em 2026-12-11):

- `manual.js`: o rótulo "Como o Desata acha o dado nos outros PDFs";
- `pdf_fields.js`: "…: o Desata não escolhe sozinho.";
- `pdf_overview.js`: "Depois o Desata testa nos outros PDFs e mostra o que achou.";
- `pdf_page.js`: "O Desata ainda não lê texto de imagens.";
- `pdf_sources.js`: "O Desata guarda uma cópia…" e "O Desata aprende onde achar e testa nos outros PDFs."

## Requisitos

| ID | Requisito |
|---|---|
| RF-6801 | Os seis textos usam o nome da marca ativa (`brand.nome`), com o mesmo artigo ("o"). |
| RF-6802 | Um teste lê os módulos da tela e recusa o nome de qualquer marca do pacote escrito à mão fora de `brand.js`. |

## Critérios de aceite

- CA-1: nenhum módulo em `web/js`, fora de `brand.js`, contém o nome de uma marca do pacote.
- CA-2: na marca padrão, os textos ficam iguais aos de hoje; o guia, o Manual e os prints não mudam.
