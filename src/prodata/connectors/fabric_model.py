"""Fontes do Microsoft Fabric (spec 064, RF-6421): o que ler, guardado pelo ID e pelo nome, sem token e sem segredo."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from prodata.connectors.sql import ensure_read_only
from prodata.domain.workflow import ID_PATTERN
from prodata.errors import InvalidInputError

SOURCE_PREFIX = "fabric:"
# ID do Fabric, ou o nome, como o OneLake aceita; nunca uma barra ou um caractere de controle
REF_PATTERN = r"^[^/\\?#\x00-\x1f]{1,256}$"
_NAME = re.compile(r"^[^\x00-\x1f]{1,256}$")
SourceKind = Literal["tabela", "arquivo", "pasta", "consulta"]
ReadPath = Literal["auto", "onelake", "sql"]


def source_fabric_id(source: str) -> str | None:
    return source[len(SOURCE_PREFIX) :] if source.startswith(SOURCE_PREFIX) else None


class FabricRef(BaseModel):
    """Um workspace ou um item: o ID acha, o nome mostra (e fica atualizado quando muda no Fabric)."""

    id: str = Field(pattern=REF_PATTERN)
    nome: str = Field("", max_length=256)
    tipo: str = Field("", max_length=40)  # Workspace, Lakehouse, Warehouse ou SQLEndpoint


class FabricSourceDefinition(BaseModel):
    tipo: SourceKind = "tabela"
    workspace: FabricRef
    item: FabricRef
    esquema: str = Field("dbo", max_length=128)
    tabela: str = Field("", max_length=256)
    caminho: str = Field("", max_length=2000)  # dentro da área Files, sem a palavra Files
    consulta: str = Field("", max_length=20000)
    caminho_leitura: ReadPath = "auto"
    servidor: str = Field(
        "", max_length=300
    )  # endereço do SQL endpoint (público na página do item; não é segredo)
    # as opções de leitura do arquivo ou da pasta, as mesmas do Input Data e do Input Folder
    opcoes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("esquema", "tabela")
    @classmethod
    def _plain(cls, value: str) -> str:
        if value and not _NAME.match(value):
            raise ValueError("nome com caractere inválido")
        return value

    @field_validator("caminho")
    @classmethod
    def _path(cls, value: str) -> str:
        parts = [p for p in value.replace("\\", "/").split("/") if p]
        if any(p in (".", "..") for p in parts):
            raise ValueError("caminho com . ou ..")
        return "/".join(parts)

    @model_validator(mode="after")
    def _complete(self) -> FabricSourceDefinition:
        if self.tipo == "tabela" and not self.tabela:
            raise ValueError("escolha a tabela")
        if self.tipo in ("arquivo", "pasta") and self.item.tipo == "Warehouse":
            raise ValueError("o Warehouse não tem a área Files")
        if self.tipo == "arquivo" and not self.caminho:
            raise ValueError("escolha o arquivo")
        if self.tipo == "consulta":
            try:
                ensure_read_only(self.consulta, "fabric")
            except InvalidInputError as exc:
                raise ValueError(exc.message) from None
        return self

    def where(self) -> str:
        """O caminho para mostrar: "Vendas › lh_vendas › dbo.pedidos"."""
        head = f"{self.workspace.nome or self.workspace.id} › {self.item.nome or self.item.id}"
        if self.tipo == "tabela":
            return f"{head} › {self.esquema}.{self.tabela}"
        if self.tipo in ("arquivo", "pasta"):
            return f"{head} › Files/{self.caminho}".rstrip("/")
        return f"{head} › consulta"


class FabricSource(FabricSourceDefinition):
    id: str = Field(pattern=ID_PATTERN)
    nome: str = Field(min_length=1, max_length=120)

    def digest(self) -> str:
        """Muda quando muda o que se lê: o que já foi lido deixa de valer. Nomes ficam de fora (o ID acha)."""
        data = self.model_dump(mode="json", exclude={"nome"})
        data["workspace"].pop("nome", None)
        data["item"].pop("nome", None)
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]

    def sensitive(self) -> dict[str, Any]:
        """O que pede conferência quando muda numa fonte da equipe (RF-6442): onde e o que se lê."""
        return {
            "workspace": self.workspace.id,
            "item": self.item.id,
            "tabela": [self.esquema, self.tabela] if self.tipo == "tabela" else None,
            "caminho": self.caminho if self.tipo in ("arquivo", "pasta") else None,
            "consulta": self.consulta if self.tipo == "consulta" else None,
            "tipo": self.tipo,
        }
