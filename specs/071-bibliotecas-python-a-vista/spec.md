# Spec 071: As bibliotecas do Python à vista

Status: Aprovada · Versão 1.0.1 · Criada: 2026-12-14

## Contexto

Retorno de uso, em 2026-12-14:

> também não achei de forma simples as expansões de bibliotecas python

Hoje as bibliotecas extras (spec 065, RF-6551..6556) só aparecem por dois caminhos:

- **Arquivo → Python…**, aba Bibliotecas. O nome do menu não fala em bibliotecas.
- O botão **Instalar**, que só surge depois que uma caixa falhou por falta de uma biblioteca.

O painel da caixa Python não fala de bibliotecas, e a busca (Ctrl+K) não acha "biblioteca", "pip" nem "instalar".

## Requisitos

| ID | Requisito |
|---|---|
| RF-7101 | O painel da caixa Python tem a seção **Bibliotecas**: as que o código usa, cada uma com o estado (vem com o programa, instalada com a versão, ou **falta**, com **Instalar** ao lado), as que já vêm com o programa e o botão **Gerenciar bibliotecas…**. A lista acompanha o código enquanto se escreve. |
| RF-7102 | A barra do editor da caixa tem o botão **Bibliotecas**, ao lado de Modelos. |
| RF-7103 | A busca (Ctrl+K) tem **Bibliotecas do Python…** e **Códigos Python aprovados…**, achados também por biblioteca, pacote, pip, instalar, import e módulo. |
| RF-7104 | No menu Arquivo, o item passa a se chamar **Python: bibliotecas e códigos aprovados…**. |
| RF-7105 | Guia: a seção de bibliotecas diz os quatro caminhos, com o print da seção nova. |

## Fora do escopo

- Instalar sem a janela de plano (o que vem, o tamanho e o aviso continuam obrigatórios).

## Critérios de aceite

1. Com `import requests` no código e sem a biblioteca, a seção mostra **requests · falta** e **Instalar**.
2. Com `import polars`, a seção mostra **polars · vem com o programa**.
3. Ctrl+K com "pip" ou "biblioteca" acha **Bibliotecas do Python…**, que abre a janela na aba Bibliotecas.
