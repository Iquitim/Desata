"""Spec 066: o catálogo das fontes (colunas, linhas, quando foi lida), para a lista e a busca da vista Dados."""

from __future__ import annotations

import io
import os
from pathlib import Path

from fastapi.testclient import TestClient

from prodata.ingestion import DatasetStore
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import inspect_file
from prodata.services.source_catalog import SourceCatalog

CSV = "cnpj,razao,valor\n12345678000199,Padaria Segredo,10\n98765432000111,Mercado,20\n"


def _catalog(tmp_path: Path, store: DatasetStore, calls: list[str]) -> SourceCatalog:
    def read(path: Path) -> dict[str, object]:
        calls.append(path.name)
        return inspect_file(path, ReadOptions(), rows=1)

    return SourceCatalog(tmp_path / "catalogo_fontes.json", store, read)


def test_files_are_read_once_and_again_only_when_they_change(tmp_path: Path, store: DatasetStore) -> None:
    store.save("clientes.csv", io.BytesIO(CSV.encode()), overwrite=True)
    calls: list[str] = []
    catalog = _catalog(tmp_path, store, calls)
    catalog.scan_files()
    entry = catalog.get()["clientes.csv"]
    assert entry.columns == ["cnpj", "razao", "valor"] and entry.rows == 2
    before = len(calls)
    catalog.scan_files()  # nada mudou: nada é lido
    assert len(calls) == before and catalog.stale_files() == []
    path = store.resolve("clientes.csv")
    path.write_text(CSV + "11111111000100,Outra,30\n", encoding="utf-8")
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 5))
    assert catalog.stale_files() == ["clientes.csv"]
    catalog.scan_files()
    assert catalog.get()["clientes.csv"].rows == 3


def test_only_names_and_counts_never_values(tmp_path: Path, store: DatasetStore) -> None:
    store.save("clientes.csv", io.BytesIO(CSV.encode()), overwrite=True)
    catalog = _catalog(tmp_path, store, [])
    catalog.scan_files()
    saved = catalog.path.read_text(encoding="utf-8")
    assert "razao" in saved and "Padaria Segredo" not in saved and "12345678000199" not in saved


def test_a_file_that_does_not_open_is_skipped(tmp_path: Path, store: DatasetStore) -> None:
    store.save("quebrado.parquet", io.BytesIO(b"isto nao e parquet"), overwrite=True)
    store.save("clientes.csv", io.BytesIO(CSV.encode()), overwrite=True)
    catalog = _catalog(tmp_path, store, [])
    catalog.scan_files()
    entries = catalog.get()
    assert "clientes.csv" in entries and "quebrado.parquet" not in entries


def test_broken_catalog_file_starts_empty(tmp_path: Path, store: DatasetStore) -> None:
    catalog = _catalog(tmp_path, store, [])
    catalog.path.write_text("{ isto não é json", encoding="utf-8")
    assert catalog.get() == {}


def test_each_run_records_what_the_input_read(client: TestClient) -> None:
    client.post(
        "/api/datasets",
        files={"file": ("clientes.csv", CSV.encode(), "text/csv")},
        data={"overwrite": "true"},
    )
    wf = {
        "id": "cat066",
        "name": "Catálogo",
        "nodes": [{"id": "i", "type": "io.input_data", "config": {"dataset": "clientes.csv"}}],
        "edges": [],
    }
    assert client.post("/api/execute", json={"workflow": wf}).status_code == 200
    entry = client.get("/api/sources/catalog").json()["entries"]["clientes.csv"]
    assert entry["columns"] == ["cnpj", "razao", "valor"] and entry["rows"] == 2 and entry["read_at"]


def test_scan_route_answers_at_once(client: TestClient) -> None:
    client.post(
        "/api/datasets", files={"file": ("novo.csv", CSV.encode(), "text/csv")}, data={"overwrite": "true"}
    )
    got = client.post("/api/sources/catalog/scan").json()
    assert got["pending"] >= 1 and isinstance(got["started"], bool)
