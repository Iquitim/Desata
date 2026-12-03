"""Perfis de execução e memória para os resultados (spec 054, T06 e T06b: RF-5431..5435)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from fastapi.testclient import TestClient

from prodata.domain.workflow import Workflow
from prodata.engine import parallel, profiles
from prodata.engine.cache import NodeEntry, ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.errors import InvalidInputError
from prodata.ingestion import DatasetStore
from prodata.services.perf_settings import PerfSettings

GB = 2**30


def test_profiles_on_this_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(profiles, "cores", lambda: 16)
    assert [profiles.max_parallel(p) for p in ("balanced", "high", "low")] == [4, 15, 1]
    assert [profiles.results_memory(p, 64 * GB) for p in ("balanced", "high", "low")] == [
        16 * GB,
        32 * GB,
        8 * GB,
    ]
    monkeypatch.setattr(profiles, "cores", lambda: 2)
    assert profiles.max_parallel("balanced") == 2 and profiles.max_parallel("high") == 1


def test_results_memory_comes_from_the_variable_then_custom_then_profile(tmp_path: Path) -> None:
    """RF-5435: a variável vale mais que tudo; o personalizado, mais que o perfil; Voltar ao do perfil desfaz."""
    perf = PerfSettings(tmp_path / "desempenho.json", 64 * GB)
    assert perf.results_memory() == 16 * GB and perf.describe()["origem_memoria"] == "perfil"
    perf.update("high", None)
    assert perf.results_memory() == 32 * GB
    perf.update(None, 6144)
    assert perf.results_memory() == 6 * GB and perf.describe()["origem_memoria"] == "personalizado"
    perf.update(None, None, clear_custom=True)
    assert perf.results_memory() == 32 * GB
    assert json.loads((tmp_path / "desempenho.json").read_text(encoding="utf-8")) == {"perfil": "high"}
    assert PerfSettings(tmp_path / "desempenho.json", 64 * GB, env_mb=700).results_memory() == 700 * 2**20


@pytest.mark.parametrize("mb", [100, 49_153])
def test_custom_memory_stays_between_512_mb_and_75_percent(tmp_path: Path, mb: int) -> None:
    with pytest.raises(InvalidInputError, match="512 MB a 49152 MB"):
        PerfSettings(tmp_path / "d.json", 64 * GB).update(None, mb)


def test_changing_the_limit_takes_effect_now(tmp_path: Path) -> None:
    """RF-5435, CA-07: o cache solta resultados até caber no limite novo, sem reiniciar."""
    cache = ResultCache(tmp_path / "cache", memory_bytes=GB)
    table = pl.DataFrame({"x": range(300_000)})
    for node in ("a", "b", "c"):
        cache.put("f", node, NodeEntry(fingerprint=node, tables={"out": table}))
    one = int(table.estimated_size())
    freed = cache.set_limit(int(1.5 * one))
    assert cache.memory_limit == int(1.5 * one) and cache.memory_used() <= 1.5 * one and freed >= one


def _runner(tmp: Path) -> WorkflowRunner:
    store = DatasetStore(tmp / "ds", max_bytes=2**31)
    store.save("vendas.csv", io.BytesIO(b"id;uf\n" + b"".join(f"{i};SP\n".encode() for i in range(5000))))
    (tmp / "exp").mkdir(exist_ok=True)
    return WorkflowRunner(ResultCache(tmp / "cache"), store, tmp / "exp")


def _flow(profile: str = "balanced", mode: str = "auto") -> Workflow:
    return Workflow.model_validate({
        "id": "perfil", "name": "Perfil", "execution": {"profile": profile, "mode": mode},
        "nodes": [{"id": "ler", "type": "io.input_data", "config": {"dataset": "vendas.csv"}},
                  {"id": "sel", "type": "prep.select", "config": {}}],
        "edges": [{"id": "e", "source": "ler", "sourceHandle": "out", "target": "sel", "targetHandle": "in"}],
    })  # fmt: skip


def test_each_profile_sets_how_many_boxes_run_together(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(profiles, "cores", lambda: 16)
    assert parallel.max_parallel(_flow("low"), {}) == 1
    assert parallel.max_parallel(_flow("high"), {}) == 15


def test_low_consumption_uses_big_volume_above_100_mb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5431: no Baixo consumo, o Automático passa para o grande volume quando a fonte passa de 100 MB."""
    monkeypatch.setattr(profiles, "LOW_LARGE_BYTES", 1000)  # a fonte do teste tem dezenas de KB
    runner = _runner(tmp_path)
    low = runner.run(_flow("low"))
    assert low.run_mode["mode"] == "large" and low.run_mode["profile"] == "low"
    assert "perfil Baixo consumo" in low.run_mode["reason"]
    assert runner.run(_flow("balanced")).run_mode["mode"] == "memory"


