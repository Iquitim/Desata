"""Arquivo do fluxo no Windows (spec 057, RF-5711, RF-5717..5720): extensão, ícone e "abrir com" da marca.

A versão instalada é registrada pelo instalador. A **portátil** (sem ``unins*.exe`` ao lado do executável) se
registra sozinha a cada abertura, só para o usuário (``HKCU``, sem administrador), apontando para o executável e
para o ``arquivo.ico`` da pasta dela. Quem manda: a instalada, enquanto o executável dela existir; entre portáteis, a
última aberta. Nunca registra outra extensão além da da marca (constituição IV). Fora do Windows, nada roda.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prodata.brand import Brand

log = logging.getLogger(__name__)

SHCNE_ASSOCCHANGED = 0x08000000
SHCNF_IDLIST = 0x0000


@dataclass(frozen=True)
class Handler:
    """Quem abre a extensão hoje: o executável do comando Abrir e se é a instalação (fora da pasta portátil)."""

    exe: Path | None
    exists: bool


def app_dir() -> Path:
    return Path(sys.executable).resolve().parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def is_portable(folder: Path | None = None) -> bool:
    """Portátil: o executável empacotado sem o desinstalador do Inno Setup ao lado (RF-5720)."""
    folder = folder or app_dir()
    return not any(folder.glob("unins*.exe"))


def _exe_from_command(command: str) -> Path | None:
    command = command.strip()
    if command.startswith('"'):
        end = command.find('"', 1)
        return Path(command[1:end]) if end > 1 else None
    return Path(command.split(" ", 1)[0]) if command else None


def _winreg() -> Any:
    import winreg  # só existe no Windows

    return winreg


def current_handler(brand: Brand) -> Handler:
    """Lê o comando Abrir registrado para o tipo de arquivo da marca (do usuário)."""
    if sys.platform != "win32":
        return Handler(None, False)
    reg = _winreg()
    try:
        with reg.OpenKey(
            reg.HKEY_CURRENT_USER, rf"Software\Classes\{brand.prog_id}\shell\open\command"
        ) as key:
            command, _ = reg.QueryValueEx(key, "")
    except OSError:
        return Handler(None, False)
    exe = _exe_from_command(str(command))
    return Handler(exe, bool(exe and exe.is_file()))


def registered_here(brand: Brand, exe: Path) -> bool:
    h = current_handler(brand)
    return bool(h.exe and h.exe.resolve() == exe.resolve())


def should_register(brand: Brand, exe: Path) -> bool:
    """RF-5719: registra se ninguém tem, se o registrado sumiu, ou se é outra portátil; a instalada manda."""
    h = current_handler(brand)
    if h.exe is None or not h.exists:
        return True
    if h.exe.resolve() == exe.resolve():
        return False  # já é esta cópia
    return is_portable(h.exe.parent)  # outra portátil: vale a última aberta; instalada: fica


def register(brand: Brand, exe: Path, icon: Path) -> None:
    """Grava a extensão, a descrição, o ícone e o Abrir da marca em HKCU e avisa o Windows."""
    reg = _winreg()
    ext = brand.flow_ext
    base = r"Software\Classes"
    values = {
        rf"{base}\{ext}": brand.prog_id,
        rf"{base}\{brand.prog_id}": brand.flow_description,
        rf"{base}\{brand.prog_id}\DefaultIcon": str(icon),
        rf"{base}\{brand.prog_id}\shell\open\command": f'"{exe}" "%1"',
    }
    for path, value in values.items():
        with reg.CreateKey(reg.HKEY_CURRENT_USER, path) as key:
            reg.SetValueEx(key, "", 0, reg.REG_SZ, value)
    notify_shell()
    log.info("Arquivo %s registrado para %s", ext, exe)


def unregister(brand: Brand) -> None:
    """Desfazer a associação (RF-5720): apaga só o que é da marca."""
    reg = _winreg()
    base = r"Software\Classes"
    for path in (
        rf"{base}\{brand.prog_id}\shell\open\command",
        rf"{base}\{brand.prog_id}\shell\open",
        rf"{base}\{brand.prog_id}\shell",
        rf"{base}\{brand.prog_id}\DefaultIcon",
        rf"{base}\{brand.prog_id}",
    ):
        with contextlib.suppress(OSError):  # já não existia: o objetivo (não ter o registro) está cumprido
            reg.DeleteKey(reg.HKEY_CURRENT_USER, path)
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, rf"{base}\{brand.flow_ext}", 0, reg.KEY_ALL_ACCESS) as key:
            value, _ = reg.QueryValueEx(key, "")
        if value == brand.prog_id:
            reg.DeleteKey(reg.HKEY_CURRENT_USER, rf"{base}\{brand.flow_ext}")
    except OSError:
        log.info("Extensão %s já não estava registrada", brand.flow_ext)
    notify_shell()


def notify_shell() -> None:
    """O Windows redesenha os ícones dos arquivos na hora (sem reiniciar)."""
    if sys.platform == "win32":
        getattr(ctypes, "windll").shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)  # noqa: B009


def ensure_portable_association(brand: Brand, data_dir: Path) -> bool:
    """Na abertura da portátil: registra quando deve. Devolve True na primeira vez (para o aviso de RF-5717)."""
    if sys.platform != "win32" or not is_frozen() or not is_portable():
        return False
    exe = Path(sys.executable).resolve()
    icon = app_dir() / "arquivo.ico"
    try:
        if not should_register(brand, exe):
            return False
        register(brand, exe, icon if icon.is_file() else exe)
    except OSError as exc:
        log.warning("Não foi possível registrar o arquivo %s: %s", brand.flow_ext, exc)
        return False
    marker = data_dir / "associacao.json"
    first = not marker.is_file()
    marker.write_text('{"avisado": true}', encoding="utf-8")
    return first
