"""O Join pela data anterior mais próxima em SQL (spec 049): o ASOF JOIN do DuckDB e a versão em SQL padrão, para o
T-SQL e o Spark SQL do Fabric (spec 060, RF-6060)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from prodata.engine.sql.fragment import ROW_POSITION, SqlInput, join_list, q

if TYPE_CHECKING:
    from prodata.nodes.transform import JoinKey


def indent(sql: str) -> str:
    return "\n".join(f"  {line}" for line in sql.splitlines())


def previous_sql(left: str, right: str, keys: list[JoinKey]) -> tuple[str, str, dict[str, str]]:
    """A junção pela data anterior mais próxima em SQL: o J com ASOF JOIN; o L, quem não tem data anterior; o R,
    as linhas da direita que nenhuma da esquerda escolheu."""
    same = [f"l.{q(k.left)} = r.{q(k.right)}" for k in keys[:-1]]
    last = keys[-1]
    condition = " AND ".join([*same, f"r.{q(last.right)} <= l.{q(last.left)}"])
    newer = " AND ".join([*(f"r2.{q(k.right)} = r.{q(k.right)}" for k in keys[:-1]),
                          f"r2.{q(last.right)} > r.{q(last.right)}", f"r2.{q(last.right)} <= l.{q(last.left)}"])  # fmt: skip
    on = " AND ".join([*same, f"l.{q(last.left)} >= r.{q(last.right)}"])
    sides = f"FROM {q(left)} AS l\nASOF JOIN {q(right)} AS r\n  ON {on}"
    only_right = (
        "SELECT r.*\nFROM {b} AS r\nWHERE NOT EXISTS (\n  SELECT 1 FROM {a} AS l WHERE {c}\n"
        "    AND NOT EXISTS (SELECT 1 FROM {b} AS r2 WHERE "
        + newer.replace("{", "{{").replace("}", "}}")
        + ")\n)"
    )
    return sides, only_right, {"a": q(left), "b": q(right), "c": condition}


PICK = "__pd_escolha"  # nomes internos da versão portátil: não colidem com as colunas da pessoa


def _positioned(block: str) -> str:
    """A tabela com a posição de cada linha em SQL padrão: o T-SQL exige ORDER BY no ROW_NUMBER(), e o NULLS FIRST
    deixa a conversão do SQLGlot no "ORDER BY (SELECT NULL)" de costume."""
    return f"(SELECT *, ROW_NUMBER() OVER (ORDER BY (SELECT NULL) NULLS FIRST) AS {ROW_POSITION} FROM {q(block)})"


def previous_portable(left: str, right: SqlInput, keys: list[JoinKey], items: list[str]) -> dict[str, str]:
    """O J e o R da data anterior mais próxima sem ASOF JOIN, para o T-SQL e o Spark SQL (spec 060, RF-6060).
    Cada linha da esquerda fica com a da direita de data mais recente até a dela, nas mesmas chaves; no empate de
    datas, a última que chegou, como no programa. O R são as linhas da direita que nenhuma escolheu."""
    last = keys[-1]
    same = [f"l2.{q(k.left)} = r2.{q(k.right)}" for k in keys[:-1]]
    match = " AND ".join([*same, f"r2.{q(last.right)} <= l2.{q(last.left)}"])
    pos = q(ROW_POSITION)
    picks = (
        f"SELECT l2.{pos} AS __pd_l, r2.{pos} AS __pd_r,\n"
        f"  ROW_NUMBER() OVER (PARTITION BY l2.{pos} ORDER BY r2.{q(last.right)} DESC, r2.{pos} DESC) AS __pd_n\n"
        f"FROM {_positioned(left)} AS l2\nINNER JOIN {_positioned(right.block)} AS r2\n  ON {match}"
    )
    chosen = f"(\n{indent(picks)}\n) AS {PICK}"
    joined = (
        f"SELECT\n  {join_list(items)}\nFROM {_positioned(left)} AS l\n"
        f"INNER JOIN {chosen}\n  ON {PICK}.__pd_l = l.{pos} AND {PICK}.__pd_n = 1\n"
        f"INNER JOIN {_positioned(right.block)} AS r\n  ON r.{pos} = {PICK}.__pd_r"
    )
    taken = f"SELECT __pd_r FROM (\n{indent(picks)}\n) AS {PICK} WHERE __pd_n = 1"
    cols = ", ".join(f"r.{q(c)}" for c in right.columns)
    unpicked = (
        f"SELECT {cols}\nFROM {_positioned(right.block)} AS r\nWHERE r.{pos} NOT IN (\n{indent(taken)}\n)"
    )
    return {"J": joined, "R": unpicked}
