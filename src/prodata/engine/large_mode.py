"""Modo grande volume (spec 053, RF-5312, RF-5314, RF-5315): as caixas compatíveis viram um plano único, lido e
executado em partes, que só vai para o disco onde precisa.

Cada caixa compatível, em vez de executar, junta o próprio passo ao plano das anteriores (``LazyFrame``). O plano
termina, e o resultado vai para o disco em partes (``sink_ipc``), quando uma saída alimenta mais de uma caixa (o ramo
que se divide lê do disco em vez de refazer a leitura, RF-5315), quando alguma caixa seguinte precisa da tabela
inteira, quando a caixa não tem caixa depois, é um ponto de cache ou é a última de "Executar até aqui". As saídas de
uma caixa vão para o disco juntas, numa leitura só (``collect_all``). A caixa no meio do plano não guarda resultado:
ela é "parte do mesmo plano".

A caixa que precisa da tabela inteira recebe a tabela já reduzida pelas anteriores; antes de carregar, o tamanho da
entrada é conferido pelo arquivo do disco e, se não couber, a execução para antes, dizendo a caixa e o que fazer
(RF-5314).
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb
import polars as pl
from pydantic import ValidationError

from prodata.domain.execution import AnchorSummary, ColumnSummary, LogEntry, NodeResult
from prodata.domain.workflow import Node, Workflow
from prodata.engine import limits, node_context, profiles
from prodata.engine.meter import Meter, tap
from prodata.engine.profiling import simple_type
from prodata.errors import ProdataError
from prodata.ingestion import arrow_parts
from prodata.ingestion.estimate import gb
from prodata.nodes import REGISTRY, ToolSpec, io_sources, memory_guard
from prodata.nodes.base import NotStreamableError, whole_table_reason

log = logging.getLogger(__name__)

PLAN = "plano"  # (caixa, saída) -> LazyFrame, durante a execução
# (caixa, saída) -> as caixas que o plano carrega e os contadores das fontes dele (o progresso, RF-5331, RF-5332)
LINEAGE = "linhagem"
SAMPLE_ROWS = 2000


def start(progress: dict[str, Any], workflow: Workflow, loop_members: set[str]) -> None:
    """``loop_members``: as caixas de dentro dos laços rodam a cada volta pelo laço, fora do plano. No Automático,
    o fluxo começa no modo memória até ``decide`` olhar as fontes."""
    progress["setting"] = workflow.execution.mode
    progress["profile"] = workflow.execution.profile  # spec 054
    progress["profile_setting"] = progress["profile"]  # o executor troca por "program" (RF-5432)
    progress["mode"] = "large" if workflow.execution.mode == "large" else "memory"
    progress["mode_reason"] = ""
    progress[PLAN] = {}
    progress[LINEAGE] = {}
    progress["fora_do_plano"] = set(loop_members)
    progress.setdefault("keep_alive", [])


def decide(
    runner: Any, workflow: Workflow, order: list[str], progress: dict[str, Any], resolution: Any
) -> list[LogEntry]:
    """Automático (RF-5311, RF-5303): memória enquanto cabe; grande volume quando a estimativa de uma fonte passa
    do que cabe. Roda quando o fluxo ganha a vez (o que cabe depende do que já está na memória). A estimativa fica
    guardada para a caixa, que não estima de novo. Devolve a linha do Log com o motivo, quando muda o modo."""
    if progress.get("setting") != "auto":
        return []
    budget = memory_guard.budget(runner.cache)
    low = (
        progress.get("profile") == "low"
    )  # Baixo consumo: grande volume quando a fonte passa de 100 MB (spec 054)
    if low:
        budget = min(budget, profiles.LOW_LARGE_BYTES)
    for node_id in order:
        node = workflow.node(node_id)
        if node.type != "io.input_data" or node.disabled or node_id in progress["fora_do_plano"]:
            continue
        try:
            cfg = REGISTRY[node.type].config.model_validate(node.config)
            ctx = node_context.build(runner, workflow, node, {}, {}, {}, True, resolution, progress)
            found = io_sources.estimate_input(ctx, cfg)
        except Exception as exc:  # a fonte com problema dá o erro dela ao executar; a decisão segue sem ela
            log.info("Sem estimativa de %s para o modo Automático: %s", node_id, exc)
            continue
        if found is not None and found.bytes > budget:
            name = node.label or REGISTRY[node.type].name
            progress["mode"] = "large"
            progress["mode_reason"] = (
                f"{name} deve ler cerca de {gb(found.bytes)}, mais do que cabe agora na memória ({gb(budget)}): o "
                "modo Automático executou o fluxo no grande volume, em partes."
                if not low
                else f"{name} deve ler cerca de {gb(found.bytes)}, mais de 100 MB: no perfil Baixo consumo, o modo "
                "Automático executou o fluxo no grande volume, em partes."
            )
            return [
                LogEntry(
                    node_id=workflow.id,
                    node_name="Modo de execução",
                    status="executed",
                    elapsed_ms=0.0,
                    message=progress["mode_reason"],
                )
            ]
    return []


def summary(progress: dict[str, Any]) -> dict[str, str]:
    """O modo usado, o que estava escolhido e o motivo, para o relatório (``ExecutionReport.run_mode``)."""
    return {
        "mode": progress.get("mode", "memory"),
        "setting": progress.get("setting", "auto"),
        "reason": progress.get("mode_reason", ""),
        "profile": progress.get("profile", "balanced"),  # spec 054, RF-5433
        "profile_setting": progress.get("profile_setting", progress.get("profile", "balanced")),  # RF-5432
    }


def fit_hint(result: NodeResult, progress: dict[str, Any]) -> NodeResult:
    """A caixa que passou do limite de memória sugere o grande volume (``limits.MEMORY_HINT_LARGE``); no fluxo que
    já roda nele, a sugestão fica só em filtrar antes ou aumentar o limite."""
    hit = result.extra.get("limit_hit")
    if progress.get("mode") == "large" and isinstance(hit, dict) and hit.get("kind") == "memory":
        hit["hint"] = limits.MEMORY_HINT
    return result


def finish(progress: dict[str, Any]) -> None:
    """Fecha o que o plano deixou aberto: conexões do DuckDB e arquivos temporários."""
    for item in progress.pop("keep_alive", []):
        try:
            item.close()
        except Exception as exc:  # fechar não pode derrubar o fim da execução; fica no log
            log.warning("Não foi possível fechar %r ao fim do plano: %s", item, exc)
    progress.pop(PLAN, None)
    progress.pop(LINEAGE, None)
    _running(progress, set(), [])
    progress.pop("fora_do_plano", None)


def reason_of(workflow: Workflow, node_id: str) -> str | None:
    """Por que a caixa precisa da tabela inteira no grande volume; ``None`` quando lê em partes."""
    node = workflow.node(node_id)
    spec = REGISTRY.get(node.type)
    if spec is None:
        return "Ferramenta desconhecida."
    try:
        cfg = spec.config.model_validate(node.config)
    except ValidationError:
        return "A configuração da caixa tem um problema."
    return whole_table_reason(spec, cfg)


LOOP_REASON = "Está dentro de um laço: roda a cada volta, com a tabela inteira."


def check(workflow: Workflow, order: list[str], loop_members: set[str] | None = None) -> list[dict[str, str]]:
    """As caixas que recebem a tabela das anteriores e vão trabalhar com ela inteira, antes de executar (RF-5314): a
    tela mostra a lista. As caixas dos laços também (rodam a cada volta, fora do plano). As fontes não entram: não
    recebem tabela de ninguém (a leitura que não cabe tem a pergunta própria)."""
    out = []
    for node_id in order:
        node = workflow.node(node_id)
        spec = REGISTRY.get(node.type)
        if node.disabled or (spec is not None and not spec.inputs):
            continue
        reason = LOOP_REASON if node_id in (loop_members or set()) else reason_of(workflow, node_id)
        if reason is None:
            continue
        out.append(
            {"node_id": node_id, "name": node.label or (spec.name if spec else node.type), "reason": reason}
        )
    return out


def _ends_plan(workflow: Workflow, node: Node, port: str, order: set[str]) -> bool:
    consumers = [e for e in workflow.edges if e.source == node.id and e.source_handle == port]
    if node.cache_point or len(consumers) != 1:
        return True
    target = consumers[0].target
    return target not in order or workflow.node(target).disabled or reason_of(workflow, target) is not None


def handle(
    runner: Any,
    workflow: Workflow,
    node: Node,
    spec: ToolSpec,
    cfg: Any,
    annotation: str,
    results: dict[str, NodeResult],
    fingerprints: dict[str, str],
    progress: dict[str, Any] | None,
    resolution: Any,
    hold: bool,
) -> NodeResult | None:
    """No grande volume, executa a caixa como parte do plano. ``None``: siga pelo caminho de sempre."""
    if progress is None or progress.get("mode") != "large" or node.id in progress.get("fora_do_plano", ()):
        return None
    reason = whole_table_reason(spec, cfg)
    if reason is not None:
        return _guard_whole(runner, workflow, node, spec, reason, annotation)
    return _stream(
        runner, workflow, node, spec, cfg, annotation, results, fingerprints, progress, resolution, hold
    )


# ------------------------------------------------------------------ a caixa que precisa da tabela inteira


def _count(n: int) -> str:
    """1234567 -> '1.234.567' (só o número; a frase tem vírgulas e o tamanho, '1,5 GB')."""
    return f"{n:,}".replace(",", ".")


def _input_size(path: Path) -> tuple[int, int]:
    """(linhas, bytes estimados na memória) de um resultado no disco, sem carregá-lo."""
    lf = arrow_parts.scan(path)
    rows = int(lf.select(pl.len()).collect().item())
    sample = lf.head(SAMPLE_ROWS).collect()
    per_row = sample.estimated_size() / sample.height if sample.height else 0
    return rows, int(per_row * rows)


def _guard_whole(
    runner: Any, workflow: Workflow, node: Node, spec: ToolSpec, reason: str, annotation: str
) -> NodeResult | None:
    rows = size = 0
    for edge in (e for e in workflow.edges if e.target == node.id):
        path = runner.cache.table_path(workflow.id, edge.source, edge.source_handle)
        if path.is_file():
            n, b = _input_size(path)
            rows, size = rows + n, size + b
    budget = memory_guard.budget(runner.cache)
    if not size or size <= budget or node.id in runner.memory_ok:
        return None  # cabe: o caminho de sempre, com a tabela já reduzida pelas caixas anteriores
    name = node.label or spec.name
    return NodeResult(
        status="error",
        annotation=annotation,
        error=(
            f"{name} precisa da tabela inteira na memória. {reason} A entrada tem {_count(rows)} linhas, cerca de "
            f"{gb(size)}, mais do que cabe agora ({gb(budget)}). Filtre ou resuma antes desta caixa, para ela "
            "receber menos linhas."
        ),
        extra={"tabela_inteira": {"motivo": reason, "linhas": rows, "estimado": size, "limite": budget}},
    )


# ------------------------------------------------------------------ a caixa que lê em partes


def _stream(
    runner: Any,
    workflow: Workflow,
    node: Node,
    spec: ToolSpec,
    cfg: Any,
    annotation: str,
    results: dict[str, NodeResult],
    fingerprints: dict[str, str],
    progress: dict[str, Any],
    resolution: Any,
    hold: bool,
) -> NodeResult | None:
    plan: dict[tuple[str, str], pl.LazyFrame] = progress[PLAN]
    lineage: dict[tuple[str, str], tuple[frozenset[str], list[Meter]]] = progress.setdefault(LINEAGE, {})
    carried: set[str] = set()
    meters: list[Meter] = []
    ports = {p.id: p for p in spec.inputs}
    lazy_inputs: dict[str, pl.LazyFrame] = {}
    fps: dict[str, str] = {}
    for edge in (e for e in workflow.edges if e.target == node.id):
        port = ports.get(edge.target_handle)
        if port is None:
            return NodeResult(status="skipped", error=f"Conexão em porta inexistente [{edge.target_handle}].")
        parent = results.get(edge.source)
        if parent is None or parent.status not in ("executed", "cached"):
            parent_name = workflow.node(edge.source).label or edge.source
            return NodeResult(
                status="skipped",
                annotation=annotation,
                error=f"Entrada [{port.label}] indisponível: '{parent_name}' não foi executado.",
            )
        lf = plan.get((edge.source, edge.source_handle))
        if lf is None:
            lf = _from_cache(runner, workflow, edge.source, edge.source_handle)
            lf = _tapped(lf, meters, _cached_rows(runner, workflow, edge.source, edge.source_handle))
        else:
            ids, theirs = lineage.get((edge.source, edge.source_handle), (frozenset(), []))
            carried |= ids
            meters += [m for m in theirs if m not in meters]
        if lf is None:
            return NodeResult(
                status="skipped", annotation=annotation, error=f"Entrada [{port.label}] indisponível."
            )
        lazy_inputs[port.id] = lf
        fps[port.id] = f"{fingerprints[edge.source]}:{edge.source_handle}"
    if missing := [p.label for p in spec.inputs if p.required and p.id not in fps]:
        return NodeResult(
            status="skipped",
            annotation=annotation,
            error="Conecte a(s) entrada(s): " + ", ".join(f"[{m}]" for m in missing),
        )
    inputs = SimpleNamespace(tables={}, models={}, fingerprints=fps)
    ctx = node_context.build(
        runner, workflow, node, {}, {}, fps, hold, resolution, progress, lazy_inputs=lazy_inputs
    )
    fp = runner._fingerprint(node, spec, cfg, ctx, inputs)
    started = time.perf_counter()
    if (reused := _reuse(runner, workflow, node, spec, fp, annotation, plan, lineage)) is not None:
        fingerprints[node.id] = fp
        return reused
    together = sorted(carried | {node.id})  # as caixas que rodam juntas quando o plano for ao disco
    try:
        if spec.side_effect:  # o Output Data grava em partes dentro da própria caixa
            _running(progress, set(together), meters)
        out = spec.lazy(ctx, cfg)  # type: ignore[misc]
        if not spec.inputs:  # uma fonte: o contador das linhas lidas
            meter = Meter(out.rows, out.rows_estimated)
            out.tables = {p: tap(lf, meter, filter_below=out.filter_below) for p, lf in out.tables.items()}
            meters = [meter]
        order = set(progress.get("order") or [])
        if spec.side_effect:  # Output Data: já gravou em partes
            runner.cache.drop(workflow.id, node.id)
            plan.update({(node.id, p): lf for p, lf in out.tables.items()})
            fingerprints[node.id] = fp
            return NodeResult(
                status="executed",
                elapsed_ms=_ms(started),
                annotation=annotation,
                extra={**out.extra, **_with(carried)},
            )
        if not any(_ends_plan(workflow, node, p, order) for p in out.tables):
            runner.cache.drop(workflow.id, node.id)  # parte do mesmo plano: nada é lido nem guardado aqui
            plan.update({(node.id, p): lf for p, lf in out.tables.items()})
            lineage.update({(node.id, p): (frozenset(together), meters) for p in out.tables})
            fingerprints[node.id] = fp
            return NodeResult(
                status="executed",
                elapsed_ms=_ms(started),
                annotation=annotation,
                extra={**out.extra, "plano": True},
            )
        _running(progress, set(together), meters)
        summary, sizes = _sink(runner, workflow, node, out.tables)
    except NotStreamableError:
        return None  # a configuração pediu a tabela inteira na hora (ex.: Excel com várias tabelas)
    except (ProdataError, ValueError, KeyError, pl.exceptions.PolarsError, duckdb.Error) as exc:
        runner.cache.drop(workflow.id, node.id)
        result: NodeResult = runner._error_result(exc, inputs, annotation, started)
        return result
    elapsed = _ms(started)
    runner.cache.put_written(
        workflow.id, node.id, list(out.tables), fingerprint=fp, extra=out.extra, elapsed_ms=elapsed,
        port_bytes=sizes, summary=summary,
    )  # fmt: skip
    _from_disk(runner, workflow, node.id, summary, plan, lineage)
    fingerprints[node.id] = fp
    return NodeResult(
        status="executed", elapsed_ms=elapsed, anchors=summary, annotation=annotation,
        extra={**out.extra, **_with(carried)},
    )  # fmt: skip


def _from_cache(runner: Any, workflow: Workflow, node_id: str, port: str) -> pl.LazyFrame | None:
    """A entrada que não está no plano: o resultado guardado, lido do disco em partes quando ele está lá."""
    path = runner.cache.table_path(workflow.id, node_id, port)
    if path.is_file():
        return arrow_parts.scan(path)
    entry = runner.cache.get(workflow.id, node_id)
    if entry is None or port not in entry.tables:
        return None
    return entry.tables[port].lazy()


def _reuse(
    runner: Any, workflow: Workflow, node: Node, spec: ToolSpec, fp: str, annotation: str,
    plan: dict[tuple[str, str], pl.LazyFrame], lineage: dict[tuple[str, str], tuple[frozenset[str], list[Meter]]],
) -> NodeResult | None:  # fmt: skip
    """O resultado guardado continua valendo (mesma impressão digital e no disco): o plano segue dali."""
    cached = runner.cache.get(workflow.id, node.id)
    if spec.side_effect or cached is None or cached.fingerprint != fp:
        return None
    paths = {p: runner.cache.table_path(workflow.id, node.id, p) for p in cached.tables}
    if not paths or not all(p.is_file() for p in paths.values()):
        return None
    summary = cached.summary or {p: _summary_of(path)[0] for p, path in paths.items()}
    _from_disk(runner, workflow, node.id, summary, plan, lineage)
    return NodeResult(
        status="cached",
        elapsed_ms=cached.elapsed_ms,
        anchors=summary,
        annotation=annotation,
        extra=cached.extra,
    )


def _running(progress: dict[str, Any], together: set[str], meters: list[Meter]) -> None:
    """O plano que está indo para o disco agora: as caixas juntas e os contadores das fontes dele (o andamento)."""
    progress["plan_nodes"] = sorted(together) if len(together) > 1 else []
    progress["medidores"] = list(meters)
    progress["medindo_desde"] = time.perf_counter()


def _with(carried: set[str]) -> dict[str, Any]:
    """No relatório da caixa que foi ao disco: as caixas do plano que rodaram junto com ela."""
    return {"plano_com": sorted(carried)} if carried else {}


def _tapped(lf: pl.LazyFrame | None, meters: list[Meter], rows: int | None) -> pl.LazyFrame | None:
    """O resultado lido do disco também conta como fonte do plano (o total é exato)."""
    if lf is None:
        return None
    meter = Meter(rows)
    meters.append(meter)
    return tap(lf, meter)


def _cached_rows(runner: Any, workflow: Workflow, node_id: str, port: str) -> int | None:
    entry = runner.cache.get(workflow.id, node_id)
    summary = (
        (entry.summary or {}).get(port) if entry is not None and isinstance(entry.summary, dict) else None
    )
    return summary.row_count if summary is not None else None


def _from_disk(
    runner: Any, workflow: Workflow, node_id: str, summary: dict[str, AnchorSummary],
    plan: dict[tuple[str, str], pl.LazyFrame], lineage: dict[tuple[str, str], tuple[frozenset[str], list[Meter]]],
) -> None:  # fmt: skip
    """O que foi para o disco vira fonte do plano das caixas seguintes, com um contador (o total é exato)."""
    for port, anchor in summary.items():
        meter = Meter(anchor.row_count)
        plan[(node_id, port)] = tap(
            arrow_parts.scan(runner.cache.table_path(workflow.id, node_id, port)), meter
        )
        lineage[(node_id, port)] = (frozenset(), [meter])


def _sink(
    runner: Any, workflow: Workflow, node: Node, tables: dict[str, pl.LazyFrame]
) -> tuple[dict[str, AnchorSummary], dict[str, int]]:
    """Grava as saídas no disco em partes, juntas (uma leitura só), e troca os arquivos só no fim (RF-5243). Com lz4:
    o zstd custava ~400 MB a mais de memória ao gravar 10 mi de linhas (medido), e estes arquivos são o cache."""
    finals = {p: runner.cache.table_path(workflow.id, node.id, p) for p in tables}
    temps = {p: path.with_name(f".{path.name}.parcial.arrow") for p, path in finals.items()}
    next(iter(finals.values())).parent.mkdir(parents=True, exist_ok=True)
    try:
        pl.collect_all(
            [lf.sink_ipc(temps[p], compression="lz4", lazy=True) for p, lf in tables.items()],
            engine="streaming",
        )
        for p, tmp in temps.items():
            os.replace(tmp, finals[p])
    finally:
        for tmp in temps.values():
            tmp.unlink(missing_ok=True)
    summary: dict[str, AnchorSummary] = {}
    sizes: dict[str, int] = {}
    for p, path in finals.items():
        summary[p], sizes[p] = _summary_of(path)
    return summary, sizes


def _summary_of(path: Path) -> tuple[AnchorSummary, int]:
    """O resumo da saída (linhas, colunas, % preenchido) e o tamanho estimado, numa passada em partes no arquivo."""
    lf = arrow_parts.scan(path)
    schema = lf.collect_schema()
    rows = int(lf.select(pl.len()).collect().item())
    nulls = lf.select(pl.all().null_count()).collect(engine="streaming").row(0) if schema else ()
    sample = lf.head(SAMPLE_ROWS).collect()
    per_row = sample.estimated_size() / sample.height if sample.height else 0
    anchor = AnchorSummary(
        kind="data",
        row_count=rows,
        col_count=len(schema),
        columns=[
            ColumnSummary(
                name=name, type=simple_type(dtype), ok_pct=round(100 - (n / rows * 100), 1) if rows else 100.0
            )
            for (name, dtype), n in zip(schema.items(), nulls, strict=True)
        ],
    )
    return anchor, int(per_row * rows)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)
