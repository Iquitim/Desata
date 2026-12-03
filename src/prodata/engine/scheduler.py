"""Caixas ao mesmo tempo (spec 054, RF-5401): cada caixa começa quando as anteriores dela terminaram.

Sempre pega a primeira caixa pronta na ordem do fluxo; com ``max_parallel = 1``, a sequência é exatamente a de antes.
Uma caixa "sozinha" (o Fim de um laço, o subfluxo, a caixa cujo limite de memória é medido no processo principal) só
começa com nada em curso, e nada começa enquanto ela roda. As caixas com a mesma chave de recurso (T02) rodam uma de
cada vez, na ordem do fluxo.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from prodata.domain.workflow import Workflow
from prodata.engine import graph


def default_parallel() -> int:
    """Equilibrado (RF-5431): a metade dos núcleos, de 2 a 4."""
    return max(2, min(4, (os.cpu_count() or 2) // 2))


@dataclass
class Plan:
    """O que o agendador precisa saber de cada caixa."""

    order: list[str]
    deps: dict[str, set[str]]
    alone: set[str] = field(default_factory=set)
    keys: dict[str, set[str]] = field(default_factory=dict)
    max_parallel: int = 1
    # Admissão pela memória (RF-5402): quanto a caixa deve ocupar, perguntado na hora de começar (as entradas já
    # estão prontas), e quanto cabe. Sem ``budget``, não há admissão.
    cost_of: Callable[[str], int] = lambda _node_id: 0
    budget: Callable[[], int] | None = None
    # Avisado a cada rodada com as caixas prontas que esperam memória (para o andamento).
    on_wait: Callable[[list[str]], None] = lambda _ids: None


def dependencies(
    workflow: Workflow, order: list[str], skip: set[str], first: set[str]
) -> dict[str, set[str]]:
    """As caixas que precisam terminar antes de cada uma: as anteriores no grafo (as de dentro dos laços contam pelo
    Fim do laço, que as executa) e, se ``first`` não está vazio, todas as de ``first`` (as fontes, sem ninguém
    olhando)."""
    run = [n for n in order if n not in skip]
    present = set(run)
    out: dict[str, set[str]] = {}
    for node_id in run:
        before = graph.ancestors(workflow, node_id) & present
        if node_id not in first:
            before |= first & present
        before.discard(node_id)
        out[node_id] = before
    return out


def run(plan: Plan, step: Callable[[str], None]) -> None:
    """Executa ``step`` para cada caixa de ``plan.deps``, na ordem do fluxo, até ``max_parallel`` ao mesmo tempo."""
    pending = [n for n in plan.order if n in plan.deps]
    if plan.max_parallel <= 1:
        for node_id in pending:
            step(node_id)
        return
    done: set[str] = set()
    running: dict[Future[None], str] = {}
    costs: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=plan.max_parallel, thread_name_prefix="caixa") as pool:
        while pending or running:
            picked, waiting = _ready(plan, pending, done, set(running.values()), costs)
            plan.on_wait(waiting)
            for node_id in picked:
                pending.remove(node_id)
                running[pool.submit(step, node_id)] = node_id
            if not running:  # nada pronto nem em curso: dependência que nunca termina (não deveria acontecer)
                raise RuntimeError(f"Caixas sem como começar: {', '.join(pending)}")
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                node_id = running.pop(future)
                done.add(node_id)
                costs.pop(node_id, None)
                future.result()  # um erro inesperado do agendador sobe (o da caixa já virou resultado)


def _ready(
    plan: Plan, pending: list[str], done: set[str], running: set[str], costs: dict[str, int]
) -> tuple[list[str], list[str]]:
    """As que podem começar agora, na ordem do fluxo, e as prontas que esperam memória. (Com uma sozinha em curso,
    nada é escolhido: ela começou com nada em curso e ``run`` só volta a escolher quando algo termina.)"""
    picked: list[str] = []
    waiting: list[str] = []
    room = plan.budget() if plan.budget is not None and running else None
    used = sum(costs.get(n, 0) for n in running)
    busy = set().union(*(plan.keys.get(n, set()) for n in running))
    waiting_keys: set[str] = set()  # chave de uma caixa anterior que ainda não começou: a vez é dela
    for node_id in pending:
        if len(running) + len(picked) >= plan.max_parallel:
            break
        mine = plan.keys.get(node_id, set())
        ready = plan.deps[node_id] <= done
        if ready and not (mine & (busy | waiting_keys)):
            if node_id in plan.alone:
                if not running and not picked:
                    picked.append(node_id)
                break  # a sozinha espera as que estão em curso, e nada passa na frente dela
            cost = plan.cost_of(node_id) if plan.budget is not None else 0
            if (running or picked) and plan.budget is not None:
                room = plan.budget() if room is None else room
                if used + cost > room:  # junto com as outras não cabe: espera a vez (RF-5402)
                    waiting.append(node_id)
                    waiting_keys |= mine
                    continue
            costs[node_id] = cost
            used += cost
            picked.append(node_id)
            busy |= mine
        waiting_keys |= mine
    return picked, waiting
