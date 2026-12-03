"""O modo do fluxo (spec 053, T04: RF-5302, RF-5303, RF-5311): Automático pela estimativa, o botão do grande volume
na pergunta de memória e a sugestão do limite de memória."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from fastapi.testclient import TestClient

from prodata.domain.execution import NodeResult
from prodata.domain.workflow import Workflow
from prodata.engine import large_mode, limits
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.nodes import io_sources

ROWS = 150_000
SMALL = 1024 * 1024  # memória para os resultados: o CSV de referência não cabe


def _table() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "id": range(ROWS),
            "uf": [("SP", "RJ", "MG", "BA")[i % 4] for i in range(ROWS)],
            "valor": [i * 1.5 for i in range(ROWS)],
            "obs": [f"observação número {i}" for i in range(ROWS)],
        }
    )


def _runner(tmp: Path, memory_bytes: int = 0) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**31)
    buf = io.BytesIO()
    _table().write_csv(buf, separator=";")
    store.save("vendas.csv", io.BytesIO(buf.getvalue()))
    xlsx = io.BytesIO()
    _table().head(40_000).write_excel(xlsx)
    store.save("vendas.xlsx", io.BytesIO(xlsx.getvalue()))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache", memory_bytes=memory_bytes), store, tmp / "exp")


def _flow(mode: str, dataset: str = "vendas.csv") -> Workflow:
    """Ler → resumir por UF: o Summarize lê em partes, então o grande volume roda inteiro."""
    return Workflow.model_validate(
        {
            "id": f"modo_{mode}",
            "name": "Modo",
            "nodes": [
                {"id": "fonte", "type": "io.input_data", "label": "Vendas", "config": {"dataset": dataset}},
                {
                    "id": "resumo",
                    "type": "transform.summarize",
                    "config": {"group_by": ["uf"], "aggregations": [{"agg": "count_all"}]},
                },
            ],
            "edges": [
                {
                    "id": "e1",
                    "source": "fonte",
                    "sourceHandle": "out",
                    "target": "resumo",
                    "targetHandle": "in",
                }
            ],
            "execution": {"mode": mode},
        }
    )


def test_auto_uses_big_volume_when_a_source_does_not_fit(tmp_path: Path) -> None:
    """RF-5311: no Automático, a fonte que não cabe faz o fluxo inteiro rodar no grande volume, sem perguntar; o
    relatório e o Log dizem por quê."""
    runner = _runner(tmp_path, SMALL)
    report = runner.run(_flow("auto"))
    assert all(r.status == "executed" for r in report.node_results.values()), report.node_results
    assert report.node_results["resumo"].anchors["out"].row_count == 4
    assert report.run_mode["mode"] == "large" and report.run_mode["setting"] == "auto"
    assert (
        "Vendas deve ler cerca de" in report.run_mode["reason"]
        and "grande volume" in report.run_mode["reason"]
    )
    line = [entry for entry in report.logs if entry.node_name == "Modo de execução"]
    assert len(line) == 1 and line[0].message == report.run_mode["reason"]


def test_auto_stays_in_memory_when_everything_fits(tmp_path: Path) -> None:
    report = _runner(tmp_path).run(_flow("auto"))
    assert report.run_mode == {
        "mode": "memory",
        "setting": "auto",
        "reason": "",
        "profile": "balanced",
        "profile_setting": "program",
    }
    assert not [entry for entry in report.logs if entry.node_name == "Modo de execução"]


def test_unattended_auto_decides_the_same_way(tmp_path: Path) -> None:
    """RF-5303: sem ninguém olhando, o modo do fluxo; no Automático, a mesma decisão pela estimativa."""
    report = _runner(tmp_path, SMALL).run(_flow("auto"), unattended=True)
    assert report.run_mode["mode"] == "large"
    assert report.node_results["resumo"].status == "executed"


def test_memory_mode_asks_with_the_big_volume_button(tmp_path: Path) -> None:
    """RF-5302: no modo memória, a pergunta oferece o grande volume quando a fonte lê em partes (CSV)."""
    report = _runner(tmp_path, SMALL).run(_flow("memory"))
    ask = report.node_results["fonte"].extra["pergunta_memoria"]
    assert ask["grande_volume"] is True
    assert report.run_mode["mode"] == "memory"


def test_excel_question_has_no_big_volume_button(tmp_path: Path) -> None:
    """O Excel é lido inteiro também no grande volume: o botão não ajudaria e não aparece."""
    runner = _runner(tmp_path, 256 * 1024)
    for mode in ("memory", "large"):
        result = runner.run(_flow(mode, "vendas.xlsx")).node_results["fonte"]
        assert result.status == "error", mode
        ask = result.extra["pergunta_memoria"]
        assert ask["grande_volume"] is False, mode
        assert "modo grande volume" not in (result.error or ""), mode


def test_big_volume_answer_runs_without_asking(tmp_path: Path) -> None:
    """A resposta Usar o modo grande volume (o mesmo fluxo com o modo trocado): lê em partes, sem a pergunta."""
    report = _runner(tmp_path, SMALL).run(_flow("large"))
    assert report.node_results["fonte"].status == "executed"
    assert "pergunta_memoria" not in report.node_results["fonte"].extra
    assert report.run_mode == {
        "mode": "large",
        "setting": "large",
        "reason": "",
        "profile": "balanced",
        "profile_setting": "program",
    }


def test_the_source_is_estimated_once_per_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """O Automático estima antes de decidir; a caixa usa a mesma estimativa (a contagem do banco não roda duas
    vezes)."""
    calls: list[str] = []
    real = io_sources._estimate_input

    def counted(ctx: Any, cfg: Any) -> Any:
        calls.append(ctx.node_id)
        return real(ctx, cfg)

    monkeypatch.setattr(io_sources, "_estimate_input", counted)
    report = _runner(tmp_path, 64 * 2**20).run(_flow("auto"))
    assert report.node_results["fonte"].status == "executed"
    assert calls == ["fonte"]


def test_memory_limit_hint_suggests_big_volume_only_outside_it() -> None:
    """A sugestão do limite de memória volta a citar o grande volume; no fluxo que já roda nele, não."""
    hit = limits.memory_error(1024, peak_bytes=2**31).extra_dict()

    def result() -> NodeResult:
        return NodeResult(status="error", error="x", extra={"limit_hit": dict(hit["limit_hit"])})

    outside = large_mode.fit_hint(result(), {"mode": "memory"})
    inside = large_mode.fit_hint(result(), {"mode": "large"})
    assert "modo grande volume" in outside.extra["limit_hit"]["hint"]
    assert inside.extra["limit_hit"]["hint"] == limits.MEMORY_HINT
    assert "grande volume" not in limits.MEMORY_HINT


def test_api_answer_and_whole_table_list(client: TestClient) -> None:
    """``modo`` vale só para a execução; a lista das caixas que precisam da tabela inteira inclui as dos laços."""
    wf = {
        "id": "modo_api",
        "name": "Modo",
        "nodes": [
            {"id": "a", "type": "io.text_input", "config": {"columns": ["x"], "rows": [["1"], ["2"]]}},
            {
                "id": "mr",
                "type": "prep.multirow",
                "config": {"recipe": "diff", "base": "x", "column": "d"},
            },
        ],
        "edges": [{"id": "e", "source": "a", "sourceHandle": "out", "target": "mr", "targetHandle": "in"}],
        "execution": {"mode": "memory"},
    }
    report = client.post("/api/execute", json={"workflow": wf, "modo": "large"}).json()
    assert report["run_mode"]["mode"] == "large" and report["run_mode"]["setting"] == "large"
    plain = client.post("/api/execute", json={"workflow": wf}).json()
    assert plain["run_mode"]["setting"] == "memory"  # a resposta não ficou no fluxo
    boxes = client.post("/api/execute/grande-volume", json={"workflow": wf}).json()["boxes"]
    assert [b["node_id"] for b in boxes] == ["mr"] and boxes[0][
        "reason"
    ] == "Esta ferramenta ainda não lê em partes."
    assert client.post("/api/execute", json={"workflow": wf, "modo": "turbo"}).status_code == 422
