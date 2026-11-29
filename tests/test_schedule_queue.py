"""Spec 052 T06: fila do agendador, cache separado, tela×agendado, marca no espaço e vigia de tempo máximo (RF-5251..5255, CA-05, CA-06)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from prodata.cli import _team_running_msg
from prodata.config import Settings
from prodata.connectors import MemorySecretStore
from prodata.domain.workflow import Workflow
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.main import build_services
from prodata.scheduling.model import Schedule, ScheduleOptions
from prodata.scheduling.queue import (
    FlowRunLock,
    ScheduleQueue,
    format_wait,
    read_max_concurrent,
    write_max_concurrent,
)
from prodata.scheduling.store import ScheduleStore
from prodata.scheduling.watchdog import ScheduleWatchdog
from prodata.team.identity import IdentityStore
from prodata.team.schedules import TeamSchedules
from prodata.team.signing import Member, Members

# ------------------------------------------------------------------ RF-5251: fila de agendamentos e concorrência


def test_max_concurrent_config_clamps_to_1_to_4(tmp_path: Path) -> None:
    assert read_max_concurrent(tmp_path) == 1
    assert write_max_concurrent(tmp_path, 3) == 3
    assert read_max_concurrent(tmp_path) == 3
    assert write_max_concurrent(tmp_path, 99) == 4
    assert write_max_concurrent(tmp_path, 0) == 1


def test_format_wait_human_readable() -> None:
    assert format_wait(0.2) == ""
    assert format_wait(4) == "esperou 4 s na fila"
    assert format_wait(12 * 60) == "esperou 12 min na fila"
    assert format_wait(65 * 60) == "esperou 1 h 5 min na fila"


def test_schedule_queue_serializes_in_arrival_order_and_cleans_dead_pids(tmp_path: Path) -> None:
    """RF-5251: 1 por vez por padrão; 2º aparece na fila e mede espera; bilhete de PID morto sai sozinho."""
    queue = ScheduleQueue(tmp_path)
    # Bilhete órfão de um PID inexistente não trava a fila.
    queue.folder.mkdir(parents=True, exist_ok=True)
    orphan = queue.folder / "00000000000000000001_99999999_deadbeef_aa.ticket.json"
    orphan.write_text(
        json.dumps({"schedule_id": "deadbeef", "workflow": "Morto", "pid": 99999999, "status": "running"}),
        encoding="utf-8",
    )

    t1 = queue.acquire("aaaaaaaa", "Fluxo A", poll_s=0.05)
    assert t1 is not None
    assert not orphan.exists()

    entered = threading.Event()
    waited_pos: list[int] = []
    t2_holder: list[Any] = []

    def worker2() -> None:
        t2 = queue.acquire("bbbbbbbb", "Fluxo B", poll_s=0.05, on_wait=lambda p: waited_pos.append(p))
        t2_holder.append(t2)
        entered.set()

    th = threading.Thread(target=worker2)
    th.start()
    time.sleep(0.35)
    assert not entered.is_set()
    snap = queue.snapshot()
    assert snap["aaaaaaaa"]["state"] == "running"
    assert snap["bbbbbbbb"]["state"] == "queued"
    assert snap["bbbbbbbb"]["position"] == 1
    assert waited_pos == [1]

    t1.release()
    th.join(timeout=5)
    assert entered.is_set()
    t2 = t2_holder[0]
    assert t2 is not None and t2.wait_seconds >= 0.25
    t2.release()
    assert queue.snapshot() == {}


def test_schedule_queue_allows_parallel_when_max_concurrent_is_2(tmp_path: Path) -> None:
    write_max_concurrent(tmp_path, 2)
    queue = ScheduleQueue(tmp_path)
    t1 = queue.acquire("11111111", "A", poll_s=0.05)
    t2 = queue.acquire("22222222", "B", poll_s=0.05)
    assert t1 is not None and t2 is not None
    snap = queue.snapshot()
    assert snap["11111111"]["state"] == "running"
    assert snap["22222222"]["state"] == "running"
    t1.release()
    t2.release()


# ------------------------------------------------------------------ RF-5252: cache separado do agendador


def test_scheduled_services_use_separate_cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RF-5252: agendado grava em <cache>/agendado/ e não apaga nem mistura com o cache da tela."""
    from prodata import cli

    monkeypatch.setenv("PRODATA_STORAGE_DIR", str(tmp_path / "dados"))
    monkeypatch.setenv("PRODATA_SEED_SAMPLES", "false")
    monkeypatch.setenv("PRODATA_SECRETS_BACKEND", "memory")

    screen = cli._services(scheduled=False)
    sched = cli._services(scheduled=True)
    assert sched.cache.cache_dir == screen.cache.cache_dir / "agendado"
    assert sched.cache.cache_dir != screen.cache.cache_dir


