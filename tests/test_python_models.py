"""Os modelos da caixa Python rodam com o próprio arquivo de exemplo (spec 065, RF-6504)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prodata.engine import python_run, python_text
from prodata.samples import python_models


@pytest.mark.parametrize("model", python_models.MODELS, ids=lambda m: m.id)
def test_model_runs_on_its_sample(model: python_models.Model, tmp_path: Path) -> None:
    cfg = python_models.apply(model.id, tmp_path / "exemplos")
    answer = python_run.run(
        python_run.Request(
            code=cfg["codigo"],
            outputs=cfg["saidas"],
            output_names=cfg["nomes"],
            pandas=cfg["formato"] == "pandas",
            files=python_text.named([Path(p) for p in cfg["arquivos"]]),
        ),
        tmp_path,
    )
    assert sorted(answer.tables) == list(range(1, cfg["saidas"] + 1))
    assert all(
        t.height > 0
        for name, t in zip(cfg["nomes"], answer.tables.values(), strict=True)
        if name != "nao_entendidas"
    )
    assert model.codigo.startswith("#")  # começa explicando o que faz


def test_time_card_model_finds_marks_and_leftovers(tmp_path: Path) -> None:
    cfg = python_models.apply("cartao_ponto", tmp_path)
    answer = python_run.run(
        python_run.Request(code=cfg["codigo"], outputs=2, output_names=cfg["nomes"],
                           files=python_text.named([Path(p) for p in cfg["arquivos"]])),
        tmp_path,
    )  # fmt: skip
    marks, left = answer.tables[1], answer.tables[2]
    assert marks.height == 16 and marks.filter(marks["nome"] == "JOSÉ DA SILVA").height == 8
    assert left["linha"].to_list() == ["03/12/2026  FALTA JUSTIFICADA"]


def test_model_routes_keep_edited_samples(client: TestClient, settings: object) -> None:
    listed = client.get("/api/python/modelos").json()
    assert len(listed) == 9 and listed[0]["nome"] == "Cartão de ponto desestruturado"
    cfg = client.post("/api/python/modelos/cartao_ponto").json()
    sample = Path(cfg["arquivos"][0])
    sample.write_text("editado", encoding="utf-8")
    again = client.post("/api/python/modelos/cartao_ponto").json()
    assert (
        Path(again["arquivos"][0]).read_text(encoding="utf-8") == "editado"
    )  # não troca o que a pessoa mexeu
    assert client.post("/api/python/modelos/nada").status_code == 404
