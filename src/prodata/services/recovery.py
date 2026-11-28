"""Cópias de recuperação (spec 055, RF-5531..5540): o fluxo não salvo de cada aba, para voltar depois de uma queda.

Cada cópia é um arquivo ``<raiz>/<chave>.json`` na pasta de dados deste computador. A chave é o id da aba, gerado pela
tela e validado (``KEY_PATTERN``): nenhum caminho vindo do cliente vira caminho em disco. A gravação é atômica
(arquivo temporário na mesma pasta, ``fsync`` e troca), para uma queda no meio não estragar a cópia anterior.

A cópia guarda só o fluxo (o mesmo conteúdo do ``.prodata.json``, sem a amostra dos dados), a origem, o nome da aba e
a hora. O log registra só a chave e o tamanho, nunca o conteúdo.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from prodata.domain.workflow import Workflow
from prodata.errors import InvalidInputError, NotFoundError
from prodata.services.versions import Changes, _digest, changes_between

log = logging.getLogger(__name__)

KEY_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
_KEY = re.compile(KEY_PATTERN)
MAX_COPIES = 20
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_COPY_BYTES = 10 * 1024 * 1024
MAX_AGE = timedelta(days=14)
FORMAT_VERSION = 1


class Origin(BaseModel):
    """De onde a aba veio. Só identifica a origem para a tela reabrir; o motor nunca abre esse caminho daqui."""

    kind: Literal["new", "library", "file", "space"]
    path: str | None = Field(None, max_length=1024)
    id: str | None = Field(None, max_length=64)
    space: str | None = Field(None, max_length=128)
    space_name: str | None = Field(None, max_length=200)


class CopyIn(BaseModel):
    name: str = Field(max_length=200)
    origin: Origin
    base: str = Field("", pattern=r"^([0-9a-f]{64})?$")  # SHA-256 do conteúdo salvo quando a cópia foi feita
    workflow: Workflow


class CopyInfo(BaseModel):
    key: str
    name: str
    origin: Origin
    base: str
    saved_at: datetime
    size: int
    nodes: int
    edges: int


class CopyFull(CopyInfo):
    workflow: Workflow


class Listing(BaseModel):
    copies: list[CopyInfo]
    expired: int = 0  # apagadas agora por terem mais de 14 dias (a tela avisa)
    trimmed: int = 0  # apagadas antes, por passar de 20 cópias ou 50 MB (a tela avisa)


def digest(workflow: Workflow) -> str:
    """Impressão do conteúdo do fluxo (a mesma das versões): igual para o mesmo fluxo, qualquer que seja a ordem."""
    return _digest(workflow)


def _check_key(key: str) -> str:
    if not _KEY.match(key):
        raise InvalidInputError("Chave de recuperação inválida.")
    return key


class RecoveryStore:
    def __init__(self, root: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.root = root
        self._clock = clock
        self._lock = threading.Lock()
        self._trimmed = 0

    def _path(self, key: str) -> Path:
        return self.root / f"{_check_key(key)}.json"

    def _files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return [p for p in self.root.glob("*.json") if _KEY.match(p.stem)]

    def _read(self, path: Path) -> CopyFull:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return CopyFull.model_validate({**raw, "size": path.stat().st_size})

    def save(self, key: str, data: CopyIn) -> CopyInfo:
        path = self._path(key)
        workflow = data.workflow.model_dump(mode="json", by_alias=True, exclude={"samples"})
        payload = {
            "version": FORMAT_VERSION,
            "key": key,
            "name": data.name,
            "origin": data.origin.model_dump(mode="json"),
            "base": data.base,
            "saved_at": self._clock().isoformat(),
            "nodes": len(data.workflow.nodes),
            "edges": len(data.workflow.edges),
            "workflow": workflow,
        }
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(raw) > MAX_COPY_BYTES:
            raise InvalidInputError(
                f"O fluxo tem {len(raw) // (1024 * 1024)} MB, acima do limite de 10 MB da cópia de recuperação."
            )
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".tmp-", suffix=".part")
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(raw)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, path)
            except OSError:
                Path(tmp).unlink(missing_ok=True)
                raise
            self._trim(keep=path)
        log.info("Cópia de recuperação %s gravada (%d bytes)", key, len(raw))
        return CopyInfo.model_validate(self._read(path).model_dump(exclude={"workflow"}))

    def _trim(self, keep: Path) -> None:
        """No máximo 20 cópias e 50 MB: as mais antigas saem primeiro (nunca a que acabou de ser gravada)."""
        files = sorted(self._files(), key=lambda p: (p != keep, -p.stat().st_mtime))
        total = 0
        for i, p in enumerate(files):
            total += p.stat().st_size
            if p != keep and (i >= MAX_COPIES or total > MAX_TOTAL_BYTES):
                p.unlink(missing_ok=True)
                self._trimmed += 1
                log.info("Cópia de recuperação %s apagada pelo limite", p.stem)

    def list(self) -> Listing:
        copies: list[CopyInfo] = []
        expired = 0
        now = self._clock()
        with self._lock:
            for p in self._files():
                try:
                    full = self._read(p)
                except (OSError, ValueError, ValidationError) as exc:
                    log.warning("Cópia de recuperação %s ilegível, ignorada: %s", p.stem, type(exc).__name__)
                    continue
                if now - full.saved_at > MAX_AGE:
                    p.unlink(missing_ok=True)
                    expired += 1
                    continue
                copies.append(CopyInfo.model_validate(full.model_dump(exclude={"workflow"})))
            trimmed, self._trimmed = self._trimmed, 0
        copies.sort(key=lambda c: c.saved_at, reverse=True)
        return Listing(copies=copies, expired=expired, trimmed=trimmed)

    def get(self, key: str) -> CopyFull:
        path = self._path(key)
        if not path.is_file():
            raise NotFoundError("Esta cópia de recuperação não existe mais.")
        return self._read(path)

    def changes(self, key: str, current: Workflow | None) -> Changes | None:
        """O que a cópia tem de diferente do conteúdo salvo agora (None: fluxo novo, nada a comparar)."""
        copy = self.get(key)
        return None if current is None else changes_between(current, copy.workflow)

    def delete(self, key: str) -> None:
        with self._lock:
            self._path(key).unlink(missing_ok=True)

    def delete_all(self) -> int:
        with self._lock:
            files = self._files()
            for p in files:
                p.unlink(missing_ok=True)
        log.info("Recuperação desligada: %d cópia(s) apagada(s)", len(files))
        return len(files)
