"""Cache compartilhado (spec 054, T04: RF-5411..5414)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest

from prodata.domain.workflow import Workflow
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.nodes import io_sources


def _runner(tmp: Path) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**30)
    store.save("vendas.csv", io.BytesIO(b"id;uf\n" + b"".join(f"{i};SP\n".encode() for i in range(500))))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache"), store, tmp / "exp")


def _flow(flow_id: str, nodes: list[dict[str, Any]], edges: list[tuple[str, str]] = ()) -> Workflow:  # type: ignore[assignment]
    return Workflow.model_validate(
        {
            "id": flow_id,
            "name": f"Fluxo {flow_id}",
            "nodes": nodes,
            "edges": [
                {"id": f"e{i}", "source": s, "sourceHandle": "out", "target": t, "targetHandle": "in"}
                for i, (s, t) in enumerate(edges)
            ],
        }
    )


def _source(node_id: str, label: str = "Vendas") -> dict[str, Any]:
    return {"id": node_id, "type": "io.input_data", "label": label, "config": {"dataset": "vendas.csv"}}


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Conta as leituras de verdade do arquivo."""
    seen: list[str] = []
    real = io_sources.read_table_noted

    def counted(path: Any, *args: Any, **kwargs: Any) -> Any:
        seen.append(Path(path).name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(io_sources, "read_table_noted", counted)
    return seen


def test_two_flows_read_the_same_file_once(tmp_path: Path, reads: list[str]) -> None:
    """RF-5411, CA-04: o fluxo da outra aba usa a leitura do primeiro, e diz de onde veio."""
    runner = _runner(tmp_path)
    first = runner.run(_flow("aba1", [_source("ler")]))
    second = runner.run(_flow("aba2", [_source("fonte", "Minhas vendas")]))
    assert reads == ["vendas.csv"]
    result = second.node_results["fonte"]
    assert result.status == "cached" and result.anchors["out"].row_count == 500
    assert result.extra["leitura_reaproveitada"] == {
        "de": "Vendas",
        "fluxo": "Fluxo aba1",
        "outro_fluxo": True,
    }
    assert first.node_results["ler"].status == "executed"


def test_the_same_source_twice_in_one_flow_reads_once(tmp_path: Path, reads: list[str]) -> None:
    report = _runner(tmp_path).run(_flow("um", [_source("a"), _source("b", "Vendas de novo")]))
    assert reads == ["vendas.csv"]
    assert {report.node_results["a"].status, report.node_results["b"].status} == {"executed", "cached"}


def test_a_changed_file_is_read_again(tmp_path: Path, reads: list[str]) -> None:
    runner = _runner(tmp_path)
    runner.run(_flow("aba1", [_source("ler")]))
    runner.datasets.save("vendas.csv", io.BytesIO(b"id;uf\n1;RJ\n"), overwrite=True)
    report = runner.run(_flow("aba2", [_source("ler")]))
    assert reads == ["vendas.csv", "vendas.csv"]
    assert report.node_results["ler"].anchors["out"].row_count == 1


def test_a_team_space_does_not_reuse_a_read_from_this_computer(tmp_path: Path, reads: list[str]) -> None:
    """RF-5414: o que foi lido fora do espaço não serve ao fluxo do espaço da equipe (e vice-versa)."""
    runner = _runner(tmp_path)
    runner.run(_flow("local", [_source("ler")]))
    runner.with_stores(origin="espaco:abc").run(_flow("equipe", [_source("ler")]))
    assert reads == ["vendas.csv", "vendas.csv"]


def test_renaming_moving_or_changing_limits_keeps_the_results(tmp_path: Path, reads: list[str]) -> None:
    """RF-5413: nome, posição, anotação e os limites de execução não mudam o dado: nada roda de novo."""
    runner = _runner(tmp_path)
    sel = {"id": "sel", "type": "prep.select", "config": {}}
    runner.run(_flow("f", [_source("ler"), sel], [("ler", "sel")]))
    moved = [
        {
            **_source("ler", "Outro nome"),
            "x": 400,
            "y": 90,
            "config": {"dataset": "vendas.csv", "limit_seconds": 30},
        },
        {**sel, "label": "Colunas", "config": {"limit_memory_mb": 2048, "isolate": False}},
    ]
    report = runner.run(_flow("f", moved, [("ler", "sel")]))
    assert {k: r.status for k, r in report.node_results.items()} == {"ler": "cached", "sel": "cached"}
    assert reads == ["vendas.csv"]


def test_a_read_that_changed_in_the_other_flow_is_not_reused(tmp_path: Path, reads: list[str]) -> None:
    """O fluxo A leu com umas opções e depois trocou o próprio resultado (outras opções): o B, com as opções de antes,
    não pode receber a tabela nova do A."""
    runner = _runner(tmp_path)
    runner.run(_flow("aba1", [_source("ler")]))
    skip = {**_source("ler"), "config": {"dataset": "vendas.csv", "skip_rows": 100}}
    runner.run(_flow("aba1", [skip]))  # o A agora tem outra tabela
    report = runner.run(_flow("aba2", [_source("ler")]))
    assert report.node_results["ler"].anchors["out"].row_count == 500
    assert reads == ["vendas.csv", "vendas.csv", "vendas.csv"]