# ------------------------------------------------------------------ RF-5253: mesmo fluxo na tela e no agendado


def test_same_flow_waits_between_screen_and_scheduled_with_progress_notice(
    tmp_path: Path, store: DatasetStore
) -> None:
    """RF-5253: tela esperando o agendado expõe waiting_external no progress() e executa assim que termina."""
    storage = tmp_path / "dados"
    exports = tmp_path / "exports"
    exports.mkdir()
    wf = Workflow.model_validate(
        {
            "id": "mesmo_fluxo",
            "name": "Vendas",
            "nodes": [
                {"id": "a", "type": "io.text_input", "config": {"table": {"columns": ["x"], "rows": [["1"]]}}}
            ],
            "edges": [],
        }
    )
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, exports, storage_dir=storage)

    # Simula execução agendada segurando a marca do mesmo fluxo.
    mark = FlowRunLock(storage).acquire("mesmo_fluxo", "Vendas", "agendado", poll_s=0.05)
    assert mark is not None

    seen_waiting: list[str] = []
    report_box: list[Any] = []

    def run_on_screen() -> None:
        report_box.append(runner.run(wf))

    th = threading.Thread(target=run_on_screen)
    th.start()
    deadline = time.perf_counter() + 4.0
    while time.perf_counter() < deadline:
        snap = runner.progress("mesmo_fluxo")
        if snap.get("waiting_external"):
            seen_waiting.append(str(snap["waiting_external"]))
            break
        time.sleep(0.05)
    assert seen_waiting and "agendada" in seen_waiting[0]

    # Libera a execução agendada → a tela prossegue e conclui.
    mark.release()
    th.join(timeout=5)
    assert report_box and report_box[0].node_results["a"].status == "executed"


# ------------------------------------------------------------------ RF-5254 / CA-06: marca assinada no espaço


def test_team_running_mark_prevents_concurrent_runs_and_expires_after_limit(tmp_path: Path) -> None:
    """CA-06 e RF-5254: marca assinada 'rodando' bloqueia o 2º computador com nome/hora e vence após o prazo."""
    space_root = tmp_path / "espaco"
    ana_id = IdentityStore(MemorySecretStore(), tmp_path / "ana.json")
    ana = ana_id.set_name("Ana")
    bruno_id = IdentityStore(MemorySecretStore(), tmp_path / "bruno.json")
    bruno = bruno_id.set_name("Bruno")
    members = Members(
        espaco="0123456789abcdef",
        versao=1,
        assinada_por=ana.usuario,
        chave_publica=ana.chave_publica,
        assinatura="test",
        membros=[
            Member(usuario=ana.usuario, nome=ana.nome, papel="publicador", chave_publica=ana.chave_publica),
            Member(
                usuario=bruno.usuario, nome=bruno.nome, papel="publicador", chave_publica=bruno.chave_publica
            ),
        ],
    )
    ts = TeamSchedules(space_root, "0123456789abcdef")
    t0 = datetime(2026, 11, 29, 11, 2, tzinfo=UTC)

    # Ana começa com validade de 300 s.
    ok_ana, mark_ana = ts.claim_running("fluxo_vendas", "aaaaaaaa", 300, ana_id, "PC-ANA", members, now=t0)
    assert ok_ana and mark_ana is not None

    # Bruno tenta 1 minuto depois: bloqueado com mensagem clara.
    ok_bruno, blocker = ts.claim_running(
        "fluxo_vendas", "bbbbbbbb", 300, bruno_id, "PC-BRUNO", members, now=t0 + timedelta(seconds=60)
    )
    assert not ok_bruno and blocker is not None
    msg = _team_running_msg(blocker)
    assert "Ana" in msg and "PC-ANA" in msg and "desde " in msg

    # Marca falsificada à mão (assinatura adulterada) não bloqueia ninguém.
    path = ts._running_path("fluxo_vendas")
    raw = json.loads(path.read_text(encoding="utf-8"))
    tampered = {**raw, "nome": "Intruso"}
    path.write_text(json.dumps(tampered), encoding="utf-8")
    assert ts.running_mark("fluxo_vendas", members, now=t0 + timedelta(seconds=60)) is None

    # Restaura a marca original e avança além do prazo (computador de Ana desligou no meio): vencida é ignorada.
    path.write_text(json.dumps(raw), encoding="utf-8")
    ok_after, mark_bruno = ts.claim_running(
        "fluxo_vendas", "bbbbbbbb", 300, bruno_id, "PC-BRUNO", members, now=t0 + timedelta(seconds=301)
    )
    assert ok_after and mark_bruno is not None
    assert mark_bruno.maquina == "PC-BRUNO"

    # Ana tentando liberar sua marca antiga não apaga a de Bruno.
    ts.release_running("fluxo_vendas", mark_ana)
    assert ts.running_mark("fluxo_vendas", members, now=t0 + timedelta(seconds=310)) is not None
    ts.release_running("fluxo_vendas", mark_bruno)
    assert ts.running_mark("fluxo_vendas", members, now=t0 + timedelta(seconds=310)) is None


