"""Limites de tempo e de memória por fluxo e por caixa (spec 052, RF-5231..5234).

- Precedência (RF-5232): o limite da caixa (Avançado) vale mais que o do fluxo.
- Padrões (RF-5233): na tela, sem limite de tempo; agendado, 2 h por fluxo; isolada, 1/2 da RAM.
- Mensagens (RF-5234): número, pico (quando há memória), sugestão e escopo (``node`` ou ``workflow``) para o link
  "Mudar o limite" abrir o lugar certo.
"""

from __future__ import annotations

import time
from typing import Any, Literal

from prodata.domain.execution import NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.engine.metrics import Reading
from prodata.errors import ProdataError

LimitKind = Literal["memory", "time"]
LimitScope = Literal["node", "workflow"]

MEMORY_HINT = "Filtre linhas ou escolha só as colunas necessárias antes desta caixa, ou aumente o limite."
# Fora do grande volume (spec 053), a sugestão inclui o modo que lê em partes.
MEMORY_HINT_LARGE = (
    "Filtre linhas ou escolha só as colunas necessárias antes desta caixa, use o modo grande volume (em Execução do "
    "fluxo…) ou aumente o limite."
)
TIME_HINT = "Filtre ou resuma antes desta caixa, ou aumente o limite."


def format_memory_mb(mb: int) -> str:
    """500 -> '500 MB', 2048 -> '2 GB', 2355 -> '2,3 GB'."""
    if mb >= 1024:
        if mb % 1024 == 0:
            return f"{mb // 1024} GB"
        return f"{mb / 1024:.1f} GB".replace(".", ",")
    return f"{mb} MB"


def format_bytes(n: int) -> str:
    if n >= 2**30:
        return f"{n / 2**30:.1f} GB".replace(".", ",")
    if n > 0:
        return f"{max(1, round(n / 2**20))} MB"
    return "0 MB"


def format_duration(seconds: int) -> str:
    """30 -> '30 s', 600 -> '10 min', 7200 -> '2 h', 90 -> '1 min 30 s'."""
    s = max(1, int(seconds))
    if s < 60:
        return f"{s} s"
    if s % 3600 == 0:
        return f"{s // 3600} h"
    if s % 60 == 0:
        return f"{s // 60} min"
    if s >= 3600:
        h, rem = divmod(s, 3600)
        m = rem // 60
        return f"{h} h {m} min" if m else f"{h} h"
    m, rem = divmod(s, 60)
    return f"{m} min {rem} s"


