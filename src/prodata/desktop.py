"""Aplicativo de desktop: servidor local + janela nativa (WebView2 no Windows). Ver spec 008.

``prodata-desktop`` (ou o executável empacotado) sobe o servidor numa porta livre de
127.0.0.1, abre a janela e encerra tudo quando a janela é fechada.
"""

from __future__ import annotations

import base64
import importlib
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from prodata.brand import marca
from prodata.desktop_assoc import ensure_portable_association
from prodata.desktop_open import flow_arg, forget_instance, hand_off, write_instance
from prodata.services.workflows import is_flow_file, is_flow_path, looks_like_flow_json

APP_NAME = marca().nome
log = logging.getLogger("prodata.desktop")


# O pywebview só aceita letras, dígitos e espaços na descrição do filtro de arquivos.
_FILTER_NAME = re.sub(r"[^\w ]", "", marca().nome) or "programa"


def _window_title() -> str:
    """ "Desata 0.9.7 · Organização", ou sem a organização quando a marca não tem."""
    from prodata import __version__

    b = marca()
    return f"{b.nome} {__version__} · {b.organizacao}" if b.organizacao else f"{b.nome} {__version__}"


def user_data_dir() -> Path:
    """Dados do usuário fora da pasta do programa (RF-802)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / marca().data_folder


def _setup_logging(data_dir: Path) -> Path:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / "prodata.log"
    handler = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # Executável sem console: stdout/stderr são None e quebrariam bibliotecas que escrevem neles.
    if sys.stdout is None:
        sys.stdout = Path(os.devnull).open("w", encoding="utf-8")  # noqa: SIM115 (vive até o fim do processo)
    if sys.stderr is None:
        sys.stderr = Path(os.devnull).open("w", encoding="utf-8")  # noqa: SIM115
    return log_file


SPLASH_MAX_SECONDS = 30


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


# Sempre o mesmo endereço local: o navegador embutido guarda preferências (painéis, tema, abas)
# por endereço, porta incluída. Com porta sorteada, tudo era esquecido a cada abertura (spec 015).
PREFERRED_PORT = 47615


def choose_port(preferred: int = PREFERRED_PORT) -> int:
    """A porta preferida, se estiver livre; senão (ex.: outra janela aberta), uma porta qualquer."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
        except OSError:
            log.info(
                "Porta %s ocupada: esta janela usa outra porta e não compartilha as preferências.", preferred
            )
            return _free_port()
    return preferred


def _wait_until_ready(url: str, server_thread: threading.Thread, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError("O servidor interno parou durante a inicialização. Veja o log.")
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1) as res:  # noqa: S310  (servidor do próprio programa)
                if res.status == 200:
                    return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"O servidor interno não respondeu em {timeout:.0f} s.")


def _error_box(message: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)  # MB_ICONERROR
    else:
        print(message, file=sys.stderr)


