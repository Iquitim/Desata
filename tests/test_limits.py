"""Spec 052 T04: limites de tempo e de memória por fluxo e por caixa (RF-5231..5234, CA-03)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from prodata.cli import _scheduled_limit
from prodata.domain.execution_settings import SCHEDULED_DEFAULT_SECONDS, ExecutionSettings
from prodata.domain.workflow import Workflow
from prodata.engine import isolated, limits
from prodata.engine.cache import ResultCache
from prodata.engine.metrics import Reading
from prodata.engine.runner import WorkflowRunner
from prodata.errors import NotFoundError
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY
from prodata.nodes.base import EXECUTION_CONFIG_FIELDS
from prodata.scheduling.model import Schedule, ScheduleOptions

# ------------------------------------------------------------------ RF-5231 e RF-5232: modelo e campos Avançado


def test_workflow_execution_omitted_when_default_and_kept_when_custom() -> None:
    """RF-5231: Workflow.execution fica fora do arquivo quando está no padrão."""
    wf = Workflow.model_validate({"id": "lim", "nodes": [], "edges": []})
    assert wf.execution.is_default()
    assert "execution" not in wf.model_dump()
    assert "execution" not in wf.model_dump_json()

    custom = Workflow.model_validate(
        {
            "id": "lim2",
            "execution": {"limit_seconds": 600, "limit_memory_mb": 2048, "mode": "large", "profile": "low"},
            "nodes": [],
            "edges": [],
        }
    )
    dumped = custom.model_dump()
    assert dumped["execution"] == {
        "limit_seconds": 600,
        "limit_memory_mb": 2048,
        "mode": "large",
        "profile": "low",
    }
    # Voltar para o padrão tira do arquivo de novo.
    reset = custom.model_copy(update={"execution": ExecutionSettings()})
    assert "execution" not in reset.model_dump()


def test_every_tool_exposes_execution_fields_last_in_advanced() -> None:
    """RF-5232: Tempo máximo, Memória máxima e Rodar isolada no Avançado de cada caixa, sempre por último."""
    for tool_type, spec in REGISTRY.items():
        fields = spec.describe()["config_fields"]
        names = [f["name"] for f in fields]
        assert tuple(names[-3:]) == EXECUTION_CONFIG_FIELDS, tool_type
        for field in fields[-3:]:
            assert field.get("group") == "Avançado", (tool_type, field["name"])


def test_node_limits_override_workflow_limits() -> None:
    """RF-5232: limites da caixa valem mais que os do fluxo."""
    wf = Workflow.model_validate(
        {
            "id": "prec",
            "execution": {"limit_seconds": 300, "limit_memory_mb": 2048},
            "nodes": [],
            "edges": [],
        }
    )
    cfg_default = REGISTRY["prep.sort"].config()
    cfg_custom = REGISTRY["prep.sort"].config(limit_seconds=900, limit_memory_mb=512)

    assert limits.node_memory_limit(wf, cfg_default) == (2048, "workflow")
    assert limits.node_memory_limit(wf, cfg_custom) == (512, "node")

    now = time.perf_counter()
    _, rep_def, scope_def = limits.node_time_limit(wf, cfg_default, now)
    assert (rep_def, scope_def) == (300, "workflow")
    rem_custom, rep_custom, scope_custom = limits.node_time_limit(wf, cfg_custom, now)
    assert (rem_custom, rep_custom, scope_custom) == (900.0, 900, "node")


def test_scheduled_default_is_two_hours_and_configurable(tmp_path: Path) -> None:
    """RF-5233: na tela sem limite; agendada 2 h por padrão, personalizável pelo agendamento."""
    assert ScheduleOptions().limit_seconds == SCHEDULED_DEFAULT_SECONDS == 7200
    assert _scheduled_limit(None, None) == 0  # type: ignore[arg-type]

    class FakeStore:
        def __init__(self, item: Schedule | None) -> None:
            self._item = item

        def get(self, _sid: str) -> Schedule:
            if self._item is None:
                raise NotFoundError("missing")
            return self._item

    class FakeServices:
        def __init__(self, item: Schedule | None) -> None:
            self.schedules = type("S", (), {"store": FakeStore(item)})()

    # Agendamento ausente/não lido: cai no padrão seguro de 2 h.
    assert _scheduled_limit(FakeServices(None), "a1b2c3d4") == 7200  # type: ignore[arg-type]

    # Agendamento com limite próprio de 30 min.
    item = Schedule.model_validate(
        {
            "id": "a1b2c3d4",
            "workflow_id": "wf1",
            "name": "Diário",
            "created_at": "2026-11-29T08:00:00",
            "options": {"limit_seconds": 1800},
        }
    )
    assert _scheduled_limit(FakeServices(item), "a1b2c3d4") == 1800  # type: ignore[arg-type]


# ------------------------------------------------------------------ RF-5234: mensagens e enforcement no processo principal


def test_limit_error_messages_match_spec() -> None:
    """RF-5234: mensagens exatas com número, pico (com '~' quando aproximado) e sugestão."""
    mem_exact = limits.memory_error(2048, peak_bytes=int(2.3 * 2**30), scope="workflow", exact=True)
    assert mem_exact.message == "Passou do limite de memória de 2 GB (pico 2,3 GB)."
    assert mem_exact.extra_dict()["limit_hit"]["scope"] == "workflow"
    assert mem_exact.extra_dict()["limit_hit"]["peak_exact"] is True
    assert (
        "modo grande volume" in mem_exact.hint.lower()
    )  # spec 053: volta a sugestão (fora do grande volume)
    assert "aumente o limite" in mem_exact.hint.lower()

    mem_approx = limits.memory_error(2048, peak_bytes=int(2.3 * 2**30), scope="node", exact=False)
    assert mem_approx.message == "Passou do limite de memória de 2 GB (pico ~2,3 GB)."
    assert mem_approx.extra_dict()["limit_hit"]["peak_exact"] is False

    tm = limits.time_error(600, scope="node")
    assert tm.message == "Passou do tempo máximo de 10 min."
    assert tm.extra_dict()["limit_hit"]["scope"] == "node"
    assert "grande volume" not in tm.hint.lower()
    assert limits.time_error(7200).message == "Passou do tempo máximo de 2 h."


def _chain_flow(node_cfg: dict[str, Any] | None = None, execution: dict[str, Any] | None = None) -> Workflow:
    data: dict[str, Any] = {
        "id": "lim_main",
        "name": "Limites",
        "nodes": [
            {
                "id": "a",
                "type": "io.text_input",
                "config": {"table": {"columns": ["x"], "rows": [["1"], ["2"]]}},
            },
            {"id": "b", "type": "prep.select", "config": node_cfg or {}},
            {"id": "c", "type": "prep.select", "config": {}},
        ],
        "edges": [
            {"id": "e1", "source": "a", "sourceHandle": "out", "target": "b", "targetHandle": "in"},
            {"id": "e2", "source": "b", "sourceHandle": "out", "target": "c", "targetHandle": "in"},
        ],
    }
    if execution:
        data["execution"] = execution
    return Workflow.model_validate(data)


def test_main_process_memory_limit_compares_delta_not_program_total(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5234: no processo principal (limite do fluxo) compara a subida da caixa (peak_delta), com '~' na mensagem."""
    gb = 2**30
    # Programa já ocupa 1 GB; a caixa só subiu 200 MB (< limite de 500 MB) → não pode falhar.
    monkeypatch.setattr(runner.sampler, "stop", lambda: Reading(gb, int(1.2 * gb), 0.1, 0.2))
    wf_ok = _chain_flow(execution={"limit_memory_mb": 500})
    rep_ok = runner.run(wf_ok)
    assert rep_ok.node_results["b"].status == "executed", rep_ok.node_results["b"].error
    assert "isolada" not in rep_ok.node_results["b"].extra
    assert rep_ok.node_results["c"].status == "executed"

    # Programa já ocupa 1 GB; a caixa subiu 2,3 GB (> limite de 2 GB do fluxo) → a caixa 'a' falha mostrando pico ~2,3 GB.
    runner.cache.clear_workflow("lim_main")
    delta = int(2.3 * gb)
    monkeypatch.setattr(runner.sampler, "stop", lambda: Reading(gb, gb + delta, 0.1, 0.2))
    wf_fail = _chain_flow(execution={"limit_memory_mb": 2048})
    report = runner.run(wf_fail)
    res_a = report.node_results["a"]
    assert res_a.status == "error"
    assert res_a.error == "Passou do limite de memória de 2 GB (pico ~2,3 GB)."
    hit = res_a.extra["limit_hit"]
    assert hit["kind"] == "memory" and hit["scope"] == "workflow"
    assert hit["peak_bytes"] == delta and hit["peak_exact"] is False
    assert runner.cache.get("lim_main", "a") is None  # não fica cacheada como válida
    assert report.node_results["b"].status == "skipped"
    assert report.node_results["c"].status == "skipped"


