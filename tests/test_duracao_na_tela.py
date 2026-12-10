"""Uma coluna de Duração na tela (spec 062, RF-6211): Resultado, Perfil, busca, valores e filtros da grade.

O polars não converte duração em texto: antes, a aba Resultado de qualquer tabela com Duração dava "Erro 500"
(o perfil da coluna), e a busca, a lista de valores e o filtro da grade caíam do mesmo jeito.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl
import pytest

from prodata.engine import profiling, results
from prodata.engine.as_text import text_series
from prodata.engine.cache import NodeEntry, ResultCache
from prodata.errors import InvalidInputError

WF, NODE = "tela", "caixa"
FRAME = pl.DataFrame(
    {
        "id": [1, 2, 3, 4],
        "tempo": [
            dt.timedelta(hours=64, minutes=30),
            dt.timedelta(hours=4, minutes=30),
            dt.timedelta(hours=-24),
            None,
        ],
        "hora": [dt.time(8), dt.time(22, 30), dt.time(5, 59), dt.time(12)],
    }
)


def _caches(tmp: Path) -> list[ResultCache]:
    memory = ResultCache(tmp / "mem")
    memory.put(WF, NODE, NodeEntry(fingerprint="x", tables={"out": FRAME}), persist=False)
    disk = ResultCache(tmp / "disco")
    path = disk.table_path(WF, NODE, "out")
    path.parent.mkdir(parents=True, exist_ok=True)
    FRAME.write_ipc(path)
    disk.put_written(
        WF, NODE, ["out"], fingerprint="x", extra={}, elapsed_ms=1.0,
        port_bytes={"out": int(FRAME.estimated_size())}, summary=None,
    )  # fmt: skip
    return [memory, disk]


def test_texto_da_duracao() -> None:
    assert text_series(FRAME["tempo"]).to_list() == ["64:30:00", "4:30:00", "-24:00:00", None]
    assert text_series(FRAME["id"]).to_list() == ["1", "2", "3", "4"]


def test_perfil_da_coluna_de_duracao() -> None:
    columns = {c["name"]: c for c in profiling.profile(FRAME)["columns"]}
    assert columns["tempo"]["type"] == "Duration"
    assert columns["tempo"]["null_count"] == 1


def test_resultado_busca_e_valores_com_duracao(tmp_path: Path) -> None:
    for cache in _caches(tmp_path):
        page = results.page(cache, WF, NODE, "out")
        assert page["filtered_count"] == 4
        # a busca acha pelo texto da tela, nas duas colunas de tempo
        assert results.page(cache, WF, NODE, "out", search="64:30")["filtered_count"] == 1
        assert results.page(cache, WF, NODE, "out", search="22:30")["filtered_count"] == 1
        values = results.distinct_values(cache, WF, NODE, "out", "tempo")
        assert sorted(v["value"] for v in values["values"]) == ["-24:00:00", "4:30:00", "64:30:00"]


@pytest.mark.parametrize(
    ("column", "op", "value", "value2", "ids"),
    [
        ("tempo", "eq", "64:30:00", None, [1]),  # o valor que o menu da célula manda
        ("tempo", "gt", "5:00", None, [1]),  # como tempo: "64:30:00" > "5:00", e não como texto
        ("tempo", "lt", "90 min", None, [3]),
        ("tempo", "between", "1 h", "24:00", [2]),
        ("hora", "ge", "12:00", None, [2, 4]),  # "9:00" viria depois de "12:00" em texto
        ("hora", "between", "05:00", "09:00", [1, 3]),
        ("tempo", "contains", "30", None, [1, 2]),
        ("tempo", "in", "4:30:00,-24:00:00", None, [2, 3]),
    ],
)
def test_filtro_da_grade_compara_hora_e_duracao_como_tempo(
    column: str, op: str, value: str, value2: str | None, ids: list[int]
) -> None:
    f = results.ExploreFilter(column=column, op=op, value=value, value2=value2)  # type: ignore[arg-type]
    assert results.apply_filters(FRAME, [f])["id"].to_list() == ids


def test_filtro_da_grade_com_duracao_que_nao_entende_explica() -> None:
    f = results.ExploreFilter(column="tempo", op="gt", value="banana")
    with pytest.raises(InvalidInputError, match="banana"):
        results.apply_filters(FRAME, [f])
