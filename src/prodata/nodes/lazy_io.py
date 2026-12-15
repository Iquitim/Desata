"""Versões em partes do Input Data e do Output Data (spec 053, RF-5312, RF-5313).

- **Input Data:** arquivo e pasta de arquivos em CSV, Parquet, Arrow e JSON Lines são lidos em partes
  (``ingestion.scan``). O que não tem leitura em partes de verdade é lido como no modo memória e segue em partes
  dali em diante: Excel (a biblioteca carrega a aba inteira; o Excel tem no máximo ~1 mi de linhas por aba), JSON em
  lista, banco, API, PDF, Jira, o CNPJ (que já lê com o filtro) e a leitura com limite de linhas.
- **Output Data:** CSV, Parquet e Arrow gravados em partes (``sink_*``), pela mesma gravação atômica. Excel e nome
  dinâmico (um arquivo por valor) precisam da tabela inteira e dizem por quê.
"""

from __future__ import annotations

from typing import Any

import polars as pl
import pyarrow as pa

from prodata.connectors.api_model import source_api_id
from prodata.connectors.fabric_model import source_fabric_id
from prodata.connectors.jira_model import source_jira_id
from prodata.connectors.queries import heavy_definition, read_definition_to_file, source_query_id
from prodata.documents.sources import source_pdf_ref
from prodata.domain.labels import LABEL_NAMES
from prodata.engine.convert import duration_text_expr
from prodata.errors import InvalidInputError, NotFoundError
from prodata.ingestion import arrow_parts, estimate
from prodata.ingestion.folders import folder_warnings, source_folder_id
from prodata.ingestion.readers import resolve_options
from prodata.ingestion.scan import scan_table, temporary
from prodata.nodes.atomic import atomic_path
from prodata.nodes.base import REGISTRY, LazyOutput, NodeContext, NotStreamableError, lazy_of
from prodata.nodes.io import InputDataConfig, OutputDataConfig, export_target
from prodata.nodes.io_sources import now_iso
from prodata.services.audit import log_export


def _whole(ctx: NodeContext, cfg: Any) -> LazyOutput:
    """Lida como no modo memória; as caixas seguintes continuam em partes."""
    out = REGISTRY["io.input_data"].run(ctx, cfg)
    rows = sum(t.height for t in out.tables.values())
    return LazyOutput(tables={p: t.lazy() for p, t in out.tables.items()}, extra=out.extra, rows=rows)


def _rows_of(path: Any, options: Any) -> tuple[int | None, bool, bool]:
    """Para o progresso: (linhas, é estimativa, a leitura pula linhas pelo filtro). Parquet e Arrow pelos metadados;
    CSV e JSON Lines por uma amostra."""
    found = estimate.estimate_file(path, options)
    if found is None:
        return None, False, False
    fmt = resolve_options(path, options).format
    return found.rows, fmt not in ("parquet", "arrow"), fmt == "parquet"


