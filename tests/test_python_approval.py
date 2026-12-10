"""Caixa Python, a ferramenta e a aprovação (spec 065, T03–T04): portas, runner, aprovação por caixa e o SQL."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prodata.domain.workflow import Workflow
from prodata.engine.runner import WorkflowRunner
from prodata.engine.sql.plan import NO_SQL, Env, build_plan
from prodata.ingestion import DatasetStore
from prodata.nodes import CATEGORIES, REGISTRY
from prodata.nodes.python_box import STARTER
from prodata.services import python_approvals as pa
from prodata.services.python_approvals import PythonApprovals
from prodata.services.trust import summary

CODE = """a, b = entrada[1], entrada[2]
saida[1] = a.join(b, on="id")
saida["contagem"] = pl.DataFrame({"n": [len(a)], "limite": [constantes["limite"]]})
"""


def _text(node_id: str, columns: list[str], rows: list[list[str]]) -> dict[str, Any]:
    table = {"columns": columns, "rows": rows}
    return {"id": node_id, "type": "io.text_input", "label": node_id, "config": {"table": table}}


def _flow(code: str = CODE, saidas: int = 3) -> Workflow:
    edge = {"sourceHandle": "out"}
    return Workflow.model_validate(
        {
            "id": "py_flow",
            "name": "Python",
            "constants": [{"name": "limite", "type": "number", "value": "10"}],
            "nodes": [
                _text("a", ["id", "x"], [["1", "p"], ["2", "q"]]),
                _text("b", ["id", "y"], [["1", "r"]]),
                {
                    "id": "py",
                    "type": "code.python",
                    "config": {"codigo": code, "saidas": saidas, "nomes": ["juntos", "contagem", ""]},
                },
                {"id": "f", "type": "prep.select", "config": {}},
            ],
            "edges": [
                {"id": "e1", "source": "a", **edge, "target": "py", "targetHandle": "in1"},
                {"id": "e2", "source": "b", **edge, "target": "py", "targetHandle": "in2"},
                {"id": "e3", "source": "py", "sourceHandle": "out1", "target": "f", "targetHandle": "in"},
            ],
        }
    )


@pytest.fixture
def approvals(tmp_path: Path, runner: WorkflowRunner) -> PythonApprovals:
    store = PythonApprovals(tmp_path / "python" / "aprovacoes.json")
    runner.python_approvals = store
    return store


# ---------------------------------------------------------------------- resumo e encadeamento


def test_digest_covers_code_files_and_libraries() -> None:
    base = {"codigo": "saida[1] = entrada[1]\n"}
    assert pa.digest(base) == pa.digest({"codigo": "saida[1] = entrada[1]\r\n"})  # só a quebra de linha
    assert pa.digest(base) != pa.digest({"codigo": "saida[1] = entrada[1]  # oi\n"})  # um comentário muda
    assert pa.digest(base) != pa.digest({**base, "arquivos": ["C:/a.txt"]})  # RF-6536
    assert pa.digest(base) != pa.digest({**base, "bibliotecas": [{"nome": "openpyxl"}]})  # RF-6557
    assert pa.digest(base) == pa.digest({**base, "saidas": 3, "nomes": ["x"]})  # nomes não mudam o código


def test_written_here_chains_from_approved_code(approvals: PythonApprovals) -> None:
    new_box = {"codigo": "saida[1] = entrada[1].head(3)\n"}
    assert approvals.written("f", "py", new_box, before={})  # caixa nova: começou do código inicial
    edited = {"codigo": "saida[1] = entrada[1].head(5)\n"}
    assert approvals.written("f", "py", edited, before=new_box)  # mudança sobre código aprovado
    assert approvals.is_approved("f", "py", edited)


def test_code_that_arrived_does_not_chain(approvals: PythonApprovals) -> None:
    arrived = {"codigo": "import os\nos.remove('x')\n"}
    retouched = {"codigo": "import os\nos.remove('y')\n"}
    assert not approvals.written("f", "py", retouched, before=arrived)  # retocar não aprova (RF-6511)
    assert not approvals.written("f", "py", arrived, before=None)
    assert approvals.pending(_flow()) == ["py"]


def test_paste_of_an_approved_box_carries_approval(approvals: PythonApprovals) -> None:
    cfg = {"codigo": "saida[1] = entrada[1]\n"}
    approvals.approve("outro", "caixa", cfg, "aprovado")
    assert approvals.written("f", "colada", cfg, before=None)
    assert not approvals.is_approved("f", "terceira", cfg)  # a aprovação é por caixa (RF-6513)


def test_approval_survives_restart_and_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "python" / "aprovacoes.json"
    PythonApprovals(path).approve("f", "py", {"codigo": "x = 1\n"}, "aprovado")
    assert PythonApprovals(path).is_approved("f", "py", {"codigo": "x = 1\n"})
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["aprovacoes"][0]["trecho"] == "x = 1" and "codigo" not in saved["aprovacoes"][0]
    path.write_text("{quebrado", encoding="utf-8")
    assert not PythonApprovals(path).is_approved("f", "py", {"codigo": "x = 1\n"})  # na dúvida, nada


def test_revoke_brings_back_waiting(approvals: PythonApprovals) -> None:
    cfg = {"codigo": "x = 1\n"}
    approvals.approve("f", "py", cfg, "aprovado")
    assert approvals.revoke("f", "py") == 1
    assert not approvals.is_approved("f", "py", cfg)


def test_attention_points_read_without_running() -> None:
    code = """import subprocess, shutil
