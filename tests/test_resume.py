"""Spec 052 T05: índice do cache em disco, reabrir sem refazer, arquivo estragado, Continuar de onde parou (RF-5241..5244, CA-04)."""

from __future__ import annotations

import json
import os
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prodata.domain.workflow import Workflow
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore


def _chain(wid: str, count: int = 10) -> Workflow:
    nodes: list[dict[str, Any]] = [
        {
            "id": "n1",
            "type": "io.text_input",
            "label": "Base",
            "config": {"table": {"columns": ["valor"], "rows": [[10], [20], [30]]}},
        }
    ]
    for i in range(2, count + 1):
        nodes.append(
            {
                "id": f"n{i}",
                "type": "prep.formula",
                "label": f"Passo {i}",
                "config": {
                    "formulas": [
                        {
                            "target": "existing",
                            "existing": "valor",
                            "type": "Auto",
                            "expression": "[valor] + 1",
                        }
                    ]
                },
            }
        )
    edges = [
        {"id": f"e{i}", "source": a, "sourceHandle": "out", "target": b, "targetHandle": "in"}
        for i, (a, b) in enumerate(pairwise(n["id"] for n in nodes), start=1)
    ]
    return Workflow.model_validate({"id": wid, "name": "Cadeia", "nodes": nodes, "edges": edges})


def _new_runner(
    cache_dir: Path, store: DatasetStore, exports: Path, *, disk_bytes: int = 0
) -> WorkflowRunner:
    return WorkflowRunner(ResultCache(cache_dir, disk_bytes=disk_bytes), store, exports)


# ------------------------------------------------------------------ RF-5241 e CA-04: índice em disco e reabrir