class DesktopApi:
    """Funções nativas expostas à página como ``window.pywebview.api`` (spec 009).

    Só diálogos do Windows e "mostrar no Explorer": a página nunca recebe acesso livre ao disco.
    """

    def __init__(self) -> None:
        # Atributos privados: o pywebview expõe à página tudo o que é público.
        self._window: Any = None
        self._dirty = False
        self._force_close = False

    def _dialog(self, kind: Any, **kwargs: Any) -> str | None:
        result = self._window.create_file_dialog(kind, **kwargs)
        if not result:
            return None
        return str(result if isinstance(result, str) else result[0])

    def choose_folder(self, start: str = "") -> str | None:
        import webview

        return self._dialog(webview.FileDialog.FOLDER, directory=start if Path(start).is_dir() else "")

    def save_file(self, suggested: str = "", start: str = "") -> str | None:
        import webview

        name, types = _save_types(suggested)
        return self._dialog(
            webview.FileDialog.SAVE,
            directory=start if Path(start).is_dir() else "",
            save_filename=name,
            file_types=types,
        )

    def open_file(self, start: str = "") -> str | None:
        import webview

        return self._dialog(
            webview.FileDialog.OPEN,
            directory=start if Path(start).is_dir() else "",
            file_types=(_workflow_filter(), "Todos os arquivos (*.*)"),
        )

    def open_data_file(self, start: str = "") -> str | None:
        """Arquivo de dados para vincular (spec 017): lido onde está, sempre na versão atual."""
        import webview

        return self._dialog(
            webview.FileDialog.OPEN,
            directory=start if Path(start).is_dir() else "",
            file_types=(_DATA_FILTER, "Todos os arquivos (*.*)"),
        )

    def open_pdf_file(self, start: str = "") -> str | None:
        """PDF para o leitor de PDF da vista Dados (spec 037): lido onde está."""
        import webview

        return self._dialog(
            webview.FileDialog.OPEN,
            directory=start if Path(start).is_dir() else "",
            file_types=("Documentos PDF (*.pdf)", "Todos os arquivos (*.*)"),
        )

    def open_wheel_file(self, start: str = "") -> str | None:
        """Uma biblioteca Python baixada (.whl) para a aba Bibliotecas da janela Python… (spec 065, RF-6553)."""
        import webview

        return self._dialog(
            webview.FileDialog.OPEN,
            directory=start if Path(start).is_dir() else "",
            file_types=("Bibliotecas Python (*.whl)",),
        )

    def save_png(self, suggested: str, data: str) -> str | None:
        """Imagem do dashboard (spec 014, RF-1452): "Salvar como" do Windows e grava o PNG escolhido."""
        import webview

        chosen = self._dialog(
            webview.FileDialog.SAVE, save_filename=png_name(suggested), file_types=(_PNG_FILTER,)
        )
        if not chosen:
            return None
        path = write_png(chosen, data)
        log.info("Imagem do dashboard salva em %s", path)
        return str(path)

    def save_generated(self, suggested: str, data: str) -> str | None:
        """Código da aba SQL (spec 020) e dashboard em HTML (spec 021): "Salvar como" do Windows."""
        import webview

        name = generated_name(suggested)
        chosen = self._dialog(
            webview.FileDialog.SAVE,
            save_filename=name,
            file_types=(_GENERATED_FILTERS[Path(name).suffix],),
        )
        if not chosen:
            return None
        path = write_generated(chosen, name, data)
        log.info("Arquivo gerado salvo em %s", path)
        return str(path)

    def set_dirty(self, dirty: bool) -> None:
        """A página avisa se há abas com alterações não salvas (usado ao fechar a janela)."""
        self._dirty = bool(dirty)

    def close_app(self) -> None:
        """Fecha a janela depois que a página resolveu as alterações pendentes."""
        self._force_close = True
        self._window.destroy()

    def _on_closing(self) -> bool:
        if not self._dirty or self._force_close:
            return True
        # Pergunta na própria página (Salvar tudo / Fechar sem salvar / Cancelar). Numa thread:
        # o evento roda na thread da interface, e evaluate_js esperaria por ela.
        threading.Thread(
            target=self._window.evaluate_js, args=("window.prodataConfirmClose?.()",), daemon=True
        ).start()
        return False

    def open_link(self, url: str) -> bool:
        """Abre a documentação de uma API no navegador padrão. Só http e https."""
        target = web_link(url)
        return webbrowser.open(target) if target else False

    def reveal(self, path: str) -> bool:
        """Abre o Explorer com o arquivo selecionado (ou a pasta, se for uma)."""
        target = Path(path)
        if not target.exists():
            return False
        if sys.platform == "win32":
            args = ["explorer", str(target)] if target.is_dir() else ["explorer", f"/select,{target}"]
            subprocess.Popen(args)  # noqa: S603  (caminho existente, sem shell)
        return True