@lazy_of("io.input_data")
def input_lazy(ctx: NodeContext, cfg: InputDataConfig) -> LazyOutput:
    other = source_jira_id(cfg.dataset) or source_pdf_ref(cfg.dataset) or source_api_id(cfg.dataset)
    if not cfg.dataset or cfg.limit or other is not None:  # API, PDF e Jira: lidos como no modo memória
        return _whole(ctx, cfg)
    if source_fabric_id(cfg.dataset) is not None:
        return _fabric(ctx, cfg)
    folder_id = source_folder_id(cfg.dataset)
    if folder_id is not None:
        return _folder(ctx, cfg, folder_id)
    query_id = source_query_id(cfg.dataset)
    if query_id is not None and ctx.queries is not None and ctx.connections is not None:
        return _query(ctx, cfg, query_id)
    try:
        path = ctx.datasets.resolve(cfg.dataset)
        info = ctx.datasets.info_of(cfg.dataset)
    except NotFoundError:  # a amostra que veio no fluxo (spec 040): o modo memória sabe ler
        return _whole(ctx, cfg)
    scanned = scan_table(path, cfg, ctx.keep_alive) if path.is_file() else None
    if scanned is None:
        whole = _whole(ctx, cfg)
        if path.is_file() and resolve_options(path, cfg).format in (
            "blocks",
            "xml",
            "raw",
        ):  # spec 065, RF-6546
            note = "Blocos de linhas, XML e texto bruto não leem em partes: o arquivo foi lido inteiro."
            whole.extra = {**whole.extra, "warnings": [*whole.extra.get("warnings", []), note]}
        return whole
    lf, notes = scanned
    rows, estimated, below = _rows_of(path, cfg)
    extra: dict[str, Any] = {
        "source_modified": info.modified_at.isoformat() if info.modified_at else None,
        "source_read_at": now_iso(),
    }
    if info.linked_path:
        extra["source_linked"] = info.linked_path
    if notes:
        extra["warnings"] = notes
    return LazyOutput(
        tables={"out": lf}, extra=extra, rows=rows, rows_estimated=estimated, filter_below=below
    )


def _fabric(ctx: NodeContext, cfg: InputDataConfig) -> LazyOutput:
    """Microsoft Fabric (spec 064): a tabela e a consulta vão para o Parquet do cache em partes, e o plano lê dali.
    Arquivo e pasta da área Files: lidos como no modo memória."""
    from prodata.nodes import fabric_read

    if fabric_read.source_of(ctx, cfg.dataset).tipo in ("arquivo", "pasta"):
        return _whole(ctx, cfg)
    path, extra = fabric_read.read_table(ctx, cfg.dataset, 0)
    rows = extra["fabric"].get("linhas")
    return LazyOutput(tables={"out": pl.scan_parquet(path)}, extra=extra, rows=rows)


def _query(ctx: NodeContext, cfg: InputDataConfig, query_id: str) -> LazyOutput:
    """Consulta de banco (RF-5312): o resultado chega em lotes e vai para um Arrow temporário, que o plano lê em
    partes. Sem leitura em lotes (ODBC), lê como no modo memória."""
    assert ctx.queries is not None and ctx.connections is not None
    query = ctx.queries.get(query_id)
    target = temporary(".arrow")
    ctx.keep_alive.append(target)
    known = (ctx.estimates or {}).get(ctx.node_id)  # a contagem que o modo Automático já fez, se fez
    total = known.rows if known is not None else None
    if not read_definition_to_file(
        query, ctx.connections, target.path, on_batch=lambda done: ctx.report_progress(done, total, "linhas")
    ):
        return _whole(ctx, cfg)
    with pa.OSFile(str(target.path), "rb") as handle:
        rows = int(pa.ipc.open_file(handle).count_rows())
    said: dict[str, Any] = {"source": query.name, "source_read_at": now_iso()}
    if heavy := heavy_definition(query, ctx.connections):
        said["warnings"] = heavy  # spec 070, RF-7035
    return LazyOutput(tables={"out": arrow_parts.scan(target.path)}, extra=said, rows=rows)


