"""Repositório de workflows em arquivos ``<id>.prodata.json``."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from prodata.brand import flow_ext_of, marca
from prodata.domain.workflow import Workflow
from prodata.errors import InvalidInputError, NotFoundError

log = logging.getLogger(__name__)
SUFFIX = ".prodata.json"  # biblioteca, na pasta de dados; o arquivo que a pessoa salva tem a extensão da marca (spec 057)


class WorkflowSummary(BaseModel):
    id: str
    name: str
    description: str
    node_count: int
    modified_at: datetime


class WorkflowRepository:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, workflow_id: str) -> Path:
        # Chamadores passam IDs já validados por ID_PATTERN (rotas e modelo Workflow),
        # então o caminho não tem como escapar do diretório.
        return self.root / f"{workflow_id}{SUFFIX}"

    def list(self) -> list[WorkflowSummary]:
        items: list[WorkflowSummary] = []
        for path in sorted(self.root.glob(f"*{SUFFIX}"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                wf = Workflow.model_validate_json(path.read_text(encoding="utf-8"))
            except (ValidationError, OSError) as exc:
                log.warning("Fluxo inválido ignorado: %s (%s)", path.name, exc)
                continue
            items.append(
                WorkflowSummary(
                    id=wf.id,
                    name=wf.name,
                    description=wf.description,
                    node_count=len(wf.nodes),
                    modified_at=datetime.fromtimestamp(path.stat().st_mtime, tz=UTC),
                )
            )
        return items

    def get(self, workflow_id: str) -> Workflow:
        path = self._path(workflow_id)
        if not path.is_file():
            raise NotFoundError(f"Fluxo não encontrado: {workflow_id}")
        return Workflow.model_validate_json(path.read_text(encoding="utf-8"))

    def exists(self, workflow_id: str) -> bool:
        return self._path(workflow_id).is_file()

    def save(self, workflow: Workflow) -> Workflow:
        path = self._path(workflow.id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(workflow.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(tmp, path)
        return workflow

    def delete(self, workflow_id: str) -> None:
        path = self._path(workflow_id)
        if not path.is_file():
            raise NotFoundError(f"Fluxo não encontrado: {workflow_id}")
        path.unlink()


# ---------------------------------------------------------------- arquivos fora da biblioteca (spec 009)


def is_flow_file(name: str) -> bool:
    """Termina com a extensão de fluxo de alguma marca do pacote, ou com a antiga ``.prodata.json`` (spec 057)."""
    return flow_ext_of(name) is not None


def external_path(raw: str) -> Path:
    """Arquivo de fluxo escolhido pelo usuário: absoluto, com pasta existente. Sem extensão de fluxo, ganha a da marca."""
    path = Path(raw.strip())
    ext = marca().flow_ext
    if not raw.strip() or not path.is_absolute():
        raise InvalidInputError(f"Informe o caminho completo do arquivo, como D:\\Fluxos\\vendas{ext}.")
    if not is_flow_file(path.name):
        path = path.with_name(path.name.removesuffix(".json") + ext)
    if not path.parent.is_dir():
        raise InvalidInputError(f"A pasta não existe: {path.parent}")
    return path.resolve()


def save_to_file(workflow: Workflow, raw_path: str) -> Path:
    path = external_path(raw_path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(workflow.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    os.replace(tmp, path)
    return path


def load_from_file(raw_path: str) -> tuple[Workflow, Path]:
    path = external_path(raw_path)
    if not path.is_file():
        raise NotFoundError(f"Arquivo não encontrado: {path}")
    try:
        return Workflow.model_validate_json(path.read_text(encoding="utf-8")), path
    except ValidationError as exc:
        raise InvalidInputError(f"O arquivo não é um fluxo do {marca().nome} válido: {path.name}") from exc