from pathlib import Path
import os
dados = open("x.txt").read()
Path("y.txt").write_text(dados)
chave = os.environ["CHAVE"]
eval("1+1")
saida[1] = entrada[1]
"""
    found = {(p["linha"], p["o_que"]) for p in pa.attention_points(code)}
    assert (1, "roda programas") in found
    assert (1, "copia, move ou apaga arquivos e pastas") in found
    assert (4, "abre arquivos") in found
    assert (5, "grava arquivos") in found
    assert (6, "lê variáveis de ambiente") in found
    assert (7, "roda texto como código (eval)") in found
    assert not [p for p in pa.attention_points(code) if p["linha"] == 8]
    assert pa.attention_points("saida[1] = (")[0]["o_que"] == "o código tem um erro de sintaxe"


# ---------------------------------------------------------------------- a ferramenta no runner


def test_tool_ports_and_category() -> None:
    spec = REGISTRY["code.python"]
    assert spec.category == "advanced" and {"id": "advanced", "label": "Avançado"} in CATEGORIES
    assert [p.id for p in spec.inputs] == ["in1", "in2", "in3", "in4", "in5"]
    assert not any(p.required for p in spec.inputs) and {p.group for p in spec.inputs} == {"in"}
    outputs = spec.describe()["outputs"]
    assert [p["id"] for p in outputs] == ["out1", "out2", "out3", "out4", "out5"]
    assert outputs[0]["when"] is None and outputs[2]["when"] == {"saidas": [3, 4, 5]}
    assert [p["label_from"] for p in outputs] == [f"nomes[{i}]" for i in range(5)]
    icons = (Path(__file__).parents[1] / "src/prodata/web/js/icons.js").read_text(encoding="utf-8")
    assert f"  {spec.icon}: '" in icons


def test_waiting_for_approval_stops_there(runner: WorkflowRunner, approvals: PythonApprovals) -> None:
    report = runner.run(_flow())
    result = report.node_results["py"]
    assert result.status == "error" and "Aguardando aprovação" in (result.error or "")
    assert result.extra["python_aprovacao"] == {"fluxo": "py_flow", "caixa": "py"}
    assert report.node_results["f"].status == "skipped"  # as de baixo não executam (constituição V)


def test_runner_without_approval_list_runs_nothing(runner: WorkflowRunner) -> None:
    assert runner.python_approvals is None
    result = runner.run(_flow()).node_results["py"]
    assert result.status == "error" and "Aguardando aprovação" in (result.error or "")
    assert result.extra["python_aprovacao"] == {"fluxo": "py_flow", "caixa": "py"}


def test_approved_box_runs_with_named_outputs(runner: WorkflowRunner, approvals: PythonApprovals) -> None:
    flow = _flow()
    approvals.approve(flow.id, "py", flow.node("py").config, "aprovado")
    report = runner.run(flow)
    result = report.node_results["py"]
    assert result.status == "executed", result.error
    tables = runner.cache.get(flow.id, "py").tables
    assert tables["out1"].to_dicts() == [{"id": 1, "x": "p", "y": "r"}]
    assert tables["out2"].to_dicts() == [{"n": 2, "limite": 10}]  # constantes["limite"] (spec 041)
    assert tables["out3"].is_empty()
    assert any("A saída #3 não recebeu tabela" in w for w in result.extra["warnings"])
    assert result.extra["python"]["esquemas"]["out1"] == {"id": "Int64", "x": "String", "y": "String"}
    assert report.node_results["f"].status == "executed"


def test_constants_used_by_the_code_are_found() -> None:
    from prodata.engine.constants import node_refs

    assert "limite" in node_refs("code.python", _flow().node("py").config)


def test_sql_export_explains_python(runner: WorkflowRunner, store: DatasetStore) -> None:
    flow = _flow()
    env = Env(runner.cache, store, None, lambda node: runner.is_fresh(flow, node), runner.apis)
    blocks = [b for b in build_plan(flow, env).blocks.values() if b.node_id == "py"]
    assert blocks and all(b.status == NO_SQL for b in blocks)
    assert "não tem equivalente em SQL" in blocks[0].reason and "Python" in blocks[0].reason


def test_protected_opening_lists_python_boxes() -> None:
    items = [i for i in summary(_flow(), {}) if i["kind"] == "python"]
    assert items == [
        {
            "node_id": "py",
            "label": "code.python",
            "kind": "python",
            "detail": "roda código Python (pede aprovação)",
            "missing": False,
        }
    ]


# ---------------------------------------------------------------------- rotas


def test_routes_review_approve_list_and_revoke(client: TestClient) -> None:
    flow = _flow().model_dump(mode="json", by_alias=True)
    cfg = flow["nodes"][2]["config"]
    box = {"fluxo": "py_flow", "caixa": "py", "config": cfg}
    assert client.post("/api/python/estado", json=box).json()["aprovado"] is False
    assert (
        client.post("/api/python/escrito", json={**box, "anterior": {"codigo": "outro"}}).json()["aprovado"]
        is False
    )
    review = client.post("/api/python/revisao", json={"workflow": flow, "caixa": "py"}).json()
    assert review["codigo"] == CODE and review["ultimo"] is None and review["pontos"] == []
    assert client.post("/api/python/pendentes", json={"workflow": flow, "caixa": ""}).json() == {
        "pendentes": ["py"]
    }
    assert client.post("/api/python/aprovar", json=box).json()["aprovado"] is True
    listed = client.get("/api/python/aprovacoes").json()
    assert [(i["fluxo"], i["caixa"], i["origem"]) for i in listed] == [("py_flow", "py", "aprovado")]
    assert client.post("/api/python/revogar", json={"fluxo": "py_flow", "caixa": "py"}).json() == {
        "revogados": 1
    }
    assert client.post("/api/python/estado", json=box).json()["aprovado"] is False


def test_new_box_with_starter_code_is_not_waiting(approvals: PythonApprovals) -> None:
    flow = _flow()
    flow.nodes[2].config = {}  # caixa recém-posta: o código inicial é do próprio programa
    assert approvals.pending(flow) == []
    assert approvals.is_approved("f", "nova", {"codigo": STARTER})


def test_last_approved_code_kept_for_the_diff(approvals: PythonApprovals, tmp_path: Path) -> None:
    first = {"codigo": "x = 1\ny = 2\n"}
    approvals.approve("f", "py", first, "aprovado")
    assert approvals.last_code("f", "py") == "x = 1\ny = 2\n"
    assert approvals.last_code("f", "outra") is None
    approvals.approve("f", "py", {"codigo": "x = 3\n"}, "escrito")
    assert approvals.last_code("f", "py") == "x = 3\n"  # a última aprovação desta caixa
    approvals.revoke("f", "py")
    assert approvals.last_code("f", "py") is None
    assert not list((tmp_path / "python" / "aprovados").glob("*.py"))  # revogar tudo apaga o código guardado
