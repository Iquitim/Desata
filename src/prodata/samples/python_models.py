"""Modelos da caixa Python (spec 065, RF-6504): código comentado em português e um arquivo de exemplo para testar.

Escolher um modelo grava o arquivo de exemplo em ``python/exemplos`` na pasta de dados (se ainda não estiver lá) e
devolve o código, as saídas e o arquivo para a caixa. Os modelos que trabalham com tabelas usam a entrada #1 quando
há uma tabela ligada, e o arquivo de exemplo quando não há, para poderem ser testados logo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Model:
    id: str
    nome: str
    descricao: str
    codigo: str
    nomes: tuple[str, ...]
    arquivos: dict[str, str] = field(default_factory=dict)
    formato: str = "polars"


CARTAO = """RELÓGIO DE PONTO - EMPRESA EXEMPLO LTDA                     Página 1
Funcionário: 0123 JOSÉ DA SILVA                           Setor: Produção
Data        Marcações
01/12/2026  07:58  12:01  13:02  17:05
02/12/2026  08:03  12:00
            13:00  17:10
03/12/2026  FALTA JUSTIFICADA
Funcionário: 0456 MARIA SOUZA                             Setor: Expedição
01/12/2026  06:55  11:00  12:00  15:02
02/12/2026  07:01  11:03  12:02  15:00
--- fim da página ---
"""

CODE_CARTAO = """# Cartão de ponto desestruturado: o funcionário vem numa linha, e as marcações do dia vêm na linha da data
# (às vezes continuam na linha de baixo). O que o script não reconhece vai para a saída "nao_entendidas",
# para você conferir.
import re

FUNCIONARIO = re.compile(r"Funcionário:\\s*(\\d+)\\s+(.+?)\\s{2,}")
DATA = re.compile(r"^(\\d{2}/\\d{2}/\\d{4})\\s+(.*)$")
HORA = re.compile(r"\\b\\d{2}:\\d{2}\\b")
IGNORAR = ("RELÓGIO DE PONTO", "Data ", "--- fim")  # cabeçalhos que não são marcação

marcacoes, nao_entendidas = [], []
codigo = nome = dia = None
for numero, linha in enumerate(ler_linhas(), start=1):
    if not linha.strip() or linha.startswith(IGNORAR):
        continue
    if achou := FUNCIONARIO.search(linha):
        codigo, nome = achou.group(1), achou.group(2).strip()
        continue
    if achou := DATA.match(linha):
        dia, resto = achou.group(1), achou.group(2)
    elif dia and linha.startswith(" "):  # continuação do dia de cima
        resto = linha
    else:
        nao_entendidas.append({"numero": numero, "linha": linha})
        continue
    horas = HORA.findall(resto)
    if not horas:
        nao_entendidas.append({"numero": numero, "linha": linha})
    for hora in horas:
        marcacoes.append({"funcionario": codigo, "nome": nome, "data": dia, "hora": hora})

saida["marcacoes"] = pl.DataFrame(marcacoes).with_columns(
    pl.col("data").str.to_date("%d/%m/%Y"),
    pl.col("hora").str.to_time("%H:%M"),
)
saida["nao_entendidas"] = pl.DataFrame(nao_entendidas, schema={"numero": pl.Int64, "linha": pl.String})
"""

RELATORIO = """EMPRESA EXEMPLO               RELATÓRIO DE VENDAS                PÁG. 1
CÓDIGO  PRODUTO               QTD       VALOR
------  --------------------  ---  ----------
001     Caneta azul            10       25,00
002     Caderno 200 folhas      3       59,70
003     Grampeador              1       32,90

EMPRESA EXEMPLO               RELATÓRIO DE VENDAS                PÁG. 2
CÓDIGO  PRODUTO               QTD       VALOR
------  --------------------  ---  ----------
004     Papel A4 (resma)        5      124,50
005     Marca-texto            12       38,40
TOTAL GERAL                    31      280,50
"""

CODE_RELATORIO = """# Relatório de sistema com o cabeçalho repetido em cada página: fica só a linha de dado, que começa com o código
# do produto. Cabeçalhos, traços, linhas em branco e o total são deixados de lado.
import re

DADO = re.compile(r"^(\\d{3})\\s+(.+?)\\s{2,}(\\d+)\\s+([\\d.,]+)$")

linhas = []
for linha in ler_linhas():
    if achou := DADO.match(linha.rstrip()):
        codigo, produto, qtd, valor = achou.groups()
        linhas.append({
            "codigo": codigo,
            "produto": produto.strip(),
            "quantidade": int(qtd),
            "valor": float(valor.replace(".", "").replace(",", ".")),  # número brasileiro
        })

