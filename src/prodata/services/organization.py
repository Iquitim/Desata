"""Organização da vista Dados (spec 034): pastas, nome de exibição, descrição e fixadas.

Spec 066: subpastas (até 3 níveis) e fontes arquivadas, que saem da vista sem serem excluídas.

Só metadados para a tela: nenhum fluxo lê este arquivo, e nada nele muda o que uma caixa executa. As fontes são
identificadas pela mesma chave da tela (``file:vendas.xlsx``, ``query:abc``...).
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from prodata.errors import InvalidInputError, NotFoundError

log = logging.getLogger(__name__)

Color = Literal["azul", "verde", "ambar", "roxo", "vermelho", "cinza"]
KEY = re.compile(r"^(file|folder|pdf|query|api|jira|jiraconn|conn|const):.{1,300}$", re.S)
MAX_FOLDERS = 300
MAX_DEPTH = 3  # Financeiro › Fechamento › 2026 (spec 066, RF-6611)
MAX_SOURCES = 5000


def _plain(value: str, limit: int) -> str:
    """Texto de uma linha, sem caracteres de controle. Vira texto na tela, nunca HTML."""
    text = "".join(c if c.isprintable() else " " if c.isspace() else "" for c in value)
    return " ".join(text.split())[:limit]


class Folder(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9]{6,16}$")
    name: str = Field(min_length=1, max_length=60)
    color: Color = "azul"
    parent: str = (
        ""  # a pasta-mãe; vazio é a raiz. A organização gravada antes da spec 066 abre toda na raiz.
    )

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        cleaned = _plain(value, 60)
        if not cleaned:
            raise ValueError("Dê um nome à pasta.")
        return cleaned


class SourceInfo(BaseModel):
    folder: str = ""
    label: str = Field("", max_length=120)
    description: str = Field("", max_length=1000)
    owner: str = Field("", max_length=120)
    pinned: bool = False
    archived: bool = False  # fora da vista, sem excluir: os fluxos que a usam continuam iguais (RF-6642)
    archived_at: str = ""

    @field_validator("label", "owner")
    @classmethod
    def _line(cls, value: str) -> str:
        return _plain(value, 120)

    @field_validator("description")
    @classmethod
    def _text(cls, value: str) -> str:
        lines = [
            "".join(c for c in line if c.isprintable() or c == "\t").strip() for line in value.splitlines()
        ]
        return "\n".join(lines).strip()[:1000]

    def empty(self) -> bool:
        return self == SourceInfo()


class Organization(BaseModel):
    folders: list[Folder] = Field(default_factory=list)
    sources: dict[str, SourceInfo] = Field(default_factory=dict)

    def parents(self) -> dict[str, str]:
        return {f.id: f.parent for f in self.folders}

    def depth(self, folder_id: str) -> int:
        """1 para uma pasta na raiz. Uma mãe que sumiu conta como raiz."""
        parents, seen, level = self.parents(), set(), 0
        while folder_id in parents and folder_id not in seen:
            seen.add(folder_id)
            level += 1
            folder_id = parents[folder_id]
        return level

    def subtree(self, folder_id: str) -> list[str]:
        """A pasta e todas as que estão dentro dela, em qualquer nível."""
        out, todo = [], [folder_id]
        while todo:
            current = todo.pop()
            if current in out:
                continue
            out.append(current)
            todo.extend(f.id for f in self.folders if f.parent == current)
        return out

    def height(self, folder_id: str) -> int:
        """Quantos níveis a pasta ocupa com as subpastas (1 sem subpastas)."""
        kids = [f.id for f in self.folders if f.parent == folder_id]
        return 1 + max((self.height(k) for k in kids), default=0)

    def check_name(self, name: str, parent: str, skip: str = "") -> None:
        if any(
            f.id != skip and f.parent == parent and f.name.casefold() == name.casefold() for f in self.folders
        ):
            raise InvalidInputError(f'Já existe uma pasta chamada "{name}" aqui.')


class SourceChanges(BaseModel):
    """O que muda nas fontes escolhidas. Campo ausente fica como está."""

    folder: str | None = None
    label: str | None = None
    description: str | None = None
    owner: str | None = None
    pinned: bool | None = None
    archived: bool | None = None


def check_key(key: str) -> str:
    if not KEY.match(key):
        raise InvalidInputError(f"Fonte desconhecida: {key[:60]}")
    return key


class OrganizationStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def get(self) -> Organization:
        if not self.path.is_file():
            return Organization()
        try:
            org = Organization.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValidationError, ValueError) as exc:
            # Arquivo estragado não pode travar a vista: começa vazio e avisa no log.
            log.warning("Organização da vista Dados ilegível, começando vazia: %s", exc)
            return Organization()
        # Mãe que sumiu, ou um ciclo gravado à mão: a pasta volta para a raiz em vez de sumir da tela.
        ids = {f.id for f in org.folders}
        for folder in org.folders:
            if folder.parent and (folder.parent not in ids or folder.parent in org.subtree(folder.id)):
                folder.parent = ""
        return org

    def _save(self, org: Organization) -> Organization:
        org.sources = {k: v for k, v in org.sources.items() if not v.empty()}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(org.model_dump(mode="json"), ensure_ascii=False, indent=1), encoding="utf-8"
        )
        os.replace(tmp, self.path)
        return org

    # ------------------------------------------------------------------ pastas

    def add_folder(self, name: str, color: Color = "azul", parent: str = "") -> Organization:
        with self._lock:
            org = self.get()
            if len(org.folders) >= MAX_FOLDERS:
                raise InvalidInputError(f"O limite é de {MAX_FOLDERS} pastas.")
            if parent and parent not in org.parents():
                raise NotFoundError("Pasta não encontrada.")
            if parent and org.depth(parent) >= MAX_DEPTH:
                raise InvalidInputError(f"As pastas vão até {MAX_DEPTH} níveis.")
            folder = Folder(id=secrets.token_hex(4), name=name, color=color, parent=parent)
            org.check_name(folder.name, parent)
            org.folders.append(folder)
            return self._save(org)

    def update_folder(self, folder_id: str, name: str, color: Color) -> Organization:
        with self._lock:
            org = self.get()
            found = next((f for f in org.folders if f.id == folder_id), None)
            if found is None:
                raise NotFoundError("Pasta não encontrada.")
            changed = Folder(id=found.id, name=name, color=color, parent=found.parent)
            org.check_name(changed.name, found.parent, skip=folder_id)
            org.folders = [changed if f.id == folder_id else f for f in org.folders]
            return self._save(org)

    def delete_folder(self, folder_id: str) -> Organization:
        """A pasta sai com as subpastas. As fontes de todos os níveis voltam para "Sem pasta": nenhuma é apagada."""
        with self._lock:
            org = self.get()
            if not any(f.id == folder_id for f in org.folders):
                raise NotFoundError("Pasta não encontrada.")
            gone = set(org.subtree(folder_id))
            org.folders = [f for f in org.folders if f.id not in gone]
            for info in org.sources.values():
                if info.folder in gone:
                    info.folder = ""
            return self._save(org)

    def move_folder(self, folder_id: str, position: int, parent: str | None = None) -> Organization:
        """Muda a pasta de lugar entre as irmãs (`position`) e, com `parent`, para dentro de outra pasta ("" é a
        raiz). As subpastas e as fontes vão junto: elas apontam para a pasta, que só troca de mãe."""
        with self._lock:
            org = self.get()
            found = next((f for f in org.folders if f.id == folder_id), None)
            if found is None:
                raise NotFoundError("Pasta não encontrada.")
            target = found.parent if parent is None else parent
            if target and target not in org.parents():
                raise NotFoundError("Pasta não encontrada.")
            if target in org.subtree(folder_id):
                raise InvalidInputError("Uma pasta não pode ir para dentro dela mesma.")
            if target and org.depth(target) + org.height(folder_id) > MAX_DEPTH:
                raise InvalidInputError(f"As pastas vão até {MAX_DEPTH} níveis: aqui, ela passaria disso.")
            if target != found.parent:
                org.check_name(found.name, target, skip=folder_id)
            found.parent = target
            rest = [f for f in org.folders if f.id != folder_id]
            siblings = [i for i, f in enumerate(rest) if f.parent == target]
            at = (
                siblings[position]
                if position < len(siblings)
                else (siblings[-1] + 1 if siblings else len(rest))
            )
            rest.insert(max(0, at), found)
            org.folders = rest
            return self._save(org)

    # ------------------------------------------------------------------ fontes

    def change_sources(self, keys: list[str], changes: SourceChanges) -> Organization:
        with self._lock:
            org = self.get()
            folders = {f.id for f in org.folders}
            if changes.folder and changes.folder not in folders:
                raise NotFoundError("Pasta não encontrada.")
            fields = changes.model_dump(exclude_none=True)
            if "archived" in fields:  # quando, para a sugestão de revisar as arquivadas
                fields["archived_at"] = datetime.now(UTC).date().isoformat() if fields["archived"] else ""
            for key in dict.fromkeys(check_key(k) for k in keys):
                current = org.sources.get(key, SourceInfo())
                org.sources[key] = SourceInfo.model_validate({**current.model_dump(), **fields})
            if len(org.sources) > MAX_SOURCES:
                raise InvalidInputError("Fontes demais para organizar.")
            return self._save(org)

    def forget(self, keys: list[str]) -> Organization:
        """A fonte foi excluída: a organização dela sai junto."""
        with self._lock:
            org = self.get()
            for key in keys:
                org.sources.pop(check_key(key), None)
            return self._save(org)
