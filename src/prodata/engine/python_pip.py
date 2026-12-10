"""O ``pip`` das bibliotecas extras da caixa Python (spec 065, RF-6551..6555).

Roda num processo novo do próprio executável (``spawn``, como a caixa), com o ambiente limpo de segredos: o programa
nunca importa o ``pip`` nem as bibliotecas instaladas. A rede só é usada aqui dentro, quando a pessoa pede para ver
o que vem ou para instalar. A saída do ``pip`` vai para um arquivo, que o programa lê para mostrar o andamento.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

PIP_TIMEOUT_S = 30 * 60
SIZE_TIMEOUT_S = 5


def _sizes(report_path: str) -> None:
    """O tamanho de cada arquivo a baixar, quando o servidor informa (só depois do ``--dry-run``)."""
    import urllib.request

    path = Path(report_path)
    report = json.loads(path.read_text(encoding="utf-8"))
    for item in report.get("install", []):
        url = str((item.get("download_info") or {}).get("url") or "")
        if not url.startswith(("https://", "http://")):
            continue
        try:
            head = urllib.request.Request(url, method="HEAD")  # noqa: S310 (só http e https, conferido acima)
            with urllib.request.urlopen(head, timeout=SIZE_TIMEOUT_S) as answer:  # noqa: S310
                item["tamanho"] = int(answer.headers.get("Content-Length") or 0)
        except Exception:  # noqa: S112 (sem tamanho, a lista sai sem ele)
            continue
    path.write_text(json.dumps(report), encoding="utf-8")


def _frozen_resources() -> None:
    """No executável, a ``distlib`` do pip não conhece o carregador do PyInstaller: sem isto, instalar uma roda
    falha com "Unable to locate finder". Os arquivos dela vão junto no pacote (``collect_data_files("pip")``)."""
    if not getattr(sys, "frozen", False):
        return
    import pip._vendor.distlib as distlib
    from pip._vendor.distlib import resources

    loader = getattr(distlib.__spec__, "loader", None)
    if loader is not None:
        resources.register_finder(loader, resources.ResourceFinder)


def _child(args: list[str], env: dict[str, str], log_path: str, report_path: str) -> None:
    from prodata.engine.python_child import clean_environment

    clean_environment()  # nada de segredo do programa no processo do pip
    os.environ.update(env)
    os.environ.update(
        {"PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1", "PYTHONIOENCODING": "utf-8"}
    )
    with Path(log_path).open("w", encoding="utf-8", buffering=1) as log:
        sys.stdout = sys.stderr = log
        _frozen_resources()
        from pip._internal.cli.main import main

        code = main(args)
        if code == 0 and report_path:
            _sizes(report_path)
        log.flush()
    os._exit(int(code or 0))


def run(
    args: list[str],
    env: dict[str, str],
    log_path: Path,
    *,
    report_path: Path | None = None,
    cancelled: Callable[[], bool] | None = None,
    timeout_s: float = PIP_TIMEOUT_S,
) -> int:
    """Roda o ``pip`` e devolve o código de saída. O andamento fica em ``log_path`` enquanto roda."""
    ctx = mp.get_context("spawn")
    proc = ctx.Process(
        target=_child,
        args=(args, env, str(log_path), str(report_path or "")),
        daemon=True,
        name="python-pip",
    )
    proc.start()
    started = time.perf_counter()
    while proc.is_alive():
        proc.join(0.2)
        if (cancelled and cancelled()) or time.perf_counter() - started > timeout_s:
            proc.kill()
            proc.join(5)
            return -1
    return int(proc.exitcode or 0)


def tail(log_path: Path, lines: int = 12) -> list[str]:
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in text.splitlines() if line.strip()][-lines:]


def text(log_path: Path) -> str:
    try:
        return log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def errors(log_path: Path) -> list[str]:
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line.removeprefix("ERROR: ").strip() for line in text.splitlines() if line.startswith("ERROR:")]


def read_report(path: Path) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data
