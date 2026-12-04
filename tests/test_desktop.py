"""Spec 010 (RF-1001): os diálogos nativos do desktop precisam de filtros que o pywebview aceite."""

import base64
from pathlib import Path

import pytest

from prodata import desktop

webview_util = pytest.importorskip("webview.util")


def test_file_filters_are_valid_for_pywebview() -> None:
    save = f"Fluxo do {desktop._FILTER_NAME} (*{desktop.marca().flow_ext})"  # extensão da marca (spec 057)
    for file_filter in (desktop._workflow_filter(), save, "Todos os arquivos (*.*)"):
        webview_util.parse_file_type(file_filter)  # lança ValueError se inválido


def test_closing_is_blocked_only_with_unsaved_changes() -> None:
    api = desktop.DesktopApi()
    assert api._on_closing() is True
    api.set_dirty(True)
    api._force_close = True
    assert api._on_closing() is True


def test_png_filter_and_names() -> None:
    webview_util.parse_file_type(desktop._PNG_FILTER)
    webview_util.parse_file_type(desktop._DATA_FILTER)
    assert desktop.png_name("Vendas 2026 - 29/10") == "10.png"  # barra separa pasta: fica só o nome
    assert desktop.png_name('Vendas: "jan"?') == "Vendas jan.png"
    assert desktop.png_name("relatorio.PNG") == "relatorio.png"
    assert desktop.png_name("...") == "dashboard.png"


def test_write_png_only_valid_images(tmp_path: Path) -> None:
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()
    path = desktop.write_png(str(tmp_path / "painel.txt"), f"data:image/png;base64,{png}")
    assert path.name == "painel.txt.png" and path.read_bytes().startswith(b"\x89PNG")
    with pytest.raises(ValueError, match="inválida"):
        desktop.write_png(str(tmp_path / "x.png"), base64.b64encode(b"<html>").decode())
    with pytest.raises(ValueError, match="não existe"):
        desktop.write_png(str(tmp_path / "nada" / "x.png"), png)
    with pytest.raises(ValueError, match="pasta e o nome"):
        desktop.write_png("x.png", png)


def test_port_is_stable_with_fallback() -> None:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        busy = probe.getsockname()[1]
        probe.listen()
        # Porta ocupada: usa outra. Porta livre: usa sempre a mesma.
        assert desktop.choose_port(busy) != busy
    free = desktop._free_port()
    assert desktop.choose_port(free) == free


def test_generated_name_is_always_sql_or_zip() -> None:
    assert desktop.generated_name("fluxo.sql") == "fluxo.sql"
    assert desktop.generated_name("fluxo.ZIP") == "fluxo.zip"
    assert desktop.generated_name("Tempo parado.GIF") == "Tempo parado.gif"
    assert ".gif" in desktop._GENERATED_FILTERS
    assert desktop.generated_name("../../etc/passwd") == "passwd.sql"
    assert desktop.generated_name('a<b>:"c.exe') == "a b c.exe.sql"
    assert desktop.generated_name("...") == "fluxo.sql"


def test_write_generated_keeps_the_expected_extension(tmp_path: Path) -> None:
    data = "data:application/sql;base64," + base64.b64encode(b"SELECT 1;").decode()
    saved = desktop.write_generated(str(tmp_path / "outro.exe"), "fluxo.sql", data)
    assert saved == tmp_path / "outro.exe.sql" and saved.read_bytes() == b"SELECT 1;"
    with pytest.raises(ValueError, match="pasta"):
        desktop.write_generated("relativo.sql", "fluxo.sql", data)
    with pytest.raises(ValueError, match="não existe"):
        desktop.write_generated(str(tmp_path / "nao" / "existe.sql"), "fluxo.sql", data)


def test_open_link_only_opens_web_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: opened.append(url) or True)
    api = desktop.DesktopApi()
    assert api.open_link("https://exemplo.com/docs") is True
    assert api.open_link("file:///c:/windows/system32/calc.exe") is False
    assert api.open_link("javascript:alert(1)") is False
    assert opened == ["https://exemplo.com/docs"]


def test_save_dialog_offers_brand_and_json() -> None:
    """RF-5751: nome sem extensão (o Windows põe a do tipo escolhido); fluxo .json abre com o tipo JSON."""
    ext = desktop.marca().flow_ext
    name, types = desktop._save_types(f"Vendas{ext}")
    assert name == "Vendas" and types[0].endswith(f"(*{ext})") and types[1] == "JSON (*.json)"
    name, types = desktop._save_types("Vendas.json")
    assert name == "Vendas" and types[0] == "JSON (*.json)"
    name, types = desktop._save_types("Antigo.prodata.json")
    assert name == "Antigo" and types[0].endswith(f"(*{ext})")
    assert desktop._save_types("")[0] == "fluxo"
    for file_filter in types:
        webview_util.parse_file_type(file_filter)
    assert "*.json)" in desktop._workflow_filter()
