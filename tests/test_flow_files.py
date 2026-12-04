"""Arquivo do fluxo com a extensão da marca (spec 057, RF-5701..5704)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata import brand
from prodata.brand import LEGACY_FLOW_EXT, FileType, flow_ext_of, flow_extensions, marca
from prodata.domain.workflow import Workflow
from prodata.errors import InvalidInputError
from prodata.services.workflows import (
    is_flow_file,
    is_flow_path,
    load_from_file,
    looks_like_flow_json,
    save_to_file,
)

FLOW = {"id": "vendas", "name": "Vendas", "nodes": [], "edges": []}


def test_each_brand_has_its_extension() -> None:
    """RF-5702: Desata .desata, neutra .fluxo; cada marca disponível com uma extensão só dela."""
    got = {b: brand.load(b).flow_ext for b in ("desata", "neutra")}
    assert got == {"desata": ".desata", "neutra": ".fluxo"}
    assert brand.load("neutra").flow_description == "Fluxo"
    every = [brand.load(b).flow_ext for b in brand.available()]
    assert len(every) == len(set(every))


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
    assert {".desata", ".fluxo", LEGACY_FLOW_EXT} <= set(exts)
    assert exts[-1] == LEGACY_FLOW_EXT


@pytest.mark.parametrize(
    ("name", "ext"),
    [
        ("a.fluxo", ".fluxo"),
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
    assert save_to_file(wf, str(tmp_path / "x.json")).name == "x.json"  # RF-5751: JSON fica JSON
    assert save_to_file(wf, str(tmp_path / "v.2024")).name == f"v.2024{marca().flow_ext}"


@pytest.mark.parametrize("ext", [".desata", ".fluxo", ".prodata.json"])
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


# ---------------------------------------------------------------- seção F: salvar e abrir como JSON (RF-5751..5755)


def test_save_as_json_keeps_the_same_content(tmp_path: Path) -> None:
    """CA-07: Vendas.json tem o mesmo conteúdo do Vendas da marca; salvar de novo grava no mesmo .json."""
    wf = Workflow.model_validate(FLOW)
    as_json = save_to_file(wf, str(tmp_path / "Vendas.json"))
    as_brand = save_to_file(wf, str(tmp_path / "Vendas"))
    assert as_json.name == "Vendas.json"
    assert as_json.read_text(encoding="utf-8") == as_brand.read_text(encoding="utf-8")
    assert save_to_file(wf, str(as_json)) == as_json
    workflow, opened = load_from_file(str(as_json))
    assert workflow.name == "Vendas" and opened == as_json.resolve()


@pytest.mark.parametrize(
    "content", ['[{"a": 1}]', '{"cliente": "Ana"}', "não é json", '{"nodes": [], "edges": 3}']
)
def test_json_that_is_not_a_flow_says_so(tmp_path: Path, content: str) -> None:
    path = tmp_path / "dados.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(InvalidInputError, match=r"Este arquivo \.json não é um fluxo"):
        load_from_file(str(path))
    assert not looks_like_flow_json(path)


def test_brand_file_that_is_not_a_flow_keeps_the_old_message(tmp_path: Path) -> None:
    path = tmp_path / f"quebrado{marca().flow_ext}"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(InvalidInputError, match=r"não é um fluxo do .* válido"):
        load_from_file(str(path))


def test_looks_like_flow_json(tmp_path: Path) -> None:
    """Arrastar (RF-5752): fluxo é objeto com nodes e edges; com BOM também; arquivo grande nem é lido."""
    flow = tmp_path / "fluxo.json"
    flow.write_text("\ufeff" + json.dumps(FLOW), encoding="utf-8")
    assert looks_like_flow_json(flow)
    assert not looks_like_flow_json(tmp_path / "nao_existe.json")


def test_big_json_is_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from prodata.services import workflows

    flow = tmp_path / "fluxo.json"
    flow.write_text(json.dumps(FLOW), encoding="utf-8")
    monkeypatch.setattr(workflows, "FLOW_JSON_MAX_BYTES", 10)
    assert not looks_like_flow_json(flow)


def test_is_flow_path_accepts_json_but_the_brand_list_does_not() -> None:
    assert is_flow_path("x.json") and is_flow_path("X.JSON") and is_flow_path(f"x{marca().flow_ext}")
    assert not is_flow_path("x.csv")
    assert ".json" not in flow_extensions()  # a lista da marca (catálogo, associação) segue sem o .json


def test_api_opens_and_saves_json(client: TestClient, tmp_path: Path) -> None:
    r = client.post(
        "/api/files/workflow/save", json={"path": str(tmp_path / "Meu fluxo.json"), "workflow": FLOW}
    )
    assert r.status_code == 200, r.text
    assert r.json()["path"].endswith("Meu fluxo.json")
    assert client.post("/api/files/workflow/open", json={"path": r.json()["path"]}).status_code == 200
    data = tmp_path / "planilha.json"
    data.write_text('[{"a": 1}]', encoding="utf-8")
    r = client.post("/api/files/workflow/open", json={"path": str(data)})
    assert r.status_code == 400 and "não é um fluxo" in r.text
