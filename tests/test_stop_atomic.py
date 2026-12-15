"""Spec 052 T03: mensagem de Parar em caixa no processo principal (RF-5222) e gravação atômica (RF-5223)."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import openpyxl
import polars as pl
import pytest

from prodata.connectors import db_session
from prodata.domain.workflow import Workflow
from prodata.engine import isolated, run_progress
from prodata.engine.runner import WorkflowRunner
from prodata.nodes import REGISTRY
from prodata.nodes.atomic import atomic_path
from prodata.nodes.base import NodeOutput

# ------------------------------------------------------------------ RF-5222: mensagem ao parar no processo principal


def test_format_elapsed_and_stopping_detail() -> None:
    assert run_progress.format_elapsed(0.0) == "0,0 s"
    assert run_progress.format_elapsed(4.25) == "4,2 s"
    assert run_progress.format_elapsed(15.9) == "15 s"
    assert run_progress.format_elapsed(72.0) == "1 min 12 s"
    assert run_progress.format_elapsed(3720.0) == "1 h 02 min"
    text = run_progress.stopping_detail("Join", 12.0)
    assert text == "Parando depois de Join (esta caixa não pode ser interrompida no meio) · 12 s"


def _main_process_flow(join_label: str = "") -> Workflow:
    table = {"columns": ["id", "valor"], "rows": [["1", 10], ["2", 20]]}
    return Workflow.model_validate(
        {
            "id": "parar_principal",
            "name": "Parar no principal",
            "nodes": [
                {"id": "a", "type": "io.text_input", "config": {"table": table}},
                {"id": "b", "type": "io.text_input", "config": {"table": table}},
                {
                    "id": "j",
                    "type": "transform.join",
                    "label": join_label,
                    "config": {"keys": [{"left": "id", "right": "id"}]},
                },
                {"id": "depois", "type": "prep.select", "config": {}},
            ],
            "edges": [
                {"id": "e1", "source": "a", "sourceHandle": "out", "target": "j", "targetHandle": "L"},
                {"id": "e2", "source": "b", "sourceHandle": "out", "target": "j", "targetHandle": "R"},
                {"id": "e3", "source": "j", "sourceHandle": "J", "target": "depois", "targetHandle": "in"},
            ],
        }
    )


@pytest.mark.parametrize(("label", "expected_name"), [("", "Join"), ("Cruzar vendas", "Cruzar vendas")])
def test_stop_in_main_process_reports_non_interruptible_with_elapsed(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch, label: str, expected_name: str
) -> None:
    """RF-5222: caixa no processo principal mostra 'Parando depois de <caixa> ...' com o tempo decorrido."""
    entered, release = threading.Event(), threading.Event()
    original = isolated.run_node

    def slow_join(
        r: Any, wf: Any, node: Any, spec: Any, cfg: Any, ctx: Any, progress: Any = None, **kwargs: Any
    ) -> NodeOutput:
        if node.id == "j":
            entered.set()
            ctx.report("trabalhando")
            release.wait(5)
        return original(r, wf, node, spec, cfg, ctx, progress=progress, **kwargs)

    monkeypatch.setattr(isolated, "run_node", slow_join)
    wf = _main_process_flow(label)
    box: dict[str, Any] = {}
    t = threading.Thread(target=lambda: box.update(report=runner.run(wf)), daemon=True)
    t.start()
    try:
        assert entered.wait(5), "a caixa Join não começou"
        before = runner.progress(wf.id)
        assert before["active"] and before["running"] == "j"
        assert before["cancelling"] is False and before["interruptible"] is False

        assert runner.cancel(wf.id)
        p1 = runner.progress(wf.id)
        assert p1["cancelling"] is True and p1["interruptible"] is False
        prefix = f"Parando depois de {expected_name} (esta caixa não pode ser interrompida no meio)"
        assert str(p1["detail"]).startswith(prefix), p1["detail"]
        assert " s" in str(p1["detail"])

        time.sleep(0.25)
        p2 = runner.progress(wf.id)
        assert p2["running_elapsed_s"] >= p1["running_elapsed_s"]
        assert str(p2["detail"]).startswith(prefix)
    finally:
        release.set()
        t.join(10)

    results = box["report"].node_results
    assert results["j"].status == "executed"
    assert results["depois"].status == "skipped" and results["depois"].extra.get("stopped") is True


def test_parar_cancela_a_consulta_de_banco_em_curso(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 070, RF-7034: a leitura de banco registrada pela caixa é cancelada no servidor quando a pessoa para."""
    entered, cancelled = threading.Event(), threading.Event()
    original = isolated.run_node

    def reading(
        r: Any, wf: Any, node: Any, spec: Any, cfg: Any, ctx: Any, progress: Any = None, **kwargs: Any
    ) -> NodeOutput:
        if node.id == "j":
            with db_session.cancellable("DW", cancelled.set):
                entered.set()
                cancelled.wait(5)
        return original(r, wf, node, spec, cfg, ctx, progress=progress, **kwargs)

    monkeypatch.setattr(isolated, "run_node", reading)
    wf = _main_process_flow()
    t = threading.Thread(target=lambda: runner.run(wf), daemon=True)
    t.start()
    try:
        assert entered.wait(5), "a caixa não começou"
        assert db_session.running(wf.id) == 1
        assert runner.cancel(wf.id)
        assert cancelled.wait(5), "o Parar não chegou à consulta"
    finally:
        cancelled.set()
        t.join(10)
    assert db_session.running(wf.id) == 0


