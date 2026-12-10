"""Aviso das colunas lidas sem uso (spec 053, RF-5341), no fim de uma execução no modo memória.

Para cada Input Data de arquivo que lê em partes (CSV, Parquet, Arrow, JSON Lines ou pasta deles) cujo resultado passa
de 100 MB, o plano do fluxo é montado a partir dela com a tabela vazia de mesmo formato e um contador de colunas logo
depois: a projeção desce até o contador como desceria até a leitura no grande volume, e ele vê só as colunas que
alguma caixa pede. As caixas compatíveis entram com a versão em partes; a caixa que precisa da tabela inteira, o
Output Data e a caixa sem caixa depois contam com todas as colunas que chegam a elas. Nada é lido nem gravado.
"""

from __future__ import annotations

import logging
from typing import Any

import polars as pl
from pydantic import ValidationError

from prodata.domain.execution import ExecutionReport, PerfWarning
from prodata.domain.workflow import Node, Workflow
from prodata.engine import graph, node_context
from prodata.ingestion.estimate import gb
from prodata.ingestion.folders import source_folder_id
from prodata.nodes import REGISTRY, memory_guard
from prodata.nodes.base import whole_table_reason
from prodata.nodes.io import InputDataConfig

log = logging.getLogger(__name__)

MIN_BYTES = 100 * 2**20  # RF-5341: fonte acima de 100 MB...
MIN_SHARE = 0.5  # ...e as colunas sem uso somam mais da metade dela


def check(runner: Any, workflow: Workflow, report: ExecutionReport) -> list[PerfWarning]:
    if report.run_mode.get("mode") != "memory":
        return []
    out = []
    for node in workflow.nodes:
        result = report.node_results.get(node.id)
        if node.type != "io.input_data" or node.disabled or result is None:
            continue
        if result.status not in ("executed", "cached"):
            continue
        try:
            warning = _source(runner, workflow, node)
        except Exception as exc:  # o aviso é um extra: nunca derruba o relatório; fica no log
            log.info("Sem o aviso das colunas de %s: %s", node.id, exc)
            continue
        if warning is not None:
            out.append(warning)
    return out


def _source(runner: Any, workflow: Workflow, node: Node) -> PerfWarning | None:
    parts = runner.cache.parts(workflow.id, node.id, "out")
    entry = runner.cache.get(workflow.id, node.id)
    total = sum(entry.port_bytes.values()) if entry is not None else 0
    if parts is None or total < MIN_BYTES or not _reads_in_parts(runner, node):
        return None
    sizes = _column_sizes(parts, total)
    used = used_columns(runner, workflow, node, parts.schema)
    unused = [c for c in parts.columns if c not in used]
    savings = sum(sizes[c] for c in unused)
    if savings <= MIN_SHARE * total:
        return None
    name = node.label or "Input Data"
    n_used = len(parts.columns) - len(unused)
    which = "a coluna usada seria lida" if n_used == 1 else f"as {n_used} seriam lidas"
    return PerfWarning(
        kind="colunas",
        node_id=node.id,
        numbers={"colunas": len(parts.columns), "usadas": n_used, "economia": savings},
        text=(
            f"{name} lê {len(parts.columns)} colunas, o fluxo usa {n_used}: no modo grande volume só {which} "
            f"(economia de ~{gb(savings)})."
        ),
        hint="Use o modo grande volume (em Execução do fluxo…) ou escolha só as colunas necessárias logo depois de ler.",
    )


def _reads_in_parts(runner: Any, node: Node) -> bool:
    """A leitura em partes lê só as colunas usadas: arquivo CSV, Parquet, Arrow ou JSON Lines, ou pasta deles."""
    cfg = InputDataConfig.model_validate(node.config)
    if cfg.limit:
        return False
    folder_id = source_folder_id(cfg.dataset)
    if folder_id is not None:
        source = runner.datasets.folders.get(folder_id)
        files = source.files()
        return bool(files) and not source.layout and all(memory_guard.scannable(f, source) for f in files)
    return bool(memory_guard.scannable(runner.datasets.resolve(cfg.dataset), cfg))


