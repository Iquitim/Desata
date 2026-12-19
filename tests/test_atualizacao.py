"""Spec 075 (RF-7521 a RF-7529): a atualização pela release do GitHub, só na marca que declara o repositório."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from prodata import brand
from prodata.errors import InvalidInputError
from prodata.services import updates

WEB = Path(__file__).resolve().parents[1] / "src" / "prodata" / "web"
ROOT = WEB.parents[2]
SETUP = b"MZ instalador de teste" * 1000
SHA = hashlib.sha256(SETUP).hexdigest()
ASSETS = "https://release-assets.githubusercontent.com/arquivo"


def release(version: str, *, digest: str | None = f"sha256:{SHA}", **extra: Any) -> dict[str, Any]:
    setup = {"name": f"Desata-{version}-setup.exe", "size": len(SETUP), "digest": digest}
    portable = {"name": f"Desata-{version}-portable.zip", "size": 99}
    return {"tag_name": f"v{version}", "draft": False, "prerelease": False, "published_at": "2027-01-02T10:00:00Z",
            "body": f"### Novo\n- coisa da {version}", "assets": [setup, portable], **extra}  # fmt: skip


Server = Callable[..., list[httpx.Request]]


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Server:
    """Um GitHub de mentira; devolve os pedidos que chegaram."""

    def install(
        releases: Any, *, status: int = 200, target: str = ASSETS, content: bytes = SETUP
    ) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if request.url.host == "api.github.com":
                return httpx.Response(status, json=releases)
            if request.url.host == "github.com":
                return httpx.Response(302, headers={"location": target})
            return httpx.Response(200, content=content)

        monkeypatch.setattr(updates, "_transport", httpx.MockTransport(answer))
        return seen

    monkeypatch.setattr(updates, "marca", lambda: brand.load("desata"))
    monkeypatch.setattr(updates, "__version__", "1.0.1")
    monkeypatch.setattr(updates, "install_kind", lambda: "instalado")
    return install


@pytest.fixture
def manager(tmp_path: Path) -> updates.UpdateManager:
    return updates.UpdateManager(tmp_path / "atualizacao")


def wait(manager: updates.UpdateManager) -> dict[str, Any]:
    assert manager._thread is not None
    manager._thread.join(timeout=20)
    return manager.status()


# ------------------------------------------------------------------ consulta


def test_versao_nova_com_as_mudancas_de_todas_as_que_faltam(
    github: Server, manager: updates.UpdateManager
) -> None:
    seen = github([
        release("1.0.1"), release("1.0.3"), release("1.0.10"), release("1.0.0"),
        release("2.0.0", draft=True), release("3.0.0", prerelease=True), release("9.9.9", tag_name="nightly"),
    ])  # fmt: skip
    info = manager.check()
    assert info["nova"] == "1.0.10" and info["pode_instalar"] is True  # por número, e não por texto
    assert [v["versao"] for v in info["versoes"]] == ["1.0.10", "1.0.3"]
    assert "coisa da 1.0.3" in info["versoes"][1]["notas"]
    assert len(seen) == 1 and seen[0].method == "GET"
    assert seen[0].headers["user-agent"] == "Desata/1.0.1" and "authorization" not in seen[0].headers


def test_em_dia_mostra_as_mudancas_da_instalada(github: Server, manager: updates.UpdateManager) -> None:
    github([release("1.0.1"), release("1.0.0")])
    info = manager.check()
    assert info["nova"] is None and info["pode_instalar"] is False
    assert [v["versao"] for v in info["versoes"]] == ["1.0.1"]
    with pytest.raises(InvalidInputError, match="Busque a atualização"):
        manager.start()


@pytest.mark.parametrize("digest", [None, "", "md5:abc", "sha256:curto"])
def test_sem_sha256_publicado_nao_instala(
    github: Server, manager: updates.UpdateManager, digest: str | None
) -> None:
    github([release("1.0.2", digest=digest)])
    info = manager.check()
    assert info["nova"] == "1.0.2" and info["pode_instalar"] is False
    with pytest.raises(InvalidInputError):
        manager.start()


def test_portatil_so_mostra_e_aponta_a_pagina(
    github: Server, manager: updates.UpdateManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(updates, "install_kind", lambda: "portatil")
    github([release("1.0.2")])
    info = manager.check()
    assert info["pode_instalar"] is False
    assert info["pagina"] == "https://github.com/Iquitim/Desata/releases/tag/v1.0.2"
    with pytest.raises(InvalidInputError, match="Só o programa instalado"):
        manager.start()


@pytest.mark.parametrize(
    ("status", "text"), [(403, "pedidos demais"), (429, "pedidos demais"), (500, "erro 500")]
)
def test_erro_do_github_em_palavras(
    github: Server, manager: updates.UpdateManager, status: int, text: str
) -> None:
    github({}, status=status)
    with pytest.raises(InvalidInputError, match=text):
        manager.check()


def test_sem_internet(manager: updates.UpdateManager, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updates, "marca", lambda: brand.load("desata"))
    with pytest.raises(InvalidInputError, match="Confira a internet"):  # o conftest recusa toda conexão
        manager.check()


# ------------------------------------------------------------------ download e instalação


def test_baixa_confere_e_so_instala_a_pedido(
    github: Server, manager: updates.UpdateManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Any] = []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda args, **kw: started.append((args, kw)))
    seen = github([release("1.0.2")])
    manager.check()
    with pytest.raises(InvalidInputError, match="Baixe"):
        manager.request_install(True)
    manager.start()
    assert wait(manager)["etapa"] == "pronto"
    assert (
        str(seen[1].url)
        == "https://github.com/Iquitim/Desata/releases/download/v1.0.2/Desata-1.0.2-setup.exe"
    )
    assert manager.run_installer() is False and not started  # fechar o programa sem pedir não instala
    manager.request_install(True)
    manager.request_install(False)
    assert manager.run_installer() is False and not started  # cancelou ao fechar
    manager.request_install(True)
    assert manager.run_installer() is True
    args, options = started[0]
    assert Path(args[0]).read_bytes() == SETUP and "/REABRIR=1" in args and "/SILENT" in args
    assert options["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1" and not options.get("shell")


def test_arquivo_trocado_depois_de_conferido_nao_executa(
    github: Server, manager: updates.UpdateManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(updates.subprocess, "Popen", lambda *_a, **_k: pytest.fail("executou"))
    github([release("1.0.2")])
    manager.check()
    manager.start()
    wait(manager)
    manager.request_install(True)
    (manager.folder / "Desata-1.0.2-setup.exe").write_bytes(b"outro")
    assert manager.run_installer() is False


@pytest.mark.parametrize("content", [SETUP[:-1] + b"X", SETUP[:-5], SETUP + b"a mais"])
def test_arquivo_que_nao_confere_e_apagado(
    github: Server, manager: updates.UpdateManager, content: bytes
) -> None:
    github([release("1.0.2")], content=content)
    manager.check()
    manager.start()
    state = wait(manager)
    assert state["etapa"] == "erro" and "não confere" in state["erro"]
    assert list(manager.folder.iterdir()) == []


@pytest.mark.parametrize(
    "target",
    [
        "https://exemplo.com/setup.exe",
        "http://release-assets.githubusercontent.com/x",
        "https://github.com.exemplo.com/x",
        "https://u:s@github.com/x",
    ],
)
def test_redirecionamento_para_fora_e_recusado(
    github: Server, manager: updates.UpdateManager, target: str
) -> None:
    seen = github([release("1.0.2")], target=target)
    manager.check()
    manager.start()
    state = wait(manager)
    assert state["etapa"] == "erro" and "fora da lista" in state["erro"]
    assert len(seen) == 2  # a consulta e o github.com; o endereço estranho nem foi acessado


def test_cancelar_apaga_o_que_baixou(
    github: Server, manager: updates.UpdateManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    github([release("1.0.2")])
    info = manager.check()
    assert info["nova"]
    setup = manager._setup
    assert setup is not None
    manager._cancel.set()
    manager._stage = "baixando"
    manager._download(setup, manager._cancel)
    assert manager.status()["etapa"] == "cancelado" and list(manager.folder.iterdir()) == []


# ------------------------------------------------------------------ só na marca com repositório


def test_marca_sem_repositorio_nao_tem_atualizacao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA-6: o servidor recusa tudo e a página não recebe o sinal do botão."""
    outra = brand.load("desata").model_copy(update={"atualizacao": None})
    assert brand.load("desata").public()["atualiza"] == "sim" and outra.public()["atualiza"] == ""
    monkeypatch.setattr(updates, "marca", lambda: outra)
    for method, path, body in [
        ("POST", "buscar", None), ("GET", "download", None), ("POST", "download", None),
        ("DELETE", "download", None), ("POST", "instalar", {"instalar": True}),
    ]:  # fmt: skip
        assert client.request(method, f"/api/atualizacao/{path}", json=body).status_code == 404


