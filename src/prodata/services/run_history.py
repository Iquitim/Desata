"""Histórico das execuções (spec 051, RF-5151..5155): só neste computador, nunca no espaço da equipe nem no fluxo.

Um arquivo por fluxo, ``<dados>/historico/<id>.jsonl``, uma linha por execução manual, agendada ou pela linha de
comando. Guarda só nomes de caixas, contagens, tempos e tamanhos: **nunca** valores, nomes de colunas, caminhos de
arquivo, consultas ou segredos. Até 200 execuções ou 5 MB por fluxo; passando disso, as mais antigas saem.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from prodata.domain.execution import ExecutionReport
from prodata.domain.workflow import ID_PATTERN, Workflow
from prodata.errors import InvalidInputError

log = logging.getLogger(__name__)

RunOrigin = Literal["manual", "agendada", "linha_de_comando"]
MAX_RUNS = 200
MAX_BYTES = 5 * 1024 * 1024
_ID = re.compile(ID_PATTERN)


def _status(report: ExecutionReport) -> str:
    statuses = {r.status for r in report.node_results.values()}
    if "error" in statuses:
        return "erro"
    if any(
        r.extra.get("stopped") or (r.error or "").startswith("Execução parada")
        for r in report.node_results.values()
    ):
        return "parada"
    return "ok"


def entry_of(
    report: ExecutionReport,
    workflow: Workflow,
    origin: RunOrigin,
    when: datetime | None = None,
    *,
    wait_ms: int = 0,
) -> dict[str, Any]:
    """A linha do histórico: o que roda e quanto, sem nada do conteúdo dos dados."""
    boxes = []
    for node_id, result in report.node_results.items():
        node = workflow.node(node_id)
        m = result.metrics
        boxes.append({
            "id": node_id,
            "nome": node.label or node.type,
            "tipo": node.type,
            "situacao": result.status,
            "ms": result.elapsed_ms,
            "pico": m.peak_delta if m else 0,
            "pico_exato": bool(m and m.peak_exact),
            "linhas_entrada": m.input_rows if m else 0,
            # a saída U do Join repete L, J e R empilhadas: contá-la dobraria as linhas que saíram
            "linhas_saida": sum(p.rows for k, p in m.ports.items() if k != "U") if m else 0,
            "bytes": sum(p.bytes for p in m.ports.values()) if m else 0,
            "origem": m.origin if m else result.status,
            "disco": bool(m and m.spilled),
        })  # fmt: skip
    peaks = [r.metrics.peak_delta for r in report.node_results.values() if r.metrics]
    row: dict[str, Any] = {
        "quando": (when or datetime.now(UTC)).isoformat(timespec="seconds"),
        "origem": origin,
        "duracao_ms": report.total_elapsed_ms,
        "situacao": _status(report),
        "pico": max(peaks) if peaks else 0,
        "caixas": boxes,
        "avisos": [w.kind for w in report.perf_warnings],
        "perfil": report.run_mode.get("profile", "balanced"),  # spec 054, RF-5433
    }
    if wait_ms > 0:
        row["espera_ms"] = int(wait_ms)
    return row


class RunHistory:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._lock = threading.Lock()

    def _path(self, workflow_id: str) -> Path:
        if not _ID.match(workflow_id):
            raise InvalidInputError("Identificador de fluxo inválido.")
        return self.root / f"{workflow_id}.jsonl"

    def _append(self, workflow_id: str, entry: dict[str, Any]) -> dict[str, Any]:
        path = self._path(workflow_id)
        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
            lines.append(line)
            while len(lines) > MAX_RUNS or (
                len(lines) > 1 and sum(len(x.encode("utf-8")) + 1 for x in lines) > MAX_BYTES
            ):
                lines.pop(0)  # as mais antigas saem primeiro (RF-5153)
            tmp = path.with_suffix(".tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.replace(tmp, path)
        return entry

    def record(
        self,
        report: ExecutionReport,
        workflow: Workflow,
        origin: RunOrigin,
        *,
        wait_ms: int = 0,
    ) -> dict[str, Any]:
        return self._append(workflow.id, entry_of(report, workflow, origin, wait_ms=wait_ms))

    def record_timeout(
        self,
        workflow: Workflow,
        origin: RunOrigin,
        elapsed_ms: float,
        message: str,
        *,
        wait_ms: int = 0,
    ) -> dict[str, Any]:
        """Registra execução agendada encerrada pelo vigia de tempo máximo (spec 052, RF-5255)."""
        row: dict[str, Any] = {
            "quando": datetime.now(UTC).isoformat(timespec="seconds"),
            "origem": origin,
            "duracao_ms": round(elapsed_ms, 1),
            "situacao": "erro",
            "pico": 0,
            "caixas": [],
            "avisos": [],
            "motivo": message,
        }
        if wait_ms > 0:
            row["espera_ms"] = int(wait_ms)
        return self._append(workflow.id, row)

    def runs(self, workflow_id: str) -> list[dict[str, Any]]:
        """As execuções do fluxo, da mais nova para a mais antiga (linha estragada fica de fora)."""
        path = self._path(workflow_id)
        if not path.is_file():
            return []
        out = []
        for raw in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(raw))
            except ValueError:
                log.warning("Linha ilegível no histórico de %s, ignorada", workflow_id)
        return out[::-1]

    def totals(self, workflow_id: str) -> list[float]:
        """Tempo total das execuções anteriores bem-sucedidas, da mais antiga para a mais nova (aviso RF-5145)."""
        return [e["duracao_ms"] for e in self.runs(workflow_id)[::-1] if e.get("situacao") == "ok"]

    def export(self, workflow_id: str, fmt: Literal["json", "csv"]) -> str:
        runs = self.runs(workflow_id)
        if fmt == "json":
            return json.dumps(runs, ensure_ascii=False, indent=2)
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";")
        writer.writerow(["quando", "origem", "situacao_execucao", "duracao_ms", "caixa", "tipo", "situacao", "ms",
                         "pico_bytes", "linhas_entrada", "linhas_saida", "bytes", "origem_resultado", "foi_para_o_disco"])  # fmt: skip
        for run in runs:
            for b in run["caixas"]:
                writer.writerow([run["quando"], run["origem"], run["situacao"], run["duracao_ms"], b["nome"], b["tipo"],
                                 b["situacao"], b["ms"], b["pico"], b["linhas_entrada"], b["linhas_saida"], b["bytes"],
                                 b["origem"], b["disco"]])  # fmt: skip
        return out.getvalue()

    def clear(self, workflow_id: str) -> None:
        with self._lock:
            self._path(workflow_id).unlink(missing_ok=True)
