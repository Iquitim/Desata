"""Repositório de conexões: metadados em JSON, senha no ``SecretStore``."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from prodata.connectors.models import Connection, ConnectionInfo
from prodata.connectors.secrets import SecretStore
from prodata.errors import NotFoundError


def secret_key(connection_id: str) -> str:
    return f"connection:{connection_id}"


class ConnectionStore:
    def __init__(self, path: Path, secrets: SecretStore) -> None:
        self.path = path
        self.secrets = secrets
        self._lock = threading.RLock()
        # Spec 070, RF-7031: as conexões que ganharam o tempo máximo ao atualizar, até a pessoa ver o aviso.
        self.notice_path = path.with_name("limites_aviso.json")

    def _read(self) -> dict[str, Connection]:
        if not self.path.is_file():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        items = {item["id"]: Connection.model_validate(item) for item in raw}
        if older := [item["name"] for item in raw if "timeout_seconds" not in item]:
            self._upgrade(items, older)
        return items

    def _upgrade(self, items: dict[str, Connection], names: list[str]) -> None:
        """Grava as conexões antigas já com o tempo máximo e guarda os nomes para o aviso único (RF-7031)."""
        with self._lock:
            self._write(items)
            pending = sorted({*self.limits_notice(), *names}, key=str.lower)
            self.notice_path.write_text(json.dumps(pending, ensure_ascii=False), encoding="utf-8")

    def limits_notice(self) -> list[str]:
        """As conexões que ganharam o tempo máximo na atualização e cujo aviso ainda não foi visto."""
        try:
            return [str(n) for n in json.loads(self.notice_path.read_text(encoding="utf-8"))]
        except OSError, ValueError:
            return []

    def ack_limits_notice(self) -> None:
        self.notice_path.unlink(missing_ok=True)

    def _write(self, items: dict[str, Connection]) -> None:
        tmp = self.path.with_suffix(".tmp")
        data = [c.model_dump(mode="json") for c in sorted(items.values(), key=lambda c: c.name.lower())]
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def _info(self, conn: Connection) -> ConnectionInfo:
        return ConnectionInfo(
            **conn.model_dump(), has_password=self.secrets.get(secret_key(conn.id)) is not None
        )

    def list(self) -> list[ConnectionInfo]:
        return [self._info(c) for c in self._read().values()]

    def get(self, connection_id: str) -> Connection:
        conn = self._read().get(connection_id)
        if conn is None:
            raise NotFoundError(f"Conexão não encontrada: {connection_id}")
        return conn

    def password(self, connection_id: str) -> str:
        return self.secrets.get(secret_key(connection_id)) or ""

    def save(self, conn: Connection, password: str | None = None) -> ConnectionInfo:
        """Salva os metadados. ``password=None`` mantém a senha atual; ``""`` remove."""
        with self._lock:
            items = self._read()
            items[conn.id] = conn
            self._write(items)
        if password is not None:
            if password:
                self.secrets.set(secret_key(conn.id), password)
            else:
                self.secrets.delete(secret_key(conn.id))
        return self._info(conn)

    def delete(self, connection_id: str) -> None:
        with self._lock:
            items = self._read()
            if connection_id not in items:
                raise NotFoundError(f"Conexão não encontrada: {connection_id}")
            del items[connection_id]
            self._write(items)
        self.secrets.delete(secret_key(connection_id))