def test_so_a_desata_declara_o_repositorio() -> None:
    declared = [p.parent.name for p in brand.MARCAS_DIR.glob("*/marca.toml") if "[atualizacao]" in p.read_text("utf-8")]  # fmt: skip
    assert declared == ["desata"]


def test_rota_responde_com_a_versao_nova(client: TestClient, github: Server) -> None:
    github([release("1.0.2")])
    assert client.post("/api/atualizacao/buscar").json()["nova"] == "1.0.2"
    assert client.get("/api/atualizacao/buscar").status_code == 405  # só a pedido: ler a página não consulta


def test_o_instalador_reabre_so_quando_o_programa_pede() -> None:
    iss = (ROOT / "packaging/installer.iss").read_text("utf-8")
    assert "Check: ReopenAfterUpdate" in iss and "{param:REABRIR|0}" in iss and "WizardSilent" in iss
    # No [Code] (Pascal), ";" não é comentário: um comentário do Inno ali quebra a build do instalador.
    code = iss.split("[Code]", 1)[1]
    assert not [line for line in code.splitlines() if line.startswith((";", "["))]


# ------------------------------------------------------------------ as notas em cartões

_NODE = """
globalThis.document = { documentElement: { dataset: {} }, createElement: () => ({}), addEventListener() {} };
globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {} };
const m = await import(process.argv[2]);
console.log(JSON.stringify(m.parseNotes(process.argv[3])));
"""