def test_main_process_memory_limit_real_small_box_with_loaded_ram(runner: WorkflowRunner) -> None:
    """Teste real (sem simulação): caixa pequena no processo principal com limite do fluxo baixo não falha com >150 MB em RAM."""
    from prodata.engine.metrics import process_memory

    # Mantém um bloco grande alocado em RAM para o processo ficar bem acima do limite de 80 MB do fluxo.
    ballast = bytearray(180 * 2**20)
    for i in range(0, len(ballast), 4096):  # toca as páginas para entrarem no conjunto de trabalho (RSS)
        ballast[i] = 1
    assert process_memory() > 150 * 2**20
    wf = Workflow.model_validate(
        {
            "id": "lim_real",
            "execution": {"limit_memory_mb": 80},
            "nodes": [
                {
                    "id": "a",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["v"], "rows": [["2"], ["1"]]}},
                },
                {
                    "id": "s",
                    "type": "prep.sort",
                    "config": {"sorts": [{"column": "v"}]},
                },
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "s", "targetHandle": "in"}
            ],
        }
    )
    report = runner.run(wf)
    assert len(ballast) > 0  # garante que o bloco permaneceu vivo durante toda a execução
    assert report.node_results["s"].status == "executed", report.node_results["s"].error
    assert "isolada" not in report.node_results["s"].extra  # limite do fluxo não isola


