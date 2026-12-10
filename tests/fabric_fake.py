"""Microsoft Fabric simulado (spec 064, RF-6451): a API do Fabric e o OneLake (DFS), no formato das respostas reais.

Serve aos testes pelo transporte do httpx (``FakeFabric.handle``) e ao navegador como servidor local
(``python tests/fabric_fake.py PASTA PORTA``; o programa aponta para ele com ``PRODATA_FABRIC_TESTE``).

Os arquivos ficam numa pasta: ``<raiz>/<id do workspace>/<id do item>/Tables|Files/…``. O OneLake aceita o workspace e
o item pelo ID ou pelo nome (``lh_vendas.Lakehouse``), como o de verdade. Reproduz paginação (página de 2), ``Range``,
``429`` com ``Retry-After``, capacidade pausada, sem permissão, token errado e recusa de qualquer escrita.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

TOKEN = "token-falso-do-fabric"
WS_VENDAS = "6f1a2b3c-0000-4000-8000-000000000001"
WS_RH = "6f1a2b3c-0000-4000-8000-000000000002"
LH_VENDAS = "7a8b9c0d-0000-4000-8000-000000000011"
LH_ESQUEMAS = "7a8b9c0d-0000-4000-8000-000000000012"
WH_FIN = "7a8b9c0d-0000-4000-8000-000000000013"
LH_RH = "7a8b9c0d-0000-4000-8000-000000000021"
SQL_HOST = "x6eps4xrq2xudenlfv6naeo3i4-vendas.datawarehouse.fabric.microsoft.com"
PAGE = 2
CONTA = {
    "name": "Ana Souza",
    "preferred_username": "ana@exemplo.com.br",
    "tid": "tenant-exemplo",
    "oid": "conta-ana",
}


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"errorCode": code, "message": message, "requestId": "req-teste"})


class FakeFabric:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.workspaces = [
            {"id": WS_VENDAS, "displayName": "Vendas", "type": "Workspace"},
            {"id": WS_RH, "displayName": "RH", "type": "Workspace"},
        ]
        self.items: dict[str, list[dict[str, Any]]] = {
            WS_VENDAS: [
                {"id": LH_VENDAS, "displayName": "lh_vendas", "type": "Lakehouse"},
                {"id": LH_ESQUEMAS, "displayName": "lh_contabil", "type": "Lakehouse", "esquemas": True},
                {"id": WH_FIN, "displayName": "wh_financeiro", "type": "Warehouse"},
            ],
            WS_RH: [{"id": LH_RH, "displayName": "lh_pessoas", "type": "Lakehouse"}],
        }
        self.paused: set[str] = set()  # workspaces com a capacidade pausada
        self.forbidden: set[str] = set()  # IDs (workspace ou item) sem permissão
        self.busy = 0  # quantos 429 ainda responder
        self.calls: list[dict[str, Any]] = []
        for ws, items in self.items.items():
            for item in items:
                for area in ("Tables", "Files"):
                    (root / ws / item["id"] / area).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ apoio

    def folder(self, ws: str, item: str) -> Path:
        return self.root / self._ws_id(ws) / self._item_id(ws, item)

    def _ws_id(self, ws: str) -> str:
        return next((w["id"] for w in self.workspaces if ws in (w["id"], w["displayName"])), ws)

    def _item_id(self, ws: str, item: str) -> str:
        name, _, kind = (
            item.rpartition(".") if item.endswith((".Lakehouse", ".Warehouse")) else (item, "", "")
        )
        for i in self.items.get(self._ws_id(ws), []):
            if item == i["id"] or (name == i["displayName"] and kind in ("", i["type"])):
                return str(i["id"])
        return item

    def _item(self, ws: str, item_id: str) -> dict[str, Any] | None:
        return next((i for i in self.items.get(ws, []) if i["id"] == item_id), None)

    @staticmethod
    def _page(rows: list[Any], params: dict[str, list[str]], key: str = "value") -> httpx.Response:
        start = int((params.get("continuationToken") or ["0"])[0])
        body: dict[str, Any] = {key: rows[start : start + PAGE]}
        if start + PAGE < len(rows):
            body["continuationToken"] = str(start + PAGE)
        return httpx.Response(200, json=body)

    # ------------------------------------------------------------------ entrada

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = urlsplit(str(request.url))
        path = unquote(url.path)
        params = parse_qs(url.query)
        self.calls.append(
            {
                "metodo": request.method,
                "caminho": path,
                "params": params,
                "range": request.headers.get("Range"),
            }
        )
        if request.method not in ("GET", "HEAD"):
            return _error(405, "MethodNotAllowed", "O Fabric falso só lê.")
        if request.headers.get("Authorization") != f"Bearer {TOKEN}" and not path.startswith("/teste/"):
            return _error(401, "TokenExpired", "Access token has expired or is not yet valid.")
        if self.busy:
            self.busy -= 1
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"errorCode": "RequestBlocked"})
        host = (url.hostname or "").lower()
        if path.startswith("/teste/conta"):
            return httpx.Response(200, json={**CONTA, "token": TOKEN})
        if host.startswith("api.") or path.startswith("/v1/"):
            return self._api(path.removeprefix("/v1"), params)
        return self._onelake(
            request.method, path.removeprefix("/onelake"), params, request.headers.get("Range")
        )

    # ------------------------------------------------------------------ API do Fabric

    def _api(self, path: str, params: dict[str, list[str]]) -> httpx.Response:
        parts = [p for p in path.split("/") if p]
        if parts == ["workspaces"]:
            return self._page(self.workspaces, params)
        if len(parts) < 2 or parts[0] != "workspaces":
            return _error(404, "EntityNotFound", "Not found")
        ws = parts[1]
        if ws in self.forbidden:
            return _error(403, "InsufficientPrivileges", "The caller does not have sufficient permissions.")
        if ws in self.paused:
            return _error(400, "CapacityNotActive", "The capacity of this workspace is paused.")
        if ws not in self.items:
            return _error(404, "WorkspaceNotFound", "Workspace not found")
        if parts[2:] == ["items"]:
            kind = (params.get("type") or [""])[0]
            rows = [
                {"id": i["id"], "displayName": i["displayName"], "type": i["type"]}
                for i in self.items[ws]
                if not kind or i["type"] == kind
            ]
            return self._page(rows, params)
        if len(parts) >= 4 and parts[2] in ("lakehouses", "warehouses"):
            item = self._item(ws, parts[3])
            if item is None:
                return _error(404, "ItemNotFound", "The requested item was not found.")
            if item["id"] in self.forbidden:
                return _error(
                    403, "InsufficientPrivileges", "The caller does not have sufficient permissions."
                )
            if parts[4:] == ["tables"]:
                if item.get("esquemas"):
                    return _error(400, "UnsupportedOperationForSchemasEnabledLakehouse", "Not supported")
                return self._page(self._tables(ws, item["id"]), params, key="data")
            props: dict[str, Any] = {}
            if item["type"] == "Lakehouse":
                props = {
                    "oneLakeTablesPath": f"https://onelake.dfs.fabric.microsoft.com/{ws}/{item['id']}/Tables",
                    "sqlEndpointProperties": {
                        "connectionString": SQL_HOST,
                        "id": "sql-" + item["id"][-4:],
                        "provisioningStatus": "Success",
                    },
                }
                if item.get("esquemas"):
                    props["defaultSchema"] = "dbo"
            else:
                props = {"connectionString": SQL_HOST}
            return httpx.Response(
                200,
                json={
                    "id": item["id"],
                    "displayName": item["displayName"],
                    "type": item["type"],
                    "properties": props,
                },
            )
        return _error(404, "EntityNotFound", "Not found")

    def _tables(self, ws: str, item_id: str) -> list[dict[str, str]]:
        base = self.root / ws / item_id / "Tables"
        return [
            {
                "name": d.name,
                "type": "Managed",
                "format": "Delta",
                "location": f"abfss://{ws}@onelake/{item_id}/Tables/{d.name}",
            }
            for d in sorted(base.iterdir())
            if d.is_dir()
        ]

    # ------------------------------------------------------------------ OneLake (DFS)

    def _onelake(
        self, method: str, path: str, params: dict[str, list[str]], rng: str | None
    ) -> httpx.Response:
        parts = [p for p in path.split("/") if p]
        if not parts:
            return _error(400, "InvalidUri", "Missing filesystem")
        ws = self._ws_id(parts[0])
        if ws in self.forbidden:
            return httpx.Response(
                403, json={"error": {"code": "AuthorizationPermissionMismatch", "message": "Forbidden"}}
            )
        if ws in self.paused:
            return httpx.Response(
                400, json={"error": {"code": "CapacityNotActive", "message": "Capacity is paused"}}
            )
        if (params.get("resource") or [""])[0] == "filesystem":
            return self._list(ws, params)
        if len(parts) < 3:
            return httpx.Response(400, json={"error": {"code": "InvalidUri", "message": "Bad path"}})
        item = self._item_id(ws, parts[1])
        if item in self.forbidden:
            return httpx.Response(
                403, json={"error": {"code": "AuthorizationPermissionMismatch", "message": "Forbidden"}}
            )
        file = self.root / ws / item / Path(*parts[2:])
        if not file.is_file():
            return httpx.Response(
                404, json={"error": {"code": "PathNotFound", "message": "The specified path does not exist."}}
            )
        data = file.read_bytes()
        headers = {
            "Content-Length": str(len(data)),
            "Last-Modified": format_datetime(datetime.fromtimestamp(file.stat().st_mtime, UTC), usegmt=True),
            "ETag": f'"0x{int(file.stat().st_mtime_ns):X}{len(data):X}"',
        }
        if method == "HEAD":
            return httpx.Response(200, headers=headers)
        if rng:
            start, _, end = rng.removeprefix("bytes=").partition("-")
            chunk = data[int(start) : int(end) + 1]
            headers["Content-Length"] = str(len(chunk))
            return httpx.Response(206, headers=headers, content=chunk)
        return httpx.Response(200, headers=headers, content=data)

    def _list(self, ws: str, params: dict[str, list[str]]) -> httpx.Response:
        directory = (params.get("directory") or [""])[0].strip("/")
        first, _, rest = directory.partition("/")
        item = self._item_id(ws, first)
        base = self.root / ws / item / rest if rest else self.root / ws / item
        if item in self.forbidden:
            return httpx.Response(
                403, json={"error": {"code": "AuthorizationPermissionMismatch", "message": "Forbidden"}}
            )
        if not base.is_dir():
            return httpx.Response(
                404, json={"error": {"code": "PathNotFound", "message": "The specified path does not exist."}}
            )
        recursive = (params.get("recursive") or ["false"])[0] == "true"
        found = sorted(base.rglob("*") if recursive else base.iterdir())
        rows = []
        for f in found:
            rel = f.relative_to(self.root / ws).as_posix()
            stat = f.stat()
            rows.append(
                {
                    "name": rel,
                    "isDirectory": "true" if f.is_dir() else "false",
                    "contentLength": "0" if f.is_dir() else str(stat.st_size),
                    "lastModified": format_datetime(datetime.fromtimestamp(stat.st_mtime, UTC), usegmt=True),
                    "etag": f"0x{stat.st_mtime_ns:X}",
                }
            )
        start = int((params.get("continuation") or ["0"])[0])
        headers = {"x-ms-continuation": str(start + 500)} if start + 500 < len(rows) else {}
        return httpx.Response(200, headers=headers, json={"paths": rows[start : start + 500]})


# ---------------------------------------------------------------------- servidor local (prints e testes manuais)


def serve(root: Path, port: int) -> None:
    fake = FakeFabric(root)

    class Handler(BaseHTTPRequestHandler):
        def _go(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            req = httpx.Request(
                self.command, f"http://127.0.0.1:{port}{self.path}", headers=dict(self.headers), content=body
            )
            res = fake.handle(req)
            self.send_response(res.status_code)
            for k, v in res.headers.items():
                if k.lower() not in ("transfer-encoding", "content-encoding"):
                    self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(res.content)

        def do_GET(self) -> None:
            self._go()

        def do_HEAD(self) -> None:
            self._go()

        def do_POST(self) -> None:
            self._go()

        def do_PUT(self) -> None:
            self._go()

        def do_DELETE(self) -> None:
            self._go()

        def do_PATCH(self) -> None:
            self._go()

        def log_message(self, *_args: Any) -> None:
            pass

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    serve(Path(sys.argv[1]), int(sys.argv[2]))
