"""Spec 066: subpastas (até 3 níveis) e fontes arquivadas na organização da vista Dados."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata.errors import InvalidInputError, NotFoundError
from prodata.services.organization import Organization, OrganizationStore, SourceChanges


@pytest.fixture
def store(tmp_path: Path) -> OrganizationStore:
    return OrganizationStore(tmp_path / "organizacao.json")


def _id(org: Organization, name: str) -> str:
    return next(f.id for f in org.folders if f.name == name)


def _tree(store: OrganizationStore) -> tuple[str, str, str]:
    """Financeiro › Fechamento › 2026."""
    fin = _id(store.add_folder("Financeiro"), "Financeiro")
    fech = _id(store.add_folder("Fechamento", parent=fin), "Fechamento")
    ano = _id(store.add_folder("2026", parent=fech), "2026")
    return fin, fech, ano


def test_three_levels_and_no_fourth(store: OrganizationStore) -> None:
    fin, fech, ano = _tree(store)
    org = store.get()
    assert [org.depth(x) for x in (fin, fech, ano)] == [1, 2, 3]
    with pytest.raises(InvalidInputError, match="3 níveis"):
        store.add_folder("Janeiro", parent=ano)


def test_same_name_is_allowed_in_different_parents(store: OrganizationStore) -> None:
    fin, fech, _ = _tree(store)
    store.add_folder("2026", parent=fin)  # outra "2026", em outra mãe
    with pytest.raises(InvalidInputError, match="aqui"):
        store.add_folder("2026", parent=fech)
    with pytest.raises(NotFoundError):
        store.add_folder("Órfã", parent="abcdef12")


def test_moving_a_folder_takes_subfolders_and_sources(store: OrganizationStore) -> None:
    _fin, fech, ano = _tree(store)
    store.change_sources(["file:jan.csv"], SourceChanges(folder=ano))
    vendas = _id(store.add_folder("Vendas"), "Vendas")
    org = store.move_folder(fech, 0, parent=vendas)
    assert {f.id: f.parent for f in org.folders}[fech] == vendas
    assert {f.id: f.parent for f in org.folders}[ano] == fech  # a subpasta continua dentro
    assert org.sources["file:jan.csv"].folder == ano
    assert org.subtree(vendas) == [vendas, fech, ano]


def test_move_refuses_cycles_and_a_fourth_level(store: OrganizationStore) -> None:
    fin, fech, ano = _tree(store)
    with pytest.raises(InvalidInputError, match="dentro dela mesma"):
        store.move_folder(fin, 0, parent=ano)
    with pytest.raises(InvalidInputError, match="dentro dela mesma"):
        store.move_folder(fin, 0, parent=fin)
    outra = _id(store.add_folder("Outra"), "Outra")
    sub = _id(store.add_folder("Sub", parent=outra), "Sub")
    with pytest.raises(InvalidInputError, match="3 níveis"):
        store.move_folder(fech, 0, parent=sub)  # Fechamento tem 2 níveis; dentro de Sub (nível 2) seriam 4
    store.move_folder(ano, 0, parent=sub)  # 2026 sozinha cabe no nível 3
    assert store.get().depth(ano) == 3


def test_move_to_root_and_order_among_siblings(store: OrganizationStore) -> None:
    _fin, fech, _ = _tree(store)
    store.add_folder("Vendas")
    org = store.move_folder(fech, 0, parent="")
    roots = [f.name for f in org.folders if not f.parent]
    assert roots == ["Fechamento", "Financeiro", "Vendas"]
    org = store.move_folder(fech, 9)  # posição além do fim: última entre as irmãs, na mesma mãe
    assert [f.name for f in org.folders if not f.parent] == ["Financeiro", "Vendas", "Fechamento"]


def test_deleting_a_folder_takes_every_level_and_keeps_the_sources(store: OrganizationStore) -> None:
    fin, fech, ano = _tree(store)
    keys = ["file:a.csv", "file:b.csv", "query:c"]
    for key, folder in zip(keys, (fin, fech, ano), strict=True):
        store.change_sources([key], SourceChanges(folder=folder))
    org = store.delete_folder(fin)
    assert org.folders == []
    assert all(
        k not in org.sources or org.sources[k].folder == "" for k in keys
    )  # sem pasta (e sem nada mais: some)


def test_old_organization_opens_unchanged(store: OrganizationStore) -> None:
    old = {
        "folders": [{"id": "abc123", "name": "Numerário", "color": "verde"}],
        "sources": {
            "file:x.csv": {"folder": "abc123", "label": "", "description": "", "owner": "", "pinned": True}
        },
    }
    store.path.write_text(json.dumps(old), encoding="utf-8")
    org = store.get()
    assert org.folders[0].parent == "" and org.folders[0].name == "Numerário"
    assert org.sources["file:x.csv"].pinned and not org.sources["file:x.csv"].archived


def test_missing_parent_or_cycle_on_disk_goes_to_root(store: OrganizationStore) -> None:
    broken = {
        "folders": [
            {"id": "aaaaaa", "name": "A", "parent": "bbbbbb"},
            {"id": "bbbbbb", "name": "B", "parent": "aaaaaa"},
            {"id": "cccccc", "name": "C", "parent": "sumiu00"},
        ],
        "sources": {},
    }
    store.path.write_text(json.dumps(broken), encoding="utf-8")
    org = store.get()
    assert {f.id: f.parent for f in org.folders}["cccccc"] == ""
    parents = {f.id: f.parent for f in org.folders}
    assert sorted([parents["aaaaaa"], parents["bbbbbb"]]) == ["", "aaaaaa"]  # o ciclo foi desfeito numa ponta


def test_archive_keeps_everything_else_and_records_the_day(store: OrganizationStore) -> None:
    fid = _id(store.add_folder("Vendas"), "Vendas")
    store.change_sources(["file:v.csv"], SourceChanges(folder=fid, pinned=True, owner="Ana"))
    org = store.change_sources(["file:v.csv"], SourceChanges(archived=True))
    info = org.sources["file:v.csv"]
    assert info.archived and len(info.archived_at) == 10
    assert (info.folder, info.pinned, info.owner) == (fid, True, "Ana")
    info = store.change_sources(["file:v.csv"], SourceChanges(archived=False)).sources["file:v.csv"]
    assert not info.archived and info.archived_at == "" and info.folder == fid


def test_routes_for_subfolders_and_archive(client: TestClient) -> None:
    org = client.post("/api/organization/folders", json={"name": "Financeiro"}).json()
    fin = _id(Organization.model_validate(org), "Financeiro")
    org = client.post("/api/organization/folders", json={"name": "Fechamento", "parent": fin}).json()
    fech = _id(Organization.model_validate(org), "Fechamento")
    moved = client.post(f"/api/organization/folders/{fech}/move", json={"position": 0, "parent": ""})
    assert moved.status_code == 200
    assert {f["id"]: f["parent"] for f in moved.json()["folders"]}[fech] == ""
    bad = client.post(f"/api/organization/folders/{fin}/move", json={"position": 0, "parent": fin})
    assert bad.status_code == 400 and "dentro dela mesma" in bad.text
    got = client.put(
        "/api/organization/sources", json={"keys": ["file:x.csv"], "changes": {"archived": True}}
    )
    assert got.json()["sources"]["file:x.csv"]["archived"] is True


def test_moving_into_a_parent_with_the_same_name_is_refused(store: OrganizationStore) -> None:
    fin, fech, _ = _tree(store)
    store.add_folder("2026", parent=fin)
    loose = _id(store.add_folder("Solta"), "Solta")
    store.add_folder("Fechamento", parent=loose)
    with pytest.raises(InvalidInputError, match="aqui"):
        store.move_folder(fech, 0, parent=loose)
