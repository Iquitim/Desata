"""Índice do cache em disco (spec 052, RF-5243) robusto a arquivo em uso e a caixas ao mesmo tempo (spec 054).

Defeito achado no conferir_exe da 0.9.7: a execução agendada lia o ``indice.json`` enquanto outra caixa trocava o
arquivo; o Windows negava a leitura, o índice era tratado como estragado, o apagar também falhava e a execução
inteira era recusada ("O arquivo já está sendo usado por outro processo").
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from prodata.engine import cache_index
from prodata.engine.cache_index import INDEX_FILE, load_index, remove_node, upsert_node


@pytest.fixture(autouse=True)
def _no_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache_index.time, "sleep", lambda _s: None)


def _index(folder: Path, nodes: dict[str, dict[str, object]]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / INDEX_FILE
    path.write_text(json.dumps({"version": 1, "nodes": nodes}), encoding="utf-8")
    return path


def _locked_reads(monkeypatch: pytest.MonkeyPatch, path: Path, times: int) -> list[int]:
    """As primeiras `times` leituras do índice dão 'em uso por outro processo', como no Windows."""
    calls = [0]
    real = Path.read_text

    def read_text(self: Path, *args: object, **kwargs: object) -> str:
        if self == path:
            calls[0] += 1
            if calls[0] <= times:
                raise PermissionError(32, "O arquivo já está sendo usado por outro processo")
        return real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", read_text)
    return calls


def test_brief_lock_is_waited_and_the_index_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _index(tmp_path / "wf", {"a": {"fingerprint": "x"}})
    calls = _locked_reads(monkeypatch, path, 2)
    nodes, warning = load_index(tmp_path / "wf")
    assert nodes == {"a": {"fingerprint": "x"}} and warning is None
    assert calls[0] == 3 and path.is_file()


def test_lasting_lock_neither_deletes_nor_breaks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _index(tmp_path / "wf", {"a": {"fingerprint": "x"}})
    _locked_reads(monkeypatch, path, 10_000)
    assert load_index(tmp_path / "wf") == ({}, None)
    assert path.is_file()
    upsert_node(tmp_path / "wf", "b", {"fingerprint": "y"})  # pulada: nunca grava por cima um índice vazio
    monkeypatch.undo()
    assert json.loads(path.read_text(encoding="utf-8"))["nodes"] == {"a": {"fingerprint": "x"}}


def test_corrupt_index_that_cannot_be_deleted_does_not_break(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "wf" / INDEX_FILE
    path.parent.mkdir()
    path.write_text("{ estragado", encoding="utf-8")
    real = Path.unlink

    def unlink(self: Path, *args: object, **kwargs: object) -> None:
        if self == path:
            raise PermissionError(32, "em uso")
        real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "unlink", unlink)
    nodes, warning = load_index(tmp_path / "wf")
    assert nodes == {} and warning and "estragado" in warning


def test_corrupt_index_is_still_discarded(tmp_path: Path) -> None:
    path = tmp_path / "wf" / INDEX_FILE
    path.parent.mkdir()
    path.write_text("{ estragado", encoding="utf-8")
    assert load_index(tmp_path / "wf")[1]
    assert not path.exists()


def test_boxes_at_the_same_time_keep_every_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Caixas paralelas gravando o mesmo índice: nenhuma some, e nada dá erro de arquivo em uso."""
    monkeypatch.undo()  # esperas de verdade: aqui o Windows nega leituras no meio da troca
    folder = tmp_path / "wf"
    errors: list[BaseException] = []

    def worker(i: int) -> None:
        try:
            for j in range(15):
                upsert_node(folder, f"n{i}_{j}", {"fingerprint": f"{i}-{j}"})
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    nodes, _ = load_index(folder)
    assert len(nodes) == 8 * 15
    remove_node(folder, "n0_0")
    assert len(load_index(folder)[0]) == 8 * 15 - 1
