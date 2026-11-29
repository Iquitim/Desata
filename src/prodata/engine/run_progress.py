"""Andamento da execução e mensagem de Parar (spec 052, RF-5222).

Mantém fora de ``runner.py`` a formatação do andamento devolvido por ``progress()``. Quando a pessoa clica em Parar
durante uma caixa no processo principal que não pode ser interrompida no meio, o ``detail`` informa isso junto com o
tempo que a caixa já levou.
"""

from __future__ import annotations

import time
from typing import Any

from prodata.engine.run_queue import RunQueue


def format_elapsed(seconds: float) -> str:
    """Tempo decorrido em português, para a mensagem de Parar."""
    s = max(0.0, seconds)
    if s < 10:
        return f"{s:.1f} s".replace(".", ",")
    total = int(s)
    if total < 60:
        return f"{total} s"
    mins, rem = divmod(total, 60)
    if mins < 60:
        return f"{mins} min {rem:02d} s"
    hours, mins = divmod(mins, 60)
    return f"{hours} h {mins:02d} min"


def stopping_detail(name: str, elapsed_s: float) -> str:
    """Texto do RF-5222 para caixa no processo principal que não pode ser interrompida no meio."""
    return f"Parando depois de {name} (esta caixa não pode ser interrompida no meio) · {format_elapsed(elapsed_s)}"


def begin_node(progress: dict[str, Any], node_id: str, name: str, *, interruptible: bool = False) -> None:
    """Registra a caixa que começa agora, o nome amigável dela e o instante de início."""
    progress["running"] = node_id
    progress["running_name"] = name
    progress["node_started"] = time.perf_counter()
    progress["interruptible"] = interruptible
    progress["detail"] = None


def snapshot(current: dict[str, Any] | None, queue: RunQueue, workflow_id: str) -> dict[str, Any]:
    """Foto do andamento de um fluxo para ``WorkflowRunner.progress``."""
    if current is None:
        return {"running": None, "done": {}, "order": [], "active": False}
    if current.get("queued"):  # esperando a vez (spec 052, RF-5201)
        return {
            "running": None,
            "done": {},
            "order": list(current["order"]),
            "active": True,
            "queue": queue.status(workflow_id),
        }
    started = current.get("node_started")
    elapsed = max(0.0, time.perf_counter() - float(started)) if started is not None else 0.0
    cancelling = bool(current.get("cancel"))
    interruptible = bool(current.get("interruptible"))
    detail = current.get("detail")
    if cancelling and current.get("running"):
        if not interruptible:
            name = str(current.get("running_name") or current["running"])
            detail = stopping_detail(name, elapsed)
        else:
            detail = detail or "Parando…"
    return {
        "running": current["running"],
        "done": dict(current["done"]),
        "detail": detail,
        "order": list(current["order"]),
        "active": True,
        "cancelling": cancelling,
        "interruptible": interruptible,
        "running_elapsed_s": round(elapsed, 1),
        "waiting_external": current.get("waiting_external"),
    }
