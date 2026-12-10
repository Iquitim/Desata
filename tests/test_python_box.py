"""Caixa Python, o motor (spec 065, T02): o processo separado, as entradas e saídas, os erros e os limites."""

from __future__ import annotations

import os
import time
from pathlib import Path

import polars as pl
import pytest

from prodata.engine import python_child, python_run, python_text
from prodata.engine.limits import LimitExceededError
from prodata.engine.python_run import PythonBoxError, Request


def _run(tmp_path: Path, code: str, **kw: object) -> python_run.Answer:
    return python_run.run(
        Request(code=code, **kw), tmp_path, time_limit_s=int(kw.pop("_t", 60)) if "_t" in kw else 60
    )  # type: ignore[arg-type]


def test_two_inputs_three_outputs_in_polars(tmp_path: Path) -> None:
    code = """
a, b = entrada[1], entrada["clientes"]
saida[1] = a.join(b, on="id")
saida["ricos"] = b.filter(pl.col("renda") > 10)
saida[3] = pl.DataFrame({"n": [len(a), len(b)]})
"""
    a = pl.DataFrame({"id": [1, 2], "x": ["p", "q"]})
    b = pl.DataFrame({"id": [1, 2], "renda": [5, 20]})
    out = _run(
        tmp_path,
        code,
        inputs=[a, b],
        input_names=["vendas", "clientes"],
        outputs=3,
        output_names=["", "ricos", ""],
    )
    assert out.tables[1].shape == (2, 3)
    assert out.tables[2]["renda"].to_list() == [20]
    assert out.tables[3]["n"].to_list() == [2, 2]


def test_pandas_in_and_out(tmp_path: Path) -> None:
    code = "df = entrada[1]\ndf['dobro'] = df['v'] * 2\nsaida[1] = df.pivot_table(index='k', values='dobro', aggfunc='sum')"
    out = _run(tmp_path, code, inputs=[pl.DataFrame({"k": ["a", "a", "b"], "v": [1, 2, 3]})], pandas=True)
    frame = out.tables[1].sort("k")
    assert frame["k"].to_list() == ["a", "b"] and frame["dobro"].to_list() == [6, 6]
    assert any("índice" in n for n in out.notes)


def test_output_that_is_not_a_table(tmp_path: Path) -> None:
    with pytest.raises(PythonBoxError) as err:
        _run(tmp_path, "saida[1] = [1, 2, 3]")
    assert "não é tabela" in str(err.value) and "list" in str(err.value)


def test_error_points_to_the_line(tmp_path: Path) -> None:
    code = "x = 1\ny = 2\nsaida[1] = entrada[1].select('nao_existe')\n"
    with pytest.raises(PythonBoxError) as err:
        _run(tmp_path, code, inputs=[pl.DataFrame({"a": [1]})])
    assert err.value.detail["linha"] == 3
    assert "linha 3" in str(err.value) and "Coluna que não existe" in str(err.value)
    assert "Traceback" in err.value.detail["detalhes"]


def test_syntax_error_before_running(tmp_path: Path) -> None:
    with pytest.raises(PythonBoxError) as err:
        _run(tmp_path, "print('antes')\nif True\n  pass\n")
    assert err.value.detail["linha"] == 2 and "escrita" in str(err.value)
    assert err.value.detail["mensagens"] == []  # nada rodou


def test_missing_library_names_it(tmp_path: Path) -> None:
    with pytest.raises(PythonBoxError) as err:
        _run(tmp_path, "import biblioteca_que_nao_existe_065\n")
    assert err.value.detail["modulo"] == "biblioteca_que_nao_existe_065"
    assert "Arquivo › Python" in str(err.value)


def test_conversions_of_odd_columns(tmp_path: Path) -> None:
    code = """
import pandas as pd
df = pd.DataFrame([[1, 2, {"a": 1}], [3, 4, [1, 2]]], columns=["x", "x", ""])
saida[1] = df
saida[2] = pl.DataFrame({"l": [[1, 2], [3]], "s": [{"a": 1}, {"a": 2}]})
"""
    out = _run(tmp_path, code, outputs=2)
    assert out.tables[1].columns == ["x", "x_2", "coluna_3"]
    assert out.tables[1]["coluna_3"].to_list() == ['{"a": 1}', "[1, 2]"]
    assert out.tables[2].schema["l"] == pl.String and out.tables[2]["s"].to_list() == ['{"a": 1}', '{"a": 2}']
    assert any("JSON" in n for n in out.notes) and any("repetida" in n for n in out.notes)


def test_print_goes_to_messages_with_time(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        "print('olá', 3)\nimport sys\nprint('aviso', file=sys.stderr)\nsaida[1] = pl.DataFrame({'a': [1]})",
    )
    assert [m["texto"] for m in out.messages] == ["olá 3", "aviso"]
    assert out.messages[1]["erro"] and len(out.messages[0]["hora"]) == 8


def test_constants_arrive(tmp_path: Path) -> None:
    out = _run(tmp_path, "saida[1] = pl.DataFrame({'m': [constantes['mes']]})", constants={"mes": "2026-11"})
    assert out.tables[1]["m"].to_list() == ["2026-11"]