# ------------------------------------------------------------------ RF-5255: vigia de tempo máximo (unitário e real)


def test_watchdog_fires_on_timeout_and_can_be_disarmed() -> None:
    events: list[str] = []
    exits: list[int] = []
    wd = ScheduleWatchdog(
        0.15,
        lambda: events.append("timeout"),
        exit_fn=lambda code: exits.append(code),
        exit_code=1,
    ).start()
    time.sleep(0.35)
    assert events == ["timeout"] and exits == [1]
    assert wd.disarm() is False

    events.clear()
    exits.clear()
    wd2 = ScheduleWatchdog(
        2.0,
        lambda: events.append("timeout"),
        exit_fn=lambda code: exits.append(code),
    ).start()
    assert wd2.disarm() is True
    time.sleep(0.1)
    assert events == [] and exits == []


def _prepare_storage(tmp_path: Path, workflow: Workflow, schedule: Schedule) -> dict[str, str]:
    storage = tmp_path / "dados"
    settings = Settings(storage_dir=storage, seed_samples=False, secrets_backend="memory")
    services = build_services(settings)
    services.workflows.save(workflow)
    services.trust.created(workflow)
    services.schedules.store.save(schedule)
    env = os.environ.copy()
    env["PRODATA_STORAGE_DIR"] = str(storage)
    env["PRODATA_SEED_SAMPLES"] = "false"
    env["PRODATA_SECRETS_BACKEND"] = "memory"
    return env


@pytest.mark.lento
def test_scheduled_watchdog_kills_stuck_main_process_sql_and_records_history(tmp_path: Path) -> None:
    """RF-5255 + decisão do usuário: SQL travado no processo principal com limite curto no agendamento
    é encerrado pelo vigia e grava 'passou do tempo máximo' no histórico antes de sair."""
    wf = Workflow.model_validate(
        {
            "id": "sql_travado",
            "name": "SQL demorado",
            "nodes": [
                {
                    "id": "a",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["v"], "rows": [["1"]]}},
                },
                {
                    "id": "sql",
                    "type": "transform.sql_query",
                    # Sem isolate e sem limite próprio na caixa → roda no processo principal!
                    "config": {"sql": "SELECT COUNT(*) AS n FROM range(8000000000) t(i) WHERE i % 7 = 3"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "sql", "targetHandle": "in"}
            ],
        }
    )
    sched = Schedule(
        id="cafe1234",
        workflow_id="sql_travado",
        name="SQL demorado",
        created_at=datetime(2026, 11, 29, 8, 0),
        options=ScheduleOptions(limit_seconds=2),
    )
    env = _prepare_storage(tmp_path, wf, sched)

    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "prodata", "run", "sql_travado", "--agendamento", "cafe1234"],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    elapsed = time.perf_counter() - t0
    assert proc.returncode == 1, proc.stderr
    assert elapsed < 20, f"Vigia não encerrou a tempo ({elapsed:.1f} s)"

    storage = tmp_path / "dados"
    store = ScheduleStore(storage / "agendamentos.json", storage / "logs" / "agendamentos.jsonl")
    records = store.records()
    assert len(records) == 1
    rec = records[0]
    assert rec.schedule_id == "cafe1234"
    assert rec.status == "failed"
    assert "passou do tempo máximo" in rec.message.lower(), rec.message

    # Aviso de falha dos agendamentos (spec 044) também enxerga essa falha.
    services = build_services(Settings(storage_dir=storage, seed_samples=False, secrets_backend="memory"))
    failures = services.schedules.failures()
    assert len(failures) == 1 and "passou do tempo máximo" in failures[0]["message"].lower()

    # Histórico de execuções (spec 051) também registrou.
    runs = services.history.runs("sql_travado")
    assert runs and runs[0]["situacao"] == "erro"
    assert "passou do tempo máximo" in str(runs[0].get("motivo", "")).lower()

    # Nenhuma marca de fila ou execução ficou presa.
    assert ScheduleQueue(storage).snapshot() == {}
    assert FlowRunLock(storage).holder("sql_travado") is None


