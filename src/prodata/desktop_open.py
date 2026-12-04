"""Uma janela só (spec 057, RF-5712..5716): dois cliques num fluxo com o programa aberto abrem numa aba dela.

A janela aberta grava ``<dados>/janela.json`` com a porta, o PID e um segredo aleatório. Um segundo processo aberto com
um arquivo entrega o caminho por ``POST /api/desktop/abrir`` com o segredo no cabeçalho e sai: uma página da internet
aberta no navegador não conhece o segredo e não consegue mandar o programa abrir arquivos (RF-5714).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import urllib.error
import urllib.request
from pathlib import Path

from prodata.services.workflows import is_flow_path

log = logging.getLogger(__name__)

HEADER = "X-Prodata-Janela"
FILE = "janela.json"


def flow_arg(argv: list[str]) -> str | None:
    """O primeiro argumento que é um arquivo de fluxo que existe (o Windows passa o caminho do clique; um ``.json``
    vem do Abrir com, RF-5752)."""
    for raw in argv[1:]:
        path = Path(raw)
        if path.is_absolute() and path.is_file() and is_flow_path(path.name):
            return str(path.resolve())
    return None


def write_instance(data_dir: Path, port: int) -> str:
    """Grava a janela aberta: porta, PID e segredo (gravação atômica). Devolve o segredo."""
    token = secrets.token_urlsafe(32)
    target = data_dir / FILE
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps({"port": port, "pid": os.getpid(), "segredo": token}), encoding="utf-8")
    os.replace(tmp, target)
    return token


def forget_instance(data_dir: Path) -> None:
    """Ao fechar: apaga o arquivo se ele ainda é desta janela."""
    target = data_dir / FILE
    try:
        if json.loads(target.read_text(encoding="utf-8")).get("pid") == os.getpid():
            target.unlink()
    except OSError, ValueError:
        return


def hand_off(data_dir: Path, path: str, timeout: float = 3.0) -> bool:
    """Tenta entregar o caminho à janela aberta. True: entregue (este processo pode sair)."""
    try:
        info = json.loads((data_dir / FILE).read_text(encoding="utf-8"))
        port, token = int(info["port"]), str(info["segredo"])
    except OSError, ValueError, KeyError, TypeError:
        return False
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/desktop/abrir",
        data=json.dumps({"path": path}).encode("utf-8"),
        headers={"Content-Type": "application/json", HEADER: token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return bool(response.status == 200)
    except (urllib.error.URLError, OSError) as exc:
        log.info("Nenhuma janela respondeu para abrir %s: %s", path, exc)
        return False