def test_secrets_do_not_reach_the_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BANCO_SENHA", "segredo")
    monkeypatch.setenv("API_TOKEN", "segredo")
    monkeypatch.setenv("PRODATA_DADOS", "x")
    monkeypatch.setenv("NOME_DO_SETOR", "comercial")
    code = "import os\nsaida[1] = pl.DataFrame({'k': sorted(k for k in os.environ if k in ('BANCO_SENHA','API_TOKEN','PRODATA_DADOS','NOME_DO_SETOR'))})"
    out = _run(tmp_path, code)
    assert out.tables[1]["k"].to_list() == ["NOME_DO_SETOR"]


def test_clean_environment_names() -> None:
    before = dict(os.environ)
    try:
        os.environ.update({"X_PASSWORD": "1", "MinhaChave_KEY": "1", "OUTRA": "1"})
        gone = python_child.clean_environment()
        assert {"X_PASSWORD", "MINHACHAVE_KEY"} <= {g.upper() for g in gone} and "OUTRA" in os.environ
    finally:
        os.environ.clear()
        os.environ.update(before)


def test_time_limit_stops_endless_loop(tmp_path: Path) -> None:
    started = time.perf_counter()
    with pytest.raises(LimitExceededError) as err:
        python_run.run(Request(code="while True:\n    pass\n"), tmp_path, time_limit_s=2)
    assert err.value.kind == "time" and time.perf_counter() - started < 40
    out = _run(tmp_path, "saida[1] = pl.DataFrame({'a': [1]})")  # o programa continua respondendo
    assert out.tables[1].height == 1


def test_stop_ends_the_process(tmp_path: Path) -> None:
    started = time.perf_counter()
    with pytest.raises(python_run.PythonStopped):
        python_run.run(
            Request(code="import time\nwhile True:\n    time.sleep(0.1)\n"),
            tmp_path,
            cancelled=lambda: time.perf_counter() - started > 3,
        )
    assert time.perf_counter() - started < 30


@pytest.mark.skipif(os.name != "nt", reason="o teto de memória por Job Object é do Windows")
def test_memory_limit(tmp_path: Path) -> None:
    code = "blocos = []\nwhile True:\n    blocos.append(bytearray(50 * 2**20))\n"
    with pytest.raises(LimitExceededError) as err:
        python_run.run(Request(code=code), tmp_path, memory_mb=300)
    assert err.value.kind == "memory"


def test_sys_exit_is_explained(tmp_path: Path) -> None:
    with pytest.raises(PythonBoxError) as err:
        _run(tmp_path, "import sys\nsys.exit(0)")
    assert "sys.exit" in str(err.value)


# ---------------------------------------------------------------- arquivos e texto


def _cards(folder: Path) -> dict[str, str]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "jan.txt").write_bytes("Funcionário: José\n01 08:00 12:00\n".encode("cp1252"))
    (folder / "fev.txt").write_bytes(b"\xef\xbb\xbfFuncion\xc3\xa1rio: Ana\r\n02 09:00\r\n")
    return python_text.named(python_text.folder_files(folder))


def test_read_text_detects_encoding(tmp_path: Path) -> None:
    files = _cards(tmp_path / "cartoes")
    assert python_text.read_text(Path(files["jan.txt"])).startswith("Funcionário: José")
    assert python_text.read_lines(Path(files["fev.txt"])) == ["Funcionário: Ana", "02 09:00"]
    assert python_text.decode(b"caf\xe9")[1] == "Latin-1"
    assert python_text.decode(b"\x93aspas\x94")[1] == "Windows-1252"


def test_once_per_file_stacks_with_file_name(tmp_path: Path) -> None:
    files = _cards(tmp_path / "cartoes")
    code = "linhas = ler_linhas()\nsaida[1] = pl.DataFrame({'nome': [linhas[0].split(': ')[1]], 'n': [len(linhas)]})"
    out = _run(tmp_path, code, files=files, per_file=True)
    frame = out.tables[1].sort("arquivo")
    assert frame.to_dicts() == [
        {"nome": "Ana", "n": 2, "arquivo": "fev.txt"},
        {"nome": "José", "n": 2, "arquivo": "jan.txt"},
    ]


def test_files_by_name_and_helpers(tmp_path: Path) -> None:
    files = _cards(tmp_path / "cartoes")
    code = "saida[1] = pl.DataFrame({'a': [len(ler_bytes('jan.txt')) > 0, ler_texto('fev.txt').startswith('Func')], 'k': sorted(arquivos)})"
    out = _run(tmp_path, code, files=files)
    assert out.tables[1]["a"].to_list() == [True, True] and out.tables[1]["k"].to_list() == [
        "fev.txt",
        "jan.txt",
    ]
    with pytest.raises(PythonBoxError) as err:
        _run(tmp_path, "ler_texto()", files=files)
    assert "Diga qual arquivo" in str(err.value)


def test_named_repeated_files(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    for d in ("a", "b"):
        (tmp_path / d / "x.txt").write_text("1", encoding="utf-8")
    assert list(python_text.named([tmp_path / "a" / "x.txt", tmp_path / "b" / "x.txt"])) == [
        "x.txt",
        "x_2.txt",
    ]


def test_head_for_the_text_panel(tmp_path: Path) -> None:
    path = tmp_path / "log.txt"
    path.write_text("\n".join(f"linha {i}" for i in range(3000)), encoding="utf-8")
    got = python_text.head(path, max_lines=10)
    assert (
        got["linhas"] == [f"linha {i}" for i in range(10)]
        and got["cortado"]
        and got["codificacao"] == "UTF-8"
    )