@pytest.mark.lento
def test_ca05_two_scheduled_subprocesses_run_one_after_another_with_separate_cache(tmp_path: Path) -> None:
    """CA-05 e RF-5251/5252: dois agendamentos disparados juntos rodam um depois do outro e gravam em cache/agendado."""
    wf1 = Workflow.model_validate(
        {
            "id": "ag_um",
            "name": "Agendado Um",
            "nodes": [
                {
                    "id": "a",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["v"], "rows": [["1"]]}},
                },
                {
                    "id": "sql",
                    "type": "transform.sql_query",
                    "config": {"sql": "SELECT COUNT(*) AS n FROM range(5000000) t(i)"},
                },
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "sql", "targetHandle": "in"}
            ],
        }
    )
    wf2 = Workflow.model_validate(
        {
            "id": "ag_dois",
            "name": "Agendado Dois",
            "nodes": [
                {
                    "id": "a",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["v"], "rows": [["2"]]}},
                },
                {"id": "s", "type": "prep.select", "config": {}},
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "s", "targetHandle": "in"}
            ],
        }
    )
    s1 = Schedule(id="1111aaaa", workflow_id="ag_um", name="Um", created_at=datetime(2026, 11, 29, 8, 0))
    s2 = Schedule(id="2222bbbb", workflow_id="ag_dois", name="Dois", created_at=datetime(2026, 11, 29, 8, 0))
    env = _prepare_storage(tmp_path, wf1, s1)
    storage = tmp_path / "dados"
    services = build_services(Settings(storage_dir=storage, seed_samples=False, secrets_backend="memory"))
    services.workflows.save(wf2)
    services.trust.created(wf2)
    services.schedules.store.save(s2)

    queue = ScheduleQueue(storage)
    # Segura a marca local do 1º fluxo para mantê-lo como "running" na fila até o 2º entrar como "queued".
    # Assim a sobreposição é 100% garantida independentemente do tempo de boot do Python sob carga.
    hold = FlowRunLock(storage).acquire("ag_um", "Agendado Um", "tela", poll_s=0.05)
    assert hold is not None
    p1: subprocess.Popen[str] | None = None
    p2: subprocess.Popen[str] | None = None
    try:
        p1 = subprocess.Popen(
            [sys.executable, "-m", "prodata", "run", "ag_um", "--agendamento", "1111aaaa"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        deadline = time.perf_counter() + 25
        while queue.snapshot().get("1111aaaa", {}).get("state") != "running":
            assert time.perf_counter() < deadline, "1º processo não assumiu a vaga da fila a tempo"
            assert p1.poll() is None, p1.communicate()
            time.sleep(0.05)

        p2 = subprocess.Popen(
            [sys.executable, "-m", "prodata", "run", "ag_dois", "--agendamento", "2222bbbb"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        deadline = time.perf_counter() + 25
        while queue.snapshot().get("2222bbbb", {}).get("state") != "queued":
            assert time.perf_counter() < deadline, "2º processo não entrou na fila atrás do 1º a tempo"
            assert p2.poll() is None, p2.communicate()
            time.sleep(0.05)
        snap = queue.snapshot()
        assert snap["1111aaaa"]["state"] == "running"
        assert snap["2222bbbb"]["state"] == "queued" and snap["2222bbbb"]["position"] == 1
        time.sleep(0.35)  # garante espera mensurável (>0,3 s) do 2º processo na fila
    finally:
        hold.release()

    assert p1 is not None and p2 is not None
    out1, err1 = p1.communicate(timeout=45)
    out2, err2 = p2.communicate(timeout=45)
    assert p1.returncode == 0, (out1, err1)
    assert p2.returncode == 0, (out2, err2)

    # Cache ficou em <cache>/agendado/, não na raiz do cache da tela.
    assert (storage / "cache" / "agendado" / "ag_um").is_dir()
    assert (storage / "cache" / "agendado" / "ag_dois").is_dir()
    assert not (storage / "cache" / "ag_um").exists()

    # Histórico registrou as duas execuções em ordem, e o 2º registrou a espera na fila.
    store = ScheduleStore(storage / "agendamentos.json", storage / "logs" / "agendamentos.jsonl")
    records = {r.schedule_id: r for r in store.records()}
    assert set(records) == {"1111aaaa", "2222bbbb"}
    assert records["1111aaaa"].finished_at <= records["2222bbbb"].finished_at
    assert records["2222bbbb"].wait_seconds >= 0.3


def test_team_running_mark_is_renewed_after_local_queue_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5254: a marca 'rodando' no espaço é renovada quando a execução começa de fato (depois da fila
    e da trava local), para que uma espera longa não faça a marca vencer no meio da execução."""
    import argparse

    from prodata import cli

    # 1. Nível de marca assinada: espera simulada de 250 s num TTL de 300 s.
    space_root = tmp_path / "espaco"
    ana_id = IdentityStore(MemorySecretStore(), tmp_path / "ana.json")
    ana = ana_id.set_name("Ana")
    bruno_id = IdentityStore(MemorySecretStore(), tmp_path / "bruno.json")
    bruno = bruno_id.set_name("Bruno")
    members = Members(
        espaco="0123456789abcdef",
        versao=1,
        assinada_por=ana.usuario,
        chave_publica=ana.chave_publica,
        assinatura="test",
        membros=[
            Member(usuario=ana.usuario, nome=ana.nome, papel="publicador", chave_publica=ana.chave_publica),
            Member(
                usuario=bruno.usuario, nome=bruno.nome, papel="publicador", chave_publica=bruno.chave_publica
            ),
        ],
    )
    ts = TeamSchedules(space_root, "0123456789abcdef")
    t0 = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
    ok, initial = ts.claim_running("fluxo_esp", "aaaaaaaa", 300, ana_id, "PC-ANA", members, now=t0)
    assert ok and initial is not None

    # Simula 250 s esperando na fila local: sem renovação, em t0 + 350 s a marca venceria.
    t_real_start = t0 + timedelta(seconds=250)
    ok_renew, renewed = ts.renew_running("fluxo_esp", initial, 300, ana_id, members, now=t_real_start)
    assert ok_renew and renewed is not None
    assert renewed.desde == t_real_start
    assert renewed.valido_ate == t_real_start + timedelta(seconds=300)

    # Em t0 + 400 s (já passou dos 300 s iniciais, mas só 150 s desde o início real): ainda bloqueia Bruno!
    ok_bruno, blocker = ts.claim_running(
        "fluxo_esp", "bbbbbbbb", 300, bruno_id, "PC-BRUNO", members, now=t0 + timedelta(seconds=400)
    )
    assert not ok_bruno and blocker is not None and blocker.assinatura == renewed.assinatura

    # 2. Fluxo no cli._run_with_guards: renovação ocorre depois da fila e da trava local, antes do runner.run.
    storage = tmp_path / "dados"
    services = build_services(Settings(storage_dir=storage, seed_samples=False, secrets_backend="memory"))
    wf = Workflow.model_validate(
        {
            "id": "fluxo_esp",
            "name": "Fluxo Espaço",
            "nodes": [
                {"id": "a", "type": "io.text_input", "config": {"table": {"columns": ["v"], "rows": [["1"]]}}}
            ],
            "edges": [],
        }
    )
    events: list[str] = []

    class FakeTeam:
        def claim_schedule_run(self, *_a: Any, **_kw: Any) -> tuple[bool, Any]:
            events.append("claim")
            return True, "marca_v1"

        def renew_schedule_run(self, _sp: str, _wf: str, mark: Any, ttl: int) -> tuple[bool, Any]:
            events.append(f"renew:{mark}:{ttl}")
            return True, "marca_v2"

        def release_schedule_run(self, _sp: str, _wf: str, mark: Any) -> None:
            events.append(f"release:{mark}")

    monkeypatch.setattr(services, "team", FakeTeam())
    monkeypatch.setattr(cli, "runner_for", lambda s, _sp: s.runner)
    real_q_acq = ScheduleQueue.acquire

    def spy_q(self: ScheduleQueue, *a: Any, **kw: Any) -> Any:
        ticket = real_q_acq(self, *a, **kw)
        assert ticket is not None
        ticket.wait_seconds = 250.0  # simula espera longa na fila
        events.append("queue_acquired")
        return ticket

    real_f_acq = FlowRunLock.acquire

    def spy_f(self: FlowRunLock, *a: Any, **kw: Any) -> Any:
        mark = real_f_acq(self, *a, **kw)
        events.append("flow_acquired")
        return mark

    real_run = services.runner.run

    def spy_run(*a: Any, **kw: Any) -> Any:
        events.append("runner_run")
        return real_run(*a, **kw)

    monkeypatch.setattr(ScheduleQueue, "acquire", spy_q)
    monkeypatch.setattr(FlowRunLock, "acquire", spy_f)
    monkeypatch.setattr(services.runner, "run", spy_run)

    args = argparse.Namespace(agendamento="aaaaaaaa", ate=None)
    report, waited = cli._run_with_guards(services, args, wf, "0123456789abcdef", datetime.now())
    assert report is not None and waited >= 250.0
    assert events == [
        "claim",
        "queue_acquired",
        "flow_acquired",
        "renew:marca_v1:7200",
        "runner_run",
        "release:marca_v2",
    ]


def test_renewal_never_takes_the_mark_of_another_computer(tmp_path: Path) -> None:
    """RF-5254: se a espera local passou da validade e outro computador assumiu o agendamento, a renovação não
    apaga a marca dele (os dois rodariam): devolve a marca do outro e esta execução não começa. Se a marca venceu e
    ninguém assumiu, renova normalmente."""
    ana_id = IdentityStore(MemorySecretStore(), tmp_path / "ana.json")
    ana = ana_id.set_name("Ana")
    bruno_id = IdentityStore(MemorySecretStore(), tmp_path / "bruno.json")
    bruno = bruno_id.set_name("Bruno")
    members = Members(
        espaco="0123456789abcdef",
        versao=1,
        assinada_por=ana.usuario,
        chave_publica=ana.chave_publica,
        assinatura="test",
        membros=[
            Member(usuario=ana.usuario, nome=ana.nome, papel="publicador", chave_publica=ana.chave_publica),
            Member(
                usuario=bruno.usuario, nome=bruno.nome, papel="publicador", chave_publica=bruno.chave_publica
            ),
        ],
    )
    ts = TeamSchedules(tmp_path / "espaco", "0123456789abcdef")
    t0 = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
    _, ana_mark = ts.claim_running("fluxo_esp", "aaaaaaaa", 300, ana_id, "PC-ANA", members, now=t0)
    assert ana_mark is not None

    # Ana esperou 400 s na fila local: a marca dela venceu e Bruno assumiu em t0 + 350 s.
    ok_bruno, bruno_mark = ts.claim_running(
        "fluxo_esp", "bbbbbbbb", 300, bruno_id, "PC-BRUNO", members, now=t0 + timedelta(seconds=350)
    )
    assert ok_bruno and bruno_mark is not None
    ok, current = ts.renew_running(
        "fluxo_esp", ana_mark, 300, ana_id, members, now=t0 + timedelta(seconds=400)
    )
    assert not ok and current is not None and current.assinatura == bruno_mark.assinatura
    still = ts.running_mark("fluxo_esp", members, now=t0 + timedelta(seconds=401))
    assert still is not None and still.assinatura == bruno_mark.assinatura  # a marca do Bruno continua lá

    # Marca vencida sem ninguém ter assumido: Ana renova e volta a bloquear os outros.
    ts.release_running("fluxo_esp", bruno_mark)
    _, ana_again = ts.claim_running("fluxo_esp", "aaaaaaaa", 300, ana_id, "PC-ANA", members, now=t0)
    assert ana_again is not None
    ok2, renewed = ts.renew_running(
        "fluxo_esp", ana_again, 300, ana_id, members, now=t0 + timedelta(seconds=900)
    )
    assert ok2 and renewed is not None and renewed.valido_ate == t0 + timedelta(seconds=1200)
