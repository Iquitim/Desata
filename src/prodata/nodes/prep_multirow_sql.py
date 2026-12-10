"""SQL da Multi-Row Formula (specs 027 e 063): várias fórmulas em ordem, cada uma sobre a anterior.

As linhas são numeradas uma vez (``__pd_ordem``: a ordenação da caixa e, no empate, a ordem de chegada). Cada fórmula
vira uma subconsulta: as outras colunas com ``lag``/``lead`` em janela, a própria coluna em ``[Row-1:…]`` com uma
consulta recursiva. O agrupamento usa os valores do momento, como o motor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from prodata.engine import formula, multirow
from prodata.engine.sql.fragment import (
    KIND_DUCK,
    NUMERIC_KINDS,
    ROW_POSITION,
    Fragment,
    NoTranslationError,
    SqlContext,
    duck_types,
    numbered,
    q,
    sql_for,
)
from prodata.nodes.prep_multirow import MultiRowConfig
from prodata.nodes.prep_sql import ORDER_NOTE

MAX_RECURSIVE_CHECK = 5000
ORDER = "__pd_ordem"


def _kind_of(duck: str | None) -> str:
    """Tipo DuckDB → família das entradas do SQL (``Int``, ``Float``, ``String``…)."""
    family = formula.family_of(duck)
    return {"Int64": "Int", "Float64": "Float"}.get(family, family)


@dataclass
class _State:
    """O que já se sabe da tabela entre uma fórmula e a próxima."""

    columns: list[str]
    kinds: dict[str, str]
    types: dict[str, str]
    recursive: bool = False
    names: list[str] = field(default_factory=list)


def _empty_start(missing: str, rule_type: str, kind: str | None) -> str:
    """O valor da "linha anterior" na primeira linha de cada grupo."""
    if missing != "empty":
        return "NULL"
    if rule_type in ("Float64", "Int64") or (rule_type != "String" and kind in NUMERIC_KINDS):
        return "0"
    return "''" if rule_type == "String" or kind == "String" else "NULL"


def _step(query: str, rule: dict[str, Any], cfg: MultiRowConfig, state: _State, after: dict[str, int]) -> str:
    """Uma fórmula sobre a consulta anterior: devolve a nova consulta e atualiza ``state``."""
    target = formula.rule_target(rule)
    existing = target in state.columns
    own = "" if existing else target
    formula.check_order(
        [c for c in multirow.referenced(rule["expression"]) if c not in state.columns and c != own], after
    )
    if rule.get("target") == "existing" and not existing:
        formula.check_order([target], after)
        raise ValueError(f"A coluna [{target}] não existe para ser alterada.")
    if absent := [c for c in cfg.group_by if c not in state.columns]:
        raise ValueError(f"Coluna(s) de agrupamento inexistente(s): {', '.join(absent)}")
    expression, refs = multirow.parse(rule["expression"])
    multirow.check_refs(refs, state.columns, target)
    chained = [r for r in refs if r.column == target]
    if len(chained) > 1 or (chained and chained[0].offset != -1):
        raise NoTranslationError(
            "Em SQL, a própria coluna só pode olhar para a linha imediatamente anterior ([Row-1:…])."
        )
    missing = "null" if rule.get("recipe") in multirow.WINDOW_RECIPES else cfg.missing
    partition = "PARTITION BY " + ", ".join(q(c) for c in cfg.group_by) + " " if cfg.group_by else ""

    def neighbor(ref: multirow.RowRef) -> str:
        function = "lag" if ref.offset < 0 else "lead"
        kind = state.kinds.get(ref.column, "")
        default = ""
        if missing == "empty" and kind in (*NUMERIC_KINDS, "String"):
            default = ", 0" if kind in NUMERIC_KINDS else ", ''"
        return f"{function}({q(ref.column)}, {abs(ref.offset)}{default}) OVER ({partition}ORDER BY {ORDER}) AS {ref.name}"

    formula.check_columns(expression, [*state.columns, *[r.name for r in refs]])
    types = dict(state.types)
    own_type = formula.DUCK_TYPES.get(
        rule.get("type") or "Auto", "VARCHAR"
    )  # a própria coluna, ainda inexistente
    types.update({r.name: KIND_DUCK.get(state.kinds.get(r.column, ""), own_type) for r in refs})
    value, kind = formula.typed_for(expression, types, formula.CASTS.get(rule.get("type") or "Auto"))
    extras = "".join(", " + neighbor(r) for r in refs if r.column != target)
    origin = f"SELECT *{extras} FROM (\n{query}\n)"
    helpers = [r.name for r in refs]
    if not chained:
        exclude = f" EXCLUDE ({', '.join(helpers)})" if helpers else ""
        head = (
            f"SELECT *{exclude} REPLACE ({value} AS {q(target)})"
            if existing
            else f"SELECT *{exclude}, {value} AS {q(target)}"
        )
        query = f"{head}\nFROM (\n{origin}\n)"
    else:
        # Própria coluna: a linha seguinte depende do valor já calculado na anterior.
        ref = chained[0]
        state.recursive = True
        position = f"row_number() OVER ({partition}ORDER BY {ORDER}) AS __pd_pos"
        same_group = "".join(f" AND b.{q(c)} IS NOT DISTINCT FROM c.{q(c)}" for c in cfg.group_by)
        start = _empty_start(missing, rule.get("type") or "Auto", state.kinds.get(target))
        exclude = ", ".join([*helpers, "__pd_pos", "__pd_novo"])
        final = (
            f"SELECT * EXCLUDE ({exclude}) REPLACE (__pd_novo AS {q(target)})"
            if existing
            else f"SELECT * EXCLUDE ({exclude}), __pd_novo AS {q(target)}"
        )
        query = (
            "WITH RECURSIVE\n"
            f"pd_base AS (\nSELECT *, {position} FROM ({origin})\n),\n"
            "pd_calc AS (\n"
            f"SELECT *, {value} AS __pd_novo FROM (SELECT b.*, {start} AS {ref.name} FROM pd_base AS b WHERE b.__pd_pos = 1)\n"
            "UNION ALL\n"
            f"SELECT *, {value} AS __pd_novo FROM (\n"
            f"SELECT b.*, c.__pd_novo AS {ref.name} FROM pd_base AS b\n"
            f"JOIN pd_calc AS c ON b.__pd_pos = c.__pd_pos + 1{same_group}\n)\n"
            ")\n"
            f"{final}\nFROM pd_calc"
        )
    state.types[target] = kind or "VARCHAR"
    state.kinds[target] = _kind_of(kind)
    if not existing:
        state.columns.append(target)
    state.names.append(target)
    return query


@sql_for("prep.multirow")
def multirow_sql(ctx: SqlContext, cfg: MultiRowConfig) -> dict[str, Fragment]:
    """As fórmulas em ordem, sobre as linhas numeradas uma vez (RF-2196, RF-6316)."""
    source = ctx.input()
    rules = [f.model_dump() for f in cfg.formulas]
    filled = [r for r in rules if formula.rule_target(r) and (r.get("expression") or "").strip()]
    if not filled:
        raise ValueError("Preencha a coluna e a expressão.")
    if absent := [i.column for i in cfg.order_by if i.column and i.column not in source.columns]:
        raise ValueError(f"Coluna(s) de ordenação inexistente(s): {', '.join(absent)}")
    order = [i for i in cfg.order_by if i.column]
    # Empates seguem a ordem de chegada, como no motor.
    sequence = ", ".join(
        [*(f"{q(i.column)} {'DESC' if i.descending else 'ASC'} NULLS LAST" for i in order), ROW_POSITION]
    )
    query = (
        f"SELECT * EXCLUDE ({ROW_POSITION}), row_number() OVER (ORDER BY {sequence}) AS {ORDER}\n"
        f"FROM {numbered(source.block)}"
    )
    state = _State(list(source.columns), dict(source.kinds), duck_types(source))
    later = formula.later_columns(rules, source.columns)
    for rule, after in zip(rules, later, strict=True):
        if rule in filled:
            query = _step(query, rule, cfg, state, after)
    notes = [ORDER_NOTE]
    sample = ctx.sample("in")
    comparable = not state.recursive or sample is None or sample.height <= MAX_RECURSIVE_CHECK
    if not comparable:
        notes.append(
            f"Consulta recursiva: acima de {MAX_RECURSIVE_CHECK} linhas, esta etapa não é comparada na conferência."
        )
    sql = f"SELECT * EXCLUDE ({ORDER})\nFROM (\n{query}\n)\nORDER BY {ORDER}"
    explain = f"Calcula {', '.join(dict.fromkeys(state.names))} olhando outras linhas"
    return {"out": Fragment(sql, explain, notes, comparable=comparable)}
