"""Arquivo do fluxo com a extensão da marca (spec 057, RF-5701..5704)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata import brand
from prodata.brand import LEGACY_FLOW_EXT, FileType, flow_ext_of, flow_extensions, marca
from prodata.domain.workflow import Workflow
from prodata.services.workflows import is_flow_file, load_from_file, save_to_file

FLOW = {"id": "vendas", "name": "Vendas", "nodes": [], "edges": []}


def test_each_brand_has_its_extension() -> None:
    """RF-5702: Desata .desata, PRO.DATA .prodata, neutra .fluxo."""
    got = {b: brand.load(b).flow_ext for b in ("desata", "protege", "neutra")}
    assert got == {"desata": ".desata", "protege": ".prodata", "neutra": ".fluxo"}
    assert brand.load("protege").flow_description == "Fluxo do PRO.DATA"


@pytest.mark.parametrize("bad", ["json", "csv", "xlsx", "ab", "1abc", "Prodata", "a" * 13, "pro.data"])
def test_invalid_or_reserved_extension_is_refused(bad: str) -> None:
    with pytest.raises(ValueError):
        FileType(extensao=bad)


def test_brand_without_file_section_uses_short_name() -> None:
    b = brand.load("neutra").model_copy(update={"arquivo": None})
    assert b.flow_ext == ".neutro"
    assert b.flow_description == "Fluxo do Neutro"


def test_open_list_has_active_first_all_brands_and_legacy() -> None:
    """RF-5703: abre a da marca, a das outras e a antiga."""
    exts = flow_extensions()
    assert exts[0] == marca().flow_ext
    assert {".desata", ".prodata", ".fluxo", LEGACY_FLOW_EXT} <= set(exts)
    assert exts[-1] == LEGACY_FLOW_EXT


@pytest.mark.parametrize(
    ("name", "ext"),
    [
        ("a.prodata", ".prodata"),
        ("A.DESATA", ".desata"),
        ("x.prodata.json", ".prodata.json"),
        ("x.json", None),
        ("x.fluxo.txt", None),
    ],
)
def test_flow_ext_of(name: str, ext: str | None) -> None:
    assert flow_ext_of(name) == ext
    assert is_flow_file(name) is (ext is not None)


def test_save_uses_brand_extension_and_keeps_legacy(tmp_path: Path) -> None:
    """RF-5704: sem extensão de fluxo, ganha a da marca; .prodata.json antigo grava no mesmo arquivo."""
    wf = Workflow.model_validate(FLOW)
    saved = save_to_file(wf, str(tmp_path / "Vendas"))
    assert saved.name == f"Vendas{marca().flow_ext}"
    assert save_to_file(wf, str(tmp_path / "antigo.prodata.json")).name == "antigo.prodata.json"
    assert save_to_file(wf, str(tmp_path / "x.json")).name == f"x{marca().flow_ext}"


@pytest.mark.parametrize("ext", [".prodata", ".desata", ".fluxo", ".prodata.json"])
def test_open_any_brand_extension(tmp_path: Path, ext: str) -> None:
    path = tmp_path / f"fluxo{ext}"
    path.write_text(json.dumps(FLOW), encoding="utf-8")
    workflow, opened = load_from_file(str(path))
    assert workflow.name == "Vendas" and opened == path.resolve()


def test_catalog_and_api(client: TestClient, tmp_path: Path) -> None:
    catalog = client.get("/api/catalog").json()
    assert catalog["flow_ext"] == marca().flow_ext and LEGACY_FLOW_EXT in catalog["flow_extensions"]
    r = client.post("/api/files/workflow/save", json={"path": str(tmp_path / "Meu fluxo"), "workflow": FLOW})
    assert r.status_code == 200, r.text
    assert r.json()["path"].endswith(marca().flow_ext)
    other = tmp_path / "de_outra_marca.desata"
    other.write_text(json.dumps(FLOW), encoding="utf-8")
    assert client.post("/api/files/workflow/open", json={"path": str(other)}).status_code == 200
