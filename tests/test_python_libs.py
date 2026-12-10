"""Caixa Python, bibliotecas extras (spec 065, T06: RF-6551..6558). Sem internet: rodas montadas no teste."""

from __future__ import annotations

import base64
import hashlib
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest

from prodata.connectors.secrets import MemorySecretStore
from prodata.engine import python_run
from prodata.errors import InvalidInputError
from prodata.services import python_libs as pl_libs
from prodata.services.python_libs import LibraryError, PythonLibs


def _wheel(folder: Path, name: str = "demo_lib", version: str = "1.0", requires: str = "") -> Path:
    """Uma roda pura mínima, com ``RECORD`` correto."""
    dist = f"{name}-{version}.dist-info"
    files = {
        f"{name}/__init__.py": f"VALOR = 42\nNOME = '{name}'\n",
        f"{dist}/METADATA": (
            f"Metadata-Version: 2.1\nName: {name.replace('_', '-')}\nVersion: {version}\nSummary: Teste\n"
            + (f"Requires-Dist: {requires}\n" if requires else "")
        ),
        f"{dist}/WHEEL": "Wheel-Version: 1.0\nGenerator: teste\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{dist}/top_level.txt": f"{name}\n",
    }
    record = []
    for path, text in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest()).rstrip(b"=").decode()
        record.append(f"{path},sha256={digest},{len(text.encode())}")
    record.append(f"{dist}/RECORD,,")
    files[f"{dist}/RECORD"] = "\n".join(record) + "\n"
    folder.mkdir(parents=True, exist_ok=True)
    wheel = folder / f"{name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as zf:
        for path, text in files.items():
            zf.writestr(path, text)
    return wheel


def _wait(libs: PythonLibs, task_id: str) -> dict[str, Any]:
    deadline = time.time() + 180
    while time.time() < deadline:
        state = libs.task(task_id)
        if state["estado"] != "rodando":
            return state
        time.sleep(0.2)
    raise AssertionError("o pip não terminou")


@pytest.fixture
def libs(tmp_path: Path) -> PythonLibs:
    return PythonLibs(tmp_path / "python", MemorySecretStore())


def test_wheel_plan_install_use_and_remove(libs: PythonLibs, tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "rodas")
    plan = _wait(libs, libs.plan(wheel=str(wheel)))
    assert plan["estado"] == "pronto", plan
    items = plan["resultado"]["itens"]
    assert [(i["nome"], i["versao"], i["pedida"]) for i in items] == [("demo-lib", "1.0", True)]
    done = _wait(libs, libs.install("", str(wheel), [{"nome": "demo-lib", "versao": "1.0"}]))
    assert done["estado"] == "pronto", done
    assert [(d["nome"], d["versao"]) for d in pl_libs.installed(libs.folder)] == [("demo-lib", "1.0")]
    # só o processo da caixa carrega a biblioteca, no fim do sys.path (RF-6552)
    answer = python_run.run(
        python_run.Request(
            code="import demo_lib\nsaida[1] = pl.DataFrame({'v': [demo_lib.VALOR]})",
            libraries_dir=str(libs.folder),
        ),
        tmp_path,
    )
    assert answer.tables[1].to_dicts() == [{"v": 42}]
    assert pl_libs.required("import demo_lib\nimport os\nimport polars as pl\n", libs.folder) == [
        {"nome": "demo-lib", "versao": "1.0"}
    ]
    libs.remove("demo-lib")
    assert pl_libs.installed(libs.folder) == []
    assert not [p for p in libs.folder.rglob("*") if p.is_file()]


def test_package_libraries_cannot_be_replaced(libs: PythonLibs) -> None:
    with pytest.raises(LibraryError, match="já vem com o programa"):
        libs.plan("pandas==1.0")
    with pytest.raises(LibraryError, match="já vem com o programa"):
        libs.plan("Polars")
    with pytest.raises(InvalidInputError):
        libs.plan("openpyxl; rm -rf /")
    with pytest.raises(InvalidInputError):
        libs.plan(wheel="C:/nao/existe.whl")


def test_dependency_on_other_numpy_is_refused(libs: PythonLibs, tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "rodas", "precisa_numpy", requires="numpy<1")
    _wheel(tmp_path / "rodas", "numpy", "0.5")  # há um numpy<1 ali: só as restrições do pacote o barram
    plan = _wait(libs, libs.plan(wheel=str(wheel)))
    assert plan["estado"] == "erro"
    assert "numpy" in plan["erro"] and "não pode ser trocada" in plan["erro"], plan["erro"]


def test_missing_dependency_is_named(libs: PythonLibs, tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "rodas", "precisa_outra", requires="biblioteca-que-nao-existe")
    plan = _wait(libs, libs.plan(wheel=str(wheel)))
    assert plan["estado"] == "erro"
    assert "precisa_outra precisa de biblioteca-que-nao-existe" in plan["erro"], plan["erro"]


def test_internal_index_password_stays_in_the_vault(libs: PythonLibs) -> None:
    with pytest.raises(InvalidInputError, match="https"):
        libs.set_index("ftp://indice.local/simple")
    with pytest.raises(InvalidInputError, match="campos próprios"):
        libs.set_index("https://ana:segredo@indice.local/simple")
    shown = libs.set_index("https://indice.local/simple/", "ana", "s3nh@")
    assert shown == {
        "url": "https://indice.local/simple",
        "interno": True,
        "usuario": "ana",
        "tem_senha": True,
    }
    assert "s3nh" not in (libs.root / "indice.json").read_text(encoding="utf-8")
    assert libs._env() == {"PIP_INDEX_URL": "https://ana:s3nh%40@indice.local/simple"}
    assert libs.set_index("")["url"] == pl_libs.PYPI and libs.secrets.get(pl_libs.SECRET_KEY) is None


def test_box_stops_when_a_library_is_missing(tmp_path: Path) -> None:
    from prodata.nodes.python_box import Library

    folder = tmp_path / "bibliotecas"
    assert pl_libs.missing(folder, [Library(nome="polars"), Library(nome="pandas")]) == []
    # do pacote com o módulo de outro nome (python-dateutil → dateutil): conta pelos metadados
    other = sorted(n for n in pl_libs.package_versions() if not pl_libs._bundled(n))
    assert other and pl_libs.missing(folder, [Library(nome=other[0])]) == []
    absent = pl_libs.missing(folder, [Library(nome="biblioteca-inexistente", versao="3.1.5")])
    assert absent == [{"nome": "biblioteca-inexistente", "versao": "3.1.5"}]
    error = pl_libs.MissingLibraryError(absent)
    assert "Precisa de: biblioteca-inexistente 3.1.5" in error.message
    assert error.extra_dict() == {"python_precisa": absent}


def test_runner_stops_before_the_process(tmp_path: Path, runner: Any) -> None:
    from prodata.domain.workflow import Workflow
    from prodata.services.python_approvals import PythonApprovals

    cfg = {"codigo": "import xyz_nao\nsaida[1] = pl.DataFrame()", "bibliotecas": [{"nome": "xyz-nao"}]}
    flow = Workflow.model_validate(
        {"id": "libs", "nodes": [{"id": "py", "type": "code.python", "config": cfg}]}
    )
    runner.python_approvals = PythonApprovals(tmp_path / "ap.json")
    runner.python_approvals.approve("libs", "py", cfg, "aprovado")
    runner.storage_dir = tmp_path / "dados"
    result = runner.run(flow).node_results["py"]
    assert result.status == "error" and "Precisa de: xyz-nao" in (result.error or "")
    assert result.extra["python_precisa"] == [{"nome": "xyz-nao", "versao": ""}]