# ------------------------------------------------------------------ RF-5223: gravação sempre atômica no Output Data


def _export_flow(fmt: str, **extra_cfg: Any) -> Workflow:
    return Workflow.model_validate(
        {
            "id": f"exp_{fmt}",
            "nodes": [
                {
                    "id": "src",
                    "type": "io.text_input",
                    "config": {"table": {"columns": ["regiao", "valor"], "rows": [["SP", 10], ["RJ", 20]]}},
                },
                {
                    "id": "out",
                    "type": "io.output_data",
                    "config": {"filename": "saida", "format": fmt, "if_exists": "replace", **extra_cfg},
                },
            ],
            "edges": [
                {"id": "e1", "source": "src", "sourceHandle": "out", "target": "out", "targetHandle": "in"}
            ],
        }
    )


def _ext(fmt: str) -> str:
    return {"csv": ".csv", "parquet": ".parquet", "json": ".json", "arrow": ".arrow", "excel": ".xlsx"}[fmt]


@pytest.mark.parametrize("fmt", ["csv", "parquet", "json", "arrow", "excel"])
def test_output_data_uses_atomic_replace_for_all_formats(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """RF-5223: todo formato grava em temporário na mesma pasta e só troca pelo final com os.replace."""
    replaces: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def spy_replace(src: Any, dst: Any) -> None:
        replaces.append((Path(src), Path(dst)))
        real_replace(src, dst)

    monkeypatch.setattr("prodata.nodes.atomic.os.replace", spy_replace)
    report = runner.run(_export_flow(fmt))
    assert report.node_results["out"].status == "executed", report.node_results["out"].error
    target = runner.exports_dir / f"saida{_ext(fmt)}"
    assert target.is_file()
    export_replaces = [(s, d) for s, d in replaces if d.parent == runner.exports_dir]
    assert len(export_replaces) == 1
    tmp_src, dst = export_replaces[0]
    assert dst == target
    assert tmp_src.parent == target.parent and tmp_src != target and ".tmp" in tmp_src.name
    assert [p.name for p in runner.exports_dir.iterdir()] == [target.name]


def _patch_writer_failure(monkeypatch: pytest.MonkeyPatch, fmt: str, exports_dir: Path) -> None:
    """Simula interrupção no meio da gravação do Output Data depois de escrever bytes parciais no temporário."""
    method = {
        "csv": "write_csv",
        "json": "write_json",
        "arrow": "write_ipc",
        "parquet": "write_parquet",
        "excel": "write_excel",
    }[fmt]
    real = getattr(pl.DataFrame, method)

    def boom(df: pl.DataFrame, dest: Any, *args: Any, **kwargs: Any) -> Any:
        path = Path(dest.filename) if hasattr(dest, "filename") else Path(dest)
        if path.parent != exports_dir:
            return real(df, dest, *args, **kwargs)
        path.write_bytes(b"parcial-corrompido")
        raise RuntimeError("interrompido no meio da gravação")

    monkeypatch.setattr(pl.DataFrame, method, boom)


@pytest.mark.parametrize("fmt", ["csv", "parquet", "json", "arrow", "excel"])
def test_failed_write_never_leaves_partial_file_or_corrupts_previous(
    runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """RF-5223: falha no meio não cria arquivo parcial, não estraga o anterior e não deixa .tmp."""
    target = runner.exports_dir / f"saida{_ext(fmt)}"

    # Caso 1: destino ainda não existe → não aparece arquivo pela metade nem temporário.
    _patch_writer_failure(monkeypatch, fmt, runner.exports_dir)
    report1 = runner.run(_export_flow(fmt))
    assert report1.node_results["out"].status == "error"
    assert not target.exists()
    assert list(runner.exports_dir.iterdir()) == []

    # Caso 2: destino já existe com conteúdo válido → continua intacto após a falha.
    previous = b"conteudo-anterior-valido"
    target.write_bytes(previous)
    report2 = runner.run(_export_flow(fmt))
    assert report2.node_results["out"].status == "error"
    assert target.read_bytes() == previous
    assert [p.name for p in runner.exports_dir.iterdir()] == [target.name]


def test_excel_add_sheet_and_template_are_atomic_and_clean_on_failure(
    runner: WorkflowRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5223: Excel com 'Adicionar planilha' e com modelo também usam troca atômica e preservam o anterior."""
    # Cria um Excel inicial válido via Output Data.
    assert runner.run(_export_flow("excel", sheet_name="Aba1")).node_results["out"].status == "executed"
    target = runner.exports_dir / "saida.xlsx"
    before = target.read_bytes()

    # Falha ao salvar em add_sheet: arquivo original continua intacto e sem .tmp.
    def fail_save(self: Any, filename: Any) -> None:
        Path(filename).write_bytes(b"lixo")
        raise RuntimeError("falha no meio do save")

    monkeypatch.setattr(openpyxl.Workbook, "save", fail_save)
    res_add = runner.run(_export_flow("excel", sheet_name="Aba2", if_exists="add_sheet")).node_results["out"]
    assert res_add.status == "error"
    assert target.read_bytes() == before
    assert [p.name for p in runner.exports_dir.iterdir()] == [target.name]

    # Falha ao salvar com modelo: destino novo não aparece e sem .tmp.
    tpl = tmp_path / "modelo.xlsx"
    tpl.write_bytes(before)
    res_tpl = runner.run(
        _export_flow("excel", filename="do_modelo", sheet_name="Aba1", template=str(tpl))
    ).node_results["out"]
    assert res_tpl.status == "error"
    assert not (runner.exports_dir / "do_modelo.xlsx").exists()
    assert [p.name for p in runner.exports_dir.iterdir()] == [target.name]


def test_atomic_path_helper_cleans_temp_on_exception(tmp_path: Path) -> None:
    target = tmp_path / "out.parquet"
    target.write_bytes(b"ok")
    with pytest.raises(KeyboardInterrupt), atomic_path(target) as tmp:
        tmp.write_bytes(b"metade")
        raise KeyboardInterrupt
    assert target.read_bytes() == b"ok"
    assert [p.name for p in tmp_path.iterdir()] == ["out.parquet"]


def test_dynamic_name_output_is_atomic(runner: WorkflowRunner) -> None:
    """RF-5223: nome dinâmico grava cada arquivo de forma atômica, sem deixar temporários."""
    wf = _export_flow("parquet", filename="vendas_{regiao}")
    report = runner.run(wf)
    assert report.node_results["out"].status == "executed", report.node_results["out"].error
    names = sorted(p.name for p in runner.exports_dir.iterdir())
    assert names == ["vendas_RJ.parquet", "vendas_SP.parquet"]
    assert REGISTRY["io.output_data"].side_effect is True
