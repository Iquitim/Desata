"""Spec 075 (RF-7511, RF-7512): ler um modelo guardado enquanto a biblioteca de modelos ainda carrega."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType

import polars as pl
import pytest

from prodata.errors import InvalidInputError
from prodata.nodes import ml_load, ml_store


def test_quem_chega_no_meio_da_carga_espera(monkeypatch: pytest.MonkeyPatch) -> None:
    ml_load.ready()  # o aquecimento de outro teste pode estar no meio: espera antes de trocar a carga
    done: list[str] = []
    started = threading.Event()

    def slow(name: str) -> ModuleType:
        started.set()
        time.sleep(0.03)
        done.append(name)
        return sys

    monkeypatch.setattr(ml_load, "_loaded", False)
    monkeypatch.setattr(ml_load, "import_module", slow)
    warm = threading.Thread(target=ml_load.ready)
    warm.start()
    assert started.wait(5)
    ml_load.ready()
    assert done == list(ml_load.MODULES)  # tudo carregado, uma vez só
    warm.join()


def test_carga_que_falha_tenta_de_novo(monkeypatch: pytest.MonkeyPatch) -> None:
    ml_load.ready()

    def broken(_name: str) -> ModuleType:
        raise ImportError("sem disco")

    with monkeypatch.context() as m:
        m.setattr(ml_load, "_loaded", False)
        m.setattr(ml_load, "import_module", broken)
        with pytest.raises(ImportError):
            ml_load.ready()
        assert ml_load._loaded is False


_ABERTURA = """
import sys, threading, time
from pathlib import Path
from prodata.main import _warm_up
from prodata.nodes import ml_store
folder = Path(sys.argv[1])
threading.Thread(target=_warm_up, daemon=True).start()
time.sleep(float(sys.argv[2]))
print(type(ml_store.load(folder, 1, ml_store.meta(folder, 1))["model"]).__name__)
"""


@pytest.mark.lento
@pytest.mark.parametrize("espera", ["0", "0.3", "0.8"])
def test_modelo_guardado_abre_durante_a_abertura(tmp_path: Path, espera: str) -> None:
    """CA-3: um processo novo, como o programa recém-atualizado, com a carga em segundo plano em vários pontos."""
    ml_load.ready()
    from sklearn.ensemble import RandomForestClassifier

    model = RandomForestClassifier(n_estimators=3).fit([[0], [1]], [0, 1])
    ml_store.save(tmp_path, 1, {"model": model, "importance": pl.DataFrame({"a": [1]})}, {})
    script = tmp_path / "abertura.py"
    script.write_text(_ABERTURA, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, str(script), str(tmp_path), espera], capture_output=True, text=True, timeout=120
    )
    assert run.stdout.strip() == "RandomForestClassifier", run.stderr[-2000:]


def test_falha_de_leitura_vai_para_o_log(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    import hashlib

    (tmp_path / "v1.joblib").write_bytes(b"nada")
    record = {"sha256": hashlib.sha256(b"nada").hexdigest()}
    with caplog.at_level(logging.WARNING), pytest.raises(InvalidInputError, match="outra versão"):
        ml_store.load(tmp_path, 1, record)
    assert "não abriu" in caplog.text and "Traceback" in caplog.text
