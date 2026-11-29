"""Cópias de recuperação das abas não salvas (spec 055, RF-5531..5540)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prodata.config import Settings
from prodata.domain.workflow import Workflow
from prodata.errors import InvalidInputError, NotFoundError
from prodata.services import recovery as rec
from prodata.services.recovery import CopyIn, Origin, RecoveryStore


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw: float) -> None:
        self.now += timedelta(**kw)


def flow(nodes: int = 2, name: str = "Vendas") -> Workflow:
    return Workflow.model_validate(
        {
            "id": "vendas",
            "name": name,
            "nodes": [{"id": f"n{i}", "type": "prep.select", "x": i * 100, "y": 0} for i in range(nodes)],
            "edges": [{"id": f"e{i}", "source": f"n{i}", "target": f"n{i + 1}"} for i in range(nodes - 1)],
        }
    )


def copy(nodes: int = 2, kind: str = "new", **origin: Any) -> CopyIn:
    return CopyIn(name="Vendas", origin=Origin(kind=kind, **origin), workflow=flow(nodes))  # type: ignore[arg-type]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> RecoveryStore:
    return RecoveryStore(tmp_path / "recuperacao", clock=clock)


def test_save_list_get_delete(store: RecoveryStore) -> None:
    info = store.save("aba_1", copy(3, "library", id="vendas"))
    assert (info.key, info.nodes, info.edges, info.origin.kind) == ("aba_1", 3, 2, "library")
    listing = store.list()
    assert [c.key for c in listing.copies] == ["aba_1"]
    assert store.get("aba_1").workflow.nodes[2].id == "n2"
    store.delete("aba_1")
    assert store.list().copies == []
    with pytest.raises(NotFoundError):
        store.get("aba_1")


def test_copy_has_only_the_flow_and_no_samples(store: RecoveryStore) -> None:
    """RF-5533: só o fluxo, a origem, o nome e a hora; nunca a amostra dos dados."""
    store.save("aba_1", copy())
    raw = json.loads((store.root / "aba_1.json").read_text(encoding="utf-8"))
    assert set(raw) == {"version", "key", "name", "origin", "base", "saved_at", "nodes", "edges", "workflow"}
    assert "samples" not in raw["workflow"]


@pytest.mark.parametrize("key", ["../fora", "a/b", "a.b", "", "x" * 65, "nome com espaço", "..\\x"])
def test_key_never_becomes_a_path(store: RecoveryStore, key: str) -> None:
    """Constituição IV: a chave vinda da tela é validada; nada é gravado fora da pasta."""
    with pytest.raises(InvalidInputError):
        store.save(key, copy())
    assert not store.root.exists() or all(p.parent == store.root for p in store.root.rglob("*"))


def test_atomic_write_keeps_previous_copy_on_failure(
    store: RecoveryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5531: uma falha no meio da gravação não estraga a cópia anterior nem deixa lixo."""
    store.save("aba_1", copy(2))

    def broken(*_: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr(rec.os, "replace", broken)
    with pytest.raises(OSError):
        store.save("aba_1", copy(5))
    assert store.get("aba_1").nodes == 2
    assert [p.name for p in store.root.iterdir()] == ["aba_1.json"]


def test_limit_of_copies_drops_the_oldest(
    store: RecoveryStore, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5540: no máximo 20 cópias; as mais antigas saem primeiro e a tela é avisada."""
    monkeypatch.setattr(rec, "MAX_COPIES", 3)
    for i in range(5):
        store.save(f"aba_{i}", copy())
        clock.advance(seconds=1)
        path = store.root / f"aba_{i}.json"
        stamp = 1_700_000_000 + i
        os.utime(path, (stamp, stamp))
    listing = store.list()
    assert sorted(c.key for c in listing.copies) == ["aba_2", "aba_3", "aba_4"]
    assert listing.trimmed == 2
    assert store.list().trimmed == 0  # o aviso sai uma vez só


def test_limit_of_total_size(store: RecoveryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rec, "MAX_TOTAL_BYTES", 1)
    store.save("aba_1", copy())
    store.save("aba_2", copy())
    assert [c.key for c in store.list().copies] == ["aba_2"]  # a que acabou de ser gravada fica


def test_too_big_flow_is_refused(store: RecoveryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rec, "MAX_COPY_BYTES", 100)
    with pytest.raises(InvalidInputError, match="10 MB"):
        store.save("aba_1", copy())
    assert store.list().copies == []


def test_copies_older_than_14_days_are_removed(store: RecoveryStore, clock: Clock) -> None:
    store.save("velha", copy())
    clock.advance(days=10)
    store.save("nova", copy())
    clock.advance(days=5)
    listing = store.list()
    assert [c.key for c in listing.copies] == ["nova"]
    assert listing.expired == 1
    assert not (store.root / "velha.json").exists()


def test_unreadable_copy_is_ignored(store: RecoveryStore) -> None:
    store.save("aba_1", copy())
    (store.root / "estragada.json").write_text("{não é json", encoding="utf-8")
    assert [c.key for c in store.list().copies] == ["aba_1"]


def test_changes_against_current(store: RecoveryStore) -> None:
    """RF-5535: o que a cópia tem a mais em relação ao conteúdo salvo agora."""
    store.save("aba_1", copy(4))
    changes = store.changes("aba_1", flow(2))
    assert changes is not None
    assert (changes.added, changes.wires_added) == (2, 2)
    assert store.changes("aba_1", None) is None


def test_delete_all(store: RecoveryStore) -> None:
    for i in range(3):
        store.save(f"aba_{i}", copy())
    assert store.delete_all() == 3
    assert store.list().copies == []


def test_base_must_be_a_sha256() -> None:
    with pytest.raises(ValueError):
        CopyIn(name="x", origin=Origin(kind="new"), base="../etc", workflow=flow())


def test_api_round_trip(client: TestClient, settings: Settings) -> None:
    body = {"name": "Vendas", "origin": {"kind": "file", "path": "C:/fluxos/vendas.prodata.json"},
            "base": "a" * 64, "workflow": flow(3).model_dump(mode="json", by_alias=True)}  # fmt: skip
    r = client.put("/api/recovery/aba_1", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["nodes"] == 3
    assert (settings.storage_dir / "recuperacao" / "aba_1.json").is_file()
    listing = client.get("/api/recovery").json()
    assert [c["key"] for c in listing["copies"]] == ["aba_1"]
    assert "workflow" not in listing["copies"][0]
    assert client.get("/api/recovery/aba_1").json()["workflow"]["nodes"][0]["id"] == "n0"
    changes = client.post(
        "/api/recovery/aba_1/changes", json={"current": flow(1).model_dump(mode="json", by_alias=True)}
    ).json()
    assert changes["added"] == 2
    assert client.delete("/api/recovery/aba_1").json() == {"ok": True}
    assert client.get("/api/recovery/aba_1").status_code == 404
    client.put("/api/recovery/aba_2", json=body)
    assert client.delete("/api/recovery").json() == {"deleted": 1}


def test_api_rejects_bad_key_and_invalid_flow(client: TestClient) -> None:
    body = {"name": "x", "origin": {"kind": "new"}, "workflow": flow().model_dump(mode="json", by_alias=True)}
    assert client.put("/api/recovery/a.b", json=body).status_code == 422
    bad = {**body, "workflow": {"id": "../x", "name": "x"}}
    assert client.put("/api/recovery/aba_1", json=bad).status_code == 422


def test_digest_ignores_key_order_and_samples(client: TestClient) -> None:
    """RF-5537: a impressão do conteúdo salvo não depende da ordem das chaves que a tela manda."""
    a = flow(2).model_dump(mode="json", by_alias=True)
    b = dict(reversed(list(a.items())))
    da = client.post("/api/recovery/digest", json={"workflow": a}).json()["digest"]
    db = client.post("/api/recovery/digest", json={"workflow": b}).json()["digest"]
    assert da == db and len(da) == 64
    other = client.post(
        "/api/recovery/digest", json={"workflow": flow(3).model_dump(mode="json", by_alias=True)}
    ).json()
    assert other["digest"] != da
