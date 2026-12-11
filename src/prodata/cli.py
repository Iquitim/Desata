"""Linha de comando (spec 033): ``prodata run <fluxo>`` executa sem servidor e sem janela.

Feito para o Agendador do Windows: o código de saída diz se deu certo, e o relatório fica na pasta de dados.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import re
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from prodata import __version__
from prodata.api.deps import Services
from prodata.brand import marca
from prodata.config import Settings
from prodata.domain.execution import ExecutionReport, NodeResult
from prodata.domain.execution_settings import SCHEDULED_DEFAULT_SECONDS
from prodata.domain.workflow import ID_PATTERN, Workflow
from prodata.engine import isolated, limits
from prodata.engine.perf_warnings import slower_than_usual
from prodata.errors import InvalidInputError, NotFoundError, ProdataError
from prodata.scheduling.queue import FlowRunLock, ScheduleQueue, format_wait
from prodata.scheduling.service import SPACE_TARGET
from prodata.scheduling.watchdog import ScheduleWatchdog
from prodata.services.run_history import RunOrigin
from prodata.services.workflows import is_flow_file, load_from_file
from prodata.team.runtime import runner_for

OK, FAILED, REFUSED = 0, 1, 2
_STATUS = {
    "executed": "ok",
    "cached": "ok (cache)",
    "error": "ERRO",
    "skipped": "não executou",
    "disabled": "desativada",
}
# Caixa que "não executou" por um motivo esperado não é falha (spec 067, RF-6702): o ponto de cache adiante já tem o
# resultado, a execução foi parada, ou a caixa espera um clique na tela (API, arquivo de saída que já existe).
_EXPECTED_SKIPS = ("held", "stopped", "api_waiting", "export_waiting")


def blocked(result: NodeResult) -> bool:
    """A caixa não executou porque não conseguiu (porta inexistente, entrada faltando, caixa de cima parada): falha."""
    return result.status == "skipped" and not any(result.extra.get(mark) for mark in _EXPECTED_SKIPS)


def _services(*, scheduled: bool = False) -> Services:
    from prodata.main import build_services

    if getattr(sys, "frozen", False) and "PRODATA_STORAGE_DIR" not in os.environ:
        # O executável instalado usa a mesma pasta de dados do programa com janela.
        from prodata.desktop import user_data_dir

        os.environ["PRODATA_STORAGE_DIR"] = str(user_data_dir())
    settings = Settings()
    # RF-5252: execução agendada usa pasta de cache separada (<cache>/agendado/) da tela aberta.
    cache_dir = (settings.cache_dir / "agendado") if scheduled else None
    return build_services(settings, cache_dir=cache_dir)


def find_workflow(services: Services, name: str) -> Workflow:
    """Arquivo de fluxo (caminho, com a extensão de uma marca ou ``.prodata.json``) ou fluxo da biblioteca (ID ou nome)."""
    as_path = Path(name)
    if is_flow_file(name) or name.lower().endswith(".json") or as_path.is_file():
        workflow, _ = load_from_file(str(as_path.resolve()))
        return workflow
    if re.fullmatch(ID_PATTERN, name) and services.workflows.exists(name):
        return services.workflows.get(name)
    matches = [s for s in services.workflows.list() if s.name.casefold() == name.casefold()]
    if len(matches) == 1:
        return services.workflows.get(matches[0].id)
    if len(matches) > 1:
        ids = ", ".join(m.id for m in matches)
        raise InvalidInputError(f"Há mais de um fluxo chamado '{name}'. Use o ID: {ids}")
    raise NotFoundError(
        f"Fluxo não encontrado: {name}. Use o caminho de um arquivo {marca().flow_ext}, ou veja os da biblioteca com 'prodata list'."
    )


def _save_report(folder: Path, workflow: Workflow, report: ExecutionReport) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    path = folder / f"{workflow.id}_{stamp}.json"
    path.write_text(report.model_dump_json(indent=1), encoding="utf-8")
    return path


def _metrics_line(result: Any) -> str:
    """Tempo, CPU, pico ("~": medido pelo programa inteiro) e linhas da caixa (spec 051, RF-5104)."""
    m = result.metrics
    if m is None:
        return ""
    rows = sum(p.rows for p in m.ports.values())
    size = sum(p.bytes for p in m.ports.values())
    peak = f"{'' if m.peak_exact else '~'}{m.peak_delta / 2**20:.0f} MB"
    return f"      {result.elapsed_ms / 1000:.2f} s · CPU {m.cpu_ms / 1000:.2f} s · pico {peak} · {m.input_rows:,} → {rows:,} linhas · {size / 2**20:.1f} MB ({m.origin})".replace(
        ",", "."
    )


def _print_report(
    workflow: Workflow, report: ExecutionReport, quiet: bool, metrics: bool = False
) -> tuple[int, int]:
    """Imprime as caixas e devolve (erros, caixas que não executaram por falha)."""
    failed = stuck = 0
    for node_id, result in report.node_results.items():
        node = workflow.node(node_id)
        failed += result.status == "error"
        stuck += blocked(result)
        if quiet and result.status != "error" and not blocked(result):
            continue
        label = node.label or node.type
        line = f"  [{_STATUS.get(result.status, result.status)}] {label}"
        if result.status in ("error", "skipped") and result.error:
            line += f": {result.error}"
        elif exported := result.extra.get("exported_path") or result.extra.get("exported_file"):
            line += f" -> {exported}"
        print(line)
        if metrics and (extra := _metrics_line(result)):
            print(extra)
        for warning in result.extra.get("warnings") or []:
            print(f"      aviso: {warning}")
    return failed, stuck


def _failure_message(workflow: Workflow, report: ExecutionReport) -> str:
    """O primeiro erro ou, sem erro, a primeira caixa que não executou, com o nome dela (RF-6704)."""
    results = report.node_results
    if first := next((r.error for r in results.values() if r.status == "error" and r.error), ""):
        return first
    for node_id, result in results.items():
        if blocked(result):
            node = workflow.node(node_id)
            return f"'{node.label or node.type}' não executou: {result.error or 'sem motivo informado'}"
    return ""


def _record(
    args: argparse.Namespace,
    started: datetime,
    status: str,
    name: str,
    message: str,
    report: ExecutionReport | None = None,
    *,
    wait_seconds: float = 0.0,
) -> None:
    """Agendamento (spec 044, RF-4434/4435): grava a execução no histórico, inclusive quando recusa."""
    schedule = getattr(args, "agendamento", None)
    if not schedule or not re.fullmatch(r"[a-f0-9]{8}", schedule):
        return
    from prodata.scheduling.store import RunRecord, ScheduleStore

    results = report.node_results.values() if report else []
    storage = Settings().storage_dir
    try:
        ScheduleStore(storage / "agendamentos.json", storage / "logs" / "agendamentos.jsonl").record(
            RunRecord(
                schedule_id=schedule,
                workflow=name,
                started_at=started,
                finished_at=datetime.now(),
                status=status,
                errors=sum(r.status == "error" for r in results),
                files=sum(
                    bool(r.extra.get("exported_path") or r.extra.get("exported_file")) for r in results
                ),
                message=message[:500],
                wait_seconds=round(max(0.0, wait_seconds), 1),
                fabric_login=any(r.extra.get("fabric_login") for r in results),
                python_caixa=next(
                    (
                        str(r.extra["python_aprovacao"].get("caixa", ""))
                        for r in results
                        if r.extra.get("python_aprovacao")
                    ),
                    "",
                ),
            )
        )
    except OSError as exc:
        print(f"Histórico do agendamento não gravado: {exc}", file=sys.stderr)
        return
    if SPACE_TARGET.match(
        getattr(args, "fluxo", "") or ""
    ):  # o time vê a última execução (spec 047, RF-4753)
        try:
            _services(scheduled=True).schedules.share_after_run(schedule)
        except (ProdataError, OSError, ValueError) as exc:
            print(f"Estado do agendamento não publicado no espaço: {exc}", file=sys.stderr)


def _scheduled_limit(services: Services, schedule_id: str | None) -> int:
    """Tempo máximo padrão de uma execução agendada: o do agendamento, ou 2 h (spec 052, RF-5233)."""
    if not schedule_id or not re.fullmatch(r"[a-f0-9]{8}", schedule_id):
        return 0
    try:
        item = services.schedules.store.get(schedule_id)
    except NotFoundError, ProdataError, OSError, AttributeError:
        return SCHEDULED_DEFAULT_SECONDS
    return item.options.limit_seconds


def _space_official(
    services: Services, args: argparse.Namespace, space_id: str, workflow_id: str
) -> Workflow:
    """A versão oficial do fluxo do espaço, se confere; senão, recusa com o motivo (RF-4752). Um agendamento que outra
    pessoa assumiu não roda mais neste computador (RF-4753)."""
    schedule = getattr(args, "agendamento", None)
    if schedule and (sub := services.team.substitution(space_id, schedule)):
        raise InvalidInputError(
            f"Este agendamento foi assumido por {sub['nome']} (computador {sub['maquina']}) e não roda mais aqui. "
            f"Exclua-o em Arquivo › Agendamentos."
        )
    workflow, reason = services.team.official(space_id, workflow_id)
    if workflow is None:
        raise InvalidInputError(reason or "A versão oficial não está disponível.")
    services.trust.space_flow(workflow, None, space=space_id)  # a assinatura do Publicador é a conferência
    return workflow


def _effective_deadline(workflow: Workflow, default_limit_s: int) -> int:
    """Tempo máximo efetivo do fluxo agendado: o do fluxo (se definido) ou o do agendamento (padrão 2 h)."""
    return workflow.execution.limit_seconds or default_limit_s


def _team_running_msg(mark: Any) -> str:
    since = mark.desde.astimezone().strftime("%H:%M")
    who = mark.nome or mark.usuario
    machine = f" ({mark.maquina})" if mark.maquina else ""
    return f"Já está rodando no computador de {who}{machine} desde {since}."


def _start_watchdog(
    services: Services,
    runner: Any,
    args: argparse.Namespace,
    workflow: Workflow,
    started: datetime,
    deadline_s: int,
    wait_seconds: float,
    release_all: Any,
) -> ScheduleWatchdog:
    """RF-5255: vigia encerra a execução agendada se vencer o tempo máximo, mesmo travada no processo principal."""
    run_started = time.perf_counter()
    timeout_msg = f"Passou do tempo máximo de {limits.format_duration(deadline_s)}."

    def _on_timeout() -> None:
        isolated.abort(runner, workflow.id)
        print(f"Erro: {timeout_msg}", file=sys.stderr, flush=True)
        _record(args, started, "failed", workflow.name, timeout_msg, wait_seconds=wait_seconds)
        with contextlib.suppress(OSError, ProdataError):
            services.history.record_timeout(
                workflow,
                "agendada",
                (time.perf_counter() - run_started) * 1000,
                timeout_msg,
                wait_ms=int(wait_seconds * 1000),
            )
        release_all()

    return ScheduleWatchdog(deadline_s, _on_timeout, exit_code=FAILED).start()


def _run_with_guards(
    services: Services,
    args: argparse.Namespace,
    workflow: Workflow,
    space_id: str | None,
    started: datetime,
) -> tuple[ExecutionReport | None, float]:
    """Coordena fila de agendamentos, marca local tela×agendado, marca no espaço e vigia de tempo (RF-5251..5255)."""
    raw_id = getattr(args, "agendamento", None)
    sched_id = str(raw_id) if raw_id and re.fullmatch(r"[a-f0-9]{8}", str(raw_id)) else ""
    limit_s = _scheduled_limit(services, sched_id or None)
    deadline_s = _effective_deadline(workflow, limit_s)
    storage = services.settings.storage_dir
    runner = runner_for(services, space_id)  # definições da equipe (spec 048)

    team_mark: Any = None
    ticket = None
    flow_mark = None
    wait_seconds = 0.0
    watchdog: ScheduleWatchdog | None = None

    def _release_all() -> None:
        if team_mark is not None and space_id:
            services.team.release_schedule_run(space_id, workflow.id, team_mark)
        if flow_mark is not None:
            flow_mark.release()
        if ticket is not None:
            ticket.release()
        worker = getattr(runner, "_isolated", None)
        if worker is not None:
            worker.close()

    try:
        # RF-5254: no espaço da equipe, recusa se outro computador já tem marca 'rodando' válida.
        if sched_id and space_id:
            claimed, mark = services.team.claim_schedule_run(
                space_id,
                workflow.id,
                sched_id,
                deadline_s or SCHEDULED_DEFAULT_SECONDS,
                socket.gethostname()[:64],
            )
            if not claimed and mark is not None:
                raise InvalidInputError(_team_running_msg(mark))
            team_mark = mark

        # RF-5251: fila de agendamentos em disco (ordem de chegada, 1..4 por vez).
        if sched_id:
            ticket = ScheduleQueue(storage).acquire(
                sched_id,
                workflow.name,
                on_wait=lambda pos: print(f"Na fila dos agendamentos (posição {pos})…", flush=True),
            )
            wait_seconds += ticket.wait_seconds if ticket is not None else 0.0

        # RF-5253: se o mesmo fluxo está rodando na tela, espera terminar.
        flow_mark = FlowRunLock(storage).acquire(
            workflow.id,
            workflow.name,
            "agendado",
            on_wait=lambda h: print(
                f"Esperando a execução {'na tela' if h.get('origin') == 'tela' else 'anterior'} de '{workflow.name}' terminar…",
                flush=True,
            ),
        )
        wait_seconds += flow_mark.wait_seconds if flow_mark is not None else 0.0
        if wait_seconds >= 1.0:
            print(f"({format_wait(wait_seconds)})", flush=True)

        # RF-5254: renova a validade da marca no espaço agora que a execução começa de fato.
        if team_mark is not None and space_id:
            renewed, current = services.team.renew_schedule_run(
                space_id, workflow.id, team_mark, deadline_s or SCHEDULED_DEFAULT_SECONDS
            )
            if not renewed:  # outro computador assumiu durante a espera: não roda e não mexe na marca dele
                team_mark = None
                raise InvalidInputError(_team_running_msg(current))
            team_mark = current

        if sched_id and deadline_s > 0:
            watchdog = _start_watchdog(
                services, runner, args, workflow, started, deadline_s, wait_seconds, _release_all
            )

        report = runner.run(
            workflow,
            args.ate,
            unattended=True,
            default_time_limit_s=limit_s,
            external_lock_held=True,
        )
        if watchdog is not None and not watchdog.disarm():
            return None, wait_seconds
        return report, wait_seconds
    finally:
        if watchdog is not None:
            watchdog.disarm()
        _release_all()


def run(args: argparse.Namespace) -> int:
    started = datetime.now()
    name = args.fluxo
    schedule_id = getattr(args, "agendamento", None)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        services = _services(scheduled=bool(schedule_id))
        space = SPACE_TARGET.match(args.fluxo)
        if space:  # fluxo do espaço da equipe (spec 047, RF-4752): só a versão oficial, conferida agora
            workflow = _space_official(services, args, space.group(1), space.group(2))
        else:
            workflow = find_workflow(services, args.fluxo)
        name = workflow.name
        # A mesma conferência da tela (spec 028): fluxo de fora só roda depois de aberto e confirmado no programa.
        if not space and not services.trust.opened(workflow):
            print(
                f"Recusado: '{workflow.name}' veio de fora e ainda não foi conferido neste computador.\n"
                f"Abra o fluxo no {marca().nome}, confira o que ele faz na faixa do topo e escolha Confiar e executar.",
                file=sys.stderr,
            )
            _record(
                args,
                started,
                "refused",
                name,
                "O fluxo veio de fora e ainda não foi confiado neste computador.",
            )
            return REFUSED
        print(f"{marca().nome} {__version__} · {workflow.name} ({len(workflow.nodes)} caixas)")
        report, wait_seconds = _run_with_guards(
            services, args, workflow, space.group(1) if space else None, started
        )
        if report is None:
            return FAILED
    except ProdataError as exc:
        print(f"Erro: {exc.message}", file=sys.stderr)
        _record(args, started, "refused", name, exc.message)
        return REFUSED
    except (OSError, ValueError, KeyError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        _record(args, started, "refused", name, str(exc))
        return REFUSED
    origin: RunOrigin = "agendada" if schedule_id else "linha_de_comando"
    report.perf_warnings += slower_than_usual(report, services.history.totals(workflow.id))
    services.history.record(
        report, workflow, origin, wait_ms=int(wait_seconds * 1000)
    )  # histórico das execuções (spec 051)
    services.sources.record_run(workflow, report)  # o que cada Input Data leu (spec 066)
    failed, stuck = _print_report(workflow, report, args.silencioso, args.metricas)
    saved = _save_report(services.settings.storage_dir / "logs" / "execucoes", workflow, report)
    if args.relatorio:
        target = Path(args.relatorio).resolve()
        if target.suffix.lower() != ".json" or not target.parent.is_dir():
            print(
                f"Relatório não gravado: {target} precisa ser um .json numa pasta existente.", file=sys.stderr
            )
        else:
            target.write_text(report.model_dump_json(indent=1), encoding="utf-8")
    seconds = f"{report.total_elapsed_ms / 1000:.1f}".replace(".", ",")
    bad = bool(failed or stuck)  # caixa que não conseguiu executar também é falha (spec 067, RF-6701)
    not_run = f" · {stuck} caixa(s) não executaram" if stuck else ""
    print(
        f"{'FALHOU' if bad else 'Concluído'} em {seconds} s · {failed} erro(s){not_run} · relatório: {saved}"
    )
    _record(
        args,
        started,
        "failed" if bad else "ok",
        name,
        _failure_message(workflow, report),
        report,
        wait_seconds=wait_seconds,
    )
    return FAILED if bad else OK


def list_workflows(_args: argparse.Namespace) -> int:
    services = _services()
    for summary in services.workflows.list():
        print(f"{summary.id}\t{summary.name}\t{summary.node_count} caixas")
    return OK


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="prodata",
        description=f"{marca().nome}: sem comando, abre o servidor web. 'run' executa um fluxo e sai.",
    )
    root.add_argument("--version", action="version", version=f"{marca().nome} {__version__}")
    commands = root.add_subparsers(dest="command")
    run_cmd = commands.add_parser("run", help="Executa um fluxo e sai (para o Agendador do Windows).")
    run_cmd.add_argument(
        "fluxo", help=f"Arquivo {marca().flow_ext}, ou ID ou nome de um fluxo da biblioteca."
    )
    run_cmd.add_argument("--ate", metavar="CAIXA", help="Executa só até esta caixa (ID).")
    run_cmd.add_argument(
        "--relatorio", metavar="ARQUIVO.json", help="Grava o relatório também neste arquivo."
    )
    run_cmd.add_argument("--silencioso", action="store_true", help="Mostra só os erros e o resumo.")
    run_cmd.add_argument(
        "--metricas", action="store_true", help="Mostra tempo, CPU, pico de memória e linhas de cada caixa."
    )
    run_cmd.add_argument(
        "--agendamento",
        metavar="ID",
        help="Execução agendada: grava o resultado no histórico dos agendamentos.",
    )
    run_cmd.set_defaults(handler=run)
    list_cmd = commands.add_parser("list", help="Lista os fluxos da biblioteca.")
    list_cmd.set_defaults(handler=list_workflows)
    commands.add_parser("serve", help="Abre o servidor web (o mesmo que não passar comando).")
    return root


def main(argv: list[str] | None = None) -> int | None:
    """Devolve o código de saída, ou None quando o pedido é abrir o servidor."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")  # acentos no console do Windows
    args = parser().parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        return None
    code: int = handler(args)
    return code


def cli_only() -> None:
    """Ponto de entrada do ``prodata-cli.exe``: nunca abre servidor."""
    code = main(sys.argv[1:] or ["--help"])
    sys.exit(OK if code is None else code)


if __name__ == "__main__":
    cli_only()