class LimitExceededError(ProdataError):
    """A caixa (ou o fluxo) passou do limite de tempo ou de memória (RF-5234)."""

    def __init__(
        self,
        kind: LimitKind,
        limit: int,
        message: str,
        *,
        scope: LimitScope = "node",
        peak_bytes: int = 0,
        peak_exact: bool = True,
        hint: str = "",
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.limit = limit
        self.scope = scope
        self.peak_bytes = peak_bytes
        self.peak_exact = peak_exact
        self.hint = hint

    def extra_dict(self) -> dict[str, Any]:
        return {
            "limit_hit": {
                "kind": self.kind,
                "scope": self.scope,
                "limit": self.limit,
                "peak_bytes": self.peak_bytes,
                "peak_exact": self.peak_exact,
                "hint": self.hint,
            }
        }


def memory_error(
    limit_mb: int, *, peak_bytes: int = 0, scope: LimitScope = "node", exact: bool = True
) -> LimitExceededError:
    prefix = "" if exact else "~"
    peak = f" (pico {prefix}{format_bytes(peak_bytes)})" if peak_bytes > 0 else ""
    msg = f"Passou do limite de memória de {format_memory_mb(limit_mb)}{peak}."
    return LimitExceededError(
        "memory", limit_mb, msg, scope=scope, peak_bytes=peak_bytes, peak_exact=exact, hint=MEMORY_HINT_LARGE
    )


def time_error(limit_seconds: int, *, scope: LimitScope = "node") -> LimitExceededError:
    msg = f"Passou do tempo máximo de {format_duration(limit_seconds)}."
    return LimitExceededError("time", limit_seconds, msg, scope=scope, hint=TIME_HINT)


def flow_time_limit(workflow: Workflow, default_time_limit_s: int = 0) -> int:
    """Tempo máximo efetivo do fluxo em segundos (0 = sem limite)."""
    return workflow.execution.limit_seconds or default_time_limit_s


def node_memory_limit(workflow: Workflow, cfg: Any) -> tuple[int, LimitScope]:
    """(limite em MB, escopo). 0 = padrão (1/2 da RAM na isolada; sem teto extra no processo principal)."""
    node_mb = int(getattr(cfg, "limit_memory_mb", 0) or 0)
    if node_mb > 0:
        return node_mb, "node"
    if workflow.execution.limit_memory_mb > 0:
        return workflow.execution.limit_memory_mb, "workflow"
    return 0, "workflow"


def node_time_limit(
    workflow: Workflow, cfg: Any, flow_started: float, default_time_limit_s: int = 0
) -> tuple[float, int, LimitScope]:
    """(tempo restante em s para esta caixa, limite a mostrar na mensagem, escopo). ``(0.0, 0, 'workflow')`` = sem limite."""
    node_s = int(getattr(cfg, "limit_seconds", 0) or 0)
    if node_s > 0:  # limite da caixa vale mais que o do fluxo (RF-5232)
        return float(node_s), node_s, "node"
    flow_s = flow_time_limit(workflow, default_time_limit_s)
    if flow_s > 0:
        remaining = max(0.001, flow_s - (time.perf_counter() - flow_started))
        return remaining, flow_s, "workflow"
    return 0.0, 0, "workflow"


def flow_expired(
    workflow: Workflow, flow_started: float, default_time_limit_s: int = 0
) -> LimitExceededError | None:
    """Se o tempo máximo do fluxo já venceu, devolve o erro correspondente; senão None."""
    flow_s = flow_time_limit(workflow, default_time_limit_s)
    if flow_s > 0 and (time.perf_counter() - flow_started) >= flow_s:
        return time_error(flow_s, scope="workflow")
    return None


def check_main_process(
    workflow: Workflow,
    node: Node,
    result: NodeResult,
    reading: Reading,
    flow_started: float,
    default_time_limit_s: int = 0,
) -> LimitExceededError | None:
    """Confere limites após uma caixa no processo principal (RF-5234): tempo e memória pelo amostrador da 051."""
    if result.status != "executed" or "isolada" in result.extra:
        return None
    node_s = int(node.config.get("limit_seconds") or 0)
    if node_s > 0 and result.elapsed_ms > node_s * 1000:
        return time_error(node_s, scope="node")
    if node_s == 0 and (expired := flow_expired(workflow, flow_started, default_time_limit_s)) is not None:
        return expired
    node_mb = int(node.config.get("limit_memory_mb") or 0)
    limit_mb = node_mb if node_mb > 0 else workflow.execution.limit_memory_mb
    scope: LimitScope = "node" if node_mb > 0 else "workflow"
    # No processo principal compara só o quanto esta caixa subiu (peak_delta), não o total já ocupado pelo programa.
    if limit_mb > 0 and reading.peak_delta > limit_mb * 2**20:
        return memory_error(limit_mb, peak_bytes=reading.peak_delta, scope=scope, exact=False)
    return None


def check_before_node(workflow: Workflow, node: Node, progress: dict[str, Any]) -> LimitExceededError | None:
    """Confere antes de rodar uma caixa se o tempo máximo do fluxo já venceu (quando a caixa não tem tempo próprio)."""
    if node.config.get("limit_seconds"):
        return None
    return flow_expired(workflow, progress.get("flow_started", 0.0), progress.get("default_time_limit_s", 0))


def workflow_time_stop(result: NodeResult) -> str | None:
    """Motivo de parada se o resultado estourou o tempo máximo do fluxo."""
    hit = result.extra.get("limit_hit")
    if hit and hit.get("scope") == "workflow" and hit.get("kind") == "time":
        return result.error
    return None


def as_node_result(exc: LimitExceededError, annotation: str = "", elapsed_ms: float = 0.0) -> NodeResult:
    """Converte ``LimitExceededError`` num ``NodeResult`` de erro com ``limit_hit``."""
    label = "Passou do limite de memória" if exc.kind == "memory" else "Passou do tempo máximo"
    return NodeResult(
        status="error",
        error=exc.message,
        annotation=annotation or label,
        elapsed_ms=elapsed_ms,
        extra=exc.extra_dict(),
    )