saida[1] = pl.DataFrame(linhas)
"""

LINHAS = """2026-12-01 08:00:01 - INFO - Sistema iniciado
2026-12-01 08:05:12 - AVISO - Disco com 85% de uso
2026-12-01 09:12:40 - ERRO - Falha ao gravar o arquivo de vendas
2026-12-01 09:13:02 - INFO - Nova tentativa de gravação
"""

CODE_LINHAS = """# Ler um TXT linha a linha: cada linha vira um registro, cortado pelo separador " - ".
linhas = []
for numero, linha in enumerate(ler_linhas(), start=1):
    if not linha.strip():
        continue
    partes = [p.strip() for p in linha.split(" - ", 2)]
    if len(partes) == 3:
        quando, nivel, mensagem = partes
    else:
        quando, nivel, mensagem = None, None, linha  # linha fora do padrão: fica inteira na mensagem
    linhas.append({"numero": numero, "quando": quando, "nivel": nivel, "mensagem": mensagem})

saida[1] = pl.DataFrame(linhas).with_columns(pl.col("quando").str.to_datetime("%Y-%m-%d %H:%M:%S", strict=False))
"""

LOG = """2026-12-01 10:00:00 ERRO Falha ao processar o pedido 1234
Traceback (most recent call last):
  File "vendas.py", line 10, in gravar
ValueError: valor inválido
2026-12-01 10:00:05 INFO Pedido 1235 processado
2026-12-01 10:01:00 ERRO Tempo esgotado na consulta
  detalhe: servidor não respondeu em 30 s
"""

CODE_LOG = """# Log com mensagens de várias linhas: uma linha que começa com data e hora abre uma mensagem nova; as outras
# (como o rastro de um erro) são juntadas à mensagem de cima.
import re

INICIO = re.compile(r"^(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}) (\\w+) (.*)$")

mensagens = []
for linha in ler_linhas():
    if achou := INICIO.match(linha):
        quando, nivel, texto = achou.groups()
        mensagens.append({"quando": quando, "nivel": nivel, "mensagem": texto, "detalhes": []})
    elif mensagens and linha.strip():
        mensagens[-1]["detalhes"].append(linha.strip())

for m in mensagens:
    m["detalhes"] = "\\n".join(m["detalhes"])
saida[1] = pl.DataFrame(mensagens).with_columns(pl.col("quando").str.to_datetime("%Y-%m-%d %H:%M:%S"))
"""

FIXA = """00012345678JOSE DA SILVA       0001234,5601122026
00098765432MARIA SOUZA         0000012,0015122026
00011122233ANA PAULA           0009999,9930112026
"""

CODE_FIXA = """# Texto com largura fixa: cada campo ocupa sempre as mesmas posições. Ajuste o leiaute abaixo com o da
# documentação do sistema (nome, início contando de 1, tamanho). Dica: o Input Data também lê largura fixa.
LEIAUTE = [("cpf", 1, 11), ("nome", 12, 20), ("valor", 32, 10), ("data", 42, 8)]

linhas = [l for l in ler_linhas() if l.strip()]
tabela = pl.DataFrame({"linha": linhas}).select(
    pl.col("linha").str.slice(inicio - 1, tamanho).str.strip_chars().alias(nome) for nome, inicio, tamanho in LEIAUTE
)
saida[1] = tabela.with_columns(
    pl.col("valor").str.replace(",", ".").cast(pl.Float64),
    pl.col("data").str.to_date("%d%m%Y"),
)
"""

JSON_NESTED = """{"pedidos": [
  {"numero": 1, "cliente": {"nome": "José", "cidade": "Recife"},
   "itens": [{"produto": "Caneta", "qtd": 10, "preco": 2.5}, {"produto": "Caderno", "qtd": 3, "preco": 19.9}]},
  {"numero": 2, "cliente": {"nome": "Ana", "cidade": "Natal"},
   "itens": [{"produto": "Papel A4", "qtd": 5, "preco": 24.9}]}
]}
"""

CODE_JSON = """# JSON aninhado em tabela: um pedido tem um cliente (objeto) e vários itens (lista). Cada item vira uma linha,
# com os dados do pedido e do cliente repetidos.
import json

dados = json.loads(ler_texto())
linhas = []
for pedido in dados["pedidos"]:
    for item in pedido["itens"]:
        linhas.append({
            "pedido": pedido["numero"],
            "cliente": pedido["cliente"]["nome"],
            "cidade": pedido["cliente"]["cidade"],
            **item,
        })

saida[1] = pl.DataFrame(linhas).with_columns((pl.col("qtd") * pl.col("preco")).alias("total"))
"""

VENDAS = """vendedor;regiao;valor;data
Ana;Nordeste;1200,50;2026-12-01
Bruno;Sul;850,00;2026-12-01
Carla;Nordeste;3400,00;2026-12-02
Davi;Sudeste;150,90;2026-12-02
Ana;Nordeste;980,00;2026-12-03
Bruno;Sul;2100,00;2026-12-03
"""

TABLE_OR_SAMPLE = """tabela = entrada[1] if len(entrada) else pl.read_csv(
    arquivos["vendas_exemplo.csv"], separator=";", decimal_comma=True, try_parse_dates=True
)  # sem tabela ligada, usa o arquivo de exemplo
"""

CODE_DIVIDIR = (
    "# Dividir em várias saídas por uma condição: cada saída recebe as linhas de uma regra.\n"
    + TABLE_OR_SAMPLE
    + """LIMITE = constantes.get("limite_venda", 1000)  # crie a constante limite_venda para mudar sem mexer no código

