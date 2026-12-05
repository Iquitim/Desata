"""Transbordo mais inteligente no modo memória (spec 053, T06: RF-5321..5323)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from prodata.domain.workflow import Workflow
from prodata.engine import scheduler, spill
from prodata.engine.cache import NodeEntry, ResultCache, StoredTables
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore

MB = 2**20


def _loaded(cache: ResultCache, wf: str, node: str) -> bool:
    entry = cache.get(wf, node)
    assert entry is not None
    tables = entry.tables
    return not isinstance(tables, StoredTables) or any(tables.is_loaded(p) for p in tables)


def _table(rows: int, seed: int = 0) -> pl.DataFrame:
    return pl.DataFrame({"k": [(i + seed) % 1000 for i in range(rows)], "v": [float(i) for i in range(rows)]})


def test_make_room_releases_first_what_no_later_box_reads(tmp_path: Path) -> None:
    """RF-5321: primeiro sai o que nenhuma caixa seguinte lê, mesmo que tenha sido usado há menos tempo."""
    cache = ResultCache(tmp_path / "c", memory_bytes=10 * MB)
    for node in ("velho", "usado_depois", "sem_uso"):
        cache.put("f", node, NodeEntry(fingerprint=node, tables={"out": _table(150_000)}))  # ~2,3 MB cada
    need = cache.memory_limit - cache.memory_used() + 1  # falta 1 byte
    freed = cache.make_room(need, keep=set(), workflow_id="f", later={"velho", "usado_depois"})
    assert [n for _, n, _ in freed] == ["sem_uso"]
    assert (
        not _loaded(cache, "f", "sem_uso")
        and _loaded(cache, "f", "velho")
        and _loaded(cache, "f", "usado_depois")
    )


def test_make_room_then_the_oldest_and_never_the_kept(tmp_path: Path) -> None:
    cache = ResultCache(tmp_path / "c", memory_bytes=10 * MB)
    for node in ("a", "b", "entrada"):
        cache.put("f", node, NodeEntry(fingerprint=node, tables={"out": _table(150_000)}))
    freed = cache.make_room(
        cache.memory_limit, keep={("f", "entrada")}, workflow_id="f", later={"a", "b", "entrada"}
    )
    assert [n for _, n, _ in freed] == ["a", "b"]  # do usado há mais tempo para o mais recente
    assert _loaded(cache, "f", "entrada")


def test_release_to_stops_at_the_target(tmp_path: Path) -> None:
    cache = ResultCache(tmp_path / "c", memory_bytes=100 * MB)
    for node in ("a", "b", "c"):
        cache.put("f", node, NodeEntry(fingerprint=node, tables={"out": _table(150_000)}))
    one = cache.memory_used() // 3
    freed = cache.release_to(cache.memory_used() - one, keep=set(), workflow_id="f", later={"a", "b", "c"})
    assert len(freed) == 1 and cache.memory_used() <= 2 * one + 1


def _flow(nodes: list[dict[str, Any]], edges: list[tuple[str, str, str, str]]) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "transbordo",
            "name": "Transbordo",
            "nodes": nodes,
            "edges": [
                {"id": f"e{i}", "source": s, "sourceHandle": sh, "target": t, "targetHandle": th}
                for i, (s, sh, t, th) in enumerate(edges)
            ],
            "execution": {"mode": "memory"},
        }
    )


def _runner(tmp: Path, memory: int, right_rows: int = 2000) -> WorkflowRunner:
    """[L] com 200 mil linhas (200 por chave) e [R] com ``right_rows`` (duas por chave, com 2.000)."""
    store = DatasetStore(tmp / "ds", max_bytes=2**31)
    for name, rows, seed in (("esq.csv", 200_000, 0), ("dir.csv", right_rows, 7)):
        buf = io.BytesIO()
        _table(rows, seed).write_csv(buf, separator=";")
        store.save(name, io.BytesIO(buf.getvalue()))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache", memory_bytes=memory), store, tmp / "exp")


JOIN_FLOW = (
    [
        {"id": "esq", "type": "io.input_data", "config": {"dataset": "esq.csv", "limit": 0}},
        {"id": "dir", "type": "io.input_data", "config": {"dataset": "dir.csv", "limit": 0}},
        {"id": "lado", "type": "prep.select", "config": {}},
        {"id": "junta", "type": "transform.join", "config": {"keys": [{"left": "k", "right": "k"}]}},
    ],
    [("esq", "out", "lado", "in"), ("lado", "out", "junta", "L"), ("dir", "out", "junta", "R")],
)


def test_before_a_join_that_multiplies_the_cache_makes_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5321 numa execução de verdade: antes do Join que dobra as linhas (cada chave duas vezes em [R]), o cache
    solta o que nenhuma caixa seguinte lê (a fonte da esquerda, que só alimentava o Select) e o relatório diz quanto."""
    monkeypatch.setattr(spill, "process_memory", lambda: 0)  # só a regra de antes da caixa
    runner = _runner(tmp_path, 12 * MB)
    report = runner.run(_flow(*JOIN_FLOW))
    junta = report.node_results["junta"]
    assert junta.status == "executed", junta.error
    assert junta.anchors["J"].row_count == 400_000
    record = junta.extra["transbordo"]
    assert record["motivo"] == "antes" and record["estimativa"] > 12 * MB
    assert record["caixas"][0] == "esq" and "lado" not in record["caixas"] and "dir" not in record["caixas"]
    assert record["bytes"] > 0


