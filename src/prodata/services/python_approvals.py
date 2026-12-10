"""Aprovação do código da caixa Python (spec 065, RF-6511..6516, RF-6536, RF-6557).

A aprovação vale para aquele código exato, naquela caixa e neste computador: um resumo SHA-256 do código, das
bibliotecas e dos arquivos que ele lê. Fica em ``python/aprovacoes.json`` na pasta de dados, nunca no fluxo, na
pasta da equipe nem numa versão. Quem decide é o servidor: o runner pergunta aqui antes de abrir o processo.

O que a pessoa escreve aqui fica aprovado (RF-6511) por encadeamento: a mudança é aprovada quando o código de antes
já era aprovado nesta caixa, quando era o código inicial de uma caixa nova, ou quando o código novo já está aprovado
em outra caixa deste computador (colar uma caixa aprovada). Código que chegou de fora e foi só retocado não herda
aprovação nenhuma.
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import os
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from prodata.domain.workflow import Workflow
from prodata.errors import ProdataError

log = logging.getLogger(__name__)
TOOL_TYPE = "code.python"
MAX_ITEMS = 5000
SNIPPET = 160
Origin = Literal["escrito", "aprovado"]


class PythonNotApprovedError(ProdataError):
    code = "python_not_approved"

    def __init__(self, workflow_id: str, node_id: str) -> None:
        super().__init__(
            "Aguardando aprovação: este código Python chegou de outro lugar e ainda não foi aprovado neste "
            "computador. Abra a caixa e escolha Revisar e aprovar."
        )
        self.workflow_id, self.node_id = workflow_id, node_id

    def extra_dict(self) -> dict[str, Any]:
        return {"python_aprovacao": {"fluxo": self.workflow_id, "caixa": self.node_id}}


def _clean(config: dict[str, Any]) -> dict[str, Any]:
    from prodata.nodes.python_box import PythonConfig

    return PythonConfig.model_validate(config or {}).model_dump(mode="json")


def digest(config: dict[str, Any]) -> str:
    """O resumo do que se aprova: código (só as quebras de linha normalizadas), bibliotecas e arquivos."""
    cfg = _clean(config)
    payload = {
        "codigo": str(cfg["codigo"]).replace("\r\n", "\n"),
        "bibliotecas": cfg["bibliotecas"],
        "arquivos": cfg["arquivos"],
        "por_arquivo": cfg["por_arquivo"],
        "formato": cfg["formato"],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


STARTER_DIGEST = ""  # preenchido na primeira consulta (evita importar a caixa ao carregar o módulo)


def starter_digest() -> str:
    global STARTER_DIGEST
    if not STARTER_DIGEST:
        STARTER_DIGEST = digest({})
    return STARTER_DIGEST


@dataclass
class Approval:
    fluxo: str
    caixa: str
    resumo: str
    quando: str
    origem: Origin
    trecho: str


class PythonApprovals:
    """Os códigos aprovados neste computador: identificações e um trecho do código para a lista, e o último código
    aprovado de cada caixa (``aprovados/``) para a diferença linha a linha na revisão (RF-6512)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._items: list[Approval] = []
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            self._items = [Approval(**item) for item in data.get("aprovacoes", [])]
        except OSError, ValueError, TypeError, AttributeError:
            # Ilegível: na dúvida, nada está aprovado, e cada caixa pede aprovação de novo.
            log.warning("Lista de códigos Python aprovados ilegível: as caixas pedirão aprovação de novo")

    def _save(self) -> None:
        del self._items[:-MAX_ITEMS]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        body = {"version": 1, "aprovacoes": [asdict(item) for item in self._items]}
        tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ------------------------------------------------------------------ consultas

    def is_approved(self, workflow_id: str, node_id: str, config: dict[str, Any]) -> bool:
        # O código inicial de uma caixa nova é do próprio programa: não pede aprovação.
        resumo = digest(config)
        return resumo == starter_digest() or self._has(workflow_id, node_id, resumo)

    def _has(self, workflow_id: str, node_id: str, resumo: str) -> bool:
        with self._lock:
            return any(
                i.fluxo == workflow_id and i.caixa == node_id and i.resumo == resumo for i in self._items
            )

    def _known(self, resumo: str) -> bool:
        with self._lock:
            return any(i.resumo == resumo for i in self._items)

    def last(self, workflow_id: str, node_id: str) -> Approval | None:
        with self._lock:
            mine = [i for i in self._items if i.fluxo == workflow_id and i.caixa == node_id]
        return mine[-1] if mine else None

    def _code_path(self, workflow_id: str, node_id: str) -> Path:
        name = hashlib.sha256(f"{workflow_id}|{node_id}".encode()).hexdigest()[:32]
        return self.path.parent / "aprovados" / f"{name}.py"

    def last_code(self, workflow_id: str, node_id: str) -> str | None:
        """O código inteiro da última aprovação desta caixa, para a diferença (``None`` se nunca houve)."""
        if self.last(workflow_id, node_id) is None:
            return None
        try:
            return self._code_path(workflow_id, node_id).read_text(encoding="utf-8")
        except OSError:
            return None

    def items(self) -> list[Approval]:
        with self._lock:
            return list(reversed(self._items))

    def check(self, workflow_id: str, node_id: str, config: dict[str, Any]) -> None:
        if not self.is_approved(workflow_id, node_id, config):
            raise PythonNotApprovedError(workflow_id, node_id)

    def pending(self, workflow: Workflow) -> list[str]:
        """As caixas Python do fluxo que vão pedir aprovação (abertura protegida, RF-6516)."""
        return [
            n.id
            for n in workflow.nodes
            if n.type == TOOL_TYPE and not self.is_approved(workflow.id, n.id, n.config)
        ]

    # ------------------------------------------------------------------ eventos

    def approve(self, workflow_id: str, node_id: str, config: dict[str, Any], origin: Origin) -> Approval:
        resumo = digest(config)
        code = " ".join(str(_clean(config)["codigo"]).split())
        item = Approval(
            workflow_id, node_id, resumo, datetime.now().isoformat(timespec="seconds"), origin, code[:SNIPPET]
        )
        with self._lock:
            # Uma aprovação por caixa e resumo; a de antes desta caixa fica para a diferença na revisão.
            self._items = [
                i
                for i in self._items
                if not (i.fluxo == workflow_id and i.caixa == node_id and i.resumo == resumo)
            ]
            self._items.append(item)
            self._save()
            target = self._code_path(workflow_id, node_id)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(_clean(config)["codigo"]), encoding="utf-8")
            except OSError:
                log.warning("Não deu para guardar o código aprovado: a revisão mostra sem a diferença")
        return item

    def written(
        self, workflow_id: str, node_id: str, config: dict[str, Any], before: dict[str, Any] | None
    ) -> bool:
        """O editor mudou o código aqui (RF-6511). Aprova só por encadeamento; devolve se ficou aprovado."""
        resumo = digest(config)
        if self._has(workflow_id, node_id, resumo):
            return True
        previous = digest(before) if before is not None else None
        chained = previous is not None and (
            previous == starter_digest() or self._has(workflow_id, node_id, previous)
        )
        if chained or self._known(resumo):  # colar uma caixa aprovada leva a aprovação junto
            self.approve(workflow_id, node_id, config, "escrito")
            return True
        return False

    def revoke(self, workflow_id: str, node_id: str, resumo: str | None = None) -> int:
        with self._lock:
            keep = [
                i
                for i in self._items
                if not (
                    i.fluxo == workflow_id and i.caixa == node_id and (resumo is None or i.resumo == resumo)
                )
            ]
            gone = len(self._items) - len(keep)
            if gone:
                self._items = keep
                self._save()
            if not any(i.fluxo == workflow_id and i.caixa == node_id for i in self._items):
                self._code_path(workflow_id, node_id).unlink(missing_ok=True)
        return gone