def _column_sizes(parts: Any, total: int) -> dict[str, int]:
    """Quanto cada coluna ocupa: a parte dela num lote, aplicada ao tamanho da fonte."""
    first = next(parts.batches(), None)
    if first is None or not first.height:
        return dict.fromkeys(parts.columns, 0)
    each = {c: int(first[c].estimated_size()) for c in parts.columns}
    whole = sum(each.values()) or 1
    return {c: int(total * size / whole) for c, size in each.items()}


def used_columns(
    runner: Any,
    workflow: Workflow,
    source: Node,
    schema: pl.Schema,
    skip: frozenset[tuple[str, str]] = frozenset(),
) -> set[str]:
    """As colunas da fonte que alguma caixa do fluxo pede (o plano montado com a tabela vazia). ``skip``: saídas sem
    caixa depois que não contam (a F do Filter levado para a leitura do Fabric, que chega vazia; spec 064)."""
    seen: set[str] = set()

    def record(frame: pl.DataFrame) -> pl.DataFrame:
        seen.update(frame.columns)
        return frame

    root = pl.DataFrame(schema=schema).lazy()
    lazy: dict[tuple[str, str], pl.LazyFrame] = {
        (source.id, "out"): root.map_batches(
            record, predicate_pushdown=False, projection_pushdown=True, slice_pushdown=False
        )
    }
    carries = {source.id}  # as caixas cujo resultado vem da fonte
    resolution = runner.resolve(workflow)
    for node_id in graph.topological_order(workflow):
        node = workflow.node(node_id)
        incoming = [e for e in workflow.edges if e.target == node_id]
        if node_id == source.id or node.disabled or not any(e.source in carries for e in incoming):
            continue
        mine = {
            e.target_handle: lazy.get((e.source, e.source_handle)) for e in incoming if e.source in carries
        }
        outputs = _step(runner, workflow, resolution, node, incoming, lazy, carries)
        if outputs is None:  # precisa de todas as colunas que chegam
            pl.collect_all([lf for lf in mine.values() if lf is not None])
            continue
        carries.add(node_id)
        for port, lf in outputs.items():
            lazy[(node_id, port)] = lf
            if (node_id, port) in skip:
                continue
            if not any(e.source == node_id and e.source_handle == port for e in workflow.edges):
                lf.collect()  # a saída sem caixa depois: a pessoa vê todas as colunas dela
    return seen


def _step(
    runner: Any,
    workflow: Workflow,
    resolution: Any,
    node: Node,
    incoming: list[Any],
    lazy: dict[tuple[str, str], pl.LazyFrame],
    carries: set[str],
) -> dict[str, pl.LazyFrame] | None:
    """As saídas da caixa como planos; ``None`` quando ela precisa de todas as colunas que chegam."""
    spec = REGISTRY.get(node.type)
    if spec is None or spec.side_effect:
        return None
    try:
        cfg = spec.config.model_validate(resolution.workflow.node(node.id).config)
    except ValidationError:
        return None
    if whole_table_reason(spec, cfg) is not None:
        return None
    inputs: dict[str, pl.LazyFrame] = {}
    for edge in incoming:
        if edge.source in carries:  # vem da fonte: o plano com o contador
            lf = lazy.get((edge.source, edge.source_handle))
        else:  # outra fonte: a tabela vazia com o formato do resultado guardado
            parts = runner.cache.parts(workflow.id, edge.source, edge.source_handle)
            lf = pl.DataFrame(schema=parts.schema).lazy() if parts is not None else None
        if lf is None:
            return None
        inputs[edge.target_handle] = lf
    ctx = node_context.build(runner, workflow, node, {}, {}, {}, True, resolution, None, lazy_inputs=inputs)
    try:
        return dict(spec.lazy(ctx, cfg).tables)  # type: ignore[misc]
    except Exception as exc:  # sem a versão em partes para esta configuração: conta com todas as colunas
        log.debug("Colunas de %s pela tabela inteira: %s", node.id, exc)
        return None