def test_ca04_reopen_reuses_finished_boxes_from_disk_and_runs_rest(
    tmp_path: Path, store: DatasetStore
) -> None:
    """CA-04 e RF-5241: fechar no meio de 10 caixas e reabrir reaproveita n1..n5 ('do disco') e roda n6..n10."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    wf = _chain("ca04", 10)

    # Sessão 1: termina só até a 5ª caixa (como se o programa tivesse fechado no meio).
    r1 = _new_runner(cache_dir, store, exports)
    rep1 = r1.run(wf, target_node_id="n5")
    assert all(rep1.node_results[f"n{i}"].status == "executed" for i in range(1, 6))
    index_file = cache_dir / "ca04" / "indice.json"
    assert index_file.is_file()
    index_data = json.loads(index_file.read_text(encoding="utf-8"))
    assert set(index_data["nodes"]) == {f"n{i}" for i in range(1, 6)}

    # Sessão 2 (novo ResultCache, RAM zerada): restore lê só o índice (sob demanda, 0 byte na RAM).
    r2 = _new_runner(cache_dir, store, exports)
    assert r2.cache.restore("ca04") == 5
    assert r2.cache.memory_used() == 0

    rep2 = r2.run(wf)
    for i in range(1, 6):
        res = rep2.node_results[f"n{i}"]
        assert res.status == "cached", (i, res)
        assert res.metrics is not None and res.metrics.origin == "disk"
        assert res.extra.get("from_disk") is True
        assert str(res.extra.get("disk_note", "")).startswith("do disco, da execução de ")
    for i in range(6, 11):
        res = rep2.node_results[f"n{i}"]
        assert res.status == "executed", (i, res)
        assert res.metrics is not None and res.metrics.origin == "executed"
    # Log registra a origem "do disco, da execução de ...".
    assert any("do disco, da execução de " in entry.message for entry in rep2.logs)
    # Valor final confere: 10 + 9 passos = 19.
    final = r2.cache.table("ca04", "n10", "out")
    assert final is not None and final["valor"].to_list() == [19, 29, 39]


def test_reopen_recomputes_from_changed_box_onwards(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5241: se a caixa 3 mudou depois de reabrir, 1..2 vêm do disco e 3..5 rodam de novo."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    wf = _chain("mudou", 5)
    _new_runner(cache_dir, store, exports).run(wf)

    # Altera a fórmula de n3 (+1 -> +10) numa sessão nova.
    data = wf.model_dump(by_alias=True)
    data["nodes"][2]["config"]["formulas"][0]["expression"] = "[valor] + 10"
    wf2 = Workflow.model_validate(data)
    rep = _new_runner(cache_dir, store, exports).run(wf2)
    assert [rep.node_results[f"n{i}"].status for i in range(1, 6)] == [
        "cached",
        "cached",
        "executed",
        "executed",
        "executed",
    ]
    assert rep.node_results["n1"].metrics is not None and rep.node_results["n1"].metrics.origin == "disk"
    assert rep.node_results["n2"].metrics is not None and rep.node_results["n2"].metrics.origin == "disk"


# ------------------------------------------------------------------ RF-5242: Continuar de onde parou


def test_resume_after_error_reuses_prior_including_side_effect(
    tmp_path: Path, store: DatasetStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5242: Continuar de onde parou roda só a caixa que falhou e as seguintes, sem regravar Output anterior."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    writes = 0
    from prodata.nodes import atomic

    real_write = atomic.write_table_atomic

    def spy_write(*args: Any, **kwargs: Any) -> None:
        nonlocal writes
        writes += 1
        real_write(*args, **kwargs)

    monkeypatch.setattr("prodata.nodes.io.write_table_atomic", spy_write)

    def make_flow(expr: str) -> Workflow:
        return Workflow.model_validate(
            {
                "id": "retomar",
                "nodes": [
                    {
                        "id": "src",
                        "type": "io.text_input",
                        "config": {"table": {"columns": ["valor"], "rows": [[10], [20]]}},
                    },
                    {
                        "id": "out",
                        "type": "io.output_data",
                        "config": {"filename": "parcial", "format": "csv", "if_exists": "replace"},
                    },
                    {
                        "id": "calc",
                        "type": "prep.formula",
                        "config": {
                            "formulas": [
                                {"target": "new", "column": "dobro", "type": "Auto", "expression": expr}
                            ]
                        },
                    },
                    {"id": "fim", "type": "prep.select", "config": {}},
                ],
                "edges": [
                    {
                        "id": "e1",
                        "source": "src",
                        "sourceHandle": "out",
                        "target": "out",
                        "targetHandle": "in",
                    },
                    {
                        "id": "e2",
                        "source": "out",
                        "sourceHandle": "out",
                        "target": "calc",
                        "targetHandle": "in",
                    },
                    {
                        "id": "e3",
                        "source": "calc",
                        "sourceHandle": "out",
                        "target": "fim",
                        "targetHandle": "in",
                    },
                ],
            }
        )

    runner = _new_runner(cache_dir, store, exports)
    # 1ª execução falha em calc (coluna inexistente), depois de gravar out.
    rep1 = runner.run(make_flow("[nao_existe] * 2"))
    assert rep1.node_results["src"].status == "executed"
    assert rep1.node_results["out"].status == "executed"
    assert rep1.node_results["calc"].status == "error"
    assert rep1.node_results["fim"].status == "skipped"
    assert writes == 1

    # Corrige calc e continua de onde parou: src e out são reaproveitados (out não grava de novo!).
    rep2 = runner.run(make_flow("[valor] * 2"), resume=True)
    assert rep2.node_results["src"].status == "cached"
    assert rep2.node_results["out"].status == "cached"
    assert rep2.node_results["calc"].status == "executed"
    assert rep2.node_results["fim"].status == "executed"
    assert writes == 1  # Output Data anterior à falha não gravou de novo


def test_api_execute_resume_and_clear_cache_routes(client: TestClient) -> None:
    """RF-5242 e RF-5244: POST /api/execute com resume=True e DELETE /api/cache/{id} e /api/cache."""
    wf = _chain("api_res", 3).model_dump(by_alias=True)
    # 1ª execução com erro em n2.
    bad = json.loads(json.dumps(wf))
    bad["nodes"][1]["config"]["formulas"][0]["expression"] = "[sumiu] + 1"
    r1 = client.post("/api/execute", json={"workflow": bad}).json()
    assert r1["node_results"]["n1"]["status"] == "executed"
    assert r1["node_results"]["n2"]["status"] == "error"

    # Corrige e chama com resume=True.
    r2 = client.post("/api/execute", json={"workflow": wf, "resume": True}).json()
    assert r2["node_results"]["n1"]["status"] == "cached"
    assert r2["node_results"]["n2"]["status"] == "executed"
    assert r2["node_results"]["n3"]["status"] == "executed"

    # Limpar o cache deste fluxo (RF-5244): próxima execução roda tudo de novo.
    assert client.delete("/api/cache/api_res").status_code == 204
    r3 = client.post("/api/execute", json={"workflow": wf}).json()
    assert [r3["node_results"][f"n{i}"]["status"] for i in (1, 2, 3)] == ["executed", "executed", "executed"]

    # Limpar o cache inteiro.
    assert client.delete("/api/cache").status_code == 204
    r4 = client.post("/api/execute", json={"workflow": wf}).json()
    assert r4["node_results"]["n1"]["status"] == "executed"


# ------------------------------------------------------------------ RF-5243: arquivo estragado e gravação atômica


def test_corrupt_arrow_is_discarded_logged_and_recomputed(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5243: arquivo Arrow corrompido é descartado com aviso no Log e a caixa roda de novo."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    wf = _chain("corrupt_arrow", 3)
    _new_runner(cache_dir, store, exports).run(wf)

    # Estraga o arquivo da caixa n2 no disco (simula queda no meio da gravação).
    bad_arrow = cache_dir / "corrupt_arrow" / "n2__out.arrow"
    assert bad_arrow.is_file()
    bad_arrow.write_bytes(b"arquivo-truncado-pela-metade")

    r2 = _new_runner(cache_dir, store, exports)
    rep = r2.run(wf)
    assert rep.node_results["n1"].status == "cached"
    assert rep.node_results["n2"].status == "executed"
    assert any("estragado" in w for w in rep.node_results["n2"].extra.get("warnings", []))
    assert any("estragado" in entry.message for entry in rep.logs)
    assert rep.node_results["n3"].status == "cached" or rep.node_results["n3"].status == "executed"
    # Na sessão seguinte, o arquivo regravado de n2 agora é válido e volta do disco!
    rep3 = _new_runner(cache_dir, store, exports).run(wf)
    assert rep3.node_results["n2"].status == "cached"
    assert rep3.node_results["n2"].metrics is not None and rep3.node_results["n2"].metrics.origin == "disk"


def test_corrupt_index_is_discarded_logged_and_rebuilt(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5243: indice.json corrompido é descartado com aviso no Log e a execução segue limpa."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    wf = _chain("corrupt_idx", 2)
    _new_runner(cache_dir, store, exports).run(wf)

    (cache_dir / "corrupt_idx" / "indice.json").write_text("{json-quebrado", encoding="utf-8")
    rep = _new_runner(cache_dir, store, exports).run(wf)
    assert rep.node_results["n1"].status == "executed"
    assert rep.node_results["n2"].status == "executed"
    assert any(
        "índice" in entry.message.lower() and "estragado" in entry.message.lower() for entry in rep.logs
    )
    assert json.loads((cache_dir / "corrupt_idx" / "indice.json").read_text(encoding="utf-8"))["version"] == 1


def test_cache_writes_are_atomic_via_os_replace(
    tmp_path: Path, store: DatasetStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5243: tanto os .arrow quanto indice.json usam os.replace e não deixam .tmp."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    replaces: list[Path] = []
    real_replace = os.replace

    def spy_replace(src: Any, dst: Any) -> None:
        replaces.append(Path(dst))
        real_replace(src, dst)

    monkeypatch.setattr("prodata.nodes.atomic.os.replace", spy_replace)
    _new_runner(cache_dir, store, exports).run(_chain("atom_cache", 2))
    names = {p.name for p in replaces}
    assert "n1__out.arrow" in names and "n2__out.arrow" in names and "indice.json" in names
    assert not list((cache_dir / "atom_cache").glob("*.tmp*"))


# ------------------------------------------------------------------ RF-5244: limite de disco e Limpar o cache


def test_index_respects_disk_limit_and_disappears_on_clear(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5244: respeita o limite do cache em disco (evitando índice órfão) e some com Limpar o cache."""
    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    # Limite bem apertado (1.500 bytes): força descartar caixas antigas do disco e do índice.
    runner = _new_runner(cache_dir, store, exports, disk_bytes=1_500)
    wf_a = _chain("fluxo_antigo", 2)
    runner.run(wf_a)
    # Garante mtime mais antigo no primeiro fluxo.
    old_time = time.time() - 60
    for f in (cache_dir / "fluxo_antigo").glob("*.arrow"):
        os.utime(f, (old_time, old_time))

    # Fluxo novo com tabela maior (~10 KB): ultrapassa 1.500 bytes e descarta fluxo_antigo do disco e do índice.
    big_rows = [[i, f"linha_{i:05d}"] for i in range(400)]
    wf_b = Workflow.model_validate(
        {
            "id": "fluxo_novo",
            "nodes": [
                {
                    "id": "g",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["id", "texto"], "rows": big_rows}},
                }
            ],
            "edges": [],
        }
    )
    runner.run(wf_b)
    assert not list((cache_dir / "fluxo_antigo").glob("*.arrow"))
    assert not (cache_dir / "fluxo_antigo" / "indice.json").exists()
    assert (cache_dir / "fluxo_novo" / "indice.json").is_file()

    # Limpar o cache apaga o índice e os arquivos Arrow.
    runner.cache.clear_all()
    assert not (cache_dir / "fluxo_novo" / "indice.json").exists()
    assert not list(cache_dir.rglob("*.arrow"))


