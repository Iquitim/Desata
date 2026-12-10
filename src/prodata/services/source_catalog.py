"""Catálogo das fontes da vista Dados (spec 066, RF-6602, RF-6631, RF-6632): colunas, linhas e quando foi lida.

Só nomes de coluna e contagens, para a lista (coluna Linhas, filtro Atualizada) e a busca ``coluna:cnpj``: nenhum valor
dos dados e nenhum segredo entra aqui. A chave é a mesma que o Input Data grava (``vendas.csv``, ``consulta:abc``…).

- Depois de cada execução, cada Input Data que rodou anota o que leu.
- Os arquivos também são lidos em segundo plano, um por vez, quando a lista pede: o esquema e a contagem, sem
  carregar a tabela. Ficam guardados pelo tamanho e pela data do arquivo e só são relidos quando ele muda.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from prodata.domain.execution import ExecutionReport
from prodata.domain.workflow import Workflow
from prodata.errors import ProdataError
from prodata.ingestion.datasets import DatasetStore
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import inspect_file

log = logging.getLogger(__name__)

MAX_COLUMNS = 500
MAX_ENTRIES = 5000
INPUT_TYPES = {"io.input_data"}


class CatalogEntry(BaseModel):
    columns: list[str] = Field(default_factory=list)
    rows: int | None = None
    read_at: str = ""  # ISO, em UTC
    stamp: str = ""  # arquivos: tamanho e data do arquivo, para saber se mudou


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _names(columns: list[str]) -> list[str]:
    return [str(c)[:120] for c in columns[:MAX_COLUMNS]]


class SourceCatalog:
    def __init__(
        self, path: Path, datasets: DatasetStore, read: Callable[[Path], dict[str, object]] | None = None
    ) -> None:
        self.path = path
        self.datasets = datasets
        self._read = read or (lambda p: inspect_file(p, ReadOptions(), rows=1))
        self._lock = threading.Lock()
        self._scanning: threading.Thread | None = None

    def get(self) -> dict[str, CatalogEntry]:
        if not self.path.is_file():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return {str(k): CatalogEntry.model_validate(v) for k, v in dict(raw).items()}
        except (OSError, ValueError, TypeError, ValidationError) as exc:
            log.warning("Catálogo das fontes ilegível, começando vazio: %s", exc)
            return {}

    def _update(self, changes: dict[str, CatalogEntry]) -> None:
        if not changes:
            return
        with self._lock:
            entries = {**self.get(), **changes}
            if len(entries) > MAX_ENTRIES:  # as lidas há mais tempo saem primeiro
                entries = dict(sorted(entries.items(), key=lambda kv: kv[1].read_at)[-MAX_ENTRIES:])
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({k: v.model_dump() for k, v in entries.items()}, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp, self.path)

    def record_run(self, workflow: Workflow, report: ExecutionReport) -> None:
        """Cada Input Data que rodou anota as colunas e as linhas que leu."""
        known = self.get()
        changes: dict[str, CatalogEntry] = {}
        for node in workflow.nodes:
            key = str(node.config.get("dataset") or "")
            result = report.node_results.get(node.id)
            anchor = result.anchors.get("out") if result else None
            if node.type not in INPUT_TYPES or not key or anchor is None or result is None:
                continue
            if result.status != "executed":
                continue
            stamp = known[key].stamp if key in known else ""
            changes[key] = CatalogEntry(
                columns=_names([c.name for c in anchor.columns]),
                rows=anchor.row_count,
                read_at=_now(),
                stamp=stamp,
            )
        self._update(changes)

    # ------------------------------------------------------------------ arquivos em segundo plano

    def _stamp(self, name: str) -> str:
        info = self.datasets.info_of(name)
        if info.missing or info.modified_at is None:
            return ""
        return f"{info.size_bytes}:{info.modified_at.isoformat()}"

    def stale_files(self) -> list[str]:
        known = self.get()
        out = []
        for info in self.datasets.list():
            if info.missing or info.modified_at is None:
                continue
            stamp = f"{info.size_bytes}:{info.modified_at.isoformat()}"
            if known.get(info.name, CatalogEntry()).stamp != stamp:
                out.append(info.name)
        return out

    def scan_files(self) -> None:
        """Lê, um por vez, os arquivos que mudaram ou ainda não foram lidos. Um arquivo que não abre fica de fora."""
        for name in self.stale_files():
            try:
                stamp = self._stamp(name)
                found = self._read(self.datasets.resolve(name))
            except (ProdataError, OSError, ValueError) as exc:
                log.info("Catálogo: %s não foi lido (%s)", name, exc)
                continue
            columns = [str(c.get("name")) for c in found.get("columns", []) if isinstance(c, dict)]  # type: ignore[union-attr]
            rows = found.get("row_count")
            self._update(
                {
                    name: CatalogEntry(
                        columns=_names(columns),
                        rows=rows if isinstance(rows, int) else None,
                        read_at=_now(),
                        stamp=stamp,
                    )
                }
            )

    def scan_in_background(self) -> bool:
        """Começa a leitura dos arquivos, se já não estiver em curso. Devolve se começou agora."""
        with self._lock:
            if self._scanning is not None and self._scanning.is_alive():
                return False
            self._scanning = threading.Thread(target=self.scan_files, name="catalogo-fontes", daemon=True)
            self._scanning.start()
            return True
