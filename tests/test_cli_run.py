"""Spec 067: a execução pela linha de comando (e a agendada) não diz que deu certo quando uma caixa não executou."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prodata import cli
from prodata.domain.execution import NodeResult
from prodata.domain.workflow import Workflow

TABLE = {"table": {"columns": ["item", "valor"], "rows": [["a", "1"], ["b", "2"]]}}


def _flow(tmp_path: Path, target_handle: str) -> Path:
    flow = {
        "id": "falso_sucesso",
        "name": "Falso sucesso",
        "nodes": [
            {"id": "t", "type": "io.text_input", "label": "Tabela", "x": 0, "y": 0, "config": TABLE},
            {
                "id": "q",
                "type": "transform.sql_query",
                "label": "Dobro",
                "x": 200,
                "y": 0,
                "config": {"sql": "SELECT item, CAST(valor AS INTEGER) * 2 AS dobro FROM input_1"},
            },
            {"id": "s", "type": "transform.sql_query", "label": "Resumo", "x": 400, "y": 0,
             "config": {"sql": "SELECT COUNT(*) AS n FROM input_1"}},
        ],
        "edges": [
            {"id": "e1", "source": "t", "target": "q", "targetHandle": target_handle},
            {"id": "e2", "source": "q", "target": "s"},
        ],
    }  # fmt: skip
    path = tmp_path / "falso_sucesso.prodata.json"
    path.write_text(json.dumps(flow), encoding="utf-8")
    # O mesmo que o botão Confiar e executar faz na tela: o fluxo de fora fica liberado neste computador.
    cli._services().trust.confirm(Workflow.model_validate(flow))
    return path


@pytest.fixture(autouse=True)
def _storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRODATA_STORAGE_DIR", str(tmp_path / "dados"))
    monkeypatch.setenv("PRODATA_SECRETS_BACKEND", "memory")


def test_a_box_that_could_not_run_fails_the_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["run", str(_flow(tmp_path, "nao_existe"))])
    out = capsys.readouterr().out
    assert code == cli.FAILED
    assert "FALHOU em" in out and "0 erro(s) · 2 caixa(s) não executaram" in out
    assert "Conexão em porta inexistente [nao_existe]" in out


def test_a_good_run_keeps_the_same_summary_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["run", str(_flow(tmp_path, "in"))])
    out = capsys.readouterr().out
    assert code == cli.OK
    assert "Concluído em" in out and "· 0 erro(s) · relatório:" in out and "não executaram" not in out


def test_quiet_still_shows_the_boxes_that_could_not_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["run", str(_flow(tmp_path, "nao_existe")), "--silencioso"])
    out = capsys.readouterr().out
    assert "[não executou] Dobro: Conexão em porta inexistente" in out
    assert "[ok] Tabela" not in out


def test_the_schedule_history_records_the_failure_with_the_box_name(tmp_path: Path) -> None:
    from prodata.scheduling.store import ScheduleStore

    code = cli.main(["run", str(_flow(tmp_path, "nao_existe")), "--agendamento", "0a1b2c3d"])
    storage = tmp_path / "dados"
    last = ScheduleStore(storage / "agendamentos.json", storage / "logs" / "agendamentos.jsonl").last_runs()
    assert code == cli.FAILED
    assert last["0a1b2c3d"].status == "failed"
    assert last["0a1b2c3d"].message == "'Dobro' não executou: Conexão em porta inexistente [nao_existe]."


@pytest.mark.parametrize("mark", ["held", "stopped", "api_waiting", "export_waiting"])
def test_expected_skips_are_not_failures(mark: str) -> None:
    assert not cli.blocked(NodeResult(status="skipped", extra={mark: True}))


@pytest.mark.parametrize("status", ["executed", "cached", "error", "disabled"])
def test_only_skipped_boxes_can_be_blocked(status: str) -> None:
    assert not cli.blocked(NodeResult(status=status))  # type: ignore[arg-type]


def test_a_skip_without_an_expected_mark_is_blocked() -> None:
    assert cli.blocked(NodeResult(status="skipped", error="Entrada [1] indisponível."))
    assert cli.blocked(NodeResult(status="skipped", extra={"outra_marca": True}))