def test_join_estimate_follows_the_key_multiplication() -> None:
    left = pl.DataFrame({"k": [1, 1, 2, 3], "a": [1.0] * 4})
    right = pl.DataFrame({"k": [1, 1, 1, 2, 9], "b": [1.0] * 5})
    cfg = type("Cfg", (), {"keys": [type("K", (), {"left": "k", "right": "k"})()], "match": "exact"})()
    rows = 2 * 3 + 1 * 1  # chave 1: 2 × 3; chave 2: 1 × 1; 3 e 9 não casam
    width = left.estimated_size() / 4 + right.estimated_size() / 5
    assert spill._join_bytes(left, right, cfg) == int(rows * width)


def test_multiple_join_estimate_follows_the_key_multiplication() -> None:
    """Spec 060, RF-6059: o Multiple Join também abre espaço pela repetição da chave, em corrente, e não pela soma."""
    from prodata.nodes import REGISTRY

    a = pl.DataFrame({"k": [1, 2, 3, 4], "a": [1.0] * 4})
    b = pl.DataFrame({"k": [1] * 5 + [2], "b": [1.0] * 6})
    c = pl.DataFrame({"k": [1] * 6 + [2], "c": [1.0] * 7})
    cfg = REGISTRY["transform.join_multi"].config.model_validate({"keys": [{"columns": ["k", "k", "k"]}]})
    inputs = {"in1": a, "in2": b, "in3": c}
    rows = 5 * 6 + 1  # chave 1: 1 × 5 × 6; chave 2: 1 × 1 × 1; 3 e 4 não estão em todas (o padrão)
    width = sum(t.estimated_size() / t.height for t in inputs.values())
    got = spill._estimate("transform.join_multi", cfg, inputs)
    assert got == int(rows * width) + sum(int(t.estimated_size()) for t in inputs.values())
    assert got > 4 * sum(
        int(t.estimated_size()) for t in inputs.values()
    )  # a soma das entradas ficava muito abaixo


def test_pressure_between_boxes_releases_down_to_60_percent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5322: com a memória do programa acima de 80% do limite, o cache solta até usar 60% dele (a caixa que acabou
    de executar fica)."""
    runner = _runner(tmp_path, 8 * MB, right_rows=200_000)
    monkeypatch.setattr(spill, "process_memory", lambda: int(0.9 * runner.cache.memory_limit))
    monkeypatch.setattr(scheduler, "default_parallel", lambda: 1)  # uma por vez: quem solta quem fica certo
    flow = _flow(
        [
            {"id": "esq", "type": "io.input_data", "config": {"dataset": "esq.csv", "limit": 0}},
            {"id": "dir", "type": "io.input_data", "config": {"dataset": "dir.csv", "limit": 0}},
            {"id": "une", "type": "transform.union", "config": {}},
        ],
        [("esq", "out", "une", "in1"), ("dir", "out", "une", "in2")],
    )
    report = runner.run(flow)
    assert report.node_results["une"].status == "executed", report.node_results["une"].error
    record = report.node_results["dir"].extra["transbordo"]  # depois da segunda fonte: a primeira sai
    assert record["motivo"] == "pressao" and record["caixas"] == ["esq"]
    assert record["programa"] == int(0.9 * runner.cache.memory_limit)


def test_at_the_end_what_only_fed_finished_boxes_leaves_memory(tmp_path: Path) -> None:
    """RF-5323: a fonte e o Select saem da memória (continuam no disco); o Join, sem caixa depois, fica."""
    runner = _runner(tmp_path, 2**31)
    report = runner.run(_flow(*JOIN_FLOW))
    assert report.node_results["junta"].status == "executed"
    cache = runner.cache
    assert not _loaded(cache, "transbordo", "esq") and not _loaded(cache, "transbordo", "lado")
    assert _loaded(cache, "transbordo", "junta")
    assert cache.table("transbordo", "esq", "out") is not None  # volta do disco quando pedida


def test_needed_later_lists_what_a_pending_box_still_reads() -> None:
    wf = _flow(*JOIN_FLOW)
    assert spill.needed_later(wf, done={"esq"}, current="lado") == {"lado", "dir"}  # a fonte esq já não serve
    assert spill.needed_later(wf, done={"esq", "dir", "lado"}, current="junta") == set()
    assert spill.needed_later(wf, done=set(), current="esq") == {"esq", "lado", "dir"}