saida["acima"] = tabela.filter(pl.col("valor") >= LIMITE)
saida["abaixo"] = tabela.filter(pl.col("valor") < LIMITE)
"""
)

CODE_PIVOTAR = (
    "# Pivotar com pandas: as regiões nas linhas, as datas nas colunas, a soma dos valores no meio.\n"
    "# Esta caixa está com as tabelas em pandas (veja Tabelas em).\n"
    + """tabela = entrada[1] if len(entrada) else pd.read_csv(
    arquivos["vendas_exemplo.csv"], sep=";", decimal=","
)  # sem tabela ligada, usa o arquivo de exemplo
pivo = tabela.pivot_table(index="regiao", columns="data", values="valor", aggfunc="sum", fill_value=0)
saida[1] = pivo.reset_index()
"""
)

FAIXAS = """minimo;maximo;comissao
0;999,99;0,02
1000;2999,99;0,03
3000;999999;0,05
"""

CODE_JUNTAR = (
    "# Juntar com uma regra própria: cada venda pega a faixa de comissão em que o valor cai (entre o mínimo e o\n"
    "# máximo), uma junção que não é por igualdade de chave.\n"
    + TABLE_OR_SAMPLE
    + """faixas = entrada[2] if len(entrada) > 1 else pl.read_csv(
    arquivos["faixas_comissao.csv"], separator=";", decimal_comma=True
).with_columns(pl.col("minimo", "maximo").cast(pl.Float64))  # os dois lados da comparação com o mesmo tipo
juntas = tabela.join_where(faixas, pl.col("valor") >= pl.col("minimo"), pl.col("valor") <= pl.col("maximo"))
saida[1] = juntas.with_columns((pl.col("valor") * pl.col("comissao")).round(2).alias("valor_comissao"))
"""
)

MODELS: tuple[Model, ...] = (
    Model("cartao_ponto", "Cartão de ponto desestruturado",
          "Acha o funcionário, o dia e as marcações espalhadas pelo texto; o resto vai para conferir.",
          CODE_CARTAO, ("marcacoes", "nao_entendidas"), {"cartao_ponto_exemplo.txt": CARTAO}),
    Model("relatorio_paginas", "Relatório com cabeçalho repetido por página",
          "Fica só a linha de dado; cabeçalhos, traços e totais saem.",
          CODE_RELATORIO, ("vendas",), {"relatorio_exemplo.txt": RELATORIO}),
    Model("linha_a_linha", "Ler um TXT linha a linha", "Cada linha vira um registro, cortado por um separador.",
          CODE_LINHAS, ("linhas",), {"sistema_exemplo.log": LINHAS}),
    Model("log_multilinha", "Log com mensagens de várias linhas",
          "Junta o rastro do erro à mensagem que ele explica.", CODE_LOG, ("mensagens",), {"erros_exemplo.log": LOG}),
    Model("largura_fixa", "Texto com largura fixa", "Corta cada linha pelas posições do leiaute.",
          CODE_FIXA, ("registros",), {"folha_exemplo.dat": FIXA}),
    Model("json_aninhado", "JSON aninhado em tabela", "Um registro por item da lista, com os dados de cima.",
          CODE_JSON, ("itens",), {"pedidos_exemplo.json": JSON_NESTED}),
    Model("dividir", "Dividir em várias saídas por uma condição", "Cada saída recebe as linhas de uma regra.",
          CODE_DIVIDIR, ("acima", "abaixo"), {"vendas_exemplo.csv": VENDAS}),
    Model("pivotar", "Pivotar com pandas", "Linhas, colunas e a soma, com as tabelas em pandas.",
          CODE_PIVOTAR, ("pivo",), {"vendas_exemplo.csv": VENDAS}, formato="pandas"),
    Model("juntar_regra", "Juntar com uma regra própria",
          "Junta pela faixa em que o valor cai, e não por chave igual.",
          CODE_JUNTAR, ("comissoes",), {"vendas_exemplo.csv": VENDAS, "faixas_comissao.csv": FAIXAS}),
)  # fmt: skip


def listing() -> list[dict[str, Any]]:
    return [
        {
            "id": m.id,
            "nome": m.nome,
            "descricao": m.descricao,
            "arquivos": list(m.arquivos),
            "saidas": len(m.nomes),
        }
        for m in MODELS
    ]


def apply(model_id: str, folder: Path) -> dict[str, Any]:
    """Grava os arquivos de exemplo (sem trocar os que a pessoa já editou) e devolve a configuração da caixa."""
    model = next((m for m in MODELS if m.id == model_id), None)
    if model is None:
        raise KeyError(model_id)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in model.arquivos.items():
        path = folder / name
        if not path.exists():
            path.write_text(content, encoding="utf-8")
        paths.append(str(path))
    return {
        "codigo": model.codigo,
        "saidas": len(model.nomes),
        "nomes": list(model.nomes),
        "formato": model.formato,
        "arquivos": paths,
        "por_arquivo": False,
    }
