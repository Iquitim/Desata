"""Bibliotecas extras da caixa Python (spec 065, RF-6551..6558).

Ficam em ``python/bibliotecas`` na pasta de dados (na portátil, dentro dela) e só o processo da caixa as carrega, no
fim do ``sys.path``: as do pacote vêm antes e nunca são trocadas. Instalar é sempre em dois passos, ver o que vem e
confirmar; só rodas prontas, nada é compilado nem executado na instalação. A senha do índice interno fica no cofre.
"""

from __future__ import annotations

import ast
import importlib.metadata as md
import importlib.util
import json
import re
import shutil
import sys
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from prodata.engine import python_pip
from prodata.errors import InvalidInputError, ProdataError

PYPI = "https://pypi.org/simple"
PYPI_PAGE = "https://pypi.org/project/{}/"
SECRET_KEY = "python:indice:senha"  # noqa: S105 (o nome da chave no cofre, não a senha)
CORE = ("numpy", "polars", "pandas", "pyarrow", "duckdb")  # do pacote mesmo sem os metadados no executável
SPEC = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]{0,99})\s*(?:==\s*([A-Za-z0-9.+!_-]{1,60}))?\s*$")
PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
DEPENDS = re.compile(r"depends on ([A-Za-z0-9][A-Za-z0-9._-]*)")
NOT_FOUND = re.compile(
    r"(?:No matching distribution found|Could not find a version that satisfies the requirement) (?:for )?(\S+)"
)


class LibraryError(ProdataError):
    code = "python_library"


class MissingLibraryError(ProdataError):
    code = "python_missing_library"

    def __init__(self, missing: list[dict[str, str]]) -> None:
        names = ", ".join(f"{m['nome']} {m['versao']}".strip() for m in missing)
        super().__init__(
            f"Precisa de: {names}. Instale em Arquivo › Python…, aba Bibliotecas, e execute de novo."
        )
        self.missing = missing

    def extra_dict(self) -> dict[str, Any]:
        return {"python_precisa": self.missing}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def package_versions() -> dict[str, str]:
    """As bibliotecas do pacote (do programa), pelo nome normalizado. Nenhuma pode ser trocada (RF-6552)."""
    found = {canonical(d.metadata["Name"] or ""): d.version for d in md.distributions() if d.metadata["Name"]}
    for name in CORE:
        if name not in found and (module := sys.modules.get(name)) is not None:
            found[name] = str(getattr(module, "__version__", ""))
    found.pop("", None)
    return found


def installed(folder: Path) -> list[dict[str, Any]]:
    """As instaladas na pasta, pelos ``*.dist-info`` (sem importar nada)."""
    if not folder.is_dir():
        return []
    out: dict[str, dict[str, Any]] = {}
    for dist in md.distributions(path=[str(folder)]):
        name = dist.metadata["Name"] or ""
        if name:
            out[canonical(name)] = {
                "nome": name,
                "versao": dist.version,
                "resumo": dist.metadata["Summary"] or "",
                "pagina": PYPI_PAGE.format(canonical(name)),
            }
    return sorted(out.values(), key=lambda d: d["nome"].lower())


def missing(folder: Path | None, libraries: list[Any]) -> list[dict[str, str]]:
    """As bibliotecas que a caixa pede e não estão aqui (RF-6556). As do pacote sempre estão."""
    if not libraries:
        return []
    here = {canonical(d["nome"]) for d in installed(folder)} if folder else set()
    here |= set(package_versions())
    wanted = [(str(getattr(lib, "nome", "")), str(getattr(lib, "versao", ""))) for lib in libraries]
    return [{"nome": n, "versao": v} for n, v in wanted if n and canonical(n) not in here and not _bundled(n)]


def _bundled(name: str) -> bool:
    """Vem no pacote mesmo sem os metadados (o executável leva o módulo): procura sem importar."""
    module = canonical(name).replace("-", "_")
    try:
        return module.isidentifier() and importlib.util.find_spec(module) is not None
    except ImportError, ValueError:
        return False


def _modules_of(folder: Path) -> dict[str, dict[str, str]]:
    """Módulo de cima → biblioteca instalada (pelo ``top_level.txt`` ou pelos arquivos do ``RECORD``)."""
    out: dict[str, dict[str, str]] = {}
    if not folder.is_dir():
        return out
    for dist in md.distributions(path=[str(folder)]):
        lib = {"nome": dist.metadata["Name"] or "", "versao": dist.version}
        tops = (dist.read_text("top_level.txt") or "").split()
        tops += [Path(str(f)).parts[0].removesuffix(".py") for f in dist.files or [] if Path(str(f)).parts]
        for top in tops:
            if top and not top.endswith((".dist-info", ".data")) and top != "__pycache__":
                out.setdefault(top, lib)
    return out


