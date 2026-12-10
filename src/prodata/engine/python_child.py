"""O processo da caixa Python (spec 065, RF-6502, RF-6506, RF-6508, RF-6523, RF-6532).

Roda só dentro do processo separado, aberto a cada execução por ``python_run``. Recebe uma pasta com ``pedido.json`` e
as entradas em Arrow; devolve as saídas em Arrow, ``resposta.json`` e as mensagens do script em ``mensagens.txt``.

Antes de qualquer código da pessoa, o ambiente perde as variáveis com senha, token ou chave, e a pasta das
bibliotecas extras entra no fim do ``sys.path`` (não substitui as do pacote).
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
import traceback
from collections.abc import Callable
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

import polars as pl

from prodata.engine import python_text

CODE_NAME = "<caixa Python>"
MAX_MESSAGES = 2 * 2**20  # o que passar disso fica de fora, com aviso
# Pedaços de nome de variável de ambiente que indicam segredo (RF-6523).
SECRET_PARTS = ("PASS", "SENHA", "TOKEN", "SECRET", "KEY", "CRED", "AUTH", "PWD", "COOKIE", "SESSION")


def clean_environment() -> list[str]:
    """Tira do ambiente do processo as variáveis com segredo e as internas do programa. Devolve os nomes tirados."""
    gone = [
        name
        for name in list(os.environ)
        if name.upper().startswith("PRODATA_") or any(part in name.upper() for part in SECRET_PARTS)
    ]
    for name in gone:
        os.environ.pop(name, None)
    return gone


class Tables:
    """``entrada[1]`` ou ``entrada["nome"]``: as tabelas que chegaram, na ordem das portas."""

    def __init__(self, frames: list[Any], names: list[str]) -> None:
        self._frames, self._names = frames, names

    def __getitem__(self, key: int | str) -> Any:
        if isinstance(key, int) and not isinstance(key, bool):
            if 1 <= key <= len(self._frames):
                return self._frames[key - 1]
            raise KeyError(f"Não há entrada {key}: esta caixa recebeu {len(self._frames)} tabela(s).")
        if key in self._names:
            return self._frames[self._names.index(key)]
        raise KeyError(
            f"Não há entrada chamada {key!r}. As entradas são: {', '.join(map(repr, self._names)) or 'nenhuma'}."
        )

    def __len__(self) -> int:
        return len(self._frames)

    def __iter__(self) -> Any:
        return iter(self._frames)

    def nomes(self) -> list[str]:
        return list(self._names)


class Outputs:
    """``saida[1] = tabela`` ou ``saida["clientes"] = tabela``."""

    def __init__(self, count: int, names: list[str]) -> None:
        self.count, self.names = count, names
        self.values: dict[int, Any] = {}

    def _slot(self, key: int | str) -> int:
        if isinstance(key, int) and not isinstance(key, bool):
            if 1 <= key <= self.count:
                return key
            raise KeyError(
                f"Não há saída {key}: esta caixa tem {self.count} saída(s). Mude em Saídas, no painel."
            )
        for i, name in enumerate(self.names[: self.count], start=1):
            if name and name == key:
                return i
        names = ", ".join(repr(n) for n in self.names[: self.count] if n)
        raise KeyError(
            f"Não há saída chamada {key!r}. {('As saídas com nome são: ' + names) if names else 'Dê nome às saídas no painel.'}"
        )

    def __setitem__(self, key: int | str, value: Any) -> None:
        self.values[self._slot(key)] = value

    def __getitem__(self, key: int | str) -> Any:
        return self.values[self._slot(key)]


class _Messages(io.TextIOBase):
    """``print`` → ``mensagens.txt``, com a hora de cada linha (RF-6506)."""

    def __init__(self, path: Path, stream: str) -> None:
        self._fh = path.open("a", encoding="utf-8")
        self._stream, self._pending, self.size = stream, "", 0

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        self._pending += str(text)
        while "\n" in self._pending:
            line, self._pending = self._pending.split("\n", 1)
            self._line(line)
        return len(text)

    def _line(self, line: str) -> None:
        if self.size > MAX_MESSAGES:
            return
        record = json.dumps(
            {"hora": time.strftime("%H:%M:%S"), "texto": line, "erro": self._stream == "err"},
            ensure_ascii=False,
        )
        self.size += len(record)
        if self.size > MAX_MESSAGES:
            record = json.dumps(
                {
                    "hora": time.strftime("%H:%M:%S"),
                    "texto": "(mensagens demais: o resto ficou de fora)",
                    "erro": True,
                }
            )
        self._fh.write(record + "\n")
        self._fh.flush()

    def flush(self) -> None:
        if self._pending:
            self._line(self._pending)
            self._pending = ""
        self._fh.flush()


# ---------------------------------------------------------------- saídas em tabela (RF-6508)


def _dedupe(names: list[Any]) -> tuple[list[str], list[str]]:
    out: list[str] = []
    notes: list[str] = []
    for i, raw in enumerate(names, start=1):
        name = str(raw).strip() if raw is not None else ""
        if not name:
            name = f"coluna_{i}"
            notes.append(f"a coluna {i} sem nome virou {name}")
        base, n = name, 1
        while name in out:
            n += 1
            name = f"{base}_{n}"
        if name != base and base:
            notes.append(f"{base} repetida virou {name}")
        out.append(name)
    return out, notes


def _json(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except TypeError, ValueError:
        return str(value)


def _from_pandas(value: Any) -> tuple[pl.DataFrame, list[str]]:
    import pandas as pd

    frame = value
    notes: list[str] = []
    if not isinstance(frame.index, pd.RangeIndex):
        frame = frame.reset_index()
        notes.append("o índice do pandas virou coluna")
    names, renamed = _dedupe(list(frame.columns))
    frame = frame.set_axis(names, axis=1)
    notes += renamed
    for col in names:
        if frame[col].dtype == object:
            kinds = {type(v) for v in frame[col].dropna().head(1000)}
            if kinds - {str}:
                if kinds & {list, dict, tuple}:
                    frame[col] = frame[col].map(_json)
                    notes.append(f"{col}: listas e dicionários viraram texto JSON")
                elif not kinds <= {int, float, bool}:
                    frame[col] = frame[col].map(lambda v: None if v is None or v != v else str(v))
                    notes.append(f"{col}: valores mistos viraram texto")
    return pl.from_pandas(frame), notes


def _fix_polars(frame: pl.DataFrame) -> tuple[pl.DataFrame, list[str]]:
    names, notes = _dedupe(frame.columns)
    if names != frame.columns:
        frame = frame.rename(dict(zip(frame.columns, names, strict=True)))
    for col, dtype in frame.schema.items():
        if isinstance(dtype, pl.List | pl.Array | pl.Struct):
            frame = frame.with_columns(
                pl.col(col).map_elements(
                    lambda v: _json(v.to_list() if hasattr(v, "to_list") else v), return_dtype=pl.String
                )
            )
            notes.append(f"{col}: listas e dicionários viraram texto JSON")
        elif dtype == pl.Object:
            frame = frame.with_columns(
                pl.col(col).map_elements(lambda v: None if v is None else str(v), return_dtype=pl.String)
            )
            notes.append(f"{col}: objetos viraram texto")
    return frame, notes


def as_table(value: Any, slot: int) -> tuple[pl.DataFrame, list[str]]:
    """Uma saída do script → tabela do programa, com as conversões ditas na nota."""
    module = type(value).__module__.split(".")[0]
    if isinstance(value, pl.LazyFrame):
        value = value.collect()
    if isinstance(value, pl.DataFrame):
        return _fix_polars(value)
    if module == "pandas" and type(value).__name__ == "DataFrame":
        frame, notes = _from_pandas(value)
        fixed, more = _fix_polars(frame)
        return fixed, notes + more
    if module == "pandas" and type(value).__name__ == "Series":
        return as_table(value.to_frame(), slot)
    if module == "pyarrow" and type(value).__name__ == "Table":
        return _fix_polars(pl.DataFrame(pl.from_arrow(value)))
    raise TypeError(
        f"A saída {slot} recebeu {type(value).__name__}, que não é tabela. Devolva uma tabela polars ou pandas, como "
        f"saida[{slot}] = pl.DataFrame(...)."
    )


# ---------------------------------------------------------------- o código


def _error(exc: BaseException, code: str) -> dict[str, Any]:
    line = getattr(exc, "lineno", None) if isinstance(exc, SyntaxError) else None
    if line is None:
        frames = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename == CODE_NAME]
        line = frames[-1].lineno if frames else None
    lines = code.split("\n")
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return {
        "tipo": type(exc).__name__,
        "mensagem": str(exc),
        "linha": line,
        "trecho": lines[line - 1].strip() if line and 0 < line <= len(lines) else "",
        "modulo": getattr(exc, "name", None) if isinstance(exc, ModuleNotFoundError) else None,
        "detalhes": detail[-20_000:],
    }


def _helpers(files: dict[str, str]) -> dict[str, Callable[..., Any]]:
    def pick(nome: str | None) -> Path:
        if nome is None:
            if len(files) == 1:
                return Path(next(iter(files.values())))
            raise KeyError("Diga qual arquivo: ler_texto('nome.txt'). Os arquivos estão em arquivos.")
        if nome in files:
            return Path(files[nome])
        if nome in files.values():
            return Path(nome)
        raise KeyError(
            f"Não há arquivo {nome!r} nesta caixa. Os arquivos são: {', '.join(files) or 'nenhum'}."
        )

    return {
        "ler_texto": lambda nome=None: python_text.read_text(pick(nome)),
        "ler_linhas": lambda nome=None: python_text.read_lines(pick(nome)),
        "ler_bytes": lambda nome=None: pick(nome).read_bytes(),
    }


def _frames(folder: Path, req: dict[str, Any]) -> list[Any]:
    frames: list[Any] = []
    for i in range(1, int(req.get("entradas", 0)) + 1):
        frame = pl.read_ipc(io.BytesIO((folder / f"in_{i}.arrow").read_bytes()))
        frames.append(frame.to_pandas() if req.get("formato") == "pandas" else frame)
    return frames


def run_once(
    code: str, req: dict[str, Any], frames: list[Any], files: dict[str, str], current: str | None
) -> Outputs:
    count = int(req.get("saidas", 1))
    out = Outputs(count, list(req.get("nomes") or []))
    names = list(req.get("nomes_entradas") or [])
    namespace: dict[str, Any] = {
        "__name__": "__caixa__",
        "__builtins__": __builtins__,
        "entrada": Tables(frames, names),
        "saida": out,
        "constantes": dict(req.get("constantes") or {}),
        "arquivos": dict(files),
        "arquivo_atual": current,
        "pl": pl,
        **_helpers(files),
    }
    if req.get("formato") == "pandas":
        import pandas as pd

        namespace["pd"] = pd
    exec(compile(code, CODE_NAME, "exec"), namespace)  # noqa: S102 — o código aprovado pela pessoa (constituição IV)
    return out


def _collect(
    results: list[tuple[str | None, Outputs]], count: int
) -> tuple[dict[int, pl.DataFrame], list[str]]:
    tables: dict[int, list[pl.DataFrame]] = {}
    notes: list[str] = []
    for current, out in results:
        for slot in range(1, count + 1):
            if slot not in out.values:
                continue
            frame, more = as_table(out.values[slot], slot)
            notes += [f"saída {slot}: {n}" for n in more]
            if current is not None:
                frame = frame.with_columns(pl.lit(current).alias("arquivo"))
            tables.setdefault(slot, []).append(frame)
    joined = {
        slot: pl.concat(parts, how="diagonal_relaxed") if len(parts) > 1 else parts[0]
        for slot, parts in tables.items()
    }
    return joined, list(dict.fromkeys(notes))


def execute(folder: Path) -> dict[str, Any]:
    """Roda o pedido da pasta e devolve a resposta (também gravada em ``resposta.json``)."""
    req = json.loads((folder / "pedido.json").read_text(encoding="utf-8"))
    code = str(req.get("codigo", ""))
    try:
        compile(code, CODE_NAME, "exec")
    except SyntaxError as exc:
        return {"ok": False, "erro": _error(exc, code)}
    extra = req.get("bibliotecas_pasta")
    if extra and extra not in sys.path:
        sys.path.append(extra)  # no fim: as do pacote vêm antes (RF-6552)
        sys.dont_write_bytecode = True  # nada é gravado na pasta das bibliotecas pelo código da caixa
    files = dict(req.get("arquivos") or {})
    stdout, stderr = sys.stdout, sys.stderr
    sys.stdout = _Messages(folder / "mensagens.txt", "out")
    sys.stderr = _Messages(folder / "mensagens.txt", "err")
    try:
        frames = _frames(folder, req)
        if req.get("por_arquivo") and files:
            results = [
                (name, run_once(code, req, frames, {name: path}, name)) for name, path in files.items()
            ]
        else:
            results = [(None, run_once(code, req, frames, files, None))]
        tables, notes = _collect(results, int(req.get("saidas", 1)))
    except SystemExit:
        return {
            "ok": False,
            "erro": {
                "tipo": "SystemExit",
                "mensagem": "O código chamou sys.exit(). Para terminar, só deixe o código acabar.",
                "linha": None,
                "trecho": "",
                "modulo": None,
                "detalhes": "",
            },
        }
    except BaseException as exc:
        return {"ok": False, "erro": _error(exc, code)}
    finally:
        for stream in (sys.stdout, sys.stderr):
            stream.flush()
        sys.stdout, sys.stderr = stdout, stderr
    written = {}
    for slot, frame in tables.items():
        path = folder / f"out_{slot}.arrow"
        frame.write_ipc(path)
        written[str(slot)] = str(path)
    return {"ok": True, "saidas": written, "notas": notes}


def serve(conn: Connection, folder: str) -> None:
    """Ponto de entrada do processo: limpa o ambiente, avisa "pronto", espera o "vai" e roda."""
    clean_environment()
    conn.send(("pronto",))
    try:
        if conn.recv() != "vai":
            return
    except EOFError, OSError:
        return
    try:
        answer = execute(Path(folder))
    except BaseException as exc:
        answer = {
            "ok": False,
            "erro": {
                "tipo": type(exc).__name__,
                "mensagem": str(exc),
                "linha": None,
                "trecho": "",
                "modulo": None,
                "detalhes": traceback.format_exc()[-20_000:],
            },
        }
    conn.send(("fim", answer))
