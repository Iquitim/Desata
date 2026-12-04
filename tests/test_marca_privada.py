"""Spec 059: marcas fora do pacote (PRODATA_MARCAS) e a publicação temporária (packaging/marca_privada.py)."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from prodata import brand
from prodata.brand import BrandError

ROOT = Path(__file__).resolve().parents[1]


def external(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, brand_id: str = "fora") -> Path:
    """Uma marca fora do pacote: cópia da neutra com outro id, nome curto e extensão, numa pasta à parte."""
    folder = tmp_path / "marcas_fora"
    target = folder / brand_id
    shutil.copytree(brand.MARCAS_DIR / "neutra", target)
    toml = target / "marca.toml"
    text = toml.read_text(encoding="utf-8").replace('nome_curto = "Neutro"', 'nome_curto = "Fora"')
    toml.write_text(text.replace('extensao = "fluxo"', 'extensao = "fora"'), encoding="utf-8")
    monkeypatch.setenv(brand.EXTRA_ENV, str(folder))
    return folder


def test_external_brand_is_found_and_reads_its_own_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = external(tmp_path, monkeypatch)
    assert "fora" in brand.available() and {"desata", "neutra"} <= set(brand.available())
    b = brand.load("fora")
    assert b.dir == (folder / "fora").resolve() and brand.is_external(b)
    assert (b.nome_curto, b.flow_ext) == ("Fora", ".fora")
    brand.check(b)  # logos e ícones achados na pasta de fora (levanta BrandError se faltar algum)
    assert not brand.is_external(brand.load("desata"))


def test_without_the_folder_the_brand_is_not_found_and_the_message_helps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    external(tmp_path, monkeypatch)
    monkeypatch.delenv(brand.EXTRA_ENV)
    with pytest.raises(BrandError, match=r"não encontrada.*PRODATA_MARCAS.*--marcas"):
        brand.load("fora")


def test_package_brand_wins_over_an_external_one_with_the_same_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    folder = external(tmp_path, monkeypatch, brand_id="neutra")
    b = brand.load("neutra")
    assert b.dir == brand.MARCAS_DIR / "neutra" and b.nome_curto == "Neutro"
    assert "neutra" in caplog.text and "mais de uma pasta" in caplog.text and folder.name in caplog.text


@pytest.mark.parametrize("bad", ["../desata", "Desata", "", "a/b", "..\\x"])
def test_brand_id_never_walks_out_of_the_folders(bad: str) -> None:
    with pytest.raises(BrandError):
        brand.load(bad)


def test_missing_extra_folder_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(brand.EXTRA_ENV, f"{tmp_path / 'nao_existe'};  ;")
    assert brand.brand_dirs() == [brand.MARCAS_DIR]


# ------------------------------------------------------------------ publicação temporária


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("marca_privada", ROOT / "packaging" / "marca_privada.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "marca_privada", module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "DIST", tmp_path / "dist")
    monkeypatch.setattr(module, "GUIDES", tmp_path / "guia")
    return module


class FakeGh:
    def __init__(self, releases: dict[str, list[str]]) -> None:
        self.releases = releases
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        import json

        self.calls.append(args)
        if args[:2] == ("release", "list"):
            return json.dumps([{"tagName": t} for t in self.releases])
        if args[:2] == ("release", "view"):
            return json.dumps({"assets": [{"name": n} for n in self.releases[args[2]]]})
        if args[:2] == ("release", "delete-asset"):
            self.releases[args[2]].remove(args[3])
        if args[:2] == ("release", "upload"):
            self.releases[args[2]] += [Path(a).name for a in args[3:] if not a.startswith("--")]
        return ""


def test_attach_checks_the_files_and_the_version_then_uploads(
    tool: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    external(tmp_path, monkeypatch)
    ver = tool.version()
    fake = FakeGh({f"v{ver}": ["Desata-Guia-do-Produto.pdf", "contexto-ia.md"]})
    monkeypatch.setattr(tool, "gh", fake)
    with pytest.raises(SystemExit, match="Faltam arquivos"):
        tool.main(["anexar", "--marca", "fora"])
    (tmp_path / "dist").mkdir()
    (tmp_path / "guia").mkdir()
    for f in tool.files_of(brand.load("fora"), ver):
        f.write_bytes(b"x")
    with pytest.raises(SystemExit, match="não é a da versão"):
        tool.main(["anexar", "--marca", "fora", "--tag", "v0.0.1"])
    tool.main(["anexar", "--marca", "fora", "--sim"])
    assert not any(c[:2] == ("release", "upload") for c in fake.calls)  # --sim não envia
    tool.main(["anexar", "--marca", "fora"])
    assert {f"Fora-{ver}-setup.exe", f"Fora-{ver}-portable.zip", "Fora-Guia-do-Produto.pdf"} <= set(
        fake.releases[f"v{ver}"]
    )


def test_attach_refuses_a_package_brand(tool: Any) -> None:
    with pytest.raises(SystemExit, match="é do pacote público"):
        tool.main(["anexar", "--marca", "desata", "--sim"])


def test_detach_removes_only_the_brand_files_from_every_release(
    tool: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    external(tmp_path, monkeypatch)
    fake = FakeGh({
        "v2.0.0": ["Desata-2.0.0-setup.exe", "Fora-2.0.0-setup.exe", "Fora-Guia-do-Produto.pdf", "contexto-ia.md"],
        "v1.0.0": ["Fora-1.0.0-portable.zip", "Neutro-1.0.0-setup.exe"],
        "v0.9.0": ["Desata-0.9.0-setup.exe"],
    })  # fmt: skip
    monkeypatch.setattr(tool, "gh", fake)
    tool.main(["listar"])
    listed = capsys.readouterr().out
    assert "Fora-2.0.0-setup.exe" in listed and "Fora-1.0.0-portable.zip" in listed
    assert "Desata-" not in listed and "Neutro-" not in listed and "contexto-ia" not in listed
    tool.main(["retirar", "--marca", "fora", "--sim"])
    assert all(c[1] != "delete-asset" for c in fake.calls)
    tool.main(["retirar", "--marca", "fora"])
    assert fake.releases == {
        "v2.0.0": ["Desata-2.0.0-setup.exe", "contexto-ia.md"],
        "v1.0.0": ["Neutro-1.0.0-setup.exe"],
        "v0.9.0": ["Desata-0.9.0-setup.exe"],
    }
    tool.main(["listar"])
    assert "Nenhuma release" in capsys.readouterr().out
