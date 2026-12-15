"""Grande volume e memória dão a mesma tabela (spec 053, RF-5313, CA-05), caixa por caixa.

A entrada da versão em partes vem de um Parquet lido com ``scan_parquet`` e o plano roda no motor em partes do
Polars (``engine="streaming"``), como no modo grande volume. A comparação é exata: mesmas colunas, mesmos tipos, mesma
ordem de linhas.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from prodata.ingestion import DatasetStore
from prodata.nodes import REGISTRY, NodeContext
from prodata.nodes.base import NotStreamableError

N = 3000


def _reference(n: int = N, offset: int = 0) -> pl.DataFrame:
    names = [
        "São Paulo",
        "  rio de janeiro ",
        "",
        None,
        "BELO   HORIZONTE",
        "Curitiba",
        "são luís",
        "Salvador",
    ]
    return pl.DataFrame(
        {
            "id": [i + offset for i in range(n)],
            "nome": [names[i % len(names)] for i in range(n)],
            "valor": [None if i % 11 == 0 else round((i * 37 % 1000) / 7, 3) for i in range(n)],
            "qtd": [None if i % 13 == 0 else i % 40 for i in range(n)],
            "data": [date(2026, 1 + i % 12, 1 + i % 28) for i in range(n)],
            "momento": [datetime(2026, 3, 1 + i % 10, i % 24, i % 60) for i in range(n)],
            "ativo": [None if i % 17 == 0 else i % 3 == 0 for i in range(n)],
            "codigo": [f"{i % 500:04d}" for i in range(n)],
            "partes": [
                None if i % 19 == 0 else ", ".join(f"p{j}" for j in range(i % 4 + 1)) for i in range(n)
            ],
        }
    )


@pytest.fixture
def parquet(tmp_path: Path) -> Path:
    path = tmp_path / "entrada.parquet"
    _reference().write_parquet(path, row_group_size=500)  # vários grupos: o motor lê em partes de verdade
    return path


def _both(
    store: DatasetStore, tmp_path: Path, tool: str, config: dict[str, Any], inputs: dict[str, Path]
) -> tuple[dict[str, pl.DataFrame], dict[str, pl.DataFrame]]:
    spec = REGISTRY[tool]
    assert spec.lazy is not None, f"{tool} não tem versão em partes"
    cfg = spec.config.model_validate(config)
    eager = spec.run(
        NodeContext({p: pl.read_parquet(f) for p, f in inputs.items()}, {}, store, tmp_path), cfg
    )
    ctx = NodeContext({}, {}, store, tmp_path, lazy_inputs={p: pl.scan_parquet(f) for p, f in inputs.items()})
    planned = spec.lazy(ctx, cfg)
    lazy = {p: lf.collect(engine="streaming") for p, lf in planned.tables.items()}
    for con in ctx.keep_alive:
        con.close()
    return eager.tables, lazy


def _same(eager: dict[str, pl.DataFrame], lazy: dict[str, pl.DataFrame]) -> None:
    assert set(eager) == set(lazy)
    for port, df in eager.items():
        assert_frame_equal(lazy[port], df, check_exact=True), port
        assert df.height or port in ("F", "D", "L", "R"), "o caso de teste devia ter linhas"


CASES: list[tuple[str, dict[str, Any]]] = [
    ("prep.filter", {"column": "valor", "operator": ">", "value": "50"}),
    ("prep.filter", {"column": "valor", "operator": "<=", "value": "12,5"}),
    ("prep.filter", {"column": "nome", "operator": "contains", "value": "SÃO"}),
    ("prep.filter", {"column": "nome", "operator": "starts_with", "value": "  rio"}),
    ("prep.filter", {"column": "nome", "operator": "is_empty"}),
    ("prep.filter", {"column": "nome", "operator": "is_not_null"}),
    ("prep.filter", {"column": "data", "operator": ">=", "value": "01/06/2026"}),
    ("prep.filter", {"column": "momento", "operator": "==", "value": "05/03/2026"}),
    ("prep.filter", {"column": "ativo", "operator": "==", "value": "sim"}),
    ("prep.filter", {"column": "codigo", "operator": "==", "value": "0042"}),
    ("prep.filter", {"mode": "expression", "expression": "[qtd] * 2 > 50 OR IsNull([valor])"}),
    ("prep.filter", {"mode": "expression", "expression": "Contains(Lowercase([nome]), 'são') AND [ativo]"}),
    ("prep.formula", {"formulas": [{"column": "total", "expression": "[valor] * [qtd]"}]}),
    (
        "prep.formula",
        {
            "formulas": [
                {"column": "maior", "expression": "Uppercase(Trim([nome]))"},
                {"target": "existing", "existing": "qtd", "type": "Float64", "expression": "[qtd] / 3"},
                {"column": "mes", "type": "Int64", "expression": "Month([data])"},
                {"column": "rotulo", "expression": "IIF([valor] > 100, Concat([maior], '!'), 'pequeno')"},
            ]
        },
    ),
    ("prep.formula", {"formulas": [{"column": "parte_do_total", "expression": "[valor] / Sum([valor])"}]}),
    ("prep.cleanse", {}),
    (
        "prep.cleanse",
        {
            "collapse_whitespace": True,
            "case_mode": "title",
            "replace_null_string": True,
            "replace_null_numeric": True,
            "numeric_default": 7,
        },
    ),
    ("prep.unique", {"keys": ["nome"]}),
    ("prep.unique", {"keys": ["nome", "ativo"]}),
    ("prep.unique", {}),
    ("prep.sort", {"sorts": [{"column": "valor", "descending": True}, {"column": "nome"}]}),
    ("prep.sort", {"sorts": [{"column": "ativo"}]}),  # muitos empates: a ordem de chegada se mantém
    ("prep.sample", {"mode": "first", "n": 10}),
    ("prep.sample", {"mode": "last", "n": 7}),
    ("prep.text_to_columns", {"column": "partes", "delimiter": ","}),
    ("prep.text_to_columns", {"column": "partes", "delimiter": ",", "max_parts": 2, "keep_original": True}),
    ("prep.text_to_columns", {"column": "partes", "delimiter": ",", "mode": "rows"}),
]


@pytest.mark.parametrize(("tool", "config"), CASES, ids=[f"{t}-{i}" for i, (t, _) in enumerate(CASES)])
def test_same_table_in_both_modes(
    store: DatasetStore, tmp_path: Path, parquet: Path, tool: str, config: dict[str, Any]
) -> None:
    _same(*_both(store, tmp_path, tool, config, {"in": parquet}))


@pytest.mark.parametrize(
    "config",
    [{}, {"source_column": "origem"}, {"mode": "by_position"}],
    ids=["nome", "origem", "posicao"],
)
def test_union_same_in_both_modes(
    store: DatasetStore, tmp_path: Path, parquet: Path, config: dict[str, Any]
) -> None:
    other = tmp_path / "outra.parquet"
    second = _reference(500, offset=10_000)
    if config.get("mode") != "by_position":
        second = second.drop("codigo").with_columns(pl.lit("x").alias("so_na_segunda"))
    second.write_parquet(other)
    _same(*_both(store, tmp_path, "transform.union", config, {"in1": parquet, "in2": other}))


def test_random_sample_says_it_needs_the_whole_table(
    store: DatasetStore, tmp_path: Path, parquet: Path
) -> None:
    """RF-5314: a configuração que precisa da tabela inteira diz por quê, para a tela mostrar antes de executar."""
    with pytest.raises(NotStreamableError, match="tabela inteira"):
        _both(store, tmp_path, "prep.sample", {"mode": "random", "n": 10}, {"in": parquet})


def test_errors_are_the_same_before_reading(store: DatasetStore, tmp_path: Path, parquet: Path) -> None:
    """Coluna que não existe: a mesma mensagem nos dois modos, já ao montar o plano."""
    for tool, config in [
        ("prep.filter", {"column": "nao_existe", "operator": "==", "value": "1"}),
        ("prep.sort", {"sorts": [{"column": "nao_existe"}]}),
        ("prep.unique", {"keys": ["nao_existe"]}),
        ("prep.formula", {"formulas": [{"column": "x", "expression": "[nao_existe] + 1"}]}),
    ]:
        spec = REGISTRY[tool]
        cfg = spec.config.model_validate(config)
        with pytest.raises(ValueError) as eager:
            spec.run(NodeContext({"in": pl.read_parquet(parquet)}, {}, store, tmp_path), cfg)
        lazy_ctx = NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": pl.scan_parquet(parquet)})
        with pytest.raises(ValueError) as lazy:
            spec.lazy(lazy_ctx, cfg)  # type: ignore[misc]
        assert str(lazy.value) == str(eager.value), tool


def test_catalog_marks_streaming_tools() -> None:
    """RF-5313: a lista das compatíveis fica no catálogo de cada ferramenta (``streaming``)."""
    described = {s.type: s.describe()["streaming"] for s in REGISTRY.values()}
    for tool in ("prep.filter", "prep.formula", "prep.sort", "transform.union"):
        assert described[tool] is True
    assert described["prep.multirow"] is False  # precisa da tabela inteira (RF-5314)


def test_uncommon_types_survive_the_trip_through_duckdb(store: DatasetStore, tmp_path: Path) -> None:
    """A Formula e o Filter por expressão passam a tabela pelo DuckDB: cada coluna volta com o tipo exato que tinha."""
    from datetime import time, timedelta
    from decimal import Decimal

    path = tmp_path / "tipos.parquet"
    pl.DataFrame(
        {
            "n": [1, 2, 3, 4],
            "hora": [time(8, 30), time(12), None, time(23, 59, 59)],
            "duracao": [timedelta(minutes=5), None, timedelta(hours=2), timedelta(seconds=1)],
            "preco": pl.Series(
                [Decimal("1.50"), Decimal("22.10"), None, Decimal("0.01")], dtype=pl.Decimal(10, 2)
            ),
            "quando": pl.Series(
                [datetime(2026, 1, 1, 10), None, datetime(2026, 6, 1, 9), datetime(2026, 12, 31, 23)]
            ).dt.replace_time_zone("America/Sao_Paulo"),
            "grupo": pl.Series(["a", "b", "a", None], dtype=pl.Categorical),
            "pequeno": pl.Series([1, 2, 3, 255], dtype=pl.UInt8),
            "lista": [["x", "y"], [], None, ["z"]],
        }
    ).write_parquet(path)
    for tool, config in [
        ("prep.formula", {"formulas": [{"column": "dobro", "expression": "[n] * 2"}]}),
        ("prep.filter", {"mode": "expression", "expression": "[n] >= 2"}),
    ]:
        _same(*_both(store, tmp_path, tool, config, {"in": path}))


def test_computed_columns_stay_on_their_rows_in_big_tables(store: DatasetStore, tmp_path: Path) -> None:
    """As colunas que o DuckDB calcula voltam ao lado das originais, linha a linha: com 300 mil linhas em 30 partes,
    cada linha fica com o próprio valor (a fórmula usa o id, então uma linha fora do lugar aparece)."""
    path = tmp_path / "grande.parquet"
    n = 300_000
    pl.DataFrame({"id": range(n), "texto": [f"linha {i}" for i in range(n)]}).write_parquet(
        path, row_group_size=10_000
    )
    double = {"formulas": [{"column": "dobro", "type": "Int64", "expression": "[id] * 2"}]}
    eager, lazy = _both(store, tmp_path, "prep.formula", double, {"in": path})
    _same(eager, lazy)
    out = lazy["out"]
    assert out.height == n and (out["dobro"] == out["id"] * 2).all()
    _same(
        *_both(
            store,
            tmp_path,
            "prep.filter",
            {"mode": "expression", "expression": "Mod([id], 7) = 3"},
            {"in": path},
        )
    )


# ------------------------------------------------------------------ Select, Summarize e Join (com os avisos)


def _both_full(
    store: DatasetStore, tmp_path: Path, tool: str, config: dict[str, Any], inputs: dict[str, Path]
) -> tuple[Any, Any, dict[str, pl.DataFrame]]:
    spec = REGISTRY[tool]
    assert spec.lazy is not None
    cfg = spec.config.model_validate(config)
    eager = spec.run(
        NodeContext({p: pl.read_parquet(f) for p, f in inputs.items()}, {}, store, tmp_path), cfg
    )
    ctx = NodeContext({}, {}, store, tmp_path, lazy_inputs={p: pl.scan_parquet(f) for p, f in inputs.items()})
    planned = spec.lazy(ctx, cfg)
    return eager, planned, {p: lf.collect(engine="streaming") for p, lf in planned.tables.items()}


@pytest.fixture
def texts(tmp_path: Path) -> Path:
    """Textos para converter: brasileiro, americano, R$, datas em vários formatos, booleanos e lixo."""
    n = 2400
    br = ["1.234,56", "R$ 12,5", " 0,5 ", "1.200", "abc", "", None, "7"]
    us = ["1,234.56", "12.5", "0.5", "1,200", "x", None, "3.75", "1,234,567"]
    datas = ["2026-03-01", "01/03/2026", "1.3.2026", "2026-10", "lixo", None, "31/12/2025 10:00", "45000"]
    bools = ["sim", "NÃO", "x", "talvez", None, "true", "0", "V"]
    path = tmp_path / "textos.parquet"
    pl.DataFrame(
        {
            "br": [br[i % 8] for i in range(n)],
            "us": [us[i % 8] for i in range(n)],
            "data_txt": [datas[i % 8] for i in range(n)],
            "flag": [bools[i % 8] for i in range(n)],
            "serial": [None if i % 9 == 0 else 45_000 + i for i in range(n)],
            "momento": [datetime(2026, 1, 1 + i % 28, i % 24) for i in range(n)],
            "resto": [f"r{i}" for i in range(n)],
        }
    ).write_parquet(path, row_group_size=300)
    return path


def _field(name: str, **kw: Any) -> dict[str, Any]:
    return {"name": name, **kw}


SELECT_CASES: list[dict[str, Any]] = [
    {
        "fields": [_field("br", cast="Float64"), _field("us", cast="Float64")]
    },  # automático: cada coluna decide
    {"fields": [_field("br", cast="Int64"), _field("us", cast="Int64")], "number_format": "br"},
    {"fields": [_field("us", cast="Float64")], "number_format": "us"},
    {
        "fields": [
            _field("data_txt", cast="Date"),
            _field("serial", cast="Date"),
            _field("momento", cast="Date"),
        ]
    },
    {"fields": [_field("flag", cast="Boolean"), _field("serial", cast="String")]},
    {"fields": [_field("resto", keep=False), _field("br", rename="valor_br")], "order": ["us", "flag"]},
    {
        "fields": [
            _field(c, keep=False) for c in ("br", "us", "data_txt", "flag", "serial", "momento", "resto")
        ]
    },
]


@pytest.mark.parametrize("config", SELECT_CASES, ids=[f"select-{i}" for i in range(len(SELECT_CASES))])
def test_select_same_table_and_warnings(
    store: DatasetStore, tmp_path: Path, texts: Path, config: dict[str, Any]
) -> None:
    eager, planned, lazy = _both_full(store, tmp_path, "prep.select", config, {"in": texts})
    assert set(lazy) == set(eager.tables)
    for port, df in eager.tables.items():
        assert_frame_equal(lazy[port], df, check_exact=True)
    assert planned.extra == eager.extra  # os mesmos avisos: formato americano e o que não converteu


AGGS = ["sum", "mean", "median", "mode", "std", "min", "max", "count", "n_unique", "first", "last"]


@pytest.mark.parametrize(
    "config",
    [
        {"group_by": ["nome"], "aggregations": [{"column": "valor", "agg": a} for a in AGGS]},
        {
            "group_by": ["nome", "ativo"],
            "aggregations": [
                {"column": "qtd", "agg": "sum", "alias": "total"},
                {"agg": "count_all"},
                {"column": "codigo", "agg": "concat"},
            ],
        },
        {
            "group_by": [],
            "aggregations": [{"column": "valor", "agg": "sum"}, {"column": "data", "agg": "max"}],
        },
        {"group_by": ["uf_inexistente_nao"], "aggregations": []},
    ],
    ids=["todas-as-operacoes", "duas-chaves", "total-geral", "erro"],
)
def test_summarize_same_in_both_modes(
    store: DatasetStore, tmp_path: Path, parquet: Path, config: dict[str, Any]
) -> None:
    if config["group_by"] == ["uf_inexistente_nao"]:
        spec = REGISTRY["transform.summarize"]
        cfg = spec.config.model_validate(config)
        with pytest.raises(ValueError) as eager:
            spec.run(NodeContext({"in": pl.read_parquet(parquet)}, {}, store, tmp_path), cfg)
        with pytest.raises(ValueError) as lazy:
            spec.lazy(NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": pl.scan_parquet(parquet)}), cfg)  # type: ignore[misc]
        assert str(lazy.value) == str(eager.value)
        return
    eager, lazy = _both(store, tmp_path, "transform.summarize", config, {"in": parquet})
    # Somar decimais em outra ordem (o motor em partes soma em paralelo) pode mudar o último bit: os decimais são
    # comparados com tolerância de 1 parte em 10^12; inteiros, textos e datas, exatos.
    assert_frame_equal(lazy["out"], eager["out"], check_exact=False, rel_tol=1e-12, abs_tol=0)


@pytest.fixture
def sides(tmp_path: Path) -> tuple[Path, Path]:
    left = tmp_path / "esquerda.parquet"
    right = tmp_path / "direita.parquet"
    n = 2000
    pl.DataFrame(
        {
            "chave": [None if i % 50 == 0 else i % 300 for i in range(n)],
            "uf": [("SP", "RJ")[i % 2] for i in range(n)],
            "valor": [i * 1.5 for i in range(n)],
        }
    ).write_parquet(left, row_group_size=250)
    pl.DataFrame(
        {
            "chave": [i % 250 for i in range(400)],
            "uf": [("SP", "MG")[i % 2] for i in range(400)],
            "nome": [f"cliente {i}" for i in range(400)],
            "texto_num": [f"{i},5" for i in range(400)],
        }
    ).write_parquet(right, row_group_size=100)
    return left, right


JOIN_CASES: list[dict[str, Any]] = [
    {"keys": [{"left": "chave", "right": "chave"}]},  # a chave repete em [R]: aviso de multiplicação
    {"keys": [{"left": "chave", "right": "chave"}, {"left": "uf", "right": "uf"}], "keys_mode": "left"},
    {"keys": [{"left": "chave", "right": "chave"}], "keys_mode": "right", "allow_multiply": True},
    {"keys": [{"left": "chave", "right": "chave"}], "stack": "LJR", "stack_column": "saida"},
    {"keys": [{"left": "chave", "right": "chave"}], "stack": "LR", "stack_column": ""},
    {
        "keys": [{"left": "chave", "right": "chave"}],
        "fields": [
            {"name": "r_uf", "keep": False},
            {"name": "texto_num", "cast": "Float64", "rename": "num"},
        ],
        "order": ["nome"],
    },
]


@pytest.mark.parametrize("config", JOIN_CASES, ids=[f"join-{i}" for i in range(len(JOIN_CASES))])
def test_join_same_tables_and_warnings(
    store: DatasetStore, tmp_path: Path, sides: tuple[Path, Path], config: dict[str, Any]
) -> None:
    left, right = sides
    eager, planned, lazy = _both_full(store, tmp_path, "transform.join", config, {"L": left, "R": right})
    assert set(lazy) == set(eager.tables)
    for port, df in eager.tables.items():
        assert_frame_equal(lazy[port], df, check_exact=True)
    assert planned.extra == eager.extra
    if config.get("allow_multiply") is None and len(config["keys"]) == 1 and not config.get("fields"):
        assert "join_multiplied" in eager.extra  # o caso de teste exercita a conta da multiplicação


def test_join_by_previous_date_says_it_needs_the_whole_tables(
    store: DatasetStore, tmp_path: Path, sides: tuple[Path, Path]
) -> None:
    left, right = sides
    with pytest.raises(NotStreamableError, match="tabelas inteiras"):
        _both_full(
            store,
            tmp_path,
            "transform.join",
            {"keys": [{"left": "chave", "right": "chave"}], "match": "previous"},
            {"L": left, "R": right},
        )


# ------------------------------------------------------------------ Input Data e Output Data


def _input_both(store: DatasetStore, tmp_path: Path, config: dict[str, Any]) -> tuple[Any, Any, pl.DataFrame]:
    spec = REGISTRY["io.input_data"]
    cfg = spec.config.model_validate(config)
    eager = spec.run(NodeContext({}, {}, store, tmp_path), cfg)
    ctx = NodeContext({}, {}, store, tmp_path)
    planned = spec.lazy(ctx, cfg)  # type: ignore[misc]
    lazy = planned.tables["out"].collect(engine="streaming")
    for item in ctx.keep_alive:
        item.close()
    return eager, planned, lazy


def _same_input(eager: Any, planned: Any, lazy: pl.DataFrame) -> None:
    assert_frame_equal(lazy, eager.tables["out"], check_exact=True)
    drop = ("source_read_at", "estimativa")
    assert {k: v for k, v in planned.extra.items() if k not in drop} == {
        k: v for k, v in eager.extra.items() if k not in drop
    }


def _codes(n: int = 4000) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "cep": [f"{i % 900:08d}" for i in range(n)],  # zero à esquerda: fica texto
            "cnpj": [f"{11_222_333_000_100 + i}" for i in range(n)],  # 14 dígitos: fica texto
            "quantidade": [i % 77 for i in range(n)],  # inteiro de verdade
            "cidade": [("São Paulo", "Goiânia", "Belém", "Maceió")[i % 4] for i in range(n)],
            "valor": [round(i * 1.25, 2) for i in range(n)],
        }
    )


@pytest.mark.parametrize(
    ("name", "writer", "config"),
    [
        ("codigos.csv", lambda df, p: df.write_csv(p, separator=";"), {}),
        ("latin.csv", lambda df, p: p.write_bytes(df.write_csv(separator=";").encode("cp1252")), {}),
        ("virgula.csv", lambda df, p: df.write_csv(p, separator=";", decimal_comma=True), {"decimal": ","}),
        (
            "titulo.csv",
            lambda df, p: p.write_text(
                "Relatório de vendas\nGerado em 2026\n" + df.write_csv(separator=";"), encoding="utf-8"
            ),
            {"skip_rows": 2, "skip_columns": 1},
        ),
        (
            "sem_cabecalho.csv",
            lambda df, p: df.write_csv(p, separator=";", include_header=False),
            {"has_header": False},
        ),
        ("dados.parquet", lambda df, p: df.write_parquet(p, row_group_size=500), {}),
        ("dados.arrow", lambda df, p: df.write_ipc(p, compression="zstd"), {}),
        ("linhas.jsonl", lambda df, p: df.write_ndjson(p), {}),
        (
            "planilha.xlsx",
            lambda df, p: df.head(500).write_excel(p),
            {},
        ),  # lida inteira; o resto segue em partes
    ],
    ids=["codigos", "cp1252", "virgula", "titulo", "sem-cabecalho", "parquet", "arrow", "jsonl", "excel"],
)
def test_input_same_in_both_modes(tmp_path: Path, name: str, writer: Any, config: dict[str, Any]) -> None:
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    source = tmp_path / name
    writer(_codes(), source)
    store.link(str(source))
    eager, planned, lazy = _input_both(store, tmp_path, {"dataset": name, **config})
    _same_input(eager, planned, lazy)
    if name == "codigos.csv":
        assert lazy.schema["cep"] == pl.String and lazy.schema["quantidade"] == pl.Int64
        assert "zeros à esquerda" in planned.extra["warnings"][0]


def test_folder_same_in_both_modes(tmp_path: Path) -> None:
    from prodata.ingestion.folders import FOLDER_PREFIX, FolderSource

    folder = tmp_path / "vendas"
    folder.mkdir()
    for i in range(3):
        df = _codes(1500)
        if i == 2:
            df = df.drop("valor").with_columns(pl.lit("novo").alias("so_no_terceiro"))
        df.write_csv(folder / f"vendas_{i}.csv", separator=";")
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    saved = store.folders.save(
        FolderSource(name="Vendas", folder=str(folder), pattern="*.csv", delimiter=";")
    )
    eager, planned, lazy = _input_both(store, tmp_path, {"dataset": FOLDER_PREFIX + saved.id})
    _same_input(eager, planned, lazy)
    assert "arquivo" in lazy.columns and planned.extra["warnings"]  # o aviso das colunas diferentes


@pytest.mark.parametrize("fmt", ["csv", "parquet", "arrow"])
def test_output_writes_the_same_file(store: DatasetStore, tmp_path: Path, parquet: Path, fmt: str) -> None:
    spec = REGISTRY["io.output_data"]
    cfg = spec.config.model_validate(
        {"filename": "saida", "format": fmt, "if_exists": "replace", "decimal": ","}
    )
    eager_dir, lazy_dir = tmp_path / "memoria", tmp_path / "partes"
    eager_dir.mkdir()
    lazy_dir.mkdir()
    eager = spec.run(NodeContext({"in": pl.read_parquet(parquet)}, {}, store, eager_dir), cfg)
    ctx = NodeContext({}, {}, store, lazy_dir, lazy_inputs={"in": pl.scan_parquet(parquet)})
    planned = spec.lazy(ctx, cfg)  # type: ignore[misc]
    assert planned.extra == eager.extra
    written = eager.extra["exported_file"]
    read = {
        "csv": lambda p: pl.read_csv(p, separator=";", decimal_comma=True),
        "parquet": pl.read_parquet,
        "arrow": pl.read_ipc,
    }[fmt]
    assert_frame_equal(read(lazy_dir / written), read(eager_dir / written), check_exact=True)
    if fmt == "csv":
        assert (lazy_dir / written).read_bytes() == (eager_dir / written).read_bytes()  # byte a byte
    assert not [p for p in lazy_dir.iterdir() if p.name.startswith(".")]  # nenhum temporário sobrando


def test_output_excel_and_dynamic_name_need_the_whole_table(
    store: DatasetStore, tmp_path: Path, parquet: Path
) -> None:
    spec = REGISTRY["io.output_data"]
    for config, reason in [
        ({"filename": "saida", "format": "excel"}, "Excel"),
        ({"filename": "vendas_{nome}", "format": "csv"}, "nome dinâmico"),
    ]:
        ctx = NodeContext({}, {}, store, tmp_path, lazy_inputs={"in": pl.scan_parquet(parquet)})
        with pytest.raises(NotStreamableError, match=reason):
            spec.lazy(ctx, spec.config.model_validate(config))  # type: ignore[misc]


def test_database_query_in_batches_gives_the_same_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-5312: a consulta chega em lotes e vai para um Arrow temporário; mesma tabela que o modo memória, mesma
    consulta só de leitura, e o temporário é apagado quando o plano termina."""
    import pyarrow as pa

    from prodata.connectors import Connection, ConnectionStore, MemorySecretStore, sql
    from prodata.connectors.queries import QueryStore, SavedQuery

    n = 120_000
    table = pa.table(
        {
            "id": pa.array(range(n), pa.int64()),
            "nome": pa.array([None if i % 9 == 0 else f"cliente {i}" for i in range(n)]),
            "valor": pa.array([i * 0.5 for i in range(n)]),
            "quando": pa.array([datetime(2026, 1, 1 + i % 28, i % 24) for i in range(n)], pa.timestamp("us")),
            "dia": pa.array([date(2026, 1 + i % 12, 1) for i in range(n)]),
        }
    )
    seen: list[tuple[str, list[str] | None]] = []

    def whole(uri: str, query: str, pre: list[str] | None) -> pl.DataFrame:
        seen.append((query, pre))
        out = pl.from_arrow(table)
        assert isinstance(out, pl.DataFrame)
        return out

    def batches(uri: str, query: str, pre: list[str] | None) -> pa.RecordBatchReader:
        seen.append((query, pre))
        return pa.RecordBatchReader.from_batches(
            table.schema, table.to_batches(max_chunksize=sql.STREAM_BATCH_ROWS)
        )

    monkeypatch.setattr(sql, "ensure_reachable", lambda *a, **k: None)
    monkeypatch.setattr(sql, "_execute", whole)
    monkeypatch.setattr(sql, "_execute_stream", batches)
    connections = ConnectionStore(tmp_path / "connections.json", MemorySecretStore())
    connections.save(
        Connection(id="dw", name="DW", kind="postgres", host="db", database="v", user="ana"), "s3gr3d0"
    )
    queries = QueryStore(tmp_path / "queries.json")
    queries.save(
        SavedQuery(id="vendas", name="Vendas", connection="dw", mode="query", query="SELECT * FROM vendas")
    )
    store = DatasetStore(tmp_path / "ds", max_bytes=2**30)
    spec = REGISTRY["io.input_data"]
    cfg = spec.config.model_validate({"dataset": "sql:vendas"})
    eager = spec.run(NodeContext({}, {}, store, tmp_path, connections, queries), cfg)
    ctx = NodeContext({}, {}, store, tmp_path, connections, queries)
    planned = spec.lazy(ctx, cfg)  # type: ignore[misc]
    lazy = planned.tables["out"].collect(engine="streaming")
    assert_frame_equal(lazy, eager.tables["out"], check_exact=True)
    assert seen[0] == seen[1]  # a mesma consulta, com a mesma trava de só leitura
    assert seen[1][1] == [
        "SET default_transaction_read_only = on",
        "SET statement_timeout = 600000",
    ]  # spec 070
    temporaries = [t.path for t in ctx.keep_alive]
    assert temporaries and all(p.exists() for p in temporaries)
    for item in ctx.keep_alive:
        item.close()
    assert not any(p.exists() for p in temporaries)