def test_disk_limit_never_evicts_running_flow_and_cleans_after_with_log_warning(
    tmp_path: Path, store: DatasetStore
) -> None:
    """RF-5244: limite de disco nunca apaga caixas do fluxo em curso; descarta outros fluxos primeiro,
    permite estourar durante a execução e limpa ao terminar com aviso no Log."""
    import uuid

    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    mb = 2**20
    cache = ResultCache(cache_dir, memory_bytes=1 * mb, disk_bytes=2 * mb)
    runner = WorkflowRunner(cache, store, exports)

    # Outro fluxo anterior no disco: deve ser descartado primeiro.
    old_rows = [[str(i), str(uuid.uuid4()) + str(uuid.uuid4())] for i in range(6000)]
    wf_old = Workflow.model_validate(
        {
            "id": "outro_anterior",
            "nodes": [
                {
                    "id": "o1",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["id", "blob"], "rows": old_rows}},
                }
            ],
            "edges": [],
        }
    )
    runner.run(wf_old)
    old_mtime = time.time() - 120
    for f in (cache_dir / "outro_anterior").glob("*.arrow"):
        os.utime(f, (old_mtime, old_mtime))
    assert list((cache_dir / "outro_anterior").glob("*.arrow"))

    # Fluxo em curso: Text Input -> 4 Formulas -> Join (com Text Input entrando na esquerda do Join).
    # Dados pouco compressíveis (UUIDs) para cada intermediário ocupar >500 KB no disco e estourar 2 MB.
    rows = [[str(i), str(uuid.uuid4()) + str(uuid.uuid4())] for i in range(10000)]
    nodes: list[dict[str, Any]] = [
        {
            "id": "src",
            "type": "io.text_input",
            "config": {"table": {"columns": ["id", "payload"], "rows": rows}},
        },
        {
            "id": "f1",
            "type": "prep.formula",
            "config": {
                "formulas": [
                    {
                        "target": "new",
                        "column": "c1",
                        "type": "String",
                        "expression": "Concat([payload], 'a')",
                    }
                ]
            },
        },
        {
            "id": "f2",
            "type": "prep.formula",
            "config": {
                "formulas": [
                    {
                        "target": "new",
                        "column": "c2",
                        "type": "String",
                        "expression": "Concat([payload], 'b')",
                    }
                ]
            },
        },
        {
            "id": "f3",
            "type": "prep.formula",
            "config": {
                "formulas": [
                    {
                        "target": "new",
                        "column": "c3",
                        "type": "String",
                        "expression": "Concat([payload], 'c')",
                    }
                ]
            },
        },
        {
            "id": "f4",
            "type": "prep.formula",
            "config": {
                "formulas": [
                    {
                        "target": "new",
                        "column": "c4",
                        "type": "String",
                        "expression": "Concat([payload], 'd')",
                    }
                ]
            },
        },
        {
            "id": "join",
            "type": "transform.join",
            "config": {"keys": [{"left": "id", "right": "id"}]},
        },
    ]
    edges = [
        {"id": "e1", "source": "src", "sourceHandle": "out", "target": "f1", "targetHandle": "in"},
        {"id": "e2", "source": "f1", "sourceHandle": "out", "target": "f2", "targetHandle": "in"},
        {"id": "e3", "source": "f2", "sourceHandle": "out", "target": "f3", "targetHandle": "in"},
        {"id": "e4", "source": "f3", "sourceHandle": "out", "target": "f4", "targetHandle": "in"},
        {"id": "e5", "source": "src", "sourceHandle": "out", "target": "join", "targetHandle": "L"},
        {"id": "e6", "source": "f4", "sourceHandle": "out", "target": "join", "targetHandle": "R"},
    ]
    wf = Workflow.model_validate(
        {"id": "ativo_grande", "name": "Ativo Grande", "nodes": nodes, "edges": edges}
    )

    report = runner.run(wf)
    # O Join precisa enxergar 'src' mesmo depois de 'src' ter saído da RAM e o disco passar de 2 MB.
    for nid in ("src", "f1", "f2", "f3", "f4", "join"):
        assert report.node_results[nid].status == "executed", (nid, report.node_results[nid].error)
    assert report.node_results["join"].anchors["J"].row_count == 10000

    # O outro fluxo mais antigo foi descartado primeiro.
    assert not list((cache_dir / "outro_anterior").glob("*.arrow"))
    # Ao terminar, o cache em disco foi limpo de volta para o limite (ou deixou só a última caixa se ela própria > limite).
    remaining = sum(p.stat().st_size for p in cache_dir.rglob("*.arrow"))
    assert remaining <= 2 * mb or len(list((cache_dir / "ativo_grande").glob("*.arrow"))) <= 3
    # Aviso no Log informando o estouro temporário e a limpeza ao terminar.
    assert any(
        "limite" in entry.message.lower() and "disco" in entry.message.lower() for entry in report.logs
    ), [e.message for e in report.logs]