def test_notas_viram_assuntos(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("sem Node neste computador")
    script = tmp_path / "notas.mjs"
    script.write_text(_NODE, encoding="utf-8")
    notes = (
        "## Desata 1.0.2\n\n**Resumo** da versão.\n\n### Banco\n- **Um**: texto\n  continua aqui\n- dois\n  - dentro\n"
        "### Arquivos\n- `Desata-1.0.2-setup.exe`\n\n🤖 Generated with [Claude Code](https://claude.com)\n"
        "### Guia\nTexto <img src=x onerror=alert(1)>\n"
    )
    module = (WEB / "js/update_notes.js").as_uri()
    run = subprocess.run([node, str(script), module, notes], capture_output=True, text=True, encoding="utf-8", timeout=60)  # fmt: skip
    assert run.returncode == 0, run.stderr[-1500:]
    out = json.loads(run.stdout)
    assert out["lead"] == ["**Resumo** da versão."]
    assert [s["title"] for s in out["sections"]] == ["Banco", "Guia"]  # sem Arquivos nem a assinatura
    assert [i["text"] for i in out["sections"][0]["items"]] == [
        "**Um**: texto continua aqui",
        "dois",
        "dentro",
    ]
    assert out["sections"][0]["items"][2]["sub"] is True
    assert out["sections"][1]["text"] == ["Texto <img src=x onerror=alert(1)>"]


def test_notas_nunca_entram_como_html() -> None:
    for name in ("update.js", "update_notes.js"):
        code = (WEB / "js" / name).read_text("utf-8")
        assert "innerHTML" not in code and "insertAdjacentHTML" not in code
