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


def _flow(tmp_path: Path, name: str = "Vendas.desata") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(FLOW), encoding="utf-8")
    return path


def test_flow_arg_takes_the_first_existing_flow(tmp_path: Path) -> None:
    flow = _flow(tmp_path)
    other = tmp_path / "planilha.xlsx"
    other.write_bytes(b"x")
    assert flow_arg(["prog.exe", str(other), str(flow)]) == str(flow.resolve())
    assert flow_arg(["prog.exe", "Vendas.desata"]) is None  # relativo: não
    assert flow_arg(["prog.exe", str(tmp_path / "nao_existe.desata")]) is None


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


class _Window:
    """Janela falsa: a página fica pronta depois de `ready_after` tentativas (a primeira falha, como no WebView2)."""

    def __init__(self, ready_after: int) -> None:
        self.calls: list[str] = []
        self.ready_after = ready_after
        self.restored = False

    def evaluate_js(self, code: str) -> bool:
        self.calls.append(code)
        if len(self.calls) == 1:
            raise RuntimeError("página carregando")
        return len(self.calls) > self.ready_after

    def restore(self) -> None:
        self.restored = True


def test_open_in_window_waits_for_the_new_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """A janela recém-aberta ainda não existe nem tem a página: tenta de novo até abrir, sem expirar o pedido."""
    from prodata import desktop

    monkeypatch.setattr(desktop.time, "sleep", lambda _s: None)
    win = _Window(ready_after=3)
    answers = iter([None, None])
    desktop._open_in_window(lambda: next(answers, win), r"C:\f\Vendas.desata")
    assert len(win.calls) == 4
    assert json.dumps(r"C:\f\Vendas.desata") in win.calls[-1]
    assert win.restored


def test_open_in_window_gives_up_at_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    from prodata import desktop

    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(desktop.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(desktop.time, "sleep", lambda _s: None)
    win = _Window(ready_after=10_000)
    desktop._open_in_window(lambda: win, "x.desata")
    assert 0 < len(win.calls) <= desktop.OPEN_WAIT_SECONDS // 10
    assert not win.restored


def test_dropped_folder_goes_to_the_page_and_never_opens_as_flow(tmp_path: Path) -> None:
    """Spec 060 (RF-6001, RF-6005): pasta solta vai para o cadastro de pasta, mesmo com o nome do fluxo."""
    from prodata.brand import marca
    from prodata.desktop import sort_drops

    ext = marca().flow_ext
    tricky = tmp_path / f"parece{ext}"
    tricky.mkdir()
    plain = tmp_path / "Fechamento"
    plain.mkdir()
    flow = tmp_path / f"fluxo{ext}"
    flow.write_text(json.dumps({"id": "a", "name": "A", "nodes": [], "edges": []}), encoding="utf-8")
    data = tmp_path / "dados.csv"
    data.write_text("a\n1\n", encoding="utf-8")
    flows, folders = sort_drops([str(tricky), str(plain), str(flow), str(data), "", str(tmp_path / "sumiu")])
    assert flows == [str(flow)]
    assert folders == [str(tricky), str(plain)]
