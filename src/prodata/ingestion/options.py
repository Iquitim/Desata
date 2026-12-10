"""Opções de leitura compartilhadas entre o nó Input Data, o preview e os testes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from prodata.forms import ui

FileFormat = Literal[
    "auto", "csv", "excel", "parquet", "json", "ndjson", "arrow", "lines", "fixed", "blocks", "xml", "raw"
]
TEXT_FORMATS = ("lines", "fixed", "blocks", "xml", "raw")  # texto fora do comum (spec 065, RF-6541)

# Campos que só fazem sentido para texto delimitado / planilhas.
_CSV = {"$format": ["csv"]}
_TABULAR = {"$format": ["csv", "excel"]}
_TEXT = {"$format": ["csv", "lines", "fixed", "blocks", "xml", "raw"]}
_LINES = {"$format": ["lines", "fixed"]}


class FixedCut(BaseModel):
    """Uma coluna da largura fixa (spec 065, RF-6543): começa em ``inicio`` (a primeira posição é 1)."""

    model_config = ConfigDict(extra="ignore")

    nome: str = Field("coluna", min_length=1, max_length=120, title="Nome")
    inicio: int = Field(1, ge=1, le=100_000, title="Começa em")
    tamanho: int = Field(1, ge=1, le=100_000, title="Tamanho")
    tipo: Literal["texto", "numero", "data"] = Field(
        "texto",
        title="Tipo",
        json_schema_extra=ui(labels={"texto": "Texto", "numero": "Número", "data": "Data"}),
    )


class ReadOptions(BaseModel):
    model_config = ConfigDict(extra="ignore")

    format: FileFormat = Field(
        "auto",
        title="Formato",
        description="'auto' detecta pela extensão e pelo conteúdo.",
        json_schema_extra=ui(
            group="Leitura",
            labels={
                "auto": "Automático",
                "csv": "CSV / texto delimitado",
                "excel": "Excel",
                "parquet": "Parquet",
                "json": "JSON (array)",
                "ndjson": "JSON Lines",
                "arrow": "Arrow IPC / Feather",
                "lines": "Uma linha por registro",
                "fixed": "Largura fixa",
                "blocks": "Blocos de linhas",
                "xml": "XML",
                "raw": "Texto bruto (para tratar com Python)",
            },
        ),
    )
    delimiter: Literal["auto", ",", ";", "\t", "|"] = Field(
        "auto",
        title="Delimitador",
        json_schema_extra=ui(
            group="Leitura",
            show_if=_CSV,
            labels={
                "auto": "Automático",
                ",": "Vírgula (,)",
                ";": "Ponto e vírgula (;)",
                "\t": "Tabulação",
                "|": "Barra vertical (|)",
            },
        ),
    )
    encoding: Literal["auto", "utf-8", "utf-8-sig", "cp1252", "latin-1"] = Field(
        "auto",
        title="Encoding",
        json_schema_extra=ui(
            group="Leitura",
            show_if=_TEXT,
            labels={
                "auto": "Automático",
                "utf-8": "UTF-8",
                "utf-8-sig": "UTF-8 com BOM",
                "cp1252": "Windows-1252",
                "latin-1": "ISO-8859-1",
            },
        ),
    )
    decimal: Literal["auto", ".", ","] = Field(
        "auto",
        title="Separador decimal",
        json_schema_extra=ui(
            group="Leitura",
            show_if=_CSV,
            labels={"auto": "Automático", ".": "Ponto (1.5)", ",": "Vírgula (1,5)"},
        ),
    )
    sheet: str = Field(
        "",
        title="Aba",
        description="Vazio = primeira aba.",
        json_schema_extra=ui(widget="sheet", group="Leitura", show_if={"$format": ["excel"]}),
    )
    sheets: list[str] = Field(
        default_factory=list,
        title="Abas empilhadas",
        description="Lê estas abas, na ordem, e junta numa tabela só, casando as colunas pelo nome. "
        "Vazio = só a aba acima.",
        json_schema_extra=ui(widget="sheets", group="Leitura", show_if={"$format": ["excel"]}),
    )
    sheet_column: str = Field(
        "aba",
        max_length=64,
        title="Coluna com o nome da aba",
        description="Nas abas empilhadas, diz de que aba veio cada linha.",
        json_schema_extra=ui(group="Leitura", show_if={"$format": ["excel"]}),
    )
    skip_rows: int = Field(
        0,
        ge=0,
        title="Pular linhas iniciais",
        description="Linhas acima da tabela (título, logotipo…). No Excel, contadas desde a linha 1: "
        "cabeçalho na linha 4 → pular 3.",
        json_schema_extra=ui(group="Leitura", show_if={"$format": ["csv", "excel", "lines", "fixed"]}),
    )
    skip_columns: int = Field(
        0,
        ge=0,
        title="Pular colunas iniciais",
        description="Descarta as N primeiras colunas que aparecem na prévia. No Excel, colunas vazias "
        "à esquerda da tabela já são ignoradas sozinhas: só conte as que têm conteúdo.",
        json_schema_extra=ui(group="Leitura", show_if=_TABULAR),
    )
    has_header: bool = Field(
        True,
        title="Primeira linha é cabeçalho",
        description="A primeira linha depois das puladas tem os nomes das colunas.",
        json_schema_extra=ui(group="Leitura", show_if=_TABULAR),
    )
    lines_blank: bool = Field(
        True, title="Pular linhas em branco", json_schema_extra=ui(group="Leitura", show_if=_LINES)
    )
    lines_ignore: str = Field(
        "",
        max_length=40,
        title="Ignorar linhas que começam com",
        description="Ex.: # para comentários. Os espaços do começo da linha não contam.",
        json_schema_extra=ui(group="Leitura", show_if=_LINES, placeholder="#"),
    )
    lines_number: bool = Field(
        False,
        title="Coluna com o número da linha",
        description="O número da linha no arquivo, contando as puladas.",
        json_schema_extra=ui(group="Leitura", show_if=_LINES),
    )
    fixed_cuts: list[FixedCut] = Field(
        default_factory=list,
        max_length=500,
        title="Colunas",
        description="Cada coluna: o nome, a posição em que começa (a primeira é 1) e o tamanho. Vazio = sugerir "
        "pelas colunas de espaço que se repetem em todas as linhas.",
        json_schema_extra=ui(widget="fixed_ruler", group="Leitura", show_if={"$format": ["fixed"]}),
    )
    block_split: Literal["blank", "starts"] = Field(
        "blank",
        title="Um registro",
        json_schema_extra=ui(
            group="Leitura",
            show_if={"$format": ["blocks"]},
            labels={"blank": "Termina na linha em branco", "starts": "Começa na linha que começa com…"},
        ),
    )
    block_start: str = Field(
        "",
        max_length=200,
        title="Começa com",
        json_schema_extra=ui(group="Leitura", show_if={"block_split": ["starts"], "$format": ["blocks"]}),
    )
    block_key: Literal["auto", ":", "="] = Field(
        "auto",
        title="Chave e valor separados por",
        json_schema_extra=ui(
            group="Leitura",
            show_if={"$format": ["blocks"]},
            labels={"auto": "Automático", ":": "Dois-pontos (chave: valor)", "=": "Igual (chave = valor)"},
        ),
    )
    xml_element: str = Field(
        "",
        max_length=200,
        title="Elemento que se repete",
        description="Cada ocorrência vira uma linha. Vazio = o sugerido (o que se repete mais perto da raiz).",
        json_schema_extra=ui(widget="xml_tree", group="Leitura", show_if={"$format": ["xml"]}),
    )
    null_values: str = Field(
        "",
        title="Valores nulos",
        description="Separados por vírgula, ex.: NA, NULL, -",
        json_schema_extra=ui(group="Avançado", show_if=_CSV, placeholder="NA, NULL"),
    )
    infer_schema_rows: int = Field(
        10_000,
        ge=0,
        title="Linhas para inferir tipos",
        description="0 = arquivo inteiro.",
        json_schema_extra=ui(group="Avançado"),
    )
    parse_dates: bool = Field(
        True, title="Detectar datas", json_schema_extra=ui(group="Avançado", show_if=_CSV)
    )

    def null_tokens(self) -> list[str]:
        return [t.strip() for t in self.null_values.split(",") if t.strip()]
