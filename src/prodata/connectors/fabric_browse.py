"""Navegar e achar no Fabric (spec 064, RF-6411..6414, RF-6422): workspaces, itens, tabelas, Files, endereço colado,
o caminho de leitura e a prévia. Tudo só leitura, pela conta da pessoa."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import polars as pl

from prodata.connectors import fabric_address
from prodata.connectors.delta_log import DeltaUnsupportedError, Snapshot, snapshot
from prodata.connectors.delta_read import read
from prodata.connectors.fabric import FabricClient, FabricError, TableFiles
from prodata.connectors.fabric_model import FabricRef, FabricSourceDefinition
from prodata.connectors.fabric_sql import select
from prodata.connectors.fabric_store import FabricStore
from prodata.errors import InvalidInputError

PREVIEW_ROWS = 100


def workspaces(store: FabricStore) -> list[dict[str, str]]:
    with store.client() as client:
        found = sorted(client.workspaces(), key=lambda w: w["nome"].lower())
    store.saw_workspaces(found)
    return found


def items(store: FabricStore, workspace: str) -> list[dict[str, str]]:
    with store.client() as client:
        if store.name_of(workspace)[0] == workspace:  # aberto direto (recente, endereço): o nome para a busca
            store.saw_workspaces(client.workspaces())
        found = client.items(workspace)
    store.saw_items(workspace, found)
    return found


def _schema_tables(client: FabricClient, workspace: str, item: str) -> list[dict[str, Any]]:
    """Lakehouse com esquemas e Warehouse no OneLake: ``Tables/<esquema>/<tabela>``."""
    out = []
    for folder in client.list(workspace, item, "Tables"):
        if folder["pasta"]:
            out += [
                {"esquema": folder["nome"], "nome": t["nome"], "modificado": t["modificado"]}
                for t in client.list(workspace, item, folder["caminho"])
                if t["pasta"]
            ]
    return out


def tables(store: FabricStore, workspace: str, item: str, kind: str) -> dict[str, Any]:
    """As tabelas do item, com o que o Fabric diz dele (nome, SQL endpoint, se tem esquemas)."""
    with store.client() as client:
        info = client.item(workspace, item, kind)
        if kind == "Warehouse":
            found = [dict(t) for t in store.sql(workspace, item, info["sql"], info["nome"]).tables()]
        elif info["esquemas"]:
            found = _schema_tables(client, workspace, item)
        else:
            found = [dict(t) for t in client.lakehouse_tables(workspace, item)]
    found.sort(key=lambda t: (t["esquema"].lower(), t["nome"].lower()))
    store.saw_tables(workspace, item, found)
    return {"item": info, "tabelas": found}


def files(store: FabricStore, workspace: str, item: str, folder: str) -> list[dict[str, Any]]:
    """O que há numa pasta da área Files (``folder`` sem a palavra Files)."""
    inside = "/".join(p for p in f"Files/{folder}".split("/") if p)
    with store.client() as client:
        found = client.list(workspace, item, inside)
    found.sort(key=lambda e: (not e["pasta"], e["nome"].lower()))
    store.saw_files(workspace, item, inside, found)
    return found


# ---------------------------------------------------------------- o caminho da leitura (RF-6422)


@dataclass
class Plan:
    caminho: str  # "onelake" ou "sql"
    motivo: str
    item: dict[str, Any]  # o que o Fabric diz do item agora (nome atual, SQL endpoint, esquemas)
    pasta: str = ""  # a pasta da tabela no OneLake
    snap: Snapshot | None = None


def table_folder(source: FabricSourceDefinition, schemas: bool) -> str:
    if source.item.tipo == "Warehouse" or schemas:
        return f"Tables/{source.esquema}/{source.tabela}"
    return f"Tables/{source.tabela}"


def plan(client: FabricClient, source: FabricSourceDefinition) -> Plan:
    """Por onde ler: tabela de Lakehouse pelo OneLake; Warehouse e consulta pelo SQL endpoint; recurso do Delta que o
    programa não lê, pelo SQL endpoint. ``caminho_leitura`` força o outro."""
    info = client.item(source.workspace.id, source.item.id, source.item.tipo or "Lakehouse")
    if source.tipo == "consulta":
        return Plan("sql", "a consulta escrita roda no SQL endpoint", info)
    if source.tipo != "tabela":
        return Plan("onelake", "arquivos da área Files vêm do OneLake", info)
    folder = table_folder(source, bool(info.get("esquemas")))
    wants = source.caminho_leitura
    if wants == "sql" or (wants == "auto" and source.item.tipo == "Warehouse"):
        why = "escolhido na caixa" if wants == "sql" else "tabela de Warehouse vai pelo SQL endpoint"
        return Plan("sql", why, info, folder)
    try:
        snap = snapshot(TableFiles(client, source.workspace.id, source.item.id, folder))
    except DeltaUnsupportedError as exc:
        if wants == "onelake":
            raise
        return Plan("sql", f"{exc.message} Por isso a leitura vai pelo SQL endpoint.", info, folder)
    why = "escolhido na caixa" if wants == "onelake" else "tabela de Lakehouse lida direto do OneLake"
    return Plan("onelake", why, info, folder, snap)


def table_info(store: FabricStore, source: FabricSourceDefinition) -> dict[str, Any]:
    """Linhas, última atualização, colunas e o caminho, sem ler os dados (RF-6411)."""
    with store.client() as client:
        p = plan(client, source)
    out: dict[str, Any] = {"caminho": p.caminho, "motivo": p.motivo}
    if p.snap is not None:
        out |= {"linhas": p.snap.rows, "versao": p.snap.version, "tamanho": p.snap.size,
                "atualizado_ms": p.snap.timestamp_ms, "colunas": _columns(p.snap.schema)}  # fmt: skip
    else:
        sql = store.sql(source.workspace.id, source.item.id, p.item.get("sql", ""), p.item.get("nome", ""))
        out["linhas"] = sql.count(source.esquema, source.tabela, [])
    return out


def _columns(schema: dict[str, pl.DataType]) -> list[dict[str, str]]:
    return [{"nome": name, "tipo": str(dtype)} for name, dtype in schema.items()]


def preview(store: FabricStore, source: FabricSourceDefinition) -> dict[str, Any]:
    """As primeiras 100 linhas pelo caminho que a leitura usaria, sem trazer a tabela inteira (RF-6413)."""
    if source.tipo in ("arquivo", "pasta"):
        raise InvalidInputError("A prévia de arquivos do OneLake aparece na caixa, depois de executar.")
    with store.client() as client:
        p = plan(client, source)
        if p.snap is not None:
            files_ = TableFiles(client, source.workspace.id, source.item.id, p.pasta)
            frame, _info = read(files_, p.snap, None, [], PREVIEW_ROWS)
            notes: list[str] = []
        else:
            sql = store.sql(
                source.workspace.id, source.item.id, p.item.get("sql", ""), p.item.get("nome", "")
            )
            if source.tipo == "consulta":
                frame, notes = sql.frame(source.consulta, PREVIEW_ROWS, written=True, preview=True)
            else:
                frame, notes = sql.frame(
                    select(source.esquema, source.tabela, None, [], PREVIEW_ROWS), preview=True
                )
    return {"caminho": p.caminho, "motivo": p.motivo, "frame": frame.head(PREVIEW_ROWS), "convertidas": notes}


# ---------------------------------------------------------------- endereço colado (RF-6414)


def _find(options: list[dict[str, str]], wanted: str, what: str) -> dict[str, str]:
    low = wanted.lower()
    for o in options:
        if o["id"].lower() == low:
            return o
    named = [o for o in options if o["nome"].lower() == low]
    if len(named) == 1:
        return named[0]
    if named:
        raise InvalidInputError(f'Há mais de um {what} chamado "{wanted}". Cole o endereço com o ID.')
    raise FabricError(
        f'Não achei o {what} "{wanted}" na sua conta. Confira o endereço ou peça acesso a quem administra.',
        "nao_existe",
    )


def _by_server(
    client: FabricClient, address: fabric_address.FabricAddress
) -> tuple[dict[str, str], dict[str, str]]:
    """Endereço do SQL endpoint: acha o item pelo nome do banco e pelo servidor."""
    if not address.banco:
        raise InvalidInputError(
            "Cole a cadeia de conexão com o banco (Database=…) ou o link do item no portal do Fabric."
        )
    host = address.servidor.split(",")[0].lower()
    for ws in client.workspaces():
        for it in client.items(ws["id"]):
            if it["nome"].lower() != address.banco.lower():
                continue
            if client.item(ws["id"], it["id"], it["tipo"])["sql"].split(",")[0].lower() == host:
                return ws, it
    raise FabricError(
        f'Não achei o item "{address.banco}" com este SQL endpoint na sua conta.',
        "nao_existe",
    )


def resolve(store: FabricStore, text: str) -> dict[str, Any]:
    """O endereço como a pessoa colou → workspace, item e o que ele aponta, já pelo ID e com os nomes."""
    address = fabric_address.parse(text)
    with store.client() as client:
        if address.forma == "sql":
            ws, it = _by_server(client, address)
        else:
            spaces = client.workspaces()
            if address.workspace == "me":
                raise InvalidInputError("Endereços do Meu workspace não têm o ID: abra o item pela lista.")
            ws = _find(spaces, address.workspace, "workspace")
            choices = client.items(ws["id"])
            same_kind = [i for i in choices if not address.tipo or i["tipo"] == address.tipo]
            it = _find(same_kind or choices, address.item, "item")
    store.saw_workspaces([ws])
    store.saw_items(ws["id"], [it])
    out: dict[str, Any] = {
        "workspace": FabricRef(id=ws["id"], nome=ws["nome"], tipo="Workspace").model_dump(),
        "item": FabricRef(id=it["id"], nome=it["nome"], tipo=it["tipo"]).model_dump(),
        "tipo": "item",
    }
    if address.tabela:
        out |= {"tipo": "tabela", "esquema": address.tabela[0], "tabela": address.tabela[1]}
    elif address.area == "Files" and address.partes:
        last = address.partes[-1]
        out |= {"tipo": "arquivo" if "." in last else "pasta", "caminho": address.caminho}
    return out
