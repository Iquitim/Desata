"""As chaves do Join conferidas antes de juntar (spec 062, RF-6233).

Data contra data e hora não casa nunca (as 14:30 não são o dia 08/12): sem a opção, o Polars dava um erro técnico
("datatypes of join keys don't match"). Agora a chave diz o que fazer, e com **Juntar pelo dia** a coluna com hora
entra na junção só pela data, numa coluna de apoio que some do resultado. Chaves de tipos que não casam (texto com
número) ganham a mesma mensagem clara. O SQL usa as mesmas regras (``condition``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

import polars as pl

from prodata.engine.sql.fragment import q
from prodata.nodes.filter_time import family

_DATES = ("Date", "Datetime")
_NUMBERS = ("Int", "Float")
_WORDS = {
    "String": "texto",
    "Int": "número",
    "Float": "número",
    "Date": "data",
    "Datetime": "data e hora",
    "Time": "hora",
    "Duration": "duração",
    "Boolean": "verdadeiro/falso",
}


class Key(Protocol):
    left: str
    right: str
    day_match: bool


HELPER = "__pd_dia_"  # colunas de apoio: uma em cada lado, com nomes diferentes (nada colide com o prefixo)


def check(key: Key, left_kind: str, right_kind: str) -> bool:
    """Se a chave junta pelo dia. Tipos que não casam viram um erro que diz o que fazer."""
    if key.day_match:
        if left_kind in _DATES and right_kind in _DATES:
            return True
        raise ValueError(
            f"'Juntar pelo dia' vale para chaves de data ou de data e hora: [{key.left}] e [{key.right}] não são."
        )
    if (
        left_kind == right_kind
        or (left_kind in _NUMBERS and right_kind in _NUMBERS)
        or "Other" in (left_kind, right_kind)
    ):
        return False
    a, b = _WORDS.get(left_kind, left_kind), _WORDS.get(right_kind, right_kind)
    if {left_kind, right_kind} == set(_DATES):
        raise ValueError(
            f"[{key.left}] é {a} e [{key.right}] é {b}: as horas não casam com o dia. Marque 'Juntar pelo dia' "
            "nesta chave para usar só a data da coluna com hora."
        )
    raise ValueError(
        f"[{key.left}] é {a} e [{key.right}] é {b}: os valores nunca casam. Converta uma delas num Select antes do Join."
    )


def prepare[T: (pl.DataFrame, pl.LazyFrame)](
    left: T,
    right: T,
    keys: list[Any],
    left_schema: Mapping[str, pl.DataType],
    right_schema: Mapping[str, pl.DataType],
) -> tuple[T, T, list[str], list[str]]:
    """As tabelas com as colunas de apoio e os nomes para juntar, na ordem das chaves. Apoio: só a data (pelo dia)
    ou o mesmo tipo de número dos dois lados (inteiro com decimal, que o Polars não junta sozinho)."""
    left_on, right_on, extra_left, extra_right = [], [], [], []
    for i, key in enumerate(keys):
        lt, rt = left_schema[key.left], right_schema[key.right]
        target: Any = pl.Date if check(key, family(lt), family(rt)) else None
        if target is None and lt != rt and lt.is_numeric() and rt.is_numeric():
            target = pl.Float64 if lt.is_float() or rt.is_float() else pl.Int64
        if target is None:
            left_on.append(key.left)
            right_on.append(key.right)
            continue
        extra_left.append(pl.col(key.left).cast(target).alias(f"{HELPER}l{i}"))
        extra_right.append(pl.col(key.right).cast(target).alias(f"{HELPER}r{i}"))
        left_on.append(f"{HELPER}l{i}")
        right_on.append(f"{HELPER}r{i}")
    if extra_left:
        left, right = left.with_columns(extra_left), right.with_columns(extra_right)
    return left, right, left_on, right_on


def check_mode(match: str, keys: list[Any]) -> None:
    """Na data anterior mais próxima a última chave já casa datas diferentes; pelo dia não se aplica."""
    if match == "previous" and any(k.day_match for k in keys):
        raise ValueError(
            "'Juntar pelo dia' não vale com 'a data anterior mais próxima': desmarque a opção nas chaves "
            "(a última chave já procura o dia anterior mais próximo)."
        )


def without_helpers[T: (pl.DataFrame, pl.LazyFrame)](frame: T) -> T:
    names = frame.collect_schema().names() if isinstance(frame, pl.LazyFrame) else frame.columns
    helpers = [c for c in names if c.startswith(HELPER)]
    return frame.drop(helpers) if helpers else frame


def condition(key: Key, left_kind: str, right_kind: str, left: str = "l", right: str = "r") -> str:
    """A mesma regra no SQL: pelo dia, as duas pontas viram data."""
    a, b = f"{left}.{q(key.left)}", f"{right}.{q(key.right)}"
    return f"CAST({a} AS DATE) = CAST({b} AS DATE)" if check(key, left_kind, right_kind) else f"{a} = {b}"
