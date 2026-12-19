"""Atualização do programa pela release mais nova do GitHub (spec 075; constituição 1.11.0, princípio IV).

Só existe na marca que declara o repositório (``[atualizacao]`` no marca.toml) e só acessa a rede quando a pessoa pede.
Os endereços são fixos e só HTTPS; o instalador é aceito só com o tamanho e o SHA-256 que o GitHub publica.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urljoin, urlsplit

import httpx

from prodata import __version__
from prodata.brand import marca
from prodata.connectors.api import _system_tls
from prodata.errors import InvalidInputError, NotFoundError

log = logging.getLogger(__name__)

API_HOST = "api.github.com"
# O download começa no github.com, que redireciona para um destes servidores de arquivos dele.
FILE_HOSTS = frozenset(
    {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
)
MAX_REDIRECTS = 5
MAX_JSON = 8 * 1024 * 1024
MAX_SETUP = 2 * 1024 * 1024 * 1024
CHUNK = 1024 * 1024
TAG = re.compile(r"^v(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")
DIGEST = re.compile(r"^sha256:([0-9a-f]{64})$")
UNINSTALLER = "unins000.exe"  # só existe na pasta de quem usou o instalador

# Trocado nos testes por um transporte simulado; o conftest põe um que recusa tudo.
_transport: httpx.BaseTransport | None = None

Kind = Literal["instalado", "portatil", "codigo"]
Stage = Literal["parado", "baixando", "pronto", "erro", "cancelado"]


def parse(version: str) -> tuple[int, int, int] | None:
    found = TAG.match(version if version.startswith("v") else f"v{version}")
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def install_kind() -> Kind:
    """Como este programa está rodando: só o instalado pode ser trocado pelo instalador (RF-7527)."""
    if not getattr(sys, "frozen", False):
        return "codigo"
    return "instalado" if (Path(sys.executable).parent / UNINSTALLER).is_file() else "portatil"


def repository() -> str:
    repo = marca().update_repo
    if not repo:
        raise NotFoundError("Esta versão do programa não tem atualização pela internet.")
    return repo


def page_url(tag: str) -> str:
    return f"https://github.com/{repository()}/releases/tag/{quote(tag, safe='')}"


def _allowed(url: str, hosts: frozenset[str]) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.hostname in hosts
        and parts.port in (None, 443)
        and not parts.username
    )


def _reason(exc: httpx.HTTPError) -> InvalidInputError:
    if isinstance(exc, httpx.TimeoutException):
        return InvalidInputError("O GitHub não respondeu a tempo. Tente de novo daqui a pouco.")
    if "certificate" in str(exc).lower():
        return InvalidInputError(
            "O certificado do GitHub não pôde ser conferido neste computador. A rede da empresa pode trocar o "
            "certificado: fale com a TI."
        )
    return InvalidInputError("Não foi possível conectar com o GitHub. Confira a internet.")


def _client() -> httpx.Client:
    options: dict[str, Any] = {
        "timeout": httpx.Timeout(30.0),
        "follow_redirects": False,
        "headers": {"User-Agent": f"{marca().nome_curto}/{__version__}"},
    }
    if _transport is not None:
        options["transport"] = _transport
    else:
        options["verify"] = _system_tls()
    return httpx.Client(**options)


@contextmanager
def _open(client: httpx.Client, url: str, hosts: frozenset[str], accept: str) -> Iterator[httpx.Response]:
    """GET seguindo os redirecionamentos à mão: cada endereço é conferido antes de ser acessado (RF-7528)."""
    for _ in range(MAX_REDIRECTS + 1):
        if not _allowed(url, hosts):
            raise InvalidInputError(
                f"O GitHub indicou um endereço fora da lista ({urlsplit(url).hostname or 'sem endereço'}). "
                "O programa não seguiu."
            )
        response = client.send(client.build_request("GET", url, headers={"Accept": accept}), stream=True)
        try:
            location = response.headers.get("location")
            if response.status_code in (301, 302, 303, 307, 308) and location:
                url = urljoin(url, location)
                continue
            if response.status_code in (403, 429):
                raise InvalidInputError(
                    "O GitHub recusou a consulta: esta rede fez pedidos demais. Tente de novo em uma hora."
                )
            if response.status_code >= 400:
                raise InvalidInputError(
                    f"O GitHub respondeu com erro {response.status_code}. Tente mais tarde."
                )
            yield response
            return
        finally:
            response.close()
    raise InvalidInputError("O GitHub redirecionou vezes demais.")


@dataclass(frozen=True)
class Setup:
    """O instalador de uma release: de onde baixar e o que tem de conferir."""

    tag: str
    name: str
    url: str
    size: int
    sha256: str


def _asset(release: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next(
        (a for a in release.get("assets") or [] if isinstance(a, dict) and a.get("name") == name), None
    )


def _setup_of(release: dict[str, Any]) -> Setup | None:
    """Só o instalador com o nome que o build gera, no próprio repositório, com tamanho e SHA-256 publicados."""
    tag = str(release["tag_name"])
    name = f"{marca().nome_curto}-{tag[1:]}-setup.exe"
    asset = _asset(release, name)
    if asset is None:
        return None
    digest = DIGEST.match(str(asset.get("digest") or ""))
    size = asset.get("size")
    if digest is None or not isinstance(size, int) or not 0 < size <= MAX_SETUP:
        return None
    # Montado aqui, e não lido da resposta: o arquivo é sempre o do repositório da marca.
    url = f"https://github.com/{repository()}/releases/download/{tag}/{name}"
    return Setup(tag, name, url, size, digest[1])


def sha256_of(path: Path) -> str:
    total = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            total.update(chunk)
    return total.hexdigest()


def _installer_env() -> dict[str, str]:
    """O instalador abre a versão nova, que herda estas variáveis: ela tem de começar do zero, sem as do PyInstaller
    (acharia que é um processo filho desta) nem a pasta de dados que o desktop calculou."""
    from prodata.desktop import user_data_dir

    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    if env.get("PRODATA_STORAGE_DIR") == str(user_data_dir()):
        del env["PRODATA_STORAGE_DIR"]
    return env


def _release_dll_folder() -> None:
    """O PyInstaller põe a pasta do programa na busca de DLLs, e um processo filho herda isso."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetDllDirectoryW(None)


