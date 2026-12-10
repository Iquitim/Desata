"""Cliente do Microsoft Fabric e do OneLake, só leitura (spec 064, RF-6411, RF-6441; constituição IV).

- **API do Fabric** (``api.fabric.microsoft.com/v1``): workspaces, Lakehouses, Warehouses e as tabelas de um Lakehouse.
- **OneLake** (API DFS do ADLS em ``onelake.dfs.fabric.microsoft.com``): listar pastas, ver tamanho, data e ETag, e ler
  um arquivo inteiro ou uma faixa de bytes. Sempre pelos IDs do workspace e do item, que não mudam quando alguém renomeia.

Só ``GET`` e ``HEAD`` saem daqui. Os erros viram ``FabricError`` em português, com o texto técnico em ``details``
(sem o token, que só existe no cabeçalho do pedido).
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Iterator
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import httpx

from prodata.connectors.api import _system_tls
from prodata.errors import ProdataError

API = "https://api.fabric.microsoft.com/v1"
ONELAKE = "https://onelake.dfs.fabric.microsoft.com"
DFS_VERSION = "2023-11-03"
TEST_BASE_ENV = (
    "PRODATA_FABRIC_TESTE"  # servidor do Fabric falso, só fora do executável (prints e testes manuais)
)
READ_METHODS = frozenset({"GET", "HEAD"})
MAX_RETRIES = 4

# Trocado nos testes por um transporte simulado.
_transport: httpx.BaseTransport | None = None


class FabricError(ProdataError):
    """Erro já em português; ``kind`` diz qual dos casos do RF-6441 e ``details`` guarda o texto técnico."""

    code = "fabric"

    def __init__(self, message: str, kind: str = "outro", details: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.details = details

    def extra_dict(self) -> dict[str, Any]:
        return {"fabric_erro": self.kind, "detalhes": self.details}


MESSAGES = {
    "permissao": "Sem permissão para ver isto no Fabric. Peça acesso a quem administra o workspace.",
    "capacidade": "A capacidade do Fabric deste workspace está pausada. Peça a quem administra para retomá-la.",
    "nao_existe": "Isto não existe mais no Fabric: foi apagado ou movido. Escolha de novo no navegador do Fabric.",
    "rede": "Sem conexão com o Fabric. Confira a internet e tente de novo.",
    "limite": "O Fabric pediu para esperar e continuou ocupado. Tente de novo em alguns minutos.",
    "login": "O acesso ao Fabric venceu. Entre de novo na vista Dados › Microsoft Fabric.",
}


def _test_base() -> str | None:
    return None if getattr(sys, "frozen", False) else os.environ.get(TEST_BASE_ENV)


def assert_read_only(method: str) -> None:
    if method.upper() not in READ_METHODS:
        raise FabricError(f"O conector do Fabric só lê: {method} não é permitido.", "outro")


def classify(status: int, body: str) -> str:
    """Qual dos erros do RF-6441, pelo código HTTP e pelo corpo da resposta do Fabric ou do OneLake."""
    low = body.lower()
    if (
        "capacitynotactive" in low
        or "capacity is paused" in low
        or ("capacity" in low and "not active" in low)
    ):
        return "capacidade"
    if status == 401:
        return "login"
    if status == 403:
        return "permissao"
    if status == 404 or "pathnotfound" in low or "itemnotfound" in low or "entitynotfound" in low:
        return "nao_existe"
    if status == 429:
        return "limite"
    return "outro"


def _date(value: str) -> str:
    try:
        return parsedate_to_datetime(value).isoformat()
    except TypeError, ValueError:
        return value


class FabricClient:
    def __init__(self, token: Callable[[str], str]) -> None:
        self._token = token
        base = _test_base()
        self.api = f"{base}/v1" if base else API
        self.onelake = f"{base}/onelake" if base else ONELAKE
        self._client = httpx.Client(
            timeout=60, verify=_system_tls(), transport=_transport, follow_redirects=False
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> FabricClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ pedidos

    def _send(self, method: str, url: str, resource: str, **kw: Any) -> httpx.Response:
        assert_read_only(method)
        headers = {"Authorization": f"Bearer {self._token(resource)}", **kw.pop("headers", {})}
        if resource == "onelake":
            headers["x-ms-version"] = DFS_VERSION
        for attempt in range(MAX_RETRIES + 1):
            try:
                res = self._client.request(method, url, headers=headers, **kw)
            except httpx.HTTPError as exc:
                raise FabricError(MESSAGES["rede"], "rede", type(exc).__name__) from None
            if res.status_code == 429 and attempt < MAX_RETRIES:
                time.sleep(self._retry_after(res, attempt))
                continue
            if res.status_code >= 400:
                text = res.text[:2000] if method != "HEAD" else ""
                kind = classify(res.status_code, text)
                message = MESSAGES.get(kind) or f"O Fabric recusou o pedido (HTTP {res.status_code})."
                raise FabricError(
                    message, kind, f"HTTP {res.status_code} {method} {url.split('?')[0]}: {text}"
                )
            return res
        raise FabricError(MESSAGES["limite"], "limite")  # pragma: no cover - o laço sempre volta antes

    @staticmethod
    def _retry_after(res: httpx.Response, attempt: int) -> float:
        try:
            return min(float(res.headers.get("Retry-After", "")), 60.0)
        except ValueError:
            return min(2.0**attempt, 30.0)

    def _json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._send("GET", f"{self.api}{path}", "fabric", params=params).json()

    def _paged(
        self, path: str, key: str = "value", params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        params = dict(params or {})
        while True:
            page = self._json(path, params)
            out += page.get(key) or []
            token = page.get("continuationToken")
            if not token:
                return out
            params["continuationToken"] = token

    # ------------------------------------------------------------------ API do Fabric

    def workspaces(self) -> list[dict[str, str]]:
        return [
            {"id": w["id"], "nome": w.get("displayName", ""), "tipo": w.get("type", "Workspace")}
            for w in self._paged("/workspaces")
        ]

    def items(self, workspace: str) -> list[dict[str, str]]:
        """Os Lakehouses e Warehouses do workspace (os outros itens não têm tabelas para ler)."""
        out = []
        for kind in ("Lakehouse", "Warehouse"):
            for item in self._paged(f"/workspaces/{workspace}/items", params={"type": kind}):
                out.append({"id": item["id"], "nome": item.get("displayName", ""), "tipo": kind})
        return sorted(out, key=lambda i: (i["tipo"], i["nome"].lower()))

    def item(self, workspace: str, item_id: str, kind: str) -> dict[str, Any]:
        """Nome, endereço do SQL endpoint e, no Lakehouse, se ele tem esquemas."""
        path = "lakehouses" if kind == "Lakehouse" else "warehouses"
        data = self._json(f"/workspaces/{workspace}/{path}/{item_id}")
        props = data.get("properties") or {}
        sql = props.get("sqlEndpointProperties") or {}
        return {
            "id": data.get("id", item_id),
            "nome": data.get("displayName", ""),
            "tipo": kind,
            "sql": sql.get("connectionString") or props.get("connectionString") or "",
            "sql_estado": sql.get("provisioningStatus", ""),
            "esquemas": bool(props.get("defaultSchema")),
        }

    def lakehouse_tables(self, workspace: str, item_id: str) -> list[dict[str, str]]:
        """As tabelas pela API. Lakehouse com esquemas não é listado por ela: o navegador usa o OneLake."""
        rows = self._paged(f"/workspaces/{workspace}/lakehouses/{item_id}/tables", key="data")
        return [{"esquema": "dbo", "nome": t["name"], "formato": t.get("format", "")} for t in rows]

    # ------------------------------------------------------------------ OneLake

    def _path(self, workspace: str, item_id: str, path: str) -> str:
        inner = "/".join(quote(p) for p in path.split("/") if p)
        return f"{self.onelake}/{workspace}/{item_id}/{inner}"

    def list(
        self, workspace: str, item_id: str, directory: str, recursive: bool = False
    ) -> list[dict[str, Any]]:
        """O que há numa pasta do item (``Files/…`` ou ``Tables/…``), com tamanho, data e ETag."""
        out: list[dict[str, Any]] = []
        prefix = f"{item_id}/"
        params: dict[str, Any] = {
            "resource": "filesystem",
            "recursive": "true" if recursive else "false",
            "directory": f"{item_id}/{directory.strip('/')}",
        }
        while True:
            res = self._send("GET", f"{self.onelake}/{workspace}", "onelake", params=params)
            for p in res.json().get("paths") or []:
                name = str(p.get("name", ""))
                out.append(
                    {
                        "caminho": name[len(prefix) :] if name.startswith(prefix) else name,
                        "nome": name.rsplit("/", 1)[-1],
                        "pasta": str(p.get("isDirectory", "false")).lower() == "true",
                        "tamanho": int(p.get("contentLength") or 0),
                        "modificado": _date(str(p.get("lastModified", ""))),
                        "etag": str(p.get("etag", "")),
                    }
                )
            token = res.headers.get("x-ms-continuation")
            if not token:
                return out
            params["continuation"] = token

    def head(self, workspace: str, item_id: str, path: str) -> dict[str, Any]:
        res = self._send("HEAD", self._path(workspace, item_id, path), "onelake")
        return {
            "tamanho": int(res.headers.get("Content-Length") or 0),
            "modificado": _date(res.headers.get("Last-Modified", "")),
            "etag": res.headers.get("ETag", ""),
        }

    def read(
        self, workspace: str, item_id: str, path: str, start: int | None = None, end: int | None = None
    ) -> bytes:
        """O arquivo inteiro, ou os bytes de ``start`` até ``end`` (exclusivo)."""
        headers = {"Range": f"bytes={start}-{end - 1}"} if start is not None and end is not None else {}
        return self._send("GET", self._path(workspace, item_id, path), "onelake", headers=headers).content

    def stream(self, workspace: str, item_id: str, path: str, chunk: int = 4 * 2**20) -> Iterator[bytes]:
        """O arquivo em pedaços, para baixar o que é grande com o andamento (RF-6433)."""
        size = self.head(workspace, item_id, path)["tamanho"]
        for start in range(0, max(size, 1), chunk):
            if size == 0:
                return
            yield self.read(workspace, item_id, path, start, min(start + chunk, size))


class TableFiles:
    """Os arquivos de uma pasta do OneLake (uma tabela Delta, por exemplo), com caminhos relativos a ela: o que o
    leitor do Delta precisa (``delta_log.DeltaFiles``)."""

    def __init__(self, client: FabricClient, workspace: str, item_id: str, base: str) -> None:
        self.client, self.workspace, self.item_id = client, workspace, item_id
        self.base = base.strip("/")

    def list(self, directory: str) -> list[dict[str, Any]]:
        return self.client.list(self.workspace, self.item_id, f"{self.base}/{directory.strip('/')}")

    def read(self, path: str, start: int | None = None, end: int | None = None) -> bytes:
        return self.client.read(self.workspace, self.item_id, f"{self.base}/{path.lstrip('/')}", start, end)