# ---------------------------------------------------------------------- pontos de atenção (RF-6512)

_CALLS = {
    "open": "abre arquivos",
    "eval": "roda texto como código (eval)",
    "exec": "roda texto como código (exec)",
    "compile": "monta código a partir de texto (compile)",
    "__import__": "importa módulos pelo nome (__import__)",
    "os.remove": "apaga arquivos",
    "os.unlink": "apaga arquivos",
    "os.rmdir": "apaga pastas",
    "os.rename": "renomeia arquivos",
    "os.replace": "substitui arquivos",
    "os.system": "roda programas",
    "os.popen": "roda programas",
    "os.startfile": "abre programas e arquivos",
    "os.getenv": "lê variáveis de ambiente",
}
_PATH_METHODS = {
    "write_text": "grava arquivos",
    "write_bytes": "grava arquivos",
    "unlink": "apaga arquivos",
    "rmdir": "apaga pastas",
    "touch": "cria arquivos",
    "mkdir": "cria pastas",
}
_MODULES = {
    "shutil": "copia, move ou apaga arquivos e pastas",
    "subprocess": "roda programas",
    "socket": "acessa a rede",
    "urllib": "acessa a rede",
    "http": "acessa a rede",
    "httpx": "acessa a rede",
    "requests": "acessa a rede",
    "ftplib": "acessa a rede",
    "smtplib": "envia e-mails",
    "importlib": "importa módulos pelo nome",
    "ctypes": "chama funções do sistema",
    "multiprocessing": "abre outros processos",
    "winreg": "mexe no registro do Windows",
}


def _dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _point(node: ast.AST, found: list[dict[str, Any]]) -> None:
    line = getattr(node, "lineno", 0)
    if isinstance(node, ast.Import | ast.ImportFrom):
        names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
        for name in names:
            if (top := name.split(".")[0]) in _MODULES:
                found.append({"linha": line, "o_que": _MODULES[top], "trecho": f"import {name}"})
    elif isinstance(node, ast.Call):
        name = _dotted(node.func)
        if name in _CALLS:
            found.append({"linha": line, "o_que": _CALLS[name], "trecho": f"{name}(…)"})
        elif isinstance(node.func, ast.Attribute) and node.func.attr in _PATH_METHODS:  # Path(...).write_text
            found.append({"linha": line, "o_que": _PATH_METHODS[node.func.attr], "trecho": f"{name}(…)"})
    elif isinstance(node, ast.Attribute) and _dotted(node) == "os.environ":
        found.append({"linha": line, "o_que": "lê variáveis de ambiente", "trecho": "os.environ"})


def attention_points(code: str) -> list[dict[str, Any]]:
    """O que o código pode fazer além de transformar tabelas, com a linha. Só lê o código, nunca o executa."""
    try:
        tree = ast.parse(code.replace("\r\n", "\n"), filename="<caixa Python>")
    except SyntaxError as exc:
        return [{"linha": exc.lineno or 0, "o_que": "o código tem um erro de sintaxe", "trecho": exc.msg}]
    found: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        _point(node, found)
    unique = {(p["linha"], p["o_que"], p["trecho"]): p for p in found}
    return sorted(unique.values(), key=lambda p: (p["linha"], p["trecho"]))
