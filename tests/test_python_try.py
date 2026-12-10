"""Caixa Python, Testar e Texto do arquivo (spec 065, T05: RF-6505, RF-6531..6534)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from prodata.domain.workflow import Workflow

CODE = """import re
linhas = ler_linhas("ponto.txt")
bons = [l for l in linhas if re.match(r"\\d{2}:\\d{2}", l)]
ruins = [l for l in linhas if l not in bons]
saida[1] = pl.DataFrame({"hora": bons})
saida[2] = pl.DataFrame({"linha": ruins})
saida[3] = entrada[1]
"""


def _flow(tmp_path: Path, code: str = CODE) -> dict[str, Any]:
    card = tmp_path / "ponto.txt"
    card.write_bytes("08:00\r\n12:00\r\nFuncionário: José\r\n13:00\r\n".encode("cp1252"))
    table = {"columns": ["n"], "rows": [[str(i)] for i in range(50)]}
    flow = Workflow.model_validate(
        {
            "id": "py_try",
            "name": "Teste",
            "nodes": [
                {"id": "t", "type": "io.text_input", "config": {"table": table}},
                {
                    "id": "py",
                    "type": "code.python",
                    "config": {
                        "codigo": code,
                        "saidas": 3,
                        "nomes": ["marcacoes", "nao_entendidas", "numeros"],
                        "arquivos": [str(card)],
                        "amostra": 10,
                    },
                },
            ],
            "edges": [
                {"id": "e", "source": "t", "sourceHandle": "out", "target": "py", "targetHandle": "in1"}
            ],
        }
    )
    return flow.model_dump(mode="json", by_alias=True)


def _approve(client: TestClient, flow: dict[str, Any]) -> None:
    box = {"fluxo": flow["id"], "caixa": "py", "config": flow["nodes"][1]["config"]}
    assert client.post("/api/python/aprovar", json=box).json()["aprovado"]


def test_try_needs_the_run_above_and_the_approval(client: TestClient, tmp_path: Path) -> None:
    flow = _flow(tmp_path)
    answer = client.post("/api/python/testar", json={"workflow": flow, "caixa": "py"}).json()
    assert answer["aprovacao"] is False and "Aguardando aprovação" in answer["erro"]  # RF-6505
    _approve(client, flow)
    assert client.post("/api/python/testar", json={"workflow": flow, "caixa": "py"}).json() == {
        "ready": False
    }


def test_try_with_sample_counts_what_became_records(client: TestClient, tmp_path: Path) -> None:
    flow = _flow(tmp_path)
    _approve(client, flow)
    services = client.app.state.services  # type: ignore[attr-defined]
    services.runner.run(Workflow.model_validate(flow), "t")
    answer = client.post("/api/python/testar", json={"workflow": flow, "caixa": "py"}).json()
    assert answer["ready"] and "erro" not in answer, answer
    outs = {o["nome"]: o for o in answer["saidas"]}
    assert outs["marcacoes"]["amostra"] == [{"hora": "08:00"}, {"hora": "12:00"}, {"hora": "13:00"}]
    assert outs["nao_entendidas"]["destaque"] and outs["nao_entendidas"]["linhas"] == 1
    assert outs["numeros"]["linhas"] == 10  # a amostra cortou a entrada em 10 linhas
    assert answer["texto"] == {"linhas_arquivo": 4, "registros": 13, "nao_entendidas": 1}  # RF-6534


def test_try_error_points_to_the_line(client: TestClient, tmp_path: Path) -> None:
    flow = _flow(tmp_path, "x = 1\nsaida[1] = entrada[1].select('nao_existe')\n")
    _approve(client, flow)
    client.app.state.services.runner.run(Workflow.model_validate(flow), "t")  # type: ignore[attr-defined]
    answer = client.post("/api/python/testar", json={"workflow": flow, "caixa": "py"}).json()
    assert "erro" in answer and answer["detalhe"]["linha"] == 2


def test_file_text_only_for_the_box_files(client: TestClient, tmp_path: Path) -> None:
    flow = _flow(tmp_path)
    card = flow["nodes"][1]["config"]["arquivos"][0]
    body = {"workflow": flow, "caixa": "py", "caminho": card}
    text = client.post("/api/python/texto", json=body).json()
    assert text["linhas"][:3] == ["08:00", "12:00", "Funcionário: José"]
    assert text["codificacao"] == "Latin-1" and text["cortado"] is False
    other = tmp_path / "outro.txt"
    other.write_text("segredo", encoding="utf-8")
    refused = client.post("/api/python/texto", json={**body, "caminho": str(other)})
    assert refused.status_code == 400 and "não está entre os arquivos" in refused.text


def test_stop_unknown_try(client: TestClient) -> None:
    assert client.post("/api/python/testar/parar", json={"teste": "nada"}).json() == {"parado": False}