def _folder(ctx: NodeContext, cfg: InputDataConfig, folder_id: str) -> LazyOutput:
    """Pasta de arquivos (spec 035): cada arquivo lido em partes, empilhado pelo nome das colunas, como o modo
    memória (a coluna com o nome do arquivo e o aviso das colunas diferentes são os mesmos)."""
    source = ctx.datasets.folders.get(folder_id)
    if source.layout:  # o CNPJ já lê aos poucos, com o filtro na leitura (spec 049)
        return _whole(ctx, cfg)
    files = source.files()
    if not files:
        raise InvalidInputError(f"Nenhum arquivo em {source.folder} casa com '{source.pattern}'.")
    column = source.file_column.strip()
    frames: list[pl.LazyFrame] = []
    seen: dict[str, list[str]] = {}
    odd: list[str] = []
    notes: list[str] = []
    for path in files:
        scanned = scan_table(path, source, ctx.keep_alive)
        if scanned is None:
            return _whole(ctx, cfg)
        lf, said = scanned
        notes += said
        names = lf.collect_schema().names()
        seen[path.name] = names
        if frames and set(names) != set(seen[files[0].name]):
            odd.append(path.name)
        if column:
            if column in names:
                raise InvalidInputError(
                    f"'{path.name}' já tem uma coluna '{column}': troque o nome da coluna do arquivo."
                )
            lf = lf.with_columns(pl.lit(path.name).alias(column))
        frames.append(lf)
    extra: dict[str, Any] = {
        "source": source.name,
        "source_read_at": now_iso(),
        "source_linked": source.folder,
    }
    extra["folder_files"] = [p.name for p in files]
    extra = folder_warnings(extra, odd, seen, files[0].name)
    found = estimate.estimate_files(files, source)  # para o progresso: a soma, pelo fator do 1º arquivo
    return LazyOutput(
        tables={"out": pl.concat(frames, how="diagonal_relaxed")},
        extra=extra,
        rows=found.rows if found is not None else None,
        rows_estimated=True,
    )


def _output_refuse(cfg: OutputDataConfig) -> str | None:
    if cfg.format not in ("csv", "parquet", "arrow"):
        return "O Excel é montado inteiro na memória antes de gravar."
    if "{" in cfg.filename:
        return "O nome dinâmico separa a tabela por valor: precisa da tabela inteira."
    return None


@lazy_of("io.output_data", refuse=_output_refuse)
def output_lazy(ctx: NodeContext, cfg: OutputDataConfig) -> LazyOutput:
    """Grava em partes. O plano das caixas anteriores roda aqui, de uma vez, direto para o arquivo."""
    lf = ctx.lazy_input()
    if len(ctx.lazy_inputs) > 1:
        raise NotStreamableError(
            "Só o Excel recebe várias tabelas, montado inteiro na memória antes de gravar."
        )
    schema = lf.collect_schema()
    names = schema.names()
    path, action = export_target(ctx, cfg)
    with atomic_path(path) as tmp:
        match cfg.format:
            case "csv":  # as mesmas regras do write_table_atomic (spec 062): duração em texto, data no estilo
                durations = [c for c, t in schema.items() if isinstance(t, pl.Duration)]
                br = cfg.datetime_style == "br"
                lf.with_columns(duration_text_expr(pl.col(c)).alias(c) for c in durations).sink_csv(
                    tmp,
                    separator=";",
                    decimal_comma=cfg.decimal == ",",
                    datetime_format="%d/%m/%Y %H:%M:%S" if br else None,
                    date_format="%d/%m/%Y" if br else None,
                    time_format="%H:%M:%S",
                )
            case "arrow":
                lf.sink_ipc(tmp, compression="zstd")
            case _:
                lf.sink_parquet(tmp)
    log_export(
        f"Output Data ({cfg.format})",
        path.name,
        LABEL_NAMES[cfg.confidentiality],
        _rows(path, cfg),
        len(names),
    )
    extra: dict[str, Any] = {
        "exported_file": path.name,
        "export_action": action,
        "confidentiality": cfg.confidentiality,
    }
    if cfg.folder.strip():
        extra["exported_path"] = str(path)
    return LazyOutput(tables={"out": lf}, extra=extra)


def _rows(path: Any, cfg: OutputDataConfig) -> int:
    """Linhas gravadas, para o registro da exportação: pelos metadados (Parquet, Arrow) ou contando o CSV."""
    match cfg.format:
        case "csv":
            lf = pl.scan_csv(path, separator=";", infer_schema=False)
        case "arrow":
            lf = pl.scan_ipc(path)
        case _:
            lf = pl.scan_parquet(path)
    return int(lf.select(pl.len()).collect(engine="streaming").item())
