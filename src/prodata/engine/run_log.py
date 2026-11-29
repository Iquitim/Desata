"""Linha do Log de cada caixa (o que a tela mostra na aba Log e o relatório leva)."""

from __future__ import annotations

from prodata.domain.execution import LogEntry, NodeResult
from prodata.domain.workflow import Workflow
from prodata.nodes import REGISTRY


def log_entry(workflow: Workflow, node_id: str, result: NodeResult) -> LogEntry:
    node = workflow.node(node_id)
    spec = REGISTRY.get(node.type)
    return LogEntry(
        node_id=node_id,
        node_name=node.label or (spec.name if spec else node.type),
        status=result.status,
        elapsed_ms=result.elapsed_ms,
        message=log_message(result),
    )


def log_message(result: NodeResult) -> str:
    rows = sum(a.row_count for a in result.anchors.values() if a.kind == "data")
    match result.status:
        case "executed":
            # o tempo fica na coluna própria do Log, formatado na tela com o separador escolhido (spec 038)
            text = f"{rows:,} linha(s)".replace(",", ".")
            warnings = result.extra.get("warnings") or []
            return f"{text} · atenção: {' '.join(warnings)}" if warnings else text
        case "cached":
            count = f"{rows:,}".replace(",", ".")
            if disk_note := result.extra.get("disk_note"):
                return f"{count} linha(s), reaproveitado ({disk_note})"
            return f"{count} linha(s), reaproveitado do cache"
        case "disabled":
            return "Desabilitado"
        case _:
            return result.error or ""