def test_node_own_limit_auto_isolates_only_isolatable_types(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5211 e RF-5232: limite próprio na caixa isola se o tipo puder; sem limite ou limite do fluxo não isola;
    Output Data, laços, modelos, Compare Runs e fontes continuam no processo principal."""
    import polars as pl

    small = {"in": pl.DataFrame({"v": [1, 2]})}
    sort_spec = REGISTRY["prep.sort"]
    assert isolated.can_isolate(sort_spec)
    assert sort_spec.describe()["can_isolate"] is True
    # Com limite próprio → isola; sem limite próprio → não isola.
    assert isolated.should_isolate(
        "prep.sort", sort_spec, small, False, free_bytes=8 * 2**30, has_node_limit=True
    )
    assert not isolated.should_isolate(
        "prep.sort", sort_spec, small, False, free_bytes=8 * 2**30, has_node_limit=False
    )

    # Tipos que NÃO podem ser isolados ficam sempre no processo principal mesmo com limite próprio.
    non_iso = [
        "io.output_data",
        "io.input_data",
        "io.text_input",
        "io.api_loop",
        "flow.loop_start",
        "flow.loop_end",
        "flow.subflow",
        "ml.automl_trainer",
        "ml.predictor",
        "ml.model_input",
        "control.compare_runs",
    ]
    for tool_type in non_iso:
        spec = REGISTRY[tool_type]
        assert not isolated.can_isolate(spec), tool_type
        assert spec.describe()["can_isolate"] is False, tool_type
        assert not isolated.should_isolate(tool_type, spec, small, False, force=True, has_node_limit=True), (
            tool_type
        )

    # Confere no WorkflowRunner (sem abrir processo): espiando worker_of.
    called: list[str] = []

    class FakeWorker:
        def run(
            self,
            node_type: str,
            config: dict[str, Any],
            inputs: dict[str, pl.DataFrame],
            *_a: Any,
            **_kw: Any,
        ) -> Any:
            called.append(node_type)
            spec = REGISTRY[node_type]
            from prodata.nodes.base import NodeContext

            out = spec.run(
                NodeContext(inputs, {}, runner.datasets, runner.exports_dir),
                spec.config.model_validate(config),
            )
            return out.tables, out.extra, 1024, 512

    monkeypatch.setattr(isolated, "worker_of", lambda _r: FakeWorker())
    monkeypatch.setattr(isolated, "free_memory", lambda: 16 * 2**30)

    # 1. Sem limite → não isola.
    called.clear()
    runner.run(_chain_flow())
    assert called == []

    # 2. Limite do fluxo inteiro → não isola.
    called.clear()
    runner.cache.clear_workflow("lim_main")
    runner.run(_chain_flow(execution={"limit_seconds": 60, "limit_memory_mb": 512}))
    assert called == []

    # 3. Limite próprio de tempo na caixa b → isola só b.
    called.clear()
    runner.cache.clear_workflow("lim_main")
    rep_t = runner.run(_chain_flow(node_cfg={"limit_seconds": 60}))
    assert called == ["prep.select"]
    assert "isolada" in rep_t.node_results["b"].extra and "isolada" not in rep_t.node_results["c"].extra

    # 4. Limite próprio de memória na caixa b → isola só b.
    called.clear()
    runner.cache.clear_workflow("lim_main")
    rep_m = runner.run(_chain_flow(node_cfg={"limit_memory_mb": 512}))
    assert called == ["prep.select"]
    assert "isolada" in rep_m.node_results["b"].extra

    # 5. Output Data com limite próprio → continua no processo principal.
    called.clear()
    wf_out = Workflow.model_validate(
        {
            "id": "lim_out",
            "nodes": [
                {
                    "id": "a",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["x"], "rows": [["1"]]}},
                },
                {
                    "id": "out",
                    "type": "io.output_data",
                    "config": {
                        "filename": "lim_out.csv",
                        "format": "csv",
                        "if_exists": "replace",
                        "limit_seconds": 30,
                        "limit_memory_mb": 256,
                    },
                },
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "out", "targetHandle": "in"}
            ],
        }
    )
    rep_out = runner.run(wf_out)
    assert rep_out.node_results["out"].status == "executed", rep_out.node_results["out"].error
    assert called == [] and "isolada" not in rep_out.node_results["out"].extra


def test_main_process_time_limit_workflow_and_node_override(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5232 e RF-5234: tempo máximo do fluxo para as seguintes; limite da caixa vale mais que o do fluxo."""
    orig = isolated.run_node

    def slow(r: Any, wf: Any, node: Any, spec: Any, cfg: Any, ctx: Any, **kw: Any) -> Any:
        if node.id == "b":
            time.sleep(1.1)
        return orig(r, wf, node, spec, cfg, ctx, **kw)

    monkeypatch.setattr(isolated, "run_node", slow)

    # Limite de 1 s no fluxo: b estoura, c fica skipped com o motivo do tempo máximo.
    wf_flow = _chain_flow(execution={"limit_seconds": 1})
    rep_flow = runner.run(wf_flow)
    assert rep_flow.node_results["b"].status == "error"
    assert rep_flow.node_results["b"].error == "Passou do tempo máximo de 1 s."
    assert rep_flow.node_results["b"].extra["limit_hit"]["scope"] == "workflow"
    assert rep_flow.node_results["c"].status == "skipped"
    assert "tempo máximo" in (rep_flow.node_results["c"].error or "")

    # Caixa b com limite próprio de 10 s vale mais que o limite de 1 s do fluxo (b passa; c vê o do fluxo).
    # Aqui desliga o isolamento para conferir a precedência no processo principal sem abrir subprocesso.
    monkeypatch.setattr(isolated, "should_isolate", lambda *_a, **_kw: False)
    runner.cache.clear_workflow("lim_main")
    wf_override = _chain_flow(node_cfg={"limit_seconds": 10}, execution={"limit_seconds": 1})
    rep_over = runner.run(wf_override)
    assert rep_over.node_results["b"].status == "executed"
    assert rep_over.node_results["c"].status == "error"
    assert rep_over.node_results["c"].error == "Passou do tempo máximo de 1 s."


def test_loop_stops_between_turns_on_workflow_time_limit(runner: WorkflowRunner) -> None:
    """RF-5234: laço confere o tempo máximo do fluxo entre uma volta e outra."""
    wf = Workflow.model_validate(
        {
            "id": "lim_loop",
            "execution": {"limit_seconds": 1},
            "nodes": [
                {
                    "id": "src",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["v"], "rows": [["1"]]}},
                },
                {
                    "id": "ini",
                    "type": "flow.loop_start",
                    "config": {"mode": "range", "start": "1", "end": "5000", "max_iterations": 5000},
                },
                {
                    "id": "f",
                    "type": "prep.formula",
                    "config": {
                        "formulas": [
                            {"target": "new", "column": "k", "type": "Auto", "expression": "[#volta]"}
                        ]
                    },
                },
                {"id": "fim", "type": "flow.loop_end", "config": {"start": "ini", "output": "last"}},
            ],
            "edges": [
                {"id": "e1", "source": "src", "sourceHandle": "out", "target": "ini", "targetHandle": "in"},
                {"id": "e2", "source": "ini", "sourceHandle": "out", "target": "f", "targetHandle": "in"},
                {"id": "e3", "source": "f", "sourceHandle": "out", "target": "fim", "targetHandle": "in"},
            ],
        }
    )
    report = runner.run(wf)
    assert report.node_results["fim"].status == "error"
    assert report.node_results["fim"].error == "Passou do tempo máximo de 1 s."
    assert report.node_results["fim"].extra["limit_hit"]["scope"] == "workflow"