def _imports(code: str) -> list[str]:
    """Os módulos de cima que o código importa, na ordem, sem repetir e sem os da biblioteca padrão."""
    try:
        tree = ast.parse(code.replace("\r\n", "\n"))
    except SyntaxError:
        return []
    tops: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            tops += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            tops.append(node.module.split(".")[0])
    return [
        t
        for t in dict.fromkeys(tops)
        if t not in sys.stdlib_module_names and t not in sys.builtin_module_names
    ]


def used(code: str, folder: Path | None) -> list[dict[str, str]]:
    """Cada biblioteca que o código usa, com o estado (spec 071, RF-7101): ``programa`` (vem com o programa),
    ``instalada`` (extra, nesta pasta) ou ``falta``."""
    mods = _modules_of(folder) if folder else {}
    pkg = package_versions()
    out: list[dict[str, str]] = []
    for top in _imports(code):
        if top in mods:
            out.append({"nome": mods[top]["nome"], "versao": mods[top]["versao"], "estado": "instalada"})
        elif importlib.util.find_spec(top) is not None:
            out.append({"nome": top, "versao": pkg.get(canonical(top), ""), "estado": "programa"})
        else:
            out.append({"nome": top, "versao": "", "estado": "falta"})
    return out


def required(code: str, folder: Path | None) -> list[dict[str, str]]:
    """O que o código importa e não é da biblioteca padrão nem do pacote, com a versão instalada aqui."""
    mods = _modules_of(folder) if folder else {}
    out: dict[str, dict[str, str]] = {}
    for top in _imports(code):
        if top in mods:
            out[canonical(mods[top]["nome"])] = mods[top]
        elif importlib.util.find_spec(top) is None:  # nem do pacote nem instalada: fica o nome do import
            out[canonical(top)] = {"nome": top, "versao": ""}
    return list(out.values())


@dataclass
class Task:
    id: str
    kind: str
    state: str = "rodando"  # rodando | pronto | erro | parado
    log: Path | None = None
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    stop: threading.Event = field(default_factory=threading.Event)


