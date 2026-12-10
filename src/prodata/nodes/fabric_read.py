"""Input Data do Microsoft Fabric (spec 064, RF-6421..6425, RF-6431..6433).

- **Tabela:** pelo OneLake (Delta lido pelo programa) ou pelo SQL endpoint, o caminho e o motivo na caixa
  (``fabric_browse.plan``); só as colunas usadas e, quando dá, o filtro do Filter logo depois (``fabric_pushdown``).
- **Sem mudanças** (RF-6425): o que foi lido fica num Parquet do cache com o resumo da fonte, da versão do Delta, das
  colunas e do filtro. Mesma versão: usa o que já leu. **Ler de novo** apaga.
- **Consulta:** a consulta escrita roda no SQL endpoint, só leitura.
- **Arquivo e pasta da área Files:** baixados para o cache com ETag (o que não mudou não baixa de novo) e lidos pelos
  mesmos leitores do Input Data e do Input Folder.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow.parquet as pq

from prodata.connectors import fabric_browse
from prodata.connectors.delta_read import ReadInfo, _file_may_match, _normalized, read
from prodata.connectors.fabric import FabricClient, FabricError, TableFiles
from prodata.connectors.fabric_model import FabricSource, source_fabric_id
from prodata.connectors.fabric_sql import select
from prodata.connectors.fabric_store import FabricStore
from prodata.engine.fabric_pushdown import Pushdown
from prodata.ingestion.estimate import Estimate
from prodata.ingestion.folders import read_folder
from prodata.ingestion.options import ReadOptions
from prodata.ingestion.readers import read_table_noted
from prodata.nodes.base import NodeContext

PARQUET_FACTOR = 4  # memória ÷ tamanho do Parquet comprimido, na média
CHUNK_FILES = 32  # arquivos do Delta lidos de cada vez antes de gravar no cache


def store_of(ctx: NodeContext) -> FabricStore:
    if ctx.fabric is None:
        raise ValueError("O Microsoft Fabric não está disponível neste ambiente.")
    store: FabricStore = ctx.fabric
    return store


def source_of(ctx: NodeContext, dataset: str) -> FabricSource:
    return store_of(ctx).source(source_fabric_id(dataset) or "")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _shown(moment: str) -> str:
    """08/12 14:30, como a caixa mostra."""
    try:
        return datetime.fromisoformat(moment).strftime("%d/%m %H:%M")
    except ValueError:
        return moment


def _options(source: FabricSource) -> ReadOptions:
    return ReadOptions.model_validate(source.opcoes)


def _renamed(
    store: FabricStore, source: FabricSource, item: dict[str, Any], notes: list[str]
) -> FabricSource:
    """RF-6421: o item mudou de nome no Fabric; o fluxo acha pelo ID, e a fonte passa a mostrar o nome novo."""
    now = str(item.get("nome") or "")
    if now and now != source.item.nome:
        notes.append(f'O item "{source.item.nome}" agora se chama "{now}" no Fabric. A fonte segue o ID.')
        return store.rename_seen(source, source.workspace.nome, now)
    return source


# ---------------------------------------------------------------- tabela e consulta


def _cache(store: FabricStore, source: FabricSource, key: dict[str, Any]) -> tuple[Path, Path]:
    raw = json.dumps({"fonte": source.digest(), **key}, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode()).hexdigest()[:16]
    folder = store.cache_dir / "fontes"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{source.id}.{digest}.parquet", folder / f"{source.id}.{digest}.json"


def _keep_only(store: FabricStore, source: FabricSource, keep: Path) -> None:
    for old in (store.cache_dir / "fontes").glob(f"{source.id}.*"):
        if old.stem.split(".")[1] != keep.stem.split(".")[1]:
            old.unlink(missing_ok=True)


class _Writer:
    """Grava o resultado no Parquet do cache em partes (o grande volume não junta tudo na memória)."""

    def __init__(self, path: Path) -> None:
        self.tmp = path.with_suffix(".tmp")
        self.path = path
        self.writer: pq.ParquetWriter | None = None
        self.rows = 0

    def add(self, frame: pl.DataFrame) -> None:
        table = frame.to_arrow()
        if self.writer is None:
            self.writer = pq.ParquetWriter(self.tmp, table.schema)
        self.writer.write_table(table.cast(self.writer.schema))
        self.rows += frame.height

    def close(self, schema: dict[str, pl.DataType]) -> None:
        if self.writer is None:
            pl.DataFrame(schema=schema).write_parquet(self.tmp)
        else:
            self.writer.close()
        os.replace(self.tmp, self.path)


def _onelake(
    ctx: NodeContext, client: FabricClient, source: FabricSource, p: fabric_browse.Plan, push: Pushdown
) -> tuple[Path, dict[str, Any]]:
    assert p.snap is not None
    store = store_of(ctx)
    path, meta_path = _cache(store, source, {"versao": p.snap.version, **push.key()})
    if path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return path, {**meta, "sem_mudancas": True}
    files = TableFiles(client, source.workspace.id, source.item.id, p.pasta)
    conds = push.conditions
    chosen = [f for f in p.snap.files if _file_may_match(p.snap, f, _normalized(p.snap, conds))]
    total = ReadInfo(arquivos=len(p.snap.files), pulados=len(p.snap.files) - len(chosen))
    writer = _Writer(path)
    done = 0
    try:
        for start in range(0, max(len(chosen), 1), CHUNK_FILES):
            part = replace(p.snap, files=chosen[start : start + CHUNK_FILES])
            frame, info = read(files, part, push.columns, conds)
            writer.add(frame)
            total.lidos += info.lidos
            total.grupos_pulados += info.grupos_pulados
            total.bytes_lidos += info.bytes_lidos
            done += len(part.files)
            ctx.report_progress(done, len(chosen), "arquivos")
    except BaseException:
        writer.tmp.unlink(missing_ok=True)
        raise
    schema = {c: t for c, t in p.snap.schema.items() if push.columns is None or c in push.columns}
    writer.close(schema)
    meta = {
        "versao": p.snap.version,
        "lido_em": _now(),
        "arquivos": total.arquivos,
        "arquivos_lidos": total.lidos,
        "arquivos_pulados": total.pulados,
        "grupos_pulados": total.grupos_pulados,
        "bytes_lidos": total.bytes_lidos,
        "linhas": writer.rows,
    }
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    _keep_only(store, source, path)
    return path, meta


def _sql_query(source: FabricSource, push: Pushdown, limit: int) -> str:
    if source.tipo == "consulta":
        return source.consulta
    return select(source.esquema, source.tabela, push.columns, push.conditions, limit or None, push.sql_where)


def _sql(
    ctx: NodeContext, source: FabricSource, p: fabric_browse.Plan, push: Pushdown, limit: int
) -> tuple[Path, dict[str, Any], list[str]]:
    store = store_of(ctx)
    sql = store.sql(source.workspace.id, source.item.id, p.item.get("sql", ""), p.item.get("nome", ""))
    path, _ = _cache(store, source, {"sql": _now(), **push.key()})
    notes: list[str] = []
    query = _sql_query(source, push, limit)
    written = source.tipo == "consulta"
    try:
        if limit and written:  # a consulta escrita ganha o TOP por fora
            frame, notes = sql.frame(query, limit, written=True)
            frame.write_parquet(path)
            rows = frame.height
        else:
            rows, notes = sql.to_file(query, path, written=written)
    except FabricError as exc:
        if not push.sql_where or exc.kind != "outro":
            raise
        push.sql_where, push.filter_node = (
            "",
            "",
        )  # a expressão traduzida não serviu: lê tudo, o Filter filtra
        push.note = "O SQL endpoint não aceitou a expressão do Filter: o filtro ficou na caixa Filter."
        rows, notes = sql.to_file(_sql_query(source, push, limit), path, written=written)
    if not path.is_file():  # nenhuma linha: o Parquet vazio
        pl.DataFrame().write_parquet(path)
    _keep_only(store, source, path)
    return path, {"lido_em": _now(), "linhas": rows}, notes


def _sql_schema(ctx: NodeContext, source: FabricSource, p: fabric_browse.Plan) -> pl.Schema:
    """As colunas da tabela (e os tipos) por uma linha, para saber quais o fluxo usa."""
    store = store_of(ctx)
    sql = store.sql(source.workspace.id, source.item.id, p.item.get("sql", ""), p.item.get("nome", ""))
    frame, _ = sql.frame(select(source.esquema, source.tabela, None, [], 1))
    return frame.schema


def read_table(ctx: NodeContext, dataset: str, limit: int) -> tuple[Path, dict[str, Any]]:
    """Tabela ou consulta: o Parquet do cache com o resultado e o que a caixa mostra."""
    store = store_of(ctx)
    source = source_of(ctx, dataset)
    notes: list[str] = []
    with store.client() as client:
        p = fabric_browse.plan(client, source)
        source = _renamed(store, source, p.item, notes)
        push = Pushdown()
        if source.tipo == "tabela" and ctx.fabric_pushdown is not None and not limit:
            schema = pl.Schema(p.snap.schema) if p.snap is not None else _sql_schema(ctx, source, p)
            push = ctx.fabric_pushdown(schema)
        if p.snap is not None and push.sql_where:  # no OneLake só o Filter básico vai para a leitura
            push.sql_where, push.filter_node = "", ""
            push.note = "No OneLake, só o Filter básico vai para a leitura: a expressão fica na caixa Filter."
        if p.snap is not None:
            if limit:
                files = TableFiles(client, source.workspace.id, source.item.id, p.pasta)
                frame, _info = read(files, p.snap, None, [], limit)
                path, _ = _cache(store, source, {"versao": p.snap.version, "limite": limit})
                frame.write_parquet(path)
                meta: dict[str, Any] = {"versao": p.snap.version, "lido_em": _now(), "linhas": frame.height}
            else:
                path, meta = _onelake(ctx, client, source, p, push)
            converted: list[str] = []
        else:
            path, meta, converted = _sql(ctx, source, p, push, limit)
    info = {
        "caminho": p.caminho,
        "motivo": p.motivo,
        "onde": source.where(),
        "colunas_lidas": len(push.columns) if push.columns is not None else None,
        "filtro_na_leitura": bool(push.filter_node),
        "filtro_nota": push.note,
        **meta,
    }
    if meta.get("sem_mudancas"):
        notes.append(f"Sem mudanças desde {_shown(str(meta.get('lido_em', '')))}: usou o que já tinha lido.")
    if converted:
        notes.append("Colunas de tipo que o programa não lê vieram como texto: " + ", ".join(converted) + ".")
    return path, {"source": source.nome, "source_read_at": _now(), "fabric": info, "warnings": notes}


# ---------------------------------------------------------------- arquivos e pastas (RF-6431..6433)


def _local(store: FabricStore, source: FabricSource, path: str) -> Path:
    base = (store.cache_dir / "arquivos" / source.workspace.id / source.item.id).resolve()
    target = (base / path).resolve()
    if base not in target.parents:
        raise ValueError("Caminho fora da área Files.")
    return target


def _download(ctx: NodeContext, client: FabricClient, source: FabricSource, path: str) -> tuple[Path, bool]:
    """O arquivo no cache; baixa só se mudou (ETag, tamanho e data). Devolve o caminho e se baixou."""
    store = store_of(ctx)
    target = _local(store, source, path)
    meta_path = target.with_name(target.name + ".fabric.json")
    head = client.head(source.workspace.id, source.item.id, f"Files/{path}")
    if target.is_file() and meta_path.is_file() and json.loads(meta_path.read_text(encoding="utf-8")) == head:
        return target, False
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".parcial")
    done = 0
    try:
        with tmp.open("wb") as out:
            for piece in client.stream(source.workspace.id, source.item.id, f"Files/{path}"):
                out.write(piece)
                done += len(piece)
                ctx.report_progress(done, head["tamanho"] or None, "bytes")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, target)
    meta_path.write_text(json.dumps(head), encoding="utf-8")
    return target, True


def local_files(ctx: NodeContext, source: FabricSource) -> tuple[list[Path], int]:
    """As cópias locais do arquivo ou dos arquivos da pasta que casam com o padrão; e quantos foram baixados."""
    store = store_of(ctx)
    with store.client() as client:
        if source.tipo == "arquivo":
            one, downloaded = _download(ctx, client, source, source.caminho)
            return [one], int(downloaded)
        pattern = str(source.opcoes.get("pattern") or "*")
        inside = "/".join(p for p in f"Files/{source.caminho}".split("/") if p)
        entries = client.list(source.workspace.id, source.item.id, inside, recursive=True)
        chosen = sorted(
            e["caminho"].removeprefix("Files/")
            for e in entries
            if not e["pasta"] and fnmatch.fnmatch(e["nome"].lower(), pattern.lower())
        )
        out: list[Path] = []
        fresh = 0
        for i, path in enumerate(chosen):
            ctx.report(f"Arquivo {i + 1} de {len(chosen)}: {path.rsplit('/', 1)[-1]}")
            local, new = _download(ctx, client, source, path)
            out.append(local)
            fresh += int(new)
    if not out:
        raise ValueError(f"Nenhum arquivo em Files/{source.caminho} casa com '{pattern}'.")
    return out, fresh


def read_files(ctx: NodeContext, dataset: str, limit: int) -> tuple[pl.DataFrame, dict[str, Any]]:
    source = source_of(ctx, dataset)
    files, fresh = local_files(ctx, source)
    options = _options(source)
    if source.tipo == "arquivo":
        frame, notes = read_table_noted(files[0], options, n_rows=limit or None)
    else:
        column = str(source.opcoes.get("file_column") or "arquivo")
        frame, notes = read_folder(files, options, column, limit=limit or None, report=ctx.report)
    unchanged = len(files) - fresh
    info = {"caminho": "onelake", "motivo": "arquivos da área Files vêm do OneLake", "onde": source.where(),
            "arquivos": len(files), "baixados": fresh, "sem_mudancas": unchanged}  # fmt: skip
    if fresh == 0:
        notes = [*notes, "Sem mudanças no Fabric: usou a cópia que já estava neste computador."]
    return frame, {"source": source.nome, "source_read_at": _now(), "fabric": info, "warnings": notes}


# ---------------------------------------------------------------- estimativa (RF-6424)

TEXT_FACTOR = 3  # memória ÷ tamanho de um CSV ou planilha, na média


def _files_estimate(store: FabricStore, source: FabricSource) -> Estimate:
    with store.client() as client:
        if source.tipo == "arquivo":
            size = int(client.head(source.workspace.id, source.item.id, f"Files/{source.caminho}")["tamanho"])
        else:
            pattern = str(source.opcoes.get("pattern") or "*").lower()
            inside = "/".join(p for p in f"Files/{source.caminho}".split("/") if p)
            entries = client.list(source.workspace.id, source.item.id, inside, recursive=True)
            size = sum(
                e["tamanho"]
                for e in entries
                if not e["pasta"] and fnmatch.fnmatch(e["nome"].lower(), pattern)
            )
    return Estimate(size * TEXT_FACTOR, None, "tamanho dos arquivos no Fabric")


def estimate(ctx: NodeContext, dataset: str, limit: int) -> Estimate | None:
    if limit or ctx.memory_budget <= 0:
        return None
    if ctx.previous_bytes > 0:
        return Estimate(ctx.previous_bytes, None, "tamanho na execução anterior", parts=True)
    source = source_of(ctx, dataset)
    if source.tipo in ("arquivo", "pasta"):  # pelo tamanho que o Fabric informa, sem baixar antes da leitura
        return _files_estimate(store_of(ctx), source)
    if source.tipo == "consulta":
        return None
    store = store_of(ctx)
    with store.client() as client:
        p = fabric_browse.plan(client, source)
        if p.snap is not None:
            schema = pl.Schema(p.snap.schema)
            push = ctx.fabric_pushdown(schema) if ctx.fabric_pushdown is not None else Pushdown()
            conds = _normalized(p.snap, push.conditions)
            size = sum(f.size for f in p.snap.files if _file_may_match(p.snap, f, conds))
            share = len(push.columns) / max(1, len(schema)) if push.columns is not None else 1.0
            return Estimate(int(size * share * PARQUET_FACTOR), p.snap.rows, "tamanho dos arquivos do Delta",
                            parts=True)  # fmt: skip
    sql = store.sql(source.workspace.id, source.item.id, p.item.get("sql", ""), p.item.get("nome", ""))
    sample, _ = sql.frame(select(source.esquema, source.tabela, None, [], 100))
    rows = sql.count(source.esquema, source.tabela, [])
    per_row = sample.estimated_size() / sample.height if sample.height else 0
    return Estimate(int(per_row * rows), rows, "contagem de linhas × amostra", parts=True)
