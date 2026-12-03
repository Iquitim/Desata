"""Mesma leitura, uma vez (spec 054, RF-5411, RF-5412, RF-5414).

Duas caixas (no mesmo fluxo ou em fluxos abertos em abas) que leem a mesma fonte com as mesmas opções e a mesma versão
do arquivo têm a mesma impressão: a segunda usa as tabelas da primeira em vez de ler de novo. O mesmo vale para o
subfluxo (a impressão dele já tem a versão do subfluxo e as entradas). O índice separa as origens: o que foi lido num
espaço da equipe não serve a um fluxo do computador, e vice-versa.
"""

from __future__ import annotations

import threading
from typing import Any

from prodata.domain.execution import NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.errors import ProdataError

SHAREABLE = ("io.input_data", "flow.subflow")


class SharedReads:
    def __init__(self) -> None:
        self._index: dict[tuple[str, str], tuple[str, str, str, str]] = {}
        self._lock = threading.Lock()

    def remember(self, origin: str, fingerprint: str, workflow: Workflow, node: Node, name: str) -> None:
        if node.type in SHAREABLE:
            with self._lock:
                self._index[(origin, fingerprint)] = (workflow.id, node.id, name, workflow.name)

    def find(self, origin: str, fingerprint: str) -> tuple[str, str, str, str] | None:
        with self._lock:
            return self._index.get((origin, fingerprint))

    def forget(self, origin: str, fingerprint: str) -> None:
        with self._lock:
            self._index.pop((origin, fingerprint), None)


def reuse(
    runner: Any, workflow: Workflow, node: Node, fingerprint: str, annotation: str, summarize: Any
) -> NodeResult | None:
    """As tabelas da mesma leitura feita por outra caixa, se ainda valem; ``None``: leia."""
    if node.type not in SHAREABLE:
        return None
    from prodata.engine.cache import NodeEntry

    origin = runner.origin
    hit = runner.shared_reads.find(origin, fingerprint)
    if hit is None or (hit[0], hit[1]) == (workflow.id, node.id):
        return None
    other_flow, other_node, name, flow_name = hit
    entry = runner.cache.get(other_flow, other_node)
    if entry is None or entry.fingerprint != fingerprint or entry.models:
        runner.shared_reads.forget(origin, fingerprint)
        return None
    try:  # da memória sem copiar; do disco, o Arrow pronto
        tables = {port: entry.tables[port] for port in entry.tables}
    except ProdataError, OSError:  # o arquivo do outro fluxo sumiu: lê de novo
        runner.shared_reads.forget(origin, fingerprint)
        return None
    note = {"de": name, "fluxo": flow_name, "outro_fluxo": other_flow != workflow.id}
    extra = {**entry.extra, "leitura_reaproveitada": note}
    mine = NodeEntry(fingerprint=fingerprint, tables=tables, extra=extra, elapsed_ms=0.0)
    runner.cache.put(workflow.id, node.id, mine)
    return NodeResult(
        status="cached", elapsed_ms=0.0, anchors=summarize(mine), annotation=annotation, extra=extra
    )
