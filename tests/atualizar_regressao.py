"""Atualiza ``tests/data/regressao_0_4_1.json`` só nas saídas que mudaram de propósito, e lista cada uma.

    PRODATA_UPDATE_REGRESSAO=1 uv run pytest tests/atualizar_regressao.py -s

Use só quando um resultado mudar de propósito, e diga o motivo no commit (como pede ``test_regression_041.py``).
Roda como teste para ter a mesma pasta de dados e as mesmas APIs de exemplo dos testes.
"""

from __future__ import annotations

import json
import os

import pytest

from prodata.domain.workflow import Workflow
from prodata.engine.runner import WorkflowRunner
from test_regression_041 import BASELINE, DATA, FLOWS, digest


@pytest.mark.skipif(not os.environ.get("PRODATA_UPDATE_REGRESSAO"), reason="só para atualizar a referência")
def test_update_baseline(runner: WorkflowRunner) -> None:
    changed: list[str] = []
    for flow, file in FLOWS.items():
        workflow = Workflow.model_validate(json.loads((DATA / file).read_text(encoding="utf-8")))
        runner.run(workflow)
        for node_id, expected in BASELINE["flows"][flow].items():
            for port, old in expected["ports"].items():
                new = digest(runner.cache.table(workflow.id, node_id, port))
                if new != old:
                    old.update(new)  # no lugar: a ordem das chaves do arquivo não muda
                    changed.append(f"{flow}: {node_id}[{port}]")
    text = json.dumps(BASELINE, indent=1, ensure_ascii=False).replace(
        "\n", "\r\n"
    )  # como o arquivo foi gerado
    (DATA / "regressao_0_4_1.json").write_bytes(text.encode("utf-8"))
    print("\nSaídas atualizadas:", *changed, sep="\n  ")