class PythonLibs:
    """A pasta das bibliotecas, o índice de onde baixar e as tarefas de instalação (uma por vez)."""

    def __init__(self, root: Path, secrets: Any) -> None:
        self.root = root
        self.folder = root / "bibliotecas"
        self.secrets = secrets
        self._index_path = root / "indice.json"
        self._lock = threading.Lock()
        self._tasks: dict[str, Task] = {}

    # ------------------------------------------------------------------ índice (RF-6553)

    def index(self) -> dict[str, Any]:
        try:
            data = json.loads(self._index_path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            data = {}
        url = str(data.get("url") or "")
        return {
            "url": url or PYPI,
            "interno": bool(url),
            "usuario": str(data.get("usuario") or ""),
            "tem_senha": bool(url and self.secrets.get(SECRET_KEY)),
        }

    def set_index(self, url: str, user: str = "", password: str | None = None) -> dict[str, Any]:
        url = url.strip().rstrip("/")
        if url and urlsplit(url).scheme not in ("https", "http"):
            raise InvalidInputError("O endereço do índice precisa começar com https://.")
        if url and urlsplit(url).username:
            raise InvalidInputError("Tire o usuário e a senha do endereço: use os campos próprios.")
        self.root.mkdir(parents=True, exist_ok=True)
        body = {"url": "" if url == PYPI else url, "usuario": user.strip() if url else ""}
        self._index_path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        if not body["url"] or password == "":
            self.secrets.delete(SECRET_KEY)
        elif password:
            self.secrets.set(SECRET_KEY, password)
        return self.index()

    def _env(self) -> dict[str, str]:
        """O índice para o processo do pip, com usuário e senha só lá dentro (nunca em log nem em arquivo)."""
        idx = self.index()
        url = idx["url"]
        password = self.secrets.get(SECRET_KEY) if idx["interno"] else None
        if idx["interno"] and idx["usuario"]:
            parts = urlsplit(url)
            auth = quote(idx["usuario"], safe="") + (f":{quote(password, safe='')}" if password else "")
            url = urlunsplit(parts._replace(netloc=f"{auth}@{parts.netloc}"))
        return {"PIP_INDEX_URL": url}

    # ------------------------------------------------------------------ consultas

    def overview(self) -> dict[str, Any]:
        pkg = package_versions()
        main = [{"nome": n, "versao": pkg[n]} for n in ("polars", "pandas", "numpy", "pyarrow") if n in pkg]
        return {
            "python": PYTHON,
            "pacote": main,
            "instaladas": installed(self.folder),
            "indice": self.index(),
        }

    def task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            task = self._tasks.get(task_id)
        if task is None:
            raise InvalidInputError("Tarefa não encontrada.")
        return {
            "id": task.id,
            "tipo": task.kind,
            "estado": task.state,
            "andamento": python_pip.tail(task.log) if task.log else [],
            "resultado": task.result,
            "erro": task.error,
        }

    def stop(self, task_id: str) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
        if task is not None:
            task.stop.set()

    # ------------------------------------------------------------------ ver o que vem e instalar

    def _target(self, name: str, wheel: str) -> tuple[list[str], str]:
        """Os argumentos do que se pede (nome com versão opcional, ou um ``.whl`` do computador) e o nome."""
        if wheel:
            path = Path(wheel)
            if not path.is_absolute() or path.suffix.lower() != ".whl" or not path.is_file():
                raise InvalidInputError("Escolha um arquivo .whl que exista neste computador.")
            asked = path.name.split("-")[0]
            return [str(path), "--no-index", "--find-links", str(path.parent)], asked
        match = SPEC.match(name or "")
        if not match:
            raise InvalidInputError("Escreva o nome da biblioteca, com a versão se quiser: openpyxl==3.1.5.")
        asked, version = match.group(1), match.group(2)
        return [f"{asked}=={version}" if version else asked], asked

    def _refuse_package(self, asked: str) -> None:
        if (version := package_versions().get(canonical(asked))) is not None:
            raise LibraryError(
                f"{asked} já vem com o programa (versão {version}) e não pode ser trocada: a caixa Python usa "
                "sempre a do pacote."
            )

    def _constraints(self, folder: Path) -> Path:
        path = folder / "restricoes.txt"
        lines = [f"{n}=={v}" for n, v in package_versions().items() if v and re.match(r"^[\w.+!-]+$", v)]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def _start(self, kind: str, work: Any) -> str:
        with self._lock:
            if any(t.state == "rodando" for t in self._tasks.values()):
                raise LibraryError("Já há uma instalação em andamento. Espere terminar.")
            task = Task(uuid.uuid4().hex[:12], kind)
            self._tasks = {k: t for k, t in self._tasks.items() if t.state == "rodando"}
            self._tasks[task.id] = task

        def body() -> None:
            try:
                task.result = work(task)
                task.state = "parado" if task.stop.is_set() else "pronto"
            except ProdataError as exc:
                task.state, task.error = "erro", exc.message
            except Exception as exc:  # o andamento mostra o motivo; nada fica pela metade na pasta
                task.state, task.error = "erro", f"Não deu para terminar: {exc}"

        threading.Thread(target=body, daemon=True, name=f"python-{kind}").start()
        return task.id

    def plan(self, name: str = "", wheel: str = "") -> str:
        """Ver o que vem (RF-6551, RF-6555): ``pip --dry-run --report`` numa tarefa; devolve o id dela."""
        target, asked = self._target(name, wheel)
        self._refuse_package(asked)
        return self._start("plano", lambda task: self._plan(task, target, asked))

    def _plan(self, task: Task, target: list[str], asked: str) -> dict[str, Any]:
        work = Path(tempfile.mkdtemp(prefix="prodata-pip-"))
        task.log = work / "pip.log"
        report = work / "relatorio.json"
        args = [
            "install", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--no-cache-dir",
            "--report", str(report), "-c", str(self._constraints(work)), *target,
        ]  # fmt: skip
        code = python_pip.run(args, self._env(), task.log, report_path=report, cancelled=task.stop.is_set)
        if task.stop.is_set():
            return {}
        if code != 0:
            raise LibraryError(self._why(asked, python_pip.errors(task.log), python_pip.text(task.log)))
        pkg = package_versions()
        items = []
        for item in python_pip.read_report(report).get("install", []):
            meta = item.get("metadata") or {}
            nome, versao = str(meta.get("name") or ""), str(meta.get("version") or "")
            items.append(
                {
                    "nome": nome,
                    "versao": versao,
                    "tamanho": int(item.get("tamanho") or 0),
                    "do_pacote": canonical(nome) in pkg,
                    "pedida": canonical(nome) == canonical(asked),
                }
            )
        return {
            "pedida": asked,
            "itens": items,
            "pagina": PYPI_PAGE.format(canonical(asked)) if not self.index()["interno"] else "",
            "python": PYTHON,
        }

    def _why(self, asked: str, errors: list[str], log: str = "") -> str:
        text = " ".join(errors)
        pkg = package_versions()
        for name in DEPENDS.findall(log):  # "x 1.0 depends on numpy<1": a do pacote que ela quer trocar
            if (version := pkg.get(canonical(name))) is not None:
                return (
                    f"{asked} precisa de outra versão de {name}, que vem com o programa (versão {version}) e não "
                    "pode ser trocada."
                )
        if found := NOT_FOUND.search(text):
            name = re.split(r"[<>=!~;\[ ]", found.group(1))[0]
            if (version := package_versions().get(canonical(name))) is not None:
                return (
                    f"{asked} precisa de outra versão de {name}, que vem com o programa (versão {version}) e não "
                    "pode ser trocada."
                )
            who = asked if canonical(name) == canonical(asked) else f"{asked} precisa de {name}, que"
            return (
                f"{who} não tem versão pronta para o Python {PYTHON} do programa neste computador (só rodas .whl "
                "são aceitas, nada é compilado aqui). Confira o nome, ou escolha outra versão."
            )
        if "ResolutionImpossible" in text or "conflict" in text.lower():
            return (
                f"{asked} precisa de outra versão de uma biblioteca que vem com o programa, e as do programa não "
                f"podem ser trocadas. Detalhe do pip: {text[:400]}"
            )
        return f"O pip não conseguiu: {text[:400] or 'sem detalhe'}"

    def install(self, name: str, wheel: str, items: list[dict[str, str]]) -> str:
        """Instala exatamente a lista conferida (RF-6551): versões fixas, sem dependências por conta própria."""
        target, asked = self._target(name, wheel)
        self._refuse_package(asked)
        pkg = package_versions()
        wanted = [i for i in items if canonical(str(i.get("nome") or "")) not in pkg]
        if not wanted or any(not SPEC.match(f"{i.get('nome')}=={i.get('versao')}") for i in wanted):
            raise InvalidInputError("Confira de novo o que será instalado.")
        pins = [
            f"{i['nome']}=={i['versao']}"
            for i in wanted
            if not (wheel and canonical(i["nome"]) == canonical(asked))
        ]
        extra = target if wheel else []
        return self._start("instalar", lambda task: self._install(task, [*extra, *pins], wanted))

    def _install(self, task: Task, args_target: list[str], wanted: list[dict[str, str]]) -> dict[str, Any]:
        work = Path(tempfile.mkdtemp(prefix="prodata-pip-"))
        task.log = work / "pip.log"
        staging = work / "preparo"
        args = [
            "install", "--target", str(staging), "--no-deps", "--only-binary=:all:", "--no-compile",
            "--no-cache-dir", "--ignore-installed", *args_target,
        ]  # fmt: skip
        code = python_pip.run(args, self._env(), task.log, cancelled=task.stop.is_set)
        if task.stop.is_set():
            shutil.rmtree(work, ignore_errors=True)
            return {}
        if code != 0:
            raise LibraryError(self._why(wanted[0]["nome"], python_pip.errors(task.log)))
        for item in wanted:
            self._remove(item["nome"], quiet=True)  # a versão de antes sai antes de a nova entrar
        self.folder.mkdir(parents=True, exist_ok=True)
        for entry in staging.iterdir():
            dest = self.folder / entry.name
            if dest.is_dir():
                shutil.rmtree(dest)
            elif dest.exists():
                dest.unlink()
            shutil.move(str(entry), str(dest))
        shutil.rmtree(work, ignore_errors=True)
        return {"instaladas": [f"{i['nome']} {i['versao']}" for i in wanted]}

    # ------------------------------------------------------------------ remover

    def remove(self, name: str) -> None:
        if not self._remove(name):
            raise InvalidInputError(f"{name} não está entre as bibliotecas instaladas.")

    def _remove(self, name: str, *, quiet: bool = False) -> bool:
        if not self.folder.is_dir():
            return False
        root = self.folder.resolve()
        gone = False
        for dist in md.distributions(path=[str(self.folder)]):
            if canonical(dist.metadata["Name"] or "") != canonical(name):
                continue
            files = list(dist.files or [])  # antes de apagar: o RECORD também sai
            for item in files:
                path = (self.folder / str(item)).resolve()
                if path.is_relative_to(root) and path.is_file():  # nunca fora da pasta das bibliotecas
                    path.unlink()
            tops = {self.folder / Path(str(f)).parts[0] for f in files if len(Path(str(f)).parts) > 1}
            if (info := getattr(dist, "_path", None)) is not None:
                tops.add(Path(info))  # a pasta .dist-info, qualquer que seja a grafia do nome
            for folder in tops:  # só as pastas que ficaram sem arquivo nenhum
                inside = folder.resolve().is_relative_to(root) and folder.is_dir()
                if inside and not any(
                    f.is_file() and "__pycache__" not in f.parts for f in folder.rglob("*")
                ):
                    shutil.rmtree(folder, ignore_errors=True)
            gone = True
        return gone or quiet
