"""Endereço colado do Fabric (spec 064, RF-6414): o link do portal, a cadeia do SQL endpoint ou um caminho do OneLake.

Só entende o texto: dizer a que workspace, item, tabela ou arquivo ele leva fica com o navegador, que consulta o
Fabric. Workspace e item podem vir pelo ID ou pelo nome; ``sufixo`` guarda o tipo que o caminho do OneLake traz
(``Lakehouse``, ``Warehouse``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlsplit

from prodata.errors import InvalidInputError

GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
PORTAL_HOSTS = ("app.fabric.microsoft.com", "app.powerbi.com", "msit.fabric.microsoft.com")
ONELAKE_HOSTS = ("onelake.dfs.fabric.microsoft.com", "onelake.blob.fabric.microsoft.com")
SQL_HOST = re.compile(r"^[A-Za-z0-9-]+\.datawarehouse\.(?:fabric|pbidedicated)\.microsoft\.com$", re.I)
ITEM_KINDS = {"lakehouses": "Lakehouse", "warehouses": "Warehouse", "sqlendpoints": "SQLEndpoint"}
EXPECTED = (
    "Cole o link do portal do Fabric (app.fabric.microsoft.com/groups/…/lakehouses/…), a cadeia do SQL endpoint "
    "(….datawarehouse.fabric.microsoft.com) ou um caminho do OneLake (abfss://…@onelake.dfs.fabric.microsoft.com/… "
    "ou https://onelake.dfs.fabric.microsoft.com/…)."
)


@dataclass
class FabricAddress:
    forma: str  # "portal", "sql" ou "onelake"
    workspace: str = ""  # ID, nome ou "me" (Meu workspace no portal)
    item: str = ""
    tipo: str = ""  # Lakehouse, Warehouse ou SQLEndpoint, quando o endereço diz
    area: str = ""  # Tables ou Files
    partes: list[str] = field(default_factory=list)  # esquema e tabela, ou as pastas e o arquivo
    servidor: str = ""  # cadeia do SQL endpoint
    banco: str = ""

    @property
    def tabela(self) -> tuple[str, str] | None:
        """``(esquema, tabela)`` quando o endereço aponta uma tabela; sem esquema, ``dbo``."""
        if self.area != "Tables" or not self.partes:
            return None
        return ("dbo", self.partes[0]) if len(self.partes) == 1 else (self.partes[0], self.partes[1])

    @property
    def caminho(self) -> str:
        """O caminho dentro da área Files (sem a palavra Files)."""
        return "/".join(self.partes) if self.area == "Files" else ""


def parse(text: str) -> FabricAddress:
    raw = (text or "").strip().strip("'\"")
    if not raw:
        raise InvalidInputError(EXPECTED)
    if raw.lower().startswith("abfss://"):
        return _abfss(raw)
    server = _sql_server(raw)
    if server:
        return server
    url = urlsplit(raw if "://" in raw else f"https://{raw}")
    host = (url.hostname or "").lower()
    if host in ONELAKE_HOSTS:
        return _onelake_path(unquote(url.path))
    if host in PORTAL_HOSTS:
        return _portal(url.path, parse_qs(url.query))
    raise InvalidInputError(f"Este endereço não é do Fabric. {EXPECTED}")


def _sql_server(raw: str) -> FabricAddress | None:
    """A cadeia do SQL endpoint, sozinha ou dentro de uma cadeia de conexão (``Server=…;Database=…``)."""
    pieces = {k.strip().lower(): v.strip() for k, _, v in (p.partition("=") for p in raw.split(";")) if v}
    host = pieces.get("server") or pieces.get("data source") or pieces.get("address") or raw.split(";")[0]
    host = re.sub(r"^tcp:", "", host.strip(), flags=re.I).split(",")[0].strip()
    if not SQL_HOST.match(host):
        return None
    database = pieces.get("database") or pieces.get("initial catalog") or ""
    return FabricAddress("sql", servidor=host.lower(), banco=database)


def _abfss(raw: str) -> FabricAddress:
    match = re.match(r"^abfss://([^@/]+)@([^/]+)(/.*)?$", raw, re.I)
    if not match or match.group(2).lower() not in ONELAKE_HOSTS:
        raise InvalidInputError(f"Este caminho abfss não é do OneLake. {EXPECTED}")
    return _onelake_path(f"/{unquote(match.group(1))}{unquote(match.group(3) or '')}")


def _onelake_path(path: str) -> FabricAddress:
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        raise InvalidInputError(
            "O caminho do OneLake precisa do workspace e do item: /workspace/item.Lakehouse/…."
        )
    item, kind = parts[1], ""
    if "." in item:
        base, _, suffix = item.rpartition(".")
        if suffix in ("Lakehouse", "Warehouse"):
            item, kind = base, suffix
    address = FabricAddress("onelake", workspace=parts[0], item=item, tipo=kind)
    if len(parts) > 2:
        if parts[2] not in ("Tables", "Files"):
            raise InvalidInputError("Depois do item, o caminho do OneLake segue por Tables/… ou Files/….")
        address.area, address.partes = parts[2], parts[3:]
    return address


def _portal(path: str, query: dict[str, list[str]]) -> FabricAddress:
    parts = [unquote(p) for p in path.split("/") if p]
    if len(parts) < 2 or parts[0] != "groups":
        raise InvalidInputError(f"Este link do portal não aponta um workspace. {EXPECTED}")
    address = FabricAddress("portal", workspace=parts[1])
    if len(parts) >= 4 and parts[2].lower() in ITEM_KINDS:
        address.item, address.tipo = parts[3], ITEM_KINDS[parts[2].lower()]
    for key in ("tableName", "table"):  # o portal leva a tabela aberta na consulta do link
        if value := (query.get(key) or [""])[0]:
            schema, _, name = value.rpartition(".")
            address.area, address.partes = "Tables", [schema, name] if schema else [name]
    if value := (query.get("path") or [""])[0]:
        pieces = [p for p in value.split("/") if p]
        if pieces and pieces[0] in ("Tables", "Files"):
            address.area, address.partes = pieces[0], pieces[1:]
    return address
