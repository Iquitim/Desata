"""Fila de execução (spec 052, RF-5201..5204)."""

from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from prodata.domain.workflow import Workflow
from prodata.engine.run_queue import LeftQueueError, RunQueue
from prodata.engine.runner import WorkflowRunner


def _hold(
    queue: RunQueue, wid: str, started: threading.Event, release: threading.Event, manual: bool = True
) -> threading.Thread:
    def body() -> None:
        with queue.turn(wid, wid.upper(), manual=manual):
            started.set()
            release.wait(5)

    t = threading.Thread(target=body, daemon=True)
    t.start()
    return t


def _wait_waiting(queue: RunQueue, n: int) -> None:
    for _ in range(100):
        if len(queue.snapshot()["waiting"]) == n:  # type: ignore[arg-type]
            return
        time.sleep(0.02)
    raise AssertionError(queue.snapshot())


def test_order_manual_before_automatic_and_status() -> None:
    queue = RunQueue()
    started, release = threading.Event(), threading.Event()
    _hold(queue, "a", started, release)
    assert started.wait(2)
    order: list[str] = []

    def runner(wid: str, manual: bool) -> threading.Thread:
        def body() -> None:
            with queue.turn(wid, wid.upper(), manual=manual):
                order.append(wid)

        t = threading.Thread(target=body, daemon=True)
        t.start()
        return t

    threads = [runner("auto1", False)]
    _wait_waiting(queue, 1)
    threads.append(runner("manual1", True))
    _wait_waiting(queue, 2)
    threads.append(runner("manual2", True))
    _wait_waiting(queue, 3)
    status = queue.status("manual2")
    assert status is not None and status["position"] == 2 and status["waiting_for"] == "A"
    assert queue.snapshot()["running"]["name"] == "A"  # type: ignore[index]
    release.set()
    for t in threads:
        t.join(5)
    assert order == ["manual1", "manual2", "auto1"]  # manual passa na frente da automática (RF-5202)


def test_leave_the_queue() -> None:
    queue = RunQueue()
    started, release = threading.Event(), threading.Event()
    _hold(queue, "a", started, release)
    assert started.wait(2)
    errors: list[BaseException] = []

    def waiter() -> None:
        try:
            with queue.turn("b", "B"):
                pass
        except LeftQueueError as exc:
            errors.append(exc)

    t = threading.Thread(target=waiter, daemon=True)
    t.start()
    _wait_waiting(queue, 1)
    assert queue.leave("b") and not queue.leave("zzz")
    t.join(3)
    assert errors and queue.status("b") is None
    release.set()


def _slow_flow(wid: str) -> Workflow:
    rows = [[str(i)] for i in range(60_000)]
    return Workflow.model_validate({"id": wid, "name": wid.title(), "nodes": [
        {"id": "t", "type": "io.text_input", "config": {"table": {"columns": ["a"], "rows": rows}}},
        {"id": "s", "type": "prep.sort", "config": {"sorts": [{"column": "a", "descending": True}]}},
    ], "edges": [{"id": "e", "source": "t", "sourceHandle": "out", "target": "s", "targetHandle": "in"}]})  # fmt: skip


def test_runner_shows_queue_in_progress_and_cancel_leaves(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enquanto A roda, B aparece na fila com a posição e quem está na frente; Parar tira B da fila."""
    gate = threading.Event()
    original = runner._run_node

    def slow(*args, **kwargs):  # type: ignore[no-untyped-def]
        gate.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_node", slow)
    a = threading.Thread(target=runner.run, args=(_slow_flow("fluxo_a"),), daemon=True)
    a.start()
    for _ in range(100):
        if runner.queue.snapshot()["running"]:
            break
        time.sleep(0.02)
    outcome: list[object] = []

    def run_b() -> None:
        try:
            outcome.append(runner.run(_slow_flow("fluxo_b")))
        except LeftQueueError as exc:
            outcome.append(exc)

    b = threading.Thread(target=run_b, daemon=True)
    b.start()
    for _ in range(100):
        if runner.progress("fluxo_b").get("queue"):
            break
        time.sleep(0.02)
    progress = runner.progress("fluxo_b")
    assert (
        progress["active"]
        and progress["queue"]["position"] == 1
        and progress["queue"]["waiting_for"] == "Fluxo_A"
    )
    assert runner.cancel("fluxo_b")
    b.join(5)
    assert isinstance(outcome[0], LeftQueueError)
    gate.set()
    a.join(10)


def test_queue_route(client: TestClient) -> None:
    got = client.get("/api/execute/fila").json()
    assert got == {"running": None, "waiting": []}
