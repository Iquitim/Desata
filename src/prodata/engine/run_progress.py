"""Andamento da execução e mensagem de Parar (spec 052, RF-5222).

Mantém fora de ``runner.py`` a formatação do andamento devolvido por ``progress()``. Quando a pessoa clica em Parar
durante uma caixa no processo principal que não pode ser interrompida no meio, o ``detail`` informa isso junto com o
tempo que a caixa já levou.
"""

from __future__ import annotations

import time
from typing import Any

from prodata.engine import meter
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
    running = progress.setdefault("running_all", [])  # spec 054: várias ao mesmo tempo
    if node_id not in running:
        running.append(node_id)
    progress.setdefault("names", {})[node_id] = name
    progress["running_name"] = name
    progress["node_started"] = time.perf_counter()
    progress["interruptible"] = interruptible
    progress["detail"] = None
    progress["andamento_caixa"] = None  # o progresso de verdade da caixa da vez (spec 053)
    progress["medidores"] = []
    progress["plan_nodes"] = []


def end_node(progress: dict[str, Any], node_id: str) -> None:
    """A caixa terminou: sai das que estão em curso (spec 054)."""
    running = progress.get("running_all") or []
    if node_id in running:
        running.remove(node_id)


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
    measured = andamento(current, started)
    if measured is not None:
        detail = measured["text"]
    together = list(current.get("running_all") or [])
    if cancelling and len(together) > 1:  # spec 054: várias em curso; nenhuma nova começa
        names = current.get("names") or {}
        detail = (
            f"Parando: esperando {len(together)} caixas em curso terminarem "
            f"({', '.join(str(names.get(n, n)) for n in together)})"
        )
    elif cancelling and current.get("running"):
        if not interruptible:
            name = str(current.get("running_name") or current["running"])
            detail = stopping_detail(name, elapsed)
        else:
            detail = detail or "Parando…"
    return {
        "running": current["running"],
        "running_all": list(current.get("running_all") or []),  # spec 054
        "waiting_memory": list(current.get("waiting_memory") or []),  # spec 054, RF-5402
        "done": dict(current["done"]),
        "detail": detail,
        "order": list(current["order"]),
        "active": True,
        "cancelling": cancelling,
        "interruptible": interruptible,
        "running_elapsed_s": round(elapsed, 1),
        "waiting_external": current.get("waiting_external"),
        "andamento": measured,  # spec 053, RF-5331..5333
        "plan_nodes": list(current.get("plan_nodes") or []),
    }


def andamento(current: dict[str, Any], node_started: float | None) -> dict[str, Any] | None:
    """O progresso de verdade: os contadores do plano que está indo para o disco (grande volume) ou o que a caixa
    informou (o banco gravando em lotes). ``None``: nada a medir (a tela fica no "Executando…")."""
    if meters := current.get("medidores"):
        return meter.snapshot(
            meters, float(current.get("medindo_desde") or node_started or time.perf_counter())
        )
    box = current.get("andamento_caixa")
    if box:
        elapsed = time.perf_counter() - float(node_started or time.perf_counter())
        return meter.describe(
            int(box["done"]), box.get("total"), str(box.get("unit") or "linhas"), False, elapsed
        )
    return None
