"""Colunas e filtro na leitura do Fabric (spec 064, RF-6423).

- **Colunas:** as que alguma caixa do fluxo pede (``unused_columns.used_columns``, spec 053). A caixa sem caixa depois
  vê todas.
- **Filtro:** o Filter só vai para a leitura quando é a única caixa ligada ao Input Data e a saída F não está ligada
  (do contrário a leitura traria só parte do que F precisa). O que vai para a leitura é a mesma condição ou uma mais
  larga; o Filter continua na tela e roda de novo sobre o que chegou, então o resultado é sempre o mesmo.
  - Básico: comparações, nulo e não nulo viram condições que pulam arquivos e grupos de linhas no OneLake e entram
    no ``WHERE`` do SQL endpoint.
  - Expressão: só no SQL endpoint, quando a tradução para T-SQL dá certo (a do SQL do fluxo, spec 027 e 033).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import polars as pl
import sqlglot
from sqlglot.errors import SqlglotError

from prodata.connectors.delta_read import Condition
from prodata.domain.workflow import Node, Workflow
from prodata.engine import formula
from prodata.engine.dates import date_or_error, moment_or_error
from prodata.engine.sql.fragment import KIND_DUCK
from prodata.engine.sql.macros import macros_used
from prodata.nodes.filter_time import family

log = logging.getLogger(__name__)

_COMPARE = ("==", "!=", ">", ">=", "<", "<=")


@dataclass
class Pushdown:
    columns: list[str] | None = None  # None: todas
    conditions: list[Condition] = field(default_factory=list)
    sql_where: str = ""  # a expressão do Filter já em T-SQL (só o SQL endpoint usa)
    filter_node: str = ""  # a caixa Filter levada para a leitura
    note: str = ""  # por que o Filter não foi para a leitura, quando havia um logo depois

    def key(self) -> dict[str, Any]:
        """O que muda o resultado da leitura: entra no resumo do que já foi lido (RF-6425)."""
        return {
            "colunas": self.columns,
            "condicoes": [[c.column, c.op, _plain(c.value)] for c in self.conditions],
            "where": self.sql_where,
        }


def _plain(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def plan(runner: Any, workflow: Workflow, node: Node, schema: pl.Schema) -> Pushdown:
    out = _filter(runner, workflow, node, schema)
    skip = frozenset({(out.filter_node, "F")}) if out.filter_node else frozenset()
    out.columns = _columns(runner, workflow, node, schema, skip)
    return out


def _filter(runner: Any, workflow: Workflow, node: Node, schema: pl.Schema) -> Pushdown:
    out = Pushdown()
    edges = [e for e in workflow.edges if e.source == node.id]
    if len(edges) != 1:
        return out
    target = workflow.node(edges[0].target)
    if target.type != "prep.filter" or target.disabled:
        return out
    if any(e.source == target.id and e.source_handle == "F" for e in workflow.edges):
        out.note = "A saída F do Filter está ligada: o filtro fica na caixa Filter, e a leitura traz tudo."
        return out
    try:
        filled = runner.resolve(workflow).workflow.node(target.id)
    except Exception:  # constante faltando etc.: a caixa Filter diz o erro
        return out
    from prodata.nodes.prep import FilterConfig

    try:
        cfg = FilterConfig.model_validate(filled.config)
    except ValueError:
        return out
    if cfg.mode == "simple":
        cond = _condition(cfg, schema)
        if cond is None:
            out.note = "Este operador do Filter não vai para a leitura: o filtro fica na caixa Filter."
            return out
        out.conditions, out.filter_node = [cond], target.id
        return out
    out.sql_where = _tsql(cfg.expression, schema)
    if out.sql_where:
        out.filter_node = target.id
    else:
        out.note = (
            "A expressão do Filter não tem tradução para o SQL endpoint: o filtro fica na caixa Filter."
        )
    return out


def _columns(
    runner: Any, workflow: Workflow, node: Node, schema: pl.Schema, skip: frozenset[tuple[str, str]]
) -> list[str] | None:
    if not any(e.source == node.id for e in workflow.edges):
        return None  # sem caixa depois: a pessoa vê todas
    from prodata.engine.unused_columns import used_columns

    try:
        used = used_columns(runner, workflow, node, schema, skip)
    except Exception as exc:  # na dúvida, todas
        log.info("Colunas usadas de %s: %s", node.id, exc)
        return None
    names = [c for c in schema.names() if c in used]
    if len(names) == len(schema):
        return None
    return names or schema.names()[:1]  # nenhuma coluna pedida (só contar linhas): uma basta


def _condition(cfg: Any, schema: pl.Schema) -> Condition | None:
    """O Filter básico como condição de mesmo efeito, ou None quando não há uma que se possa garantir."""
    if cfg.column not in schema:
        return None
    if cfg.operator == "is_null":
        return Condition(cfg.column, "is_null")
    if cfg.operator == "is_not_null":
        return Condition(cfg.column, "not_null")
    if cfg.operator not in _COMPARE:
        return None
    dtype = schema[cfg.column]
    value: Any
    try:
        if dtype.is_integer():
            number = float(cfg.value.replace(",", "."))
            if not number.is_integer():
                return None
            value = int(number)
        elif dtype.is_float() or isinstance(dtype, pl.Decimal):
            value = float(cfg.value.replace(",", "."))
        elif dtype == pl.Boolean:
            if cfg.operator not in ("==", "!="):
                return None
            value = cfg.value.strip().lower() in ("true", "1", "sim", "verdadeiro")
        elif dtype == pl.Date:
            value = date_or_error(cfg.value, cfg.column)
        elif isinstance(dtype, pl.Datetime):
            moment = moment_or_error(cfg.value, cfg.column)
            if not isinstance(moment, datetime) or dtype.time_zone:  # só a data, ou fuso: fica no Filter
                return None
            value = moment
        elif dtype == pl.String:
            value = cfg.value
        else:
            return None
    except ValueError:
        return None
    return Condition(cfg.column, cfg.operator, value)


def _tsql(expression: str, schema: pl.Schema) -> str:
    if not expression.strip():
        return ""
    types = {name: KIND_DUCK.get(family(dtype), "VARCHAR") for name, dtype in schema.items()}
    try:
        formula.check_columns(expression, schema.names())
        duck, _ = formula.typed_for(expression, types)
        if macros_used(duck):  # funções do programa (AX_…) não existem no Fabric
            return ""
        return str(sqlglot.transpile(duck, read="duckdb", write="tsql")[0])
    except (SqlglotError, ValueError, formula.FormulaError) as exc:
        log.info("Expressão do Filter sem T-SQL: %s", exc)
        return ""