# O pywebview só aceita letras, dígitos e espaços na descrição do filtro: "PRO.DATA" quebrava o diálogo.
def _workflow_filter() -> str:
    """Todas as extensões de fluxo (spec 057): a da marca, as das outras marcas do pacote e a antiga."""
    from prodata.brand import flow_extensions

    return f"Fluxos do {_FILTER_NAME} ({';'.join('*' + e for e in [*flow_extensions(), '.json'])})"


_JSON_FILTER = "JSON (*.json)"


def _save_types(suggested: str) -> tuple[str, tuple[str, ...]]:
    """Salvar como (RF-5751): o nome vai sem a extensão e o Windows põe a do tipo escolhido, o da marca (padrão) ou
    JSON. Um nome com extensão ficaria igual ao trocar o tipo; fluxo que já é .json abre com o tipo JSON escolhido."""
    from prodata.brand import flow_ext_of

    brand = f"Fluxo do {_FILTER_NAME} (*{marca().flow_ext})"
    name = suggested or "fluxo"
    ext = flow_ext_of(name)
    if ext:
        return name[: -len(ext)], (brand, _JSON_FILTER)
    if name.lower().endswith(".json"):
        return name[: -len(".json")], (_JSON_FILTER, brand)
    return name, (brand, _JSON_FILTER)


_PNG_FILTER = "Imagem PNG (*.png)"
_DATA_FILTER = "Planilhas e dados (*.csv;*.txt;*.tsv;*.tab;*.xlsx;*.xlsm;*.xls;*.xlsb;*.parquet;*.pq;*.json;*.jsonl;*.ndjson;*.arrow;*.feather;*.log;*.dat;*.prn;*.xml)"
_SQL_FILTER = "Código SQL (*.sql)"
_ZIP_FILTER = "Arquivo compactado (*.zip)"
_GENERATED_FILTERS = {
    ".sql": _SQL_FILTER,
    ".zip": _ZIP_FILTER,
    ".html": "Página da web (*.html)",
    ".gif": "Imagem GIF (*.gif)",
    ".modelo": f"Modelo do {_FILTER_NAME} (*.modelo)",
}
_GENERATED_MAX_BYTES = 64 * 1024 * 1024
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_MAX_BYTES = 64 * 1024 * 1024


def png_name(name: str) -> str:
    """Nome de arquivo saneado, sempre terminando em .png (constituição IV)."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", Path(name.replace("\\", "/")).name)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    stem = re.sub(r"\.png$", "", stem, flags=re.IGNORECASE).strip(" .")[:120]
    return f"{stem or 'dashboard'}.png"


def write_png(raw_path: str, data: str) -> Path:
    """Grava o PNG no destino escolhido: caminho absoluto, pasta existente, extensão fixa."""
    path = Path(raw_path)
    if not path.is_absolute():
        raise ValueError("Escolha a pasta e o nome da imagem.")
    path = path.with_name(png_name(path.name))
    if not path.parent.is_dir():
        raise ValueError(f"A pasta não existe: {path.parent}")
    raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
    if not raw.startswith(_PNG_SIGNATURE) or len(raw) > _PNG_MAX_BYTES:
        raise ValueError("A imagem gerada é inválida.")
    path.write_bytes(raw)
    return path


def _splash(action: str, *args: str) -> None:
    """Tela de abertura do executável (spec 018): texto de andamento e fechamento. Fora do executável
    (ou com a tela já fechada) não faz nada."""
    try:
        getattr(importlib.import_module("pyi_splash"), action)(*args)
    except Exception:
        log.debug("Tela de abertura indisponível para %s", action)


def splash_text(message: str) -> None:
    _splash("update_text", message)


def close_splash() -> None:
    """Fecha a caixa de abertura. Pode ser chamada várias vezes: o sinal normal pode se perder (spec 021)."""
    _splash("close")
    if getattr(sys, "frozen", False):
        # O fechamento é um pedido assíncrono: confere depois e, se a janela continuar lá, esconde direto.
        threading.Timer(1.0, _hide_leftover_splash).start()


def _hide_leftover_splash() -> None:
    """Esconde janelas Tk deste processo. O programa só usa Tk na caixa de abertura."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    own = os.getpid()
    hidden: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd: int, _param: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if pid.value == own and name.value.startswith("Tk") and user32.IsWindowVisible(hwnd):
            user32.ShowWindow(hwnd, 0)  # SW_HIDE
            hidden.append(name.value)
        return True

    user32.EnumWindows(visit, 0)
    if hidden:
        log.warning("A caixa de abertura não fechou pelo sinal normal; janela escondida: %s", hidden)


