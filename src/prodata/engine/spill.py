"""Transbordo mais inteligente no modo memória (spec 053, RF-5321..5323).

- **Antes de uma caixa que vai criar uma tabela** (RF-5321): pela estimativa da saída (o Join pela multiplicação da
  chave, o Summarize pelos grupos, as demais pelo tamanho das entradas), o cache solta para o disco primeiro o que
  nenhuma caixa seguinte vai usar, depois o que foi usado há mais tempo, até caber. As entradas da caixa ficam.
- **Entre caixas** (RF-5322): se a memória do programa passa de 80% do limite, o cache solta até ficar em 60%.
- **No fim** (RF-5323): o resultado que só alimenta caixas já executadas sai da memória; continua no disco para a tela.

O que saiu fica no relatório da caixa (``extra["transbordo"]``), para o painel de desempenho mostrar quando aconteceu.
Só sai da memória o que está gravado no disco: dali ele volta quando alguém precisar.
"""

from __future__ import annotations

import logging
from typing import Any, cast

import polars as pl

from prodata.domain.execution import NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.engine.metrics import process_memory
from prodata.nodes.base import in_group
from prodata.nodes.join_multi import estimate

log = logging.getLogger(__name__)

PRESSURE = 0.8  # RF-5322: acima de 80% do limite, entre caixas...
TARGET = 0.6  # ...o cache solta até 60%
KEY = "transbordo"


def needed_later(workflow: Workflow, done: set[str], current: str) -> set[str]:
    """As caixas cujo resultado ainda vai ser lido por uma caixa que não executou."""
    pending = {n.id for n in workflow.nodes if n.id not in done and n.id != current and not n.disabled}
    return {e.source for e in workflow.edges if e.target in pending}


def _estimate(spec_type: str, cfg: Any, inputs: dict[str, pl.DataFrame]) -> int:
    """Quanto a saída deve ocupar na memória."""
    sizes = {port: int(df.estimated_size()) for port, df in inputs.items()}
    try:
        if spec_type == "transform.join" and "L" in inputs and "R" in inputs and cfg.match == "exact":
            return _join_bytes(inputs["L"], inputs["R"], cfg) + sizes["L"] + sizes["R"]
        if spec_type == "transform.join_multi":
            return _join_multi_bytes(inputs, cfg)
        if spec_type == "transform.summarize" and "in" in inputs:
            return _summary_bytes(inputs["in"], cfg)
    except (pl.exceptions.PolarsError, KeyError, ValueError) as exc:  # a caixa dá o erro dela ao executar
        log.debug("Sem estimativa de saída para %s: %s", spec_type, exc)
    return sum(sizes.values())


def _width(df: pl.DataFrame) -> float:
    return df.estimated_size() / df.height if df.height else 0.0


def _join_bytes(left: pl.DataFrame, right: pl.DataFrame, cfg: Any) -> int:
    """As linhas do J pela multiplicação da chave (linhas de cada valor em [L] × em [R]) × a largura das duas."""
    left_on = [k.left for k in cfg.keys]
    right_on = [k.right for k in cfg.keys]
    lc = left.lazy().group_by(left_on).len("l")
    rc = right.lazy().group_by(right_on).len("r")
    rows = lc.join(rc, left_on=left_on, right_on=right_on).select((pl.col("l") * pl.col("r")).sum()).collect()
    return int((rows.item() or 0) * (_width(left) + _width(right)))


def _join_multi_bytes(inputs: dict[str, pl.DataFrame], cfg: Any) -> int:
    """As linhas do Multiple Join pela repetição da chave em corrente (spec 060, RF-6059) × a largura de todas."""
    ports = in_group(inputs, "in")
    if len(ports) < 2:
        return sum(int(df.estimated_size()) for df in inputs.values())
    tables = [inputs[p] for p in ports]
    rows = cast(int, estimate(tables, ports, cfg)["rows"])
    return int(rows * sum(_width(t) for t in tables)) + sum(int(t.estimated_size()) for t in tables)


def _summary_bytes(table: pl.DataFrame, cfg: Any) -> int:
    """Os grupos × uma linha do resumo (as chaves e uma coluna por agregação)."""
    groups = table.select(pl.struct(cfg.group_by).n_unique()).item() if cfg.group_by else 1
    keys = table.select(cfg.group_by)
    per_row = _width(keys) + 16 * len(cfg.aggregations)
    return int(groups * per_row)


def before(
    runner: Any,
    workflow: Workflow,
    node: Node,
    cfg: Any,
    inputs: dict[str, pl.DataFrame],
    progress: dict[str, Any] | None,
) -> None:
    """RF-5321: abre espaço antes de a caixa criar a tabela. As entradas dela não saem."""
    if progress is None or progress.get("mode") == "large":
        return
    cache = runner.cache
    need = _estimate(node.type, cfg, inputs)
    if cache.memory_used() + need <= cache.memory_limit:
        return
    keep = {(workflow.id, e.source) for e in workflow.edges if e.target == node.id} | {(workflow.id, node.id)}
    later = needed_later(workflow, set(progress.get("done", {})), node.id)
    freed = cache.make_room(need, keep=keep, workflow_id=workflow.id, later=later)
    if freed:
        progress.setdefault(KEY, {})[node.id] = {"motivo": "antes", "estimativa": need, **_summary(freed)}


def after(
    runner: Any, workflow: Workflow, node_id: str, result: NodeResult, progress: dict[str, Any]
) -> NodeResult:
    """Junta ao relatório o que saiu antes da caixa e, entre caixas, confere a memória do programa (RF-5322)."""
    record: dict[str, Any] | None = progress.get(KEY, {}).pop(node_id, None)
    cache = runner.cache
    used = process_memory()
    if progress.get("mode") != "large" and used > PRESSURE * cache.memory_limit:
        later = needed_later(workflow, {*progress.get("done", {}), node_id}, node_id)
        target = int(TARGET * cache.memory_limit)
        freed = cache.release_to(target, keep={(workflow.id, node_id)}, workflow_id=workflow.id, later=later)
        if freed:
            pressure = {"motivo": "pressao", "programa": used, **_summary(freed)}
            record = {**record, "depois": pressure} if record else pressure
    if record:
        result.extra = {**result.extra, KEY: record}
    return result


def finish(cache: Any, workflow: Workflow, results: dict[str, NodeResult]) -> None:
    """RF-5323: o resultado cujas caixas seguintes já executaram sai da memória (fica no disco para a tela). O das
    caixas sem caixa depois fica, porque é o que a pessoa costuma olhar."""
    ran = {nid for nid, r in results.items() if r.status in ("executed", "cached")}
    consumers: dict[str, set[str]] = {}
    for edge in workflow.edges:
        consumers.setdefault(edge.source, set()).add(edge.target)
    done = [nid for nid, targets in consumers.items() if nid in ran and targets <= ran]
    cache.release_nodes(workflow.id, done)


def _summary(freed: list[tuple[str, str, int]]) -> dict[str, Any]:
    """Quanto saiu e de quais caixas (as do próprio fluxo)."""
    return {"bytes": sum(b for _, _, b in freed), "caixas": [n for _, n, _ in freed]}
