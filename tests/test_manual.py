"""Manual dentro do programa (spec 029, RF-2983..2989): gerado do guia, com links que apontam para algo que existe."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prodata.brand import marca
from prodata.nodes import REGISTRY

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "src" / "prodata" / "web" / "manual"
TARGETS_JS = (ROOT / "src" / "prodata" / "web" / "js" / "manual_targets.js").read_text(encoding="utf-8")
GUIDE = ROOT / "docs" / "guia" / "guia.html"


def _generator() -> Any:
    spec = importlib.util.spec_from_file_location("gerar_manual", ROOT / "docs" / "guia" / "gerar_manual.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def manual() -> dict[str, Any]:
    return json.loads((MANUAL / "manual.json").read_text(encoding="utf-8"))


def _html(manual: dict[str, Any]) -> str:
    """O que a marca ativa mostra: sem atualização pela internet, manual.js tira os trechos sobre ela (spec 075)."""
    html = "\n".join(c["html"] for c in manual["chapters"])
    cut = r"<!-- só com atualização -->.*?<!-- fim: só com atualização -->"
    return html if marca().update_repo else re.sub(cut, "", html, flags=re.S)


def test_manual_is_generated_from_the_guide() -> None:
    expected = _generator().render()
    assert (MANUAL / "manual.json").read_text(encoding="utf-8") == expected, (
        "Rode: uv run python docs/guia/gerar_manual.py"
    )


def test_every_chapter_has_a_title_and_text(manual: dict[str, Any]) -> None:
    # 34 numerados, em 7 partes (1.0.0: Datas, horas e durações; Microsoft Fabric; Caixa Python), e a abertura
    assert len(manual["chapters"]) == 35
    assert {c["part"] for c in manual["chapters"] if c["number"]} == {
        "Parte I · Começar",
        "Parte II · Trazer dados",
        "Parte III · Transformar",
        "Parte IV · Mostrar",
        "Parte V · Automatizar",
        "Parte VI · Trabalhar junto",
        "Parte VII · Referência",
    }
    for chapter in manual["chapters"]:
        assert chapter["title"] and chapter["html"] and chapter["sections"], chapter["id"]


def test_every_show_link_has_a_target(manual: dict[str, Any]) -> None:
    keys = set(re.findall(r"^  (\w+): \{ (?:view|sel|panel)", TARGETS_JS, re.M))
    used = set(re.findall(r'data-show="(\w+)"', _html(manual)))
    assert used, "o guia não tem nenhum Mostrar onde fica"
    assert used <= keys, used - keys


def test_every_tool_link_is_a_real_tool(manual: dict[str, Any]) -> None:
    used = set(re.findall(r'data-tool="([\w.]+)"', _html(manual)))
    assert len(used) > 10 and used <= set(REGISTRY), used - set(REGISTRY)


def test_context_chapters_exist(manual: dict[str, Any]) -> None:
    block = TARGETS_JS[TARGETS_JS.index("export const CONTEXT") :]
    titles = {c["title"] for c in manual["chapters"]}
    wanted = set(re.findall(r"'([A-ZÀ-Ú][^']+)'", block))
    assert wanted and wanted <= titles, wanted - titles


def test_every_image_exists(manual: dict[str, Any]) -> None:
    names = set(re.findall(r'data-img="([^"]+)"', _html(manual)))
    assert len(names) > 40
    assert not [n for n in names if not (MANUAL / "img" / n).is_file()]


def test_images_have_a_dark_version(manual: dict[str, Any]) -> None:
    names = set(re.findall(r'data-img="([^"]+)"', _html(manual)))
    missing = [n for n in names if not (MANUAL / "img-escuro" / n).is_file()]
    assert not missing, missing


def test_interactive_parts_stay_out_of_the_pdf() -> None:
    guide = GUIDE.read_text(encoding="utf-8")
    assert ".manual-only { display: none; }" in guide
    assert not re.search(r"<button(?![^>]*manual-only)", guide), "todo botão do guia é só do Manual"


def test_examples_exist_and_run(manual: dict[str, Any], client: TestClient) -> None:
    used = set(re.findall(r'data-try="(\w+)"', _html(manual)))
    assert used == {p.stem for p in (MANUAL / "exemplos").glob("*.json")}
    for name in sorted(used):
        flow = json.loads((MANUAL / "exemplos" / f"{name}.json").read_text(encoding="utf-8"))
        report = client.post("/api/execute", json={"workflow": flow})
        assert report.status_code == 200, (name, report.text[:300])
        bad = {  # "cached": a mesma fonte do exemplo anterior, lida uma vez só (spec 054, RF-5411)
            k: v.get("error")
            for k, v in report.json()["node_results"].items()
            if v["status"] not in ("executed", "cached")
        }
        assert not bad, (name, bad)


def test_a_parte_da_atualizacao_so_vale_na_marca_que_se_atualiza(
    manual: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 075: o guia (PDF) da marca sem repositório não fala da atualização; o Manual sabe o que tirar na tela."""
    from prodata import brand

    spec = importlib.util.spec_from_file_location("marca_guia", ROOT / "docs" / "guia" / "marca_guia.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    guide = GUIDE.read_text(encoding="utf-8")
    assert guide.count("<!-- só com atualização -->") == guide.count("<!-- fim: só com atualização -->") == 2
    current = marca()
    repo = brand.Updates(repositorio="dono/programa")
    monkeypatch.setattr(brand, "marca", lambda: current.model_copy(update={"atualizacao": repo}))
    assert "Buscar atualização" in module.render(guide) and "atualizar.png" in module.render(guide)
    monkeypatch.setattr(brand, "marca", lambda: current.model_copy(update={"atualizacao": None}))
    without = module.render(guide)
    assert "Buscar atualização" not in without and "atualizar.png" not in without and "GitHub" not in without
    assert without.count("<div") == without.count("</div>") and "Segurança e privacidade" in without

    only = [s["title"] for c in manual["chapters"] for s in c["sections"] if s.get("so") == "atualiza"]
    assert only == ["Atualizar o programa"]
    rest = " ".join(s["text"] for c in manual["chapters"] for s in c["sections"] if "so" not in s)
    assert "Buscar atualização" not in rest and "Dados públicos sob controle" in rest


def test_o_pacote_de_outra_marca_troca_todos_os_prints(tmp_path: Path) -> None:
    """Um print que só a marca padrão tem não pode ir no pacote de outra marca."""
    spec = importlib.util.spec_from_file_location("build_pacote", ROOT / "packaging" / "build.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for theme in ("img", "img-escuro"):
        (tmp_path / "prontos" / theme).mkdir(parents=True)
        (tmp_path / "prontos" / theme / "flow.png").write_bytes(b"nova")
        (tmp_path / "pacote" / theme).mkdir(parents=True)
        (tmp_path / "pacote" / theme / "atualizar.png").write_bytes(b"da outra marca")
    module.replace_prints(tmp_path / "prontos", tmp_path / "pacote")
    assert sorted(p.name for p in (tmp_path / "pacote").rglob("*.png")) == ["flow.png", "flow.png"]


def test_guide_cover_shows_the_current_version() -> None:
    from prodata import __version__

    guide = (Path(__file__).resolve().parents[1] / "docs/guia/guia.html").read_text(encoding="utf-8")
    assert f"Versão {__version__} ·" in guide


def test_prints_are_all_from_the_current_version() -> None:
    """Spec 046: os prints do Manual e do guia saem todos da mesma geração completa, desta versão. Subir a versão sem
    refazer os prints quebra aqui, antes de o guia misturar telas de versões diferentes."""
    from prodata import __version__
    from prodata.brand import DEFAULT

    manifest = Path(__file__).resolve().parents[1] / "src/prodata/web/manual/prints.json"
    info = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    hint = "Rode: uv run --with playwright --with pillow python docs/guia/imagens/gerar_imagens.py (sem IMAGENS_SO)"
    assert info.get("versao") == __version__ and info.get("marca") == DEFAULT, f"{info} · {hint}"