# ------------------------------------------------------------------ RF-5234 / CA-03: caixa isolada (tempo e memória)


@pytest.mark.lento
def test_isolated_node_time_limit_kills_process(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5232 e RF-5234: caixa isolada com Tempo máximo é encerrada ao estourar o relógio."""
    exports = tmp_path / "exports"
    exports.mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, exports)
    try:
        wf = Workflow.model_validate(
            {
                "id": "iso_time",
                "nodes": [
                    {
                        "id": "a",
                        "type": "io.text_input",
                        "config": {"table": {"columns": ["v"], "rows": [["1"]]}},
                    },
                    {
                        "id": "x",
                        "type": "transform.sql_query",
                        "config": {
                            "sql": "SELECT COUNT(*) AS n FROM range(4000000000) t(i) WHERE i % 7 = 3",
                            "limit_seconds": 1,
                        },
                    },
                ],
                "edges": [
                    {"id": "e1", "source": "a", "sourceHandle": "out", "target": "x", "targetHandle": "in"}
                ],
            }
        )
        t0 = time.perf_counter()
        report = runner.run(wf)
        assert time.perf_counter() - t0 < 15
        res = report.node_results["x"]
        assert res.status == "error"
        assert res.error == "Passou do tempo máximo de 1 s."
        assert res.extra["limit_hit"]["kind"] == "time" and res.extra["limit_hit"]["scope"] == "node"
    finally:
        worker = getattr(runner, "_isolated", None)
        if worker is not None:
            worker.close()


@pytest.mark.lento
def test_isolated_node_memory_limit_ca03_keeps_program_alive(tmp_path: Path, store: DatasetStore) -> None:
    """CA-03: teto de memória na caixa isolada para a caixa com pico e sugestão; o programa segue funcionando."""
    exports = tmp_path / "exports"
    exports.mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, exports)
    try:
        wf = Workflow.model_validate(
            {
                "id": "iso_mem",
                "nodes": [
                    {
                        "id": "a",
                        "type": "io.text_input",
                        "config": {"table": {"columns": ["v"], "rows": [["1"]]}},
                    },
                    {
                        "id": "x",
                        "type": "transform.sql_query",
                        "config": {
                            "sql": "SELECT * FROM range(400000000) t(i) ORDER BY random()",
                            "isolate": True,
                            "limit_memory_mb": 350,
                        },
                    },
                ],
                "edges": [
                    {"id": "e1", "source": "a", "sourceHandle": "out", "target": "x", "targetHandle": "in"}
                ],
            }
        )
        report = runner.run(wf)
        res = report.node_results["x"]
        assert res.status == "error"
        assert "Passou do limite de memória de 350 MB" in (res.error or ""), res.error
        hit = res.extra["limit_hit"]
        assert hit["kind"] == "memory" and hit["scope"] == "node" and hit["peak_exact"] is True
        assert "aumente o limite" in hit["hint"].lower()

        # O programa continua aberto e executa normalmente logo depois.
        ok_wf = Workflow.model_validate(
            {
                "id": "iso_ok",
                "nodes": [
                    {
                        "id": "a",
                        "type": "io.text_input",
                        "config": {"table": {"columns": ["v"], "rows": [["1"], ["2"]]}},
                    },
                    {
                        "id": "s",
                        "type": "prep.sort",
                        "config": {"sorts": [{"column": "v", "descending": True}], "isolate": True},
                    },
                ],
                "edges": [
                    {"id": "e1", "source": "a", "sourceHandle": "out", "target": "s", "targetHandle": "in"}
                ],
            }
        )
        ok_rep = runner.run(ok_wf)
        assert ok_rep.node_results["s"].status == "executed"
    finally:
        worker = getattr(runner, "_isolated", None)
        if worker is not None:
            worker.close()


def _small_flow(box: dict[str, Any]) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "iso_small",
            "nodes": [
                {
                    "id": "a",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["v"], "rows": [["1"], ["2"]]}},
                },
                {"id": "s", **box},
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "s", "targetHandle": "in"}
            ],
        }
    )


@pytest.mark.lento
def test_box_memory_limit_counts_only_what_the_box_uses(tmp_path: Path, store: DatasetStore) -> None:
    """RF-5213: a caixa com limite próprio vai para o processo separado; o limite vale para o que ela usar, não para
    o Python e as bibliotecas já carregados nele. Uma caixa de 2 linhas passa com 100 MB; a que precisa de GBs para
    sem mostrar um pico menor que o limite; e o processo segue servindo as caixas seguintes."""
    exports = tmp_path / "exports"
    exports.mkdir()
    runner = WorkflowRunner(ResultCache(tmp_path / "cache"), store, exports)
    sort = {"type": "prep.sort", "config": {"sorts": [{"column": "v"}], "limit_memory_mb": 100}}
    try:
        for box in (
            sort,
            {
                "type": "transform.sql_query",
                "config": {"sql": "SELECT * FROM input_1", "limit_memory_mb": 100},
            },
        ):
            runner.cache.clear_workflow("iso_small")
            res = runner.run(_small_flow(box)).node_results["s"]
            assert res.status == "executed", res.error
            assert "isolada" in res.extra  # foi mesmo para o processo separado

        runner.cache.clear_workflow("iso_small")
        big = {
            "type": "transform.sql_query",
            "config": {
                "sql": "SELECT i, md5(i::VARCHAR) AS h FROM range(60000000) t(i) ORDER BY h",
                "limit_memory_mb": 300,
            },
        }
        res = runner.run(_small_flow(big)).node_results["s"]
        assert res.status == "error" and "Passou do limite de memória de 300 MB" in (res.error or ""), (
            res.error
        )
        peak = res.extra["limit_hit"]["peak_bytes"]
        assert peak == 0 or peak >= 300 * 2**20  # nunca "pico" menor que o limite

        runner.cache.clear_workflow("iso_small")
        assert runner.run(_small_flow(sort)).node_results["s"].status == "executed"
    finally:
        worker = getattr(runner, "_isolated", None)
        if worker is not None:
            worker.close()
