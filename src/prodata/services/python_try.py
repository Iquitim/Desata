"""Testar a caixa Python com uma amostra e mostrar o texto dos arquivos (spec 065, RF-6505, RF-6533, RF-6534).

O Testar lê as tabelas que chegaram na caixa na última execução (como a prévia da Formula, spec 063), corta cada uma
em ``amostra`` linhas e roda o código no mesmo processo separado da execução, com a mesma regra de aprovação. Nada
é gravado no resultado do fluxo.
"""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path
from typing import Any

import polars as pl

from prodata.domain.workflow import Workflow
from prodata.engine import constants as constants_engine
from prodata.engine import python_run, python_text
from prodata.engine.node_context import input_labels
from prodata.engine.serialize import json_rows
from prodata.errors import InvalidInputError, NotFoundError
from prodata.nodes.base import NodeContext, in_group
from prodata.nodes.python_box import PythonConfig, build_request, files_of, output_name
from prodata.services import python_libs

PREVIEW_ROWS = 200
TRY_FILES = 20  # com uma pasta e "uma vez por arquivo", o teste usa os primeiros arquivos
NOT_UNDERSTOOD = "nao_entendidas"
_stops: dict[str, threading.Event] = {}
_lock = threading.Lock()


def python_node(workflow: Workflow, node_id: str) -> Any:
    try:
        node = workflow.node(node_id)
    except KeyError as exc:
        raise NotFoundError("Caixa não encontrada no fluxo.") from exc
    if node.type != "code.python":
        raise InvalidInputError("Esta caixa não é uma caixa Python.")
    return node


def file_text(workflow: Workflow, node_id: str, path: str, max_lines: int) -> dict[str, Any]:
    """Painel Texto do arquivo: só de um arquivo que a caixa escolheu (direto ou dentro da pasta escolhida)."""
    cfg = PythonConfig.model_validate(python_node(workflow, node_id).config or {})
    chosen = {str(Path(p)) for p in files_of(cfg).values()}
    target = str(Path(path))
    if target not in chosen:
        raise InvalidInputError("Este arquivo não está entre os arquivos da caixa.")
    return {"caminho": target, **python_text.head(Path(target), max_lines)}


def stop(token: str) -> bool:
    with _lock:
        event = _stops.get(token)
    if event is not None:
        event.set()
    return event is not None


def _inputs(services: Any, workflow: Workflow, node: Any, sample: int) -> dict[str, pl.DataFrame] | None:
    tables: dict[str, pl.DataFrame] = {}
    for edge in (e for e in workflow.edges if e.target == node.id):
        lazy = services.cache.frame(workflow.id, edge.source, edge.source_handle)
        if lazy is None:
            return None  # a caixa de cima ainda não executou: a tela pede para executar antes
        tables[edge.target_handle] = lazy.head(sample).collect()
    return tables


def _context(services: Any, workflow: Workflow, node: Any, tables: dict[str, pl.DataFrame]) -> NodeContext:
    resolved = constants_engine.resolve(workflow, services.constants.all())
    if problem := resolved.problems.get(node.id):
        raise InvalidInputError(problem)
    return NodeContext(
        inputs={p: tables[p] for p in in_group(tables, "in")},
        models={},
        datasets=services.datasets,
        exports_dir=services.settings.exports_dir,
        constants=resolved.values.get(node.id, {}),
        input_labels=input_labels(workflow, node.id),
        workflow_id=workflow.id,
        node_id=node.id,
    )


def _file_lines(files: dict[str, str]) -> int:
    total = 0
    for path in files.values():
        try:
            total += len(python_text.read_lines(Path(path)))
        except OSError:
            continue
    return total


def try_box(services: Any, workflow: Workflow, node_id: str, token: str = "") -> dict[str, Any]:
    """Roda o código com a amostra. Sem aprovação, devolve o motivo (o mesmo do runner, RF-6505)."""
    node = python_node(workflow, node_id)
    cfg = PythonConfig.model_validate(node.config or {})
    services.python_approvals.check(workflow.id, node.id, dict(node.config))
    if absent := python_libs.missing(_libraries(services), cfg.bibliotecas):
        raise python_libs.MissingLibraryError(absent)
    tables = _inputs(services, workflow, node, cfg.amostra)
    if tables is None:
        return {"ready": False}
    request = build_request(_context(services, workflow, node, tables), cfg, _libraries(services))
    notes: list[str] = []
    if cfg.por_arquivo and len(request.files) > TRY_FILES:
        request.files = dict(list(request.files.items())[:TRY_FILES])
        notes.append(f"O teste usou os primeiros {TRY_FILES} arquivos da pasta.")
    event = threading.Event()
    if token:
        with _lock:
            _stops[token] = event
    try:
        with tempfile.TemporaryDirectory(prefix="prodata-python-teste-") as folder:
            answer = python_run.run(request, Path(folder), cancelled=event.is_set)
    finally:
        with _lock:
            _stops.pop(token, None)
    return _report(cfg, answer, request, [*notes, *answer.notes])


def _libraries(services: Any) -> Path | None:
    storage = getattr(services.settings, "storage_dir", None)
    return Path(storage) / "python" / "bibliotecas" if storage else None


def _report(
    cfg: PythonConfig, answer: python_run.Answer, request: python_run.Request, notes: list[str]
) -> dict[str, Any]:
    outputs: list[dict[str, Any]] = []
    records = not_understood = 0
    for slot in range(1, cfg.saidas + 1):
        frame = answer.tables.get(slot)
        name = output_name(cfg, slot)
        if frame is None:
            notes.append(f"A saída {name or f'#{slot}'} não recebeu tabela. Use saida[{slot}] = tabela.")
            frame = pl.DataFrame()
        if name == NOT_UNDERSTOOD:
            not_understood += frame.height
        else:
            records += frame.height
        outputs.append(
            {
                "porta": f"out{slot}",
                "nome": name,
                "linhas": frame.height,
                "colunas": [{"nome": c, "tipo": str(t)} for c, t in frame.schema.items()],
                "amostra": json_rows(frame.head(PREVIEW_ROWS)),
                "destaque": name == NOT_UNDERSTOOD,
            }
        )
    out: dict[str, Any] = {
        "ready": True,
        "saidas": outputs,
        "mensagens": answer.messages[-500:],
        "notas": notes,
    }
    if request.files:
        out["texto"] = {
            "linhas_arquivo": _file_lines(request.files),
            "registros": records,
            "nao_entendidas": not_understood,
        }
    return out