def test_the_program_profile_applies_on_screen_and_the_flow_profile_wins(client: TestClient) -> None:
    """RF-5432: na tela, o fluxo sem perfil próprio usa o do programa; o do fluxo vale mais; o histórico guarda."""
    assert client.put("/api/desempenho", json={"perfil": "low"}).json()["perfil"] == "low"
    flow: dict[str, Any] = {
        "id": "perfil_api", "name": "Perfil",
        "nodes": [{"id": "a", "type": "io.text_input", "config": {"columns": ["x"], "rows": [["1"]]}}], "edges": [],
    }  # fmt: skip
    mode = client.post("/api/execute", json={"workflow": flow}).json()["run_mode"]
    assert (mode["profile"], mode["profile_setting"]) == ("low", "program")
    own = {**flow, "execution": {"profile": "high"}}
    assert client.post("/api/execute", json={"workflow": own}).json()["run_mode"]["profile"] == "high"
    rows = client.get("/api/workflows/perfil_api/historico").json()
    assert sorted(r["perfil"] for r in rows) == ["high", "low"]  # uma execução em cada perfil


def test_put_changes_the_cache_limit_at_once(client: TestClient) -> None:
    info = client.put("/api/desempenho", json={"memoria_resultados_mb": 1024}).json()
    assert info["origem_memoria"] in ("personalizado", "variavel")
    performance = client.get("/api/performance").json()
    assert performance["limite_resultados"] == info["memoria_resultados"]
    back = client.put("/api/desempenho", json={"voltar_ao_perfil": True}).json()
    assert back["memoria_personalizada_mb"] is None


def test_the_flow_follows_the_program_unless_it_chose_a_profile(tmp_path: Path) -> None:
    """RF-5432, CA-09: O do programa (o padrão) segue o perfil do programa, também sem ninguém olhando; um perfil
    escolhido no fluxo, Equilibrado inclusive, vale mais."""
    runner = _runner(tmp_path)
    runner.program_profile = lambda: "low"
    assert Workflow.model_validate({"id": "x", "name": "x"}).execution.profile == "program"
    for unattended in (False, True):
        followed = runner.run(_flow("program"), unattended=unattended).run_mode
        assert (followed["profile"], followed["profile_setting"]) == ("low", "program")
        own = runner.run(_flow("balanced"), unattended=unattended).run_mode
        assert (own["profile"], own["profile_setting"]) == ("balanced", "balanced")


def test_the_command_line_reads_the_program_profile(tmp_path: Path) -> None:
    """CA-09: a linha de comando e o agendador montam o programa por ``build_services``, que lê desempenho.json."""
    from prodata.config import Settings
    from prodata.main import build_services

    (tmp_path / "desempenho.json").write_text('{"perfil": "low"}', encoding="utf-8")
    services = build_services(Settings(storage_dir=tmp_path))
    flow = {
        "id": "cli",
        "name": "x",
        "nodes": [{"id": "a", "type": "io.text_input", "config": {}}],
        "edges": [],
    }
    report = services.runner.run(Workflow.model_validate(flow), unattended=True)
    assert report.run_mode["profile"] == "low" and report.run_mode["profile_setting"] == "program"


def test_a_flow_on_the_program_profile_is_saved_without_execution() -> None:
    """O padrão não muda o arquivo do fluxo (nem a assinatura): O do programa fica fora do JSON."""
    flow = Workflow.model_validate({"id": "x", "name": "x", "execution": {"profile": "program"}})
    assert "execution" not in flow.model_dump()
    chosen = Workflow.model_validate({"id": "x", "name": "x", "execution": {"profile": "balanced"}})
    assert chosen.model_dump()["execution"]["profile"] == "balanced"