def test_resume_recomputes_when_source_csv_changes_and_logs_reason(
    tmp_path: Path, store: DatasetStore
) -> None:
    """RF-5241 e RF-5242: Continuar de onde parou detecta arquivo de origem alterado, refaz a fonte e
    tudo o que depende dela, e registra '<arquivo> mudou desde a parada; refeito a partir daqui' no Log."""
    import io

    cache_dir, exports = tmp_path / "cache", tmp_path / "exports"
    exports.mkdir()
    store.save("vendas.csv", io.BytesIO(b"valor\n10\n20\n"), overwrite=True)

    wf_fail = Workflow.model_validate(
        {
            "id": "res_csv",
            "name": "Vendas CSV",
            "nodes": [
                {"id": "inp", "type": "io.input_data", "config": {"dataset": "vendas.csv"}},
                {"id": "sel", "type": "prep.select", "config": {}},
                {
                    "id": "bad",
                    "type": "prep.formula",
                    "config": {
                        "formulas": [
                            {"target": "new", "column": "dobro", "type": "Auto", "expression": "[sumiu] * 2"}
                        ]
                    },
                },
            ],
            "edges": [
                {"id": "e1", "source": "inp", "sourceHandle": "out", "target": "sel", "targetHandle": "in"},
                {"id": "e2", "source": "sel", "sourceHandle": "out", "target": "bad", "targetHandle": "in"},
            ],
        }
    )
    runner = _new_runner(cache_dir, store, exports)
    rep1 = runner.run(wf_fail)
    assert rep1.node_results["inp"].status == "executed"
    assert rep1.node_results["sel"].status == "executed"
    assert rep1.node_results["bad"].status == "error"

    # Altera o conteúdo (e tamanho) de vendas.csv e corrige a fórmula antes de Continuar de onde parou.
    time.sleep(0.05)
    store.save("vendas.csv", io.BytesIO(b"valor\n100\n200\n300\n"), overwrite=True)
    wf_ok = wf_fail.model_copy(
        update={
            "nodes": [
                wf_fail.nodes[0],
                wf_fail.nodes[1],
                wf_fail.nodes[2].model_copy(
                    update={
                        "config": {
                            "formulas": [
                                {
                                    "target": "new",
                                    "column": "dobro",
                                    "type": "Auto",
                                    "expression": "[valor] * 2",
                                }
                            ]
                        }
                    }
                ),
            ]
        }
    )

    rep2 = runner.run(wf_ok, resume=True)
    # A fonte mudou → ela e todos os descendentes executam de novo com os novos dados (3 linhas, não 2!).
    assert rep2.node_results["inp"].status == "executed"
    assert rep2.node_results["sel"].status == "executed"
    assert rep2.node_results["bad"].status == "executed"
    assert rep2.node_results["bad"].anchors["out"].row_count == 3
    table = runner.cache.table("res_csv", "bad", "out")
    assert table is not None and table["dobro"].to_list() == [200, 400, 600]
    assert any(
        "vendas.csv mudou desde a parada; refeito a partir daqui" in entry.message for entry in rep2.logs
    ), [e.message for e in rep2.logs]
