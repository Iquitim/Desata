"""A tela lendo do disco (spec 053, T05, RF-5316): Resultado, Perfil e Dashboard sem trazer a tabela para a memória."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import polars as pl
import pyarrow as pa
import pytest

from prodata.dashboard.filters import filter_options, used_columns
from prodata.engine import results
from prodata.engine.cache import ResultCache, StoredTables
from prodata.errors import InvalidInputError
from prodata.nodes.atomic import atomic_path
from prodata.nodes.bi import ChartConfig

WF, NODE = "tela", "caixa"


def _table(n: int, distinct_text: int = 0) -> pl.DataFrame:
    """``distinct_text``: quantos textos diferentes na coluna ``obs`` (0 = todos diferentes)."""
    return pl.DataFrame(
        {
            "id": range(n),
            "uf": [("SP", "RJ", "MG", "BA")[i % 4] for i in range(n)],
            "valor": [(i * 7919) % 100_003 / 10 for i in range(n)],
            "obs": [f"linha {i % distinct_text if distinct_text else i}" for i in range(n)],
        }
    )


def _on_disk(tmp: Path, df: pl.DataFrame) -> ResultCache:
    """Um resultado do grande volume: gravado no disco e registrado sem ser lido."""
    cache = ResultCache(tmp / "cache")
    path = cache.table_path(WF, NODE, "out")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_ipc(path, compression="zstd")
    cache.put_written(
        WF, NODE, ["out"], fingerprint="x", extra={}, elapsed_ms=1.0,
        port_bytes={"out": int(df.estimated_size())}, summary=None,
    )  # fmt: skip
    return cache


def _in_memory(tmp: Path, df: pl.DataFrame) -> ResultCache:
    from prodata.engine.cache import NodeEntry

    cache = ResultCache(tmp / "cache_mem")
    cache.put(WF, NODE, NodeEntry(fingerprint="x", tables={"out": df}), persist=False)
    return cache


def _loaded(cache: ResultCache) -> bool:
    entry = cache.get(WF, NODE)
    assert entry is not None
    return not isinstance(entry.tables, StoredTables) or entry.tables.is_loaded("out")


def test_disk_and_memory_give_the_same_page_profile_and_values(tmp_path: Path) -> None:
    df = _table(20_000)
    disk, memory = _on_disk(tmp_path, df), _in_memory(tmp_path, df)
    filters = [results.ExploreFilter(column="uf", op="ne", value="BA")]
    for kwargs in (
        {"sort_col": "valor", "sort_desc": True, "offset": 30, "limit": 25},
        {"offset": 19_990, "limit": 50},
        {"search": "linha 19", "sort_col": "uf", "filters": filters},
    ):
        a = results.page(disk, WF, NODE, "out", **kwargs)  # type: ignore[arg-type]
        b = results.page(memory, WF, NODE, "out", **kwargs)  # type: ignore[arg-type]
        assert a == b
    values = results.distinct_values(disk, WF, NODE, "out", "uf", limit=2, search="")
    assert values == results.distinct_values(memory, WF, NODE, "out", "uf", limit=2, search="")
    assert values["distinct"] == 4 and values["truncated"] and len(values["values"]) == 2
    assert not _loaded(disk)  # nada disso trouxe a tabela para a memória do programa


def test_ties_keep_the_arrival_order(tmp_path: Path) -> None:
    """Muitos empates espalhados por vários lotes: a página é a mesma da ordenação estável na memória."""
    df = _table(20_000)
    cache = ResultCache(tmp_path / "cache")
    path = cache.table_path(WF, NODE, "out")
    path.parent.mkdir(parents=True, exist_ok=True)
    with pa.ipc.new_file(str(path), df.to_arrow().schema) as writer:  # lotes de 1.000 linhas
        writer.write_table(df.to_arrow(), max_chunksize=1000)
    cache.put_written(
        WF, NODE, ["out"], fingerprint="x", extra={}, elapsed_ms=1.0, port_bytes={"out": 0}, summary=None
    )
    for desc in (False, True):
        page = results.page(cache, WF, NODE, "out", sort_col="uf", sort_desc=desc, offset=4995, limit=10)
        expected = df.sort("uf", descending=desc, maintain_order=True).slice(4995, 10)["id"].to_list()
        assert [r["id"] for r in page["rows"]] == expected, desc


def _peak(kind: str, rows: int, folder: Path) -> int:
    script = Path(__file__).with_name("medir_tela.py")
    out = subprocess.run(
        [sys.executable, str(script), kind, str(rows), str(folder)],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(out.stdout.strip().splitlines()[-1])


@pytest.mark.lento
@pytest.mark.parametrize("kind", ["pagina", "perfil"])
def test_reading_from_disk_does_not_grow_with_the_table(kind: str, tmp_path: Path) -> None:
    """A página ordenada e o perfil de um resultado no disco: com 8× mais linhas, a memória não sobe junto. Cada
    medição num processo limpo (a primeira conta do Polars num processo reserva memória para as threads)."""
    small, big = _peak(kind, 1_000_000, tmp_path), _peak(kind, 8_000_000, tmp_path)
    # A tabela de 8 mi ocupa ~350 MB na memória: lida inteira, a diferença passaria disso; lote a lote, fica em ~60 MB.
    assert big - small < 150 * 2**20, (small, big)


def test_broken_file_gives_the_friendly_message_and_is_discarded(tmp_path: Path) -> None:
    cache = _on_disk(tmp_path, _table(100))
    cache.table_path(WF, NODE, "out").write_bytes(b"estragado")
    with pytest.raises(InvalidInputError, match="execute o fluxo de novo"):
        results.page(cache, WF, NODE, "out")
    assert cache.get(WF, NODE) is None


def test_in_memory_error_does_not_discard_the_result(tmp_path: Path) -> None:
    cache = _in_memory(tmp_path, _table(100))
    with pytest.raises(InvalidInputError):  # filtro numa coluna que não existe
        results.page(cache, WF, NODE, "out", filters=[results.ExploreFilter(column="x", op="eq", value=1)])
    assert cache.get(WF, NODE) is not None


def test_replacing_waits_while_the_screen_reads(tmp_path: Path) -> None:
    """No Windows, a troca do arquivo é negada enquanto alguém o lê: a gravação espera, em vez de falhar."""
    target = tmp_path / "saida.arrow"
    _table(10).write_ipc(target)
    holding = threading.Event()

    def reader() -> None:
        with target.open("rb"):
            holding.set()
            time.sleep(0.4)

    thread = threading.Thread(target=reader)
    thread.start()
    holding.wait()
    with atomic_path(target) as tmp:
        _table(3).write_ipc(tmp)
    thread.join()
    assert pl.read_ipc(target).height == 3


def test_dashboard_reads_only_the_columns_it_uses(tmp_path: Path) -> None:
    df = _table(1000)
    path = tmp_path / "visual.arrow"
    df.write_ipc(path)
    lf = pl.scan_ipc(path)
    cfg = ChartConfig(x_column="uf", y_column="valor")
    assert used_columns("bi.chart", cfg, lf, []) == ["uf", "valor"] == used_columns("bi.chart", cfg, df, [])
    assert filter_options([lf]) == filter_options([df])