class UpdateManager:
    """A consulta, o download e o instalador conferido, à espera de o programa fechar."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._setup: Setup | None = None
        self._stage: Stage = "parado"
        self._received = 0
        self._error = ""
        self._install = False

    # ---------------------------------------------------------------- consulta

    def check(self) -> dict[str, Any]:
        """As versões publicadas, da mais nova para a mais antiga, e as mudanças das que faltam aqui (RF-7523)."""
        url = f"https://{API_HOST}/repos/{repository()}/releases?per_page=50"
        try:
            with (
                _client() as client,
                _open(client, url, frozenset({API_HOST}), "application/vnd.github+json") as res,
            ):
                body = b""
                for chunk in res.iter_bytes():
                    body += chunk
                    if len(body) > MAX_JSON:
                        raise InvalidInputError("A resposta do GitHub veio grande demais.")
                found = httpx.Response(200, content=body).json()
        except httpx.HTTPError as exc:
            log.info("Busca de atualização: %s", exc)
            raise _reason(exc) from None
        except ValueError:
            raise InvalidInputError("O GitHub devolveu uma resposta que não dá para ler.") from None
        releases = [
            (version, r)
            for r in (found if isinstance(found, list) else [])
            if isinstance(r, dict) and not r.get("draft") and not r.get("prerelease")
            if (version := parse(str(r.get("tag_name") or ""))) and str(r["tag_name"]).startswith("v")
        ]
        if not releases:
            raise InvalidInputError("Não há nenhuma versão publicada no GitHub.")
        releases.sort(key=lambda item: item[0], reverse=True)
        here = parse(__version__) or (0, 0, 0)
        newest, latest = releases[0]
        newer = newest > here
        shown = [r for v, r in releases if (v > here if newer else v == here)]
        setup = _setup_of(latest) if newer else None
        with self._lock:
            if self._stage != "baixando" and setup != self._setup:
                self._setup, self._stage, self._received, self._error = setup, "parado", 0, ""
        kind = install_kind()
        portable = _asset(latest, f"{marca().nome_curto}-{str(latest['tag_name'])[1:]}-portable.zip")
        offer = portable if kind == "portatil" else None
        return {
            "instalada": __version__,
            "nova": str(latest["tag_name"])[1:] if newer else None,
            "tipo": kind,
            "tamanho": setup.size if setup else (offer or {}).get("size"),
            "pode_instalar": kind == "instalado" and setup is not None,
            "pagina": page_url(str(latest["tag_name"])),
            "versoes": [
                {
                    "versao": str(r["tag_name"])[1:],
                    "data": r.get("published_at") or "",
                    "notas": str(r.get("body") or "")[:200_000],
                    "pagina": page_url(str(r["tag_name"])),
                }
                for r in shown
            ],
            "download": self.status(),
        }

    # ---------------------------------------------------------------- download

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "etapa": self._stage,
                "recebido": self._received,
                "total": self._setup.size if self._setup else 0,
                "versao": self._setup.tag[1:] if self._setup else None,
                "erro": self._error,
            }

    def start(self) -> dict[str, Any]:
        repository()
        if install_kind() != "instalado":
            raise InvalidInputError(
                "Só o programa instalado se atualiza sozinho. Baixe a versão nova na página."
            )
        with self._lock:
            if self._setup is None:
                raise InvalidInputError("Busque a atualização antes de baixar.")
            if self._stage not in ("baixando", "pronto"):
                self._stage, self._received, self._error = "baixando", 0, ""
                self._cancel = threading.Event()
                self._thread = threading.Thread(
                    target=self._download,
                    args=(self._setup, self._cancel),
                    name="prodata-update",
                    daemon=True,
                )
                self._thread.start()
        return self.status()

    def cancel(self) -> dict[str, Any]:
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        return self.status()

    def _path(self, setup: Setup) -> Path:
        return self.folder / setup.name

    def _download(self, setup: Setup, cancel: threading.Event) -> None:
        part = self._path(setup).with_suffix(".part")
        stage: Stage = "erro"
        error = ""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            for old in self.folder.glob("*-setup.*"):  # um download só por vez: os antigos saem
                old.unlink(missing_ok=True)
            total = hashlib.sha256()
            size = 0
            with (
                _client() as client,
                _open(client, setup.url, FILE_HOSTS, "application/octet-stream") as res,
                part.open("wb") as f,
            ):
                for chunk in res.iter_bytes(CHUNK):
                    if cancel.is_set():
                        stage = "cancelado"
                        return
                    size += len(chunk)
                    if size > setup.size:
                        break
                    f.write(chunk)
                    total.update(chunk)
                    with self._lock:
                        self._received = size
            if size != setup.size or total.hexdigest() != setup.sha256:
                error = (
                    "O arquivo baixado não confere com o publicado no GitHub. Ele foi apagado. Tente de novo."
                )
                return
            part.replace(self._path(setup))
            stage = "pronto"
        except InvalidInputError as exc:
            error = exc.message
        except httpx.HTTPError as exc:
            log.info("Download da atualização: %s", exc)
            error = _reason(exc).message
        except OSError as exc:
            log.warning("Download da atualização: %s", exc)
            error = "Não foi possível gravar o instalador. Confira o espaço em disco."
        finally:
            if stage != "pronto":
                part.unlink(missing_ok=True)
            with self._lock:
                self._stage, self._error = stage, error

    # ---------------------------------------------------------------- instalação

    def request_install(self, wanted: bool) -> dict[str, bool]:
        """Marca (ou desmarca) que o instalador roda quando a janela fechar (RF-7526)."""
        with self._lock:
            if wanted and (self._stage != "pronto" or install_kind() != "instalado"):
                raise InvalidInputError("Baixe a atualização antes de instalar.")
            self._install = wanted
        return {"ok": True}

    def run_installer(self) -> bool:
        """Chamado pelo desktop depois de fechar tudo. Confere o SHA-256 outra vez e abre o instalador."""
        with self._lock:
            setup, wanted = self._setup, self._install
        if not wanted or setup is None:
            return False
        path = self._path(setup)
        if not path.is_file() or sha256_of(path) != setup.sha256:
            log.error("O instalador %s mudou depois de conferido; nada foi instalado", path)
            return False
        log.info("Instalando a versão %s", setup.tag)
        _release_dll_folder()
        subprocess.Popen(  # noqa: S603  (caminho montado aqui, conteúdo conferido, sem shell)
            [str(path), "/SILENT", "/NORESTART", "/REABRIR=1"],
            cwd=str(self.folder),
            env=_installer_env(),
            close_fds=True,
        )
        return True
