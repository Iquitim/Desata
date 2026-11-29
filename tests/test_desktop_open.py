"""Uma janela só e o arquivo do fluxo no Windows (spec 057, RF-5712..5720)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata import brand, desktop_assoc
from prodata.brand import FileType
from prodata.desktop_assoc import Handler, should_register
from prodata.desktop_open import FILE, HEADER, flow_arg, forget_instance, hand_off, write_instance

FLOW = {"id": "vendas", "name": "Vendas", "nodes": [], "edges": []}


def _flow(tmp_path: Path, name: str = "Vendas.prodata") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(FLOW), encoding="utf-8")
    return path


def test_flow_arg_takes_the_first_existing_flow(tmp_path: Path) -> None:
    flow = _flow(tmp_path)
    other = tmp_path / "planilha.xlsx"
    other.write_bytes(b"x")
    assert flow_arg(["prog.exe", str(other), str(flow)]) == str(flow.resolve())
    assert flow_arg(["prog.exe", "Vendas.prodata"]) is None  # relativo: não
    assert flow_arg(["prog.exe", str(tmp_path / "nao_existe.prodata")]) is None


def test_instance_file_is_written_and_forgotten_by_its_owner(tmp_path: Path) -> None:
    token = write_instance(tmp_path, 47615)
    info = json.loads((tmp_path / FILE).read_text(encoding="utf-8"))
    assert info == {"port": 47615, "pid": os.getpid(), "segredo": token} and len(token) >= 40
    forget_instance(tmp_path)
    assert not (tmp_path / FILE).exists()
    (tmp_path / FILE).write_text(json.dumps({"port": 1, "pid": -1, "segredo": "x"}), encoding="utf-8")
    forget_instance(tmp_path)  # de outra janela: fica
    assert (tmp_path / FILE).exists()


def test_hand_off_without_window_returns_false(tmp_path: Path) -> None:
    assert hand_off(tmp_path, str(_flow(tmp_path))) is False  # sem janela.json
    (tmp_path / FILE).write_text(json.dumps({"port": 9, "pid": 1, "segredo": "x"}), encoding="utf-8")
    assert hand_off(tmp_path, str(_flow(tmp_path)), timeout=0.5) is False  # ninguém responde


def test_open_route_needs_the_secret(client: TestClient, tmp_path: Path) -> None:
    """RF-5714: sem o segredo, nada abre; com ele, a janela recebe o caminho."""
    opened: list[str] = []
    app = client.app
    app.state.window_secret = "segredo-da-janela"  # type: ignore[attr-defined]
    app.state.open_path = opened.append  # type: ignore[attr-defined]
    flow = _flow(tmp_path)
    assert client.post("/api/desktop/abrir", json={"path": str(flow)}).status_code == 404
    assert (
        client.post("/api/desktop/abrir", json={"path": str(flow)}, headers={HEADER: "errado"}).status_code
        == 404
    )
    ok = client.post("/api/desktop/abrir", json={"path": str(flow)}, headers={HEADER: "segredo-da-janela"})
    assert ok.status_code == 200 and opened == [str(flow.resolve())]
    bad = tmp_path / "x.txt"
    bad.write_text("{}", encoding="utf-8")
    assert (
        client.post(
            "/api/desktop/abrir", json={"path": str(bad)}, headers={HEADER: "segredo-da-janela"}
        ).status_code
        == 400
    )


def test_association_route_outside_the_executable(client: TestClient) -> None:
    got = client.get("/api/desktop/associacao").json()
    assert got["portable"] is False and got["ext"] == brand.marca().flow_ext
    assert client.delete("/api/desktop/associacao").status_code == 400


def test_portable_is_detected_by_the_missing_uninstaller(tmp_path: Path) -> None:
    assert desktop_assoc.is_portable(tmp_path)
    (tmp_path / "unins000.exe").write_bytes(b"")
    assert not desktop_assoc.is_portable(tmp_path)


@pytest.mark.parametrize(
    ("command", "exe"),
    [
        ('"C:\\Apps\\PRO.DATA\\PRO.DATA.exe" "%1"', "C:\\Apps\\PRO.DATA\\PRO.DATA.exe"),
        ("C:\\x.exe %1", "C:\\x.exe"),
        ("", None),
    ],
)
def test_exe_from_command(command: str, exe: str | None) -> None:
    got = desktop_assoc._exe_from_command(command)
    assert (str(got) if got else None) == exe


def test_who_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RF-5719: ninguém ou sumiu → registra; esta cópia → não; outra portátil → registra; instalada → não."""
    me = tmp_path / "eu" / "PRO.DATA.exe"
    me.parent.mkdir()
    me.write_bytes(b"")
    installed = tmp_path / "instalada" / "PRO.DATA.exe"
    installed.parent.mkdir()
    installed.write_bytes(b"")
    (installed.parent / "unins000.exe").write_bytes(b"")
    other = tmp_path / "outra" / "PRO.DATA.exe"
    other.parent.mkdir()
    other.write_bytes(b"")
    b = brand.marca()
    for handler, expected in [
        (Handler(None, False), True),
        (Handler(tmp_path / "sumiu.exe", False), True),
        (Handler(me, True), False),
        (Handler(other, True), True),
        (Handler(installed, True), False),
    ]:
        monkeypatch.setattr(desktop_assoc, "current_handler", lambda _b, h=handler: h)
        assert should_register(b, me) is expected, handler


@pytest.mark.skipif(sys.platform != "win32", reason="registro do Windows")
def test_register_and_unregister_in_the_user_registry(tmp_path: Path) -> None:
    """Grava e apaga de verdade, com uma marca de teste que não colide com nada do usuário."""
    test_brand = brand.load("neutra").model_copy(
        update={
            "nome_curto": "ConferenciaSpec057",
            "arquivo": FileType(extensao="conf057x", descricao="Teste"),
        }
    )
    exe = tmp_path / "Conferencia.exe"
    exe.write_bytes(b"")
    try:
        desktop_assoc.register(test_brand, exe, tmp_path / "arquivo.ico")
        handler = desktop_assoc.current_handler(test_brand)
        assert handler.exe == exe and handler.exists
        assert desktop_assoc.registered_here(test_brand, exe)
    finally:
        desktop_assoc.unregister(test_brand)
    assert desktop_assoc.current_handler(test_brand).exe is None