def web_link(url: str) -> str | None:
    """O endereço, se for uma página da web comum. Nada de arquivos, programas ou credenciais no endereço."""
    target = (url or "").strip()
    parts = urlsplit(target)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.username or parts.password:
        return None
    return target


def generated_name(name: str) -> str:
    """Nome saneado, sempre terminando em .sql, .zip, .html, .gif ou .modelo (constituição IV)."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", Path(name.replace("\\", "/")).name)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    found = re.search(r"\.(sql|zip|html|gif|modelo)$", stem, flags=re.IGNORECASE)
    extension = found.group(1).lower() if found else "sql"
    stem = re.sub(r"\.(sql|zip|html|gif|modelo)$", "", stem, flags=re.IGNORECASE).strip(" .")[:120]
    return f"{stem or 'fluxo'}.{extension}"


def write_generated(raw_path: str, suggested: str, data: str) -> Path:
    """Grava o arquivo no destino escolhido: caminho absoluto, pasta existente, extensão fixa."""
    path = Path(raw_path)
    if not path.is_absolute():
        raise ValueError("Escolha a pasta e o nome do arquivo.")
    extension = Path(generated_name(suggested)).suffix
    path = path.with_name(Path(generated_name(path.name)).stem + extension)
    if not path.parent.is_dir():
        raise ValueError(f"A pasta não existe: {path.parent}")
    raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
    if len(raw) > _GENERATED_MAX_BYTES:
        raise ValueError("O arquivo gerado é grande demais.")
    path.write_bytes(raw)
    return path


def _splash_failsafe() -> None:
    """Se a janela nunca avisar que apareceu, a caixa de abertura também não pode ficar para sempre."""
    time.sleep(SPLASH_MAX_SECONDS)
    close_splash()


def main() -> None:
    chosen = "PRODATA_STORAGE_DIR" in os.environ  # pasta escolhida à mão: nada de oferta de mudança de marca
    data_dir = Path(os.environ.setdefault("PRODATA_STORAGE_DIR", str(user_data_dir())))
    source = None if chosen else _brand_source(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    log_file = _setup_logging(data_dir)
    if source is not None:
        _offer_brand_migration(source, data_dir)
    wanted = flow_arg(sys.argv)
    if wanted and hand_off(data_dir, wanted):  # programa já aberto: o fluxo abre numa aba dele (spec 057)
        log.info("Fluxo %s entregue à janela aberta", wanted)
        close_splash()
        return
    try:
        run(data_dir)
    except Exception as exc:
        log.exception("Falha ao iniciar o %s", APP_NAME)
        close_splash()
        _error_box(f"Não foi possível iniciar o {APP_NAME}.\n\n{exc}\n\nDetalhes em:\n{log_file}")
        raise SystemExit(1) from exc
    log.info("Encerrado")
    logging.shutdown()
    # Servidor e janela já foram fechados e o log gravado. A finalização normal do Python
    # (runtime .NET do pythonnet, pools de threads) levava ~5 s sem fazer nada útil.
    os._exit(0)


def _ask(text: str) -> bool:
    """Pergunta Sim/Não numa janela do Windows. Fora dele, não pergunta."""
    if sys.platform != "win32":
        return False
    import ctypes

    return int(getattr(ctypes, "windll").user32.MessageBoxW(None, text, APP_NAME, 0x24)) == 6  # noqa: B009


def _tell(text: str) -> None:
    """Aviso numa janela do Windows (fora dele, só no log)."""
    log.warning(text)
    if sys.platform == "win32":
        import ctypes

        getattr(ctypes, "windll").user32.MessageBoxW(None, text, APP_NAME, 0x40)  # noqa: B009


def _brand_source(data_dir: Path) -> Any:
    from prodata.brand_migration import source_for

    try:
        return source_for(marca(), data_dir)
    except OSError:
        return None


def _offer_brand_migration(source: Any, data_dir: Path) -> None:
    """Primeira abertura desta marca, com dados de outra no computador (spec 036, RF-3622 e RF-3623)."""
    from prodata.brand_migration import copy_data, copy_secrets, remember, secret_keys
    from prodata.connectors.secrets import KeyringSecretStore

    close_splash()
    name = marca().nome
    if not _ask(
        f"Encontramos dados do {source.name} neste computador, em {source.folder}.\n\n"
        f"Trazer para o {name} as fontes, os fluxos, a organização, as constantes e os modelos?\n\n"
        "É uma cópia: a pasta antiga fica como está."
    ):
        remember(data_dir, source, data=False, secrets=False, missing=[])
        return
    copy_data(source.folder, data_dir)
    keys = secret_keys(data_dir)
    missing: list[str] = []
    wants = (
        bool(source.service)
        and len(keys) > 1
        and _ask(
            f"Copiar também as senhas e os tokens das conexões do {source.name}?\n\n"
            f"Eles vão do cofre do Windows do {source.name} para o do {name}, neste computador e neste usuário. "
            "Nada sai da máquina. Sem copiar, as conexões aparecem na vista Dados pedindo a senha de novo."
        )
    )
    if wants:
        _copied, missing = copy_secrets(keys, KeyringSecretStore(source.service), KeyringSecretStore())
        if missing:
            _tell(
                f"{len(missing)} senha(s) não puderam ser copiadas. As conexões que precisam delas aparecem "
                "no filtro Com problema da vista Dados."
            )
    remember(data_dir, source, data=True, secrets=wants, missing=missing)
    log.info("Dados trazidos de %s (senhas: %s, faltando: %d)", source.folder, wants, len(missing))


OPEN_WAIT_SECONDS = 90  # a janela recém-aberta pode levar uns segundos para a página ficar pronta


def _open_in_window(get_window: Any, path: str) -> None:
    """Abre o fluxo numa aba da janela e a traz para a frente (spec 057, RF-5713). Roda fora do pedido: com a janela
    recém-aberta, a página ainda carrega; tenta de novo até ela estar pronta, em vez de deixar o pedido expirar (o
    segundo processo abriria uma janela própria, noutra porta)."""
    call = f"typeof window.prodataOpenPath === 'function' ? (window.prodataOpenPath({json.dumps(path)}), true) : false"
    deadline = time.monotonic() + OPEN_WAIT_SECONDS
    window = None
    while time.monotonic() < deadline:
        window = get_window()
        try:
            if window is not None and window.evaluate_js(call):
                break
        except Exception as exc:
            log.debug("Janela ainda não pronta para abrir %s: %s", path, exc)
        time.sleep(0.5)
    else:
        log.warning("A janela não ficou pronta para abrir %s", path)
        return
    try:
        window.restore()
        window.on_top = True
        window.on_top = False
    except Exception as exc:
        log.info("Não foi possível trazer a janela para a frente: %s", exc)


def sort_drops(paths: list[str]) -> tuple[list[str], list[str]]:
    """Itens soltos na janela → (fluxos para abrir, pastas para cadastrar). O resto é dado, que o canvas recebe.
    Uma pasta nunca abre como fluxo, mesmo com o nome terminado na extensão do fluxo (spec 060, RF-6005)."""
    flows: list[str] = []
    folders: list[str] = []
    for path in paths:
        if not path:
            continue
        target = Path(path)
        if target.is_dir():
            folders.append(path)
        # um .json só abre como fluxo se for um (RF-5752); senão é dado, e o canvas cria o Input Data
        elif target.is_file() and (
            is_flow_file(target.name) or (is_flow_path(path) and looks_like_flow_json(target))
        ):
            flows.append(path)
    return flows, folders


def _watch_drops(window: Any) -> None:
    """Arrastar do Explorer para a janela: o arquivo de fluxo abre numa aba (RF-5716) e a pasta vai para o cadastro
    de pasta de arquivos (spec 060, RF-6001). Só o desktop sabe o caminho."""
    from webview.dom import DOMEventHandler

    def dropped(event: dict[str, Any]) -> None:
        paths = [
            item.get("pywebviewFullPath") or ""
            for item in (event.get("dataTransfer") or {}).get("files") or []
        ]
        flows, folders = sort_drops(paths)
        for path in flows:
            threading.Thread(target=_open_in_window, args=(lambda: window, path), daemon=True).start()
        if folders:
            try:
                window.evaluate_js(
                    f"window.prodataDropFolders && window.prodataDropFolders({json.dumps(folders)})"
                )
            except Exception as exc:
                log.info("Pasta solta não chegou à página: %s", exc)

    try:
        window.dom.document.events.drop += DOMEventHandler(dropped, prevent_default=False)
    except Exception as exc:
        log.info("Arrastar do Explorer indisponível: %s", exc)


def run(data_dir: Path) -> None:
    splash_text("Carregando o motor de dados…")
    import uvicorn
    import webview

    from prodata import __version__
    from prodata.config import Settings
    from prodata.main import create_app

    port = choose_port()
    url = f"http://127.0.0.1:{port}"
    settings = Settings(host="127.0.0.1", port=port, cors_origins=[url])
    app = create_app(settings)
    log.info("%s %s iniciando em %s (dados: %s)", APP_NAME, __version__, url, data_dir)

    # log_config=None: o padrão do uvicorn escreve no console, que não existe no executável.
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_config=None,
        access_log=False,
        # A WebView mantém conexões abertas: sem limite, fechar o app esperava ~6 s.
        timeout_graceful_shutdown=2,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="prodata-server", daemon=True)
    splash_text("Iniciando o servidor local…")
    thread.start()
    _wait_until_ready(url, thread)
    splash_text("Abrindo a janela…")

    webview.settings["ALLOW_DOWNLOADS"] = True  # exportações do Output Data
    api = DesktopApi()
    # Spec 057: o fluxo pedido pelo Windows (dois cliques) abre já na primeira tela; os seguintes chegam por pedido.
    first = flow_arg(sys.argv)
    start_url = f"{url}/?abrir={quote(first)}" if first else url
    app.state.association_notice = ensure_portable_association(marca(), data_dir)
    api._window = webview.create_window(
        _window_title(),
        start_url,
        width=1440,
        height=900,
        min_size=(1024, 680),
        text_select=True,
        js_api=api,
    )
    app.state.window_secret = write_instance(data_dir, port)
    app.state.open_path = lambda path: threading.Thread(  # o pedido responde na hora; a aba abre quando der
        target=_open_in_window, args=(lambda: api._window, path), daemon=True
    ).start()
    api._window.events.loaded += lambda: _watch_drops(api._window)
    api._window.events.closing += api._on_closing
    api._window.events.shown += close_splash
    api._window.events.loaded += close_splash
    # private_mode=False: mantém preferências do usuário (tema, painéis) entre sessões.
    webview.start(_splash_failsafe, private_mode=False, storage_path=str(data_dir / "webview"))

    log.info("Janela fechada; encerrando servidor")
    forget_instance(data_dir)
    server.should_exit = True
    thread.join(timeout=10)
    app.state.updates.run_installer()  # só quando a pessoa pediu Instalar e reabrir (spec 075)


if __name__ == "__main__":
    main()
