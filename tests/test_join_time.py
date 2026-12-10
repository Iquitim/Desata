"""Spec 062 T08: Join, Summarize, Sort e Unique com data, data e hora, hora e duração.

O Join junta data com data e hora pelo dia quando a chave pede ("Juntar pelo dia"); tipos que nunca casam param com
uma mensagem que diz o que fazer. Memória, grande volume e SQL dão o mesmo resultado.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from prodata.engine import duck
from prodata.engine.sql.fragment import SQL_REGISTRY, SqlContext
from prodata.engine.sql.macros import install_all
from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from test_sql_equivalence import _inputs, assert_same, run_both

VENDAS = pl.DataFrame(
    {
        "id": [1, 2, 3, 4],
        "quando": [
            datetime(2026, 3, 2, 8, 15),
            datetime(2026, 3, 2, 17, 40),
            datetime(2026, 3, 3, 23, 59),
            datetime(2026, 3, 5, 0, 1),
        ],
    }
)
COTACAO = pl.DataFrame(
    {"dia": [date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4)], "valor": [5.1, 5.2, 5.3]}
)
POR_DIA = {"keys": [{"left": "quando", "right": "dia", "day_match": True}]}


def _eager(
    config: dict[str, Any], store: DatasetStore, tmp_path: Path, left: Any = VENDAS, right: Any = COTACAO
):
    spec = REGISTRY["transform.join"]
    return spec.run(
        NodeContext({"L": left, "R": right}, {}, store, tmp_path), spec.config.model_validate(config)
    )


def test_data_e_hora_com_data_junta_pelo_dia(store: DatasetStore, tmp_path: Path) -> None:
    out = _eager(POR_DIA, store, tmp_path).tables
    assert out["J"]["id"].to_list() == [1, 2, 3]
    assert out["J"]["valor"].to_list() == [5.1, 5.1, 5.2]
    assert out["J"].columns == ["id", "quando", "dia", "valor"]  # nada das colunas de apoio
    assert out["L"]["id"].to_list() == [4]
    assert out["L"].columns == VENDAS.columns
    assert out["R"]["dia"].to_list() == [date(2026, 3, 4)]
    assert out["R"].columns == COTACAO.columns


def test_pelo_dia_avisa_a_multiplicacao_contando_pelo_dia(store: DatasetStore, tmp_path: Path) -> None:
    right = pl.DataFrame({"dia": [date(2026, 3, 2), date(2026, 3, 2)], "valor": [1.0, 2.0]})
    out = _eager(POR_DIA, store, tmp_path, right=right)
    assert out.tables["J"].height == 4
    assert out.extra["join_multiplied"]["left_rows"] == 2


def test_duas_datas_e_hora_pelo_dia_ignoram_a_hora(store: DatasetStore, tmp_path: Path) -> None:
    right = pl.DataFrame({"momento": [datetime(2026, 3, 3, 6, 0)], "turno": ["manhã"]})
    config = {"keys": [{"left": "quando", "right": "momento", "day_match": True}]}
    assert _eager(config, store, tmp_path, right=right).tables["J"]["id"].to_list() == [3]
    exact = {"keys": [{"left": "quando", "right": "momento"}]}
    assert _eager(exact, store, tmp_path, right=right).tables["J"].height == 0


@pytest.mark.parametrize(
    ("right", "config", "message"),
    [
        (COTACAO, {"keys": [{"left": "quando", "right": "dia"}]}, "Marque 'Juntar pelo dia'"),
        (
            pl.DataFrame({"codigo": ["1", "2"]}),
            {"keys": [{"left": "id", "right": "codigo"}]},
            "[id] é número e [codigo] é texto: os valores nunca casam. Converta uma delas num Select",
        ),
        (
            pl.DataFrame({"codigo": ["1", "2"]}),
            {"keys": [{"left": "id", "right": "codigo", "day_match": True}]},
            "'Juntar pelo dia' vale para chaves de data",
        ),
    ],
    ids=["data-sem-pelo-dia", "numero-com-texto", "pelo-dia-sem-data"],
)
def test_tipos_que_nao_casam_dizem_o_que_fazer(
    right: pl.DataFrame, config: dict[str, Any], message: str, store: DatasetStore, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match=None) as caught:
        _eager(config, store, tmp_path, right=right)
    assert message in str(caught.value)


def test_numeros_de_tipos_diferentes_continuam_juntando(store: DatasetStore, tmp_path: Path) -> None:
    right = pl.DataFrame({"codigo": [1.0, 2.5, 3.0], "nome": ["a", "meio", "c"]})  # 2,5 não é 2
    out = _eager({"keys": [{"left": "id", "right": "codigo"}]}, store, tmp_path, right=right)
    assert out.tables["J"]["nome"].to_list() == ["a", "c"]


JOIN_CASES = [
    POR_DIA,
    {**POR_DIA, "keys_mode": "left"},
    {**POR_DIA, "keys_mode": "right"},
    {**POR_DIA, "stack": "LJR"},
]


@pytest.mark.parametrize("config", JOIN_CASES, ids=["ambas", "esquerda", "direita", "empilha"])
def test_pelo_dia_sql_igual_ao_motor(config: dict[str, Any], store: DatasetStore, tmp_path: Path) -> None:
    assert_same(run_both("transform.join", {"L": VENDAS, "R": COTACAO}, store, tmp_path, **config))


@pytest.mark.parametrize("config", JOIN_CASES, ids=["ambas", "esquerda", "direita", "empilha"])
def test_pelo_dia_grande_volume_igual_a_memoria(
    config: dict[str, Any], store: DatasetStore, tmp_path: Path
) -> None:
    spec = REGISTRY["transform.join"]
    cfg = spec.config.model_validate(config)
    eager = spec.run(NodeContext({"L": VENDAS, "R": COTACAO}, {}, store, tmp_path), cfg)
    lazy = {"L": VENDAS.lazy(), "R": COTACAO.lazy()}
    planned = spec.lazy(NodeContext({}, {}, store, tmp_path, lazy_inputs=lazy), cfg)  # type: ignore[misc]
    assert set(planned.tables) == set(eager.tables)
    for port, table in eager.tables.items():
        assert planned.tables[port].collect().equals(table), port


def test_sql_tambem_recusa_tipos_que_nao_casam() -> None:
    with pytest.raises(ValueError, match="Juntar pelo dia"):
        _sql_only({"keys": [{"left": "quando", "right": "dia"}]}, {"L": VENDAS, "R": COTACAO})


# ------------------------------------------------------------------ Summarize, Sort e Unique com hora e duração

PONTO = pl.DataFrame(
    {
        "pessoa": ["ana", "bia", "ana", "bia", "ana"],
        "entrada": [time(8, 0), time(9, 30), time(7, 45), time(9, 30), time(8, 15)],
        "trabalho": [
            timedelta(hours=8),
            timedelta(hours=7, minutes=30),
            timedelta(hours=9, minutes=15),
            timedelta(hours=7, minutes=30),
            timedelta(hours=6),
        ],
    }
)


def test_resumo_soma_a_duracao_e_tira_a_media_da_hora(store: DatasetStore, tmp_path: Path) -> None:
    aggs = [
        {"column": "trabalho", "agg": "sum", "alias": "total"},
        {"column": "trabalho", "agg": "mean", "alias": "media"},
        {"column": "entrada", "agg": "min", "alias": "primeira"},
        {"column": "entrada", "agg": "max", "alias": "ultima"},
        {"column": "entrada", "agg": "mean", "alias": "chegada"},
    ]
    results = run_both(
        "transform.summarize", {"in": PONTO}, store, tmp_path, group_by=["pessoa"], aggregations=aggs
    )
    assert_same(results)
    engine = results["out"][1]
    assert engine.row(0, named=True) == {
        "pessoa": "ana",
        "total": timedelta(hours=23, minutes=15),
        "media": timedelta(hours=7, minutes=45),
        "primeira": time(7, 45),
        "ultima": time(8, 15),
        "chegada": time(8, 0),
    }


def test_resumo_recusa_somar_hora_do_dia(store: DatasetStore, tmp_path: Path) -> None:
    spec = REGISTRY["transform.summarize"]
    cfg = spec.config.model_validate({"aggregations": [{"column": "entrada", "agg": "sum"}]})
    with pytest.raises(ValueError, match="hora"):
        spec.run(NodeContext({"in": PONTO}, {}, store, tmp_path), cfg)


def test_ordena_por_hora_e_duracao(store: DatasetStore, tmp_path: Path) -> None:
    config = {"sorts": [{"column": "entrada"}, {"column": "trabalho", "descending": True}]}
    results = run_both("prep.sort", {"in": PONTO}, store, tmp_path, **config)
    assert_same(results)
    engine = results["out"][1]
    assert engine["entrada"].to_list() == [time(7, 45), time(8, 0), time(8, 15), time(9, 30), time(9, 30)]


def test_unico_por_hora_e_duracao(store: DatasetStore, tmp_path: Path) -> None:
    results = run_both("prep.unique", {"in": PONTO}, store, tmp_path, keys=["entrada", "trabalho"])
    assert_same(results)
    assert results["U"][1].height == 4
    assert results["D"][1]["pessoa"].to_list() == ["bia"]


# ------------------------------------------------------------------ alto desempenho (DuckDB)


def _duck(tool: str, config: dict[str, Any], inputs: dict[str, pl.DataFrame], tmp_path: Path) -> Any:
    spec = REGISTRY[tool]
    cfg = spec.config.model_validate(config)
    ctx = NodeContext(inputs, {}, None, tmp_path)  # type: ignore[arg-type]
    return spec.run(ctx, cfg), duck.run(tool, ctx, cfg, spec.run, tmp_path / "duck", 512)


def test_alto_desempenho_junta_pelo_dia_no_polars(tmp_path: Path) -> None:
    right = pl.DataFrame({"momento": [datetime(2026, 3, 3, 6, 0)], "turno": ["manhã"]})
    config = {"keys": [{"left": "quando", "right": "momento", "day_match": True}]}
    _, got = _duck("transform.join", config, {"L": VENDAS, "R": right}, tmp_path)
    assert got is None  # mesmo tipo dos dois lados, mas pelo dia: o DuckDB juntaria pela hora exata


@pytest.mark.parametrize(
    ("tool", "config"),
    [
        ("prep.sort", {"sorts": [{"column": "entrada", "descending": True}, {"column": "pessoa"}]}),
        ("prep.unique", {"keys": ["entrada"]}),
    ],
    ids=["sort", "unique"],
)
def test_alto_desempenho_com_hora_no_duckdb_e_duracao_no_polars(
    tool: str, config: dict[str, Any], tmp_path: Path
) -> None:
    expected, got = _duck(tool, config, {"in": PONTO.drop("trabalho")}, tmp_path)
    assert got is not None and got.extra["motor"]["nome"] == "DuckDB"
    for port, table in expected.tables.items():
        assert_frame_equal(got.tables[port], table), port
    assert _duck(tool, config, {"in": PONTO}, tmp_path)[1] is None  # a duração fica no Polars, que é exato


def test_juntar_pelo_dia_so_aparece_para_chaves_de_data() -> None:
    from prodata.nodes.base import describe_fields

    keys = next(f for f in describe_fields(REGISTRY["transform.join"].config) if f["name"] == "keys")
    day = next(f for f in keys["item_fields"] if f["name"] == "day_match")
    assert day["show_if_types"] == {"left": ["Date", "Datetime"], "right": ["Date", "Datetime"]}
    assert day["default"] is False


def test_pelo_dia_com_data_anterior_mais_proxima_diz_o_que_fazer(store: DatasetStore, tmp_path: Path) -> None:
    config = {**POR_DIA, "match": "previous"}
    with pytest.raises(ValueError, match="desmarque a opção"):
        _eager(config, store, tmp_path)
    with pytest.raises(ValueError, match="desmarque a opção"):
        _sql_only(config, {"L": VENDAS, "R": COTACAO})


def _sql_only(config: dict[str, Any], tables: dict[str, pl.DataFrame]) -> Any:
    """Só a tradução para SQL, sem rodar o motor antes (que já recusaria)."""
    con = duckdb.connect(":memory:")
    install_all(con)
    try:
        ctx = SqlContext(_inputs(con, tables), sample=lambda port: tables.get(port))
        return SQL_REGISTRY["transform.join"](ctx, REGISTRY["transform.join"].config.model_validate(config))
    finally:
        con.close()
