"""Cadastro do Fabric (spec 064): a conta, as fontes, os recentes e o que já foi aberto nesta sessão (para a busca).

Nada aqui guarda token ou segredo: a conta cuida do acesso cifrado; os arquivos guardam IDs, nomes e definições.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from prodata.connectors.fabric import FabricClient
from prodata.connectors.fabric_auth import FabricAccount
from prodata.connectors.fabric_model import FabricSource
from prodata.connectors.fabric_sql import FabricLimits, FabricSql, SqlTarget
from prodata.connectors.secrets import SecretStore
from prodata.errors import InvalidInputError, NotFoundError

MAX_RECENT = 15


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError, ValueError:
        return default


class FabricStore:
    def __init__(self, folder: Path, secrets: SecretStore, cache_dir: Path) -> None:
        self.folder = folder
        self.account = FabricAccount(folder, secrets)
        self.cache_dir = cache_dir / "fabric"  # o que foi lido (RF-6425) e as cópias dos arquivos (RF-6431)
        self._lock = threading.Lock()
        self._sources_file = folder / "fontes.json"
        self._recent_file = folder / "recentes.json"
        self._limits_file = (
            folder / "limites.json"
        )  # os limites de segurança do SQL endpoint (spec 070, RF-7042)
        # o que foi listado nesta sessão: workspace → nome e itens; item → nome, tipo, tabelas e pastas (RF-6412)
        self._seen: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ acesso

    def client(self) -> FabricClient:
        return FabricClient(self.account.token)

    def sql(self, workspace: str, item: str, servidor: str, banco: str) -> FabricSql:
        if not servidor:
            raise InvalidInputError(
                "Este item não informou o endereço do SQL endpoint. Abra o item no Fabric e confira se o SQL "
                "endpoint terminou de ser criado."
            )
        return FabricSql(self.account.token, SqlTarget(servidor, banco, workspace, item), self.limits())

    def limits(self) -> FabricLimits:
        """Sem arquivo, valem os padrões seguros (10 minutos, fila de 2). Um arquivo estragado também cai neles."""
        data = _read_json(self._limits_file, {})
        try:
            return FabricLimits.model_validate(data if isinstance(data, dict) else {})
        except ValueError:
            return FabricLimits()

    def save_limits(self, limits: FabricLimits) -> FabricLimits:
        with self._lock:
            _write_json(self._limits_file, limits.model_dump())
        return limits

    def logout(self) -> None:
        """Sair da conta (RF-6402): apaga o acesso, a memória da sessão e o que foi lido; as fontes ficam."""
        self.account.logout()
        with self._lock:
            self._seen.clear()
        shutil.rmtree(self.cache_dir, ignore_errors=True)

    # ------------------------------------------------------------------ fontes

    def sources(self) -> list[FabricSource]:
        raw = _read_json(self._sources_file, [])
        return sorted((FabricSource.model_validate(s) for s in raw), key=lambda s: s.nome.lower())

    def source(self, source_id: str) -> FabricSource:
        for s in self.sources():
            if s.id == source_id:
                return s
        raise NotFoundError(f"Fonte do Fabric não encontrada: {source_id}. Ela foi excluída da vista Dados?")

    def save_source(self, source: FabricSource) -> FabricSource:
        with self._lock:
            items = {s.id: s for s in self.sources()}
            items[source.id] = source
            _write_json(self._sources_file, [s.model_dump(mode="json") for s in items.values()])
        return source

    def rename_seen(self, source: FabricSource, workspace: str, item: str) -> FabricSource:
        """O item ou o workspace mudou de nome no Fabric (RF-6421): grava o nome novo na fonte."""
        changed = source.model_copy(
            update={
                "workspace": source.workspace.model_copy(update={"nome": workspace}),
                "item": source.item.model_copy(update={"nome": item}),
            }
        )
        return self.save_source(changed) if changed != source else source

    def delete_source(self, source_id: str) -> None:
        with self._lock:
            items = {s.id: s for s in self.sources()}
            if items.pop(source_id, None) is None:
                raise NotFoundError(f"Fonte do Fabric não encontrada: {source_id}")
            _write_json(self._sources_file, [s.model_dump(mode="json") for s in items.values()])
        self.forget(source_id)

    def forget(self, source_id: str) -> None:
        """Ler de novo (RF-6425): apaga o que já foi lido desta fonte."""
        folder = self.cache_dir / "fontes"
        for path in folder.glob(f"{source_id}.*") if folder.is_dir() else []:
            path.unlink(missing_ok=True)

    # ------------------------------------------------------------------ recentes (IDs e nomes, nunca dados)

    def recent(self) -> list[dict[str, Any]]:
        raw = _read_json(self._recent_file, [])
        return raw if isinstance(raw, list) else []

    def add_recent(self, entry: dict[str, Any]) -> None:
        keep = {
            k: entry.get(k)
            for k in ("tipo", "workspace", "item", "esquema", "tabela", "caminho")
            if entry.get(k)
        }
        keep["quando"] = datetime.now().isoformat(timespec="seconds")
        same = ("tipo", "workspace", "item", "esquema", "tabela", "caminho")

        def key(e: dict[str, Any]) -> str:
            return json.dumps([e.get(k) if k not in ("workspace", "item") else (e.get(k) or {}).get("id")
                               for k in same])  # fmt: skip

        with self._lock:
            rest = [e for e in self.recent() if key(e) != key(keep)]
            _write_json(self._recent_file, [keep, *rest][:MAX_RECENT])

    # ------------------------------------------------------------------ memória da sessão (para a busca)

    def saw_workspaces(self, workspaces: list[dict[str, str]]) -> None:
        with self._lock:
            for w in workspaces:
                self._seen.setdefault(w["id"], {"itens": {}})["nome"] = w["nome"]

    def saw_items(self, workspace: str, items: list[dict[str, str]]) -> None:
        with self._lock:
            known = self._seen.setdefault(workspace, {"itens": {}, "nome": workspace})["itens"]
            for i in items:
                known.setdefault(i["id"], {"tabelas": [], "arquivos": {}}).update(
                    nome=i["nome"], tipo=i["tipo"]
                )

    def _item(self, workspace: str, item: str) -> dict[str, Any]:
        ws = self._seen.setdefault(workspace, {"itens": {}, "nome": workspace})
        return ws["itens"].setdefault(item, {"tabelas": [], "arquivos": {}, "nome": item, "tipo": ""})

    def saw_tables(self, workspace: str, item: str, tables: list[dict[str, Any]]) -> None:
        with self._lock:
            self._item(workspace, item)["tabelas"] = [
                {"esquema": t["esquema"], "nome": t["nome"]} for t in tables
            ]

    def saw_files(self, workspace: str, item: str, folder: str, entries: list[dict[str, Any]]) -> None:
        with self._lock:
            self._item(workspace, item)["arquivos"][folder] = [
                {"caminho": e["caminho"], "nome": e["nome"], "pasta": e["pasta"]} for e in entries
            ]

    def name_of(self, workspace: str, item: str = "") -> tuple[str, str]:
        with self._lock:
            ws = self._seen.get(workspace) or {}
            it = (ws.get("itens") or {}).get(item) or {}
            return str(ws.get("nome") or workspace), str(it.get("nome") or item)

    def search(self, text: str, limit: int = 50) -> list[dict[str, Any]]:
        """Tabelas, arquivos e itens cujo nome tem o texto, nos workspaces já abertos, com o caminho (RF-6412)."""
        needle = text.strip().lower()
        if not needle:
            return []
        out: list[dict[str, Any]] = []
        with self._lock:
            seen = json.loads(json.dumps(self._seen))
        for ws_id, ws in seen.items():
            wref = {"id": ws_id, "nome": ws.get("nome", ws_id)}
            for item_id, it in (ws.get("itens") or {}).items():
                iref = {"id": item_id, "nome": it.get("nome", item_id), "tipo": it.get("tipo", "")}
                head = f"{wref['nome']} › {iref['nome']}"
                if needle in iref["nome"].lower():
                    out.append({"tipo": "item", "workspace": wref, "item": iref, "caminho_tela": head})
                for t in it.get("tabelas") or []:
                    if needle in t["nome"].lower():
                        out.append({"tipo": "tabela", "workspace": wref, "item": iref, "esquema": t["esquema"],
                                    "tabela": t["nome"], "caminho_tela": f"{head} › {t['esquema']}.{t['nome']}"})  # fmt: skip
                for entries in (it.get("arquivos") or {}).values():
                    for e in entries:
                        if needle in e["nome"].lower():
                            out.append({"tipo": "pasta" if e["pasta"] else "arquivo", "workspace": wref,
                                        "item": iref, "caminho": e["caminho"].removeprefix("Files/"),
                                        "caminho_tela": f"{head} › {e['caminho']}"})  # fmt: skip
        out.sort(key=lambda r: (not r["caminho_tela"].lower().endswith(needle), r["caminho_tela"].lower()))
        return out[:limit]
