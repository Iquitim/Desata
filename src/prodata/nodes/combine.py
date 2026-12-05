"""Contas comuns ao Join, ao Multiple Join e ao Union (spec 033 e spec 060): repetição da chave e as mensagens de
entradas que não se juntam."""

from __future__ import annotations

from collections.abc import Callable

import polars as pl


def _count(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def multiplication(
    left: pl.LazyFrame,
    right: pl.LazyFrame,
    left_on: list[str],
    right_on: list[str],
    joined_rows: Callable[[], int],
) -> dict[str, int] | None:
    """Quantas linhas de [L] viraram quantas no J, quando a chave repete em [R] (spec 033). Sobre planos: o modo
    memória e o grande volume (spec 053) usam a mesma conta, e o tamanho do J só é contado quando a chave repete."""
    count = lambda lf: int(lf.select(pl.len()).collect(engine="streaming").item())  # noqa: E731
    right_keys = right.select(right_on).drop_nulls()
    repeated = right_keys.filter(pl.struct(right_on).is_duplicated()).unique(maintain_order=True)
    repeated_keys = count(repeated)
    if not repeated_keys:
        return None
    matched = count(left.join(right_keys.unique(), left_on=left_on, right_on=right_on, how="semi"))
    rows = joined_rows()
    if rows <= matched:
        return None
    hit = count(left.join(repeated, left_on=left_on, right_on=right_on, how="semi"))
    left_keys = left.select(left_on).drop_nulls()
    both = count(
        left_keys.filter(pl.struct(left_on).is_duplicated())
        .unique()
        .join(repeated, left_on=left_on, right_on=right_on, how="semi")
    )
    return {
        "left_rows": matched,
        "joined_rows": rows,
        "left_hit": hit,
        "repeated_keys": repeated_keys,
        "both_sides": both,
    }


def multiplication_warning(stats: dict[str, int]) -> str:
    text = (
        f"A chave repete em [R] ({_count(stats['repeated_keys'])} valor(es)): "
        f"{_count(stats['left_rows'])} linhas de [L] viraram {_count(stats['joined_rows'])} no J. "
    )
    if stats["both_sides"]:
        return text + (
            f"Em {_count(stats['both_sides'])} valor(es) ela repete dos dois lados, e somas feitas depois "
            "contam em dobro. Resuma um dos lados antes, com Summarize ou Unique."
        )
    return text + (
        "Se [R] é um cadastro, use Unique antes: somas de colunas de [L] feitas depois contam em dobro. "
        "Se a repetição é esperada, marque isso em Avançado."
    )


def check_positions(widths: list[int]) -> None:
    """Pela posição, todas as entradas com o mesmo número de colunas; o erro diz qual difere (spec 060, RF-6043)."""
    for k, width in enumerate(widths[1:], start=2):
        if width != widths[0]:
            raise ValueError(
                f"A entrada #{k} tem {width} coluna(s) e a #1 tem {widths[0]}: para alinhar pela posição, "
                "todas precisam ter o mesmo número de colunas."
            )


def type_clash(schemas: list[dict[str, pl.DataType]], names: list[str]) -> str:
    """A primeira coluna com tipos que não se juntam, e em quais entradas (para a mensagem do erro)."""
    seen: dict[str, tuple[pl.DataType, str]] = {}
    for schema, name in zip(schemas, names, strict=True):
        for col, dtype in schema.items():
            if col in seen and not _compatible(seen[col][0], dtype):
                first_type, first = seen[col]
                return f"A coluna [{col}] é {first_type} em {first} e {dtype} em {name}: converta uma delas antes."
            seen.setdefault(col, (dtype, name))
    return ""


def _compatible(a: pl.DataType, b: pl.DataType) -> bool:
    if a == b or a == pl.Null or b == pl.Null:
        return True
    return (a.is_numeric() and b.is_numeric()) or (a.is_temporal() and b.is_temporal())
