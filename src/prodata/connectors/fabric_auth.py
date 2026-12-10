"""Conta da Microsoft para o Microsoft Fabric (spec 064, RF-6401..6403; constituição IV).

Duas formas de entrar:

- **pessoa:** login no navegador com a conta corporativa (``msal.PublicClientApplication``). O tenant vem do próprio
  login. O acesso guardado (o cache de tokens do msal, maior que o limite do cofre do Windows) fica cifrado em
  ``acesso.bin``, com a chave no cofre; **Sair da conta** apaga os dois;
- **aplicativo da organização** (agendamentos): ID do aplicativo, ID do tenant e segredo, com o segredo no cofre.

O que fica em ``conta.json`` não é segredo: a forma, os IDs de aplicativo, o nome e o e-mail mostrados e as datas de
entrada e do último uso. Nenhum token sai deste módulo a não ser pelo ``token()``, que só os clientes do Fabric chamam.
"""

from __future__ import annotations

import contextlib
import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import msal
from cryptography.fernet import Fernet, InvalidToken

from prodata.connectors.fabric import _test_base
from prodata.connectors.secrets import SecretStore
from prodata.errors import InvalidInputError, ProdataError

# O aplicativo público que as bibliotecas da Microsoft usam quando nada é configurado (o da Azure CLI).
DEFAULT_CLIENT_ID = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"
AUTHORITY = "https://login.microsoftonline.com/organizations"
SCOPES = {
    "fabric": "https://api.fabric.microsoft.com/.default",
    "onelake": "https://storage.azure.com/.default",
    "sql": "https://database.windows.net/.default",
}
KEY = "fabric:chave"  # chave do cache cifrado
APP_SECRET = "fabric:app"  # noqa: S105 - nome da entrada no cofre; segredo do aplicativo da organização
WARN_DAYS = 75  # o acesso de pessoa cai por volta dos 90 dias sem uso (RF-6403)
LOGIN_TIMEOUT_S = 300
_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_TENANT = re.compile(r"^(?:[0-9a-fA-F-]{36}|[A-Za-z0-9.-]{3,253})$")
# Códigos do Entra ID que querem dizer "este aplicativo não pode entrar aqui": a organização bloqueia o padrão.
_BLOCKED_APP = ("AADSTS65001", "AADSTS65002", "AADSTS700016", "AADSTS50105", "AADSTS53003", "AADSTS500011")

# Trocados nos testes por falsos (o msal real abriria o navegador).
_public_app: Any = msal.PublicClientApplication
_confidential_app: Any = msal.ConfidentialClientApplication


def _now() -> datetime:
    return datetime.now(UTC)


class FabricLoginError(ProdataError):
    """Sem acesso, acesso vencido ou login recusado. A mensagem diz o que fazer; o texto técnico vai nos detalhes."""

    code = "fabric_login"

    def __init__(self, message: str, details: str = "") -> None:
        super().__init__(message)
        self.details = details

    def extra_dict(self) -> dict[str, Any]:
        return {"fabric_login": True, "detalhes": self.details} if self.details else {"fabric_login": True}


def _why(result: dict[str, Any] | None) -> str:
    if not result:
        return ""
    return f"{result.get('error', '')}: {result.get('error_description', '')}".strip(": ")


class FabricAccount:
    def __init__(self, folder: Path, secrets: SecretStore) -> None:
        self.folder = folder
        self.secrets = secrets
        self._lock = threading.Lock()
        self._app: Any = None
        self._cache: msal.SerializableTokenCache | None = None

    # ------------------------------------------------------------------ o que não é segredo

    @property
    def _settings_path(self) -> Path:
        return self.folder / "conta.json"

    @property
    def _cache_path(self) -> Path:
        return self.folder / "acesso.bin"

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self._settings_path.read_text(encoding="utf-8"))
        except FileNotFoundError, ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self._settings_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._settings_path)

    def settings(self) -> dict[str, Any]:
        data = self._read()
        return {
            "forma": data.get("forma", "pessoa"),
            "client_id": data.get("client_id", ""),
            "app_id": data.get("app_id", ""),
            "tenant_id": data.get("tenant_id", ""),
            "tem_segredo": bool(self.secrets.get(APP_SECRET)),
            "client_id_padrao": DEFAULT_CLIENT_ID,
        }

    def save_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        """A forma de entrar e os IDs. O segredo do aplicativo vai para o cofre; vazio mantém o que já estava."""
        forma = body.get("forma", "pessoa")
        if forma not in ("pessoa", "aplicativo"):
            raise InvalidInputError(
                "Escolha entrar com a conta da pessoa ou com o aplicativo da organização."
            )
        client_id = str(body.get("client_id") or "").strip()
        if client_id and not _GUID.match(client_id):
            raise InvalidInputError("O ID do aplicativo tem o formato 00000000-0000-0000-0000-000000000000.")
        data = self._read()
        changed = forma != data.get("forma", "pessoa") or client_id != data.get("client_id", "")
        data.update(forma=forma, client_id=client_id)
        if forma == "aplicativo":
            app_id = str(body.get("app_id") or "").strip()
            tenant = str(body.get("tenant_id") or "").strip()
            if not _GUID.match(app_id):
                raise InvalidInputError("Informe o ID do aplicativo (00000000-0000-0000-0000-000000000000).")
            if not _TENANT.match(tenant):
                raise InvalidInputError(
                    "Informe o ID do tenant ou o domínio da organização (exemplo.com.br)."
                )
            changed = changed or app_id != data.get("app_id") or tenant != data.get("tenant_id")
            data.update(app_id=app_id, tenant_id=tenant)
            if secret := str(body.get("segredo") or ""):
                self.secrets.set(APP_SECRET, secret)
                changed = True
            elif not self.secrets.get(APP_SECRET):
                raise InvalidInputError(
                    "Informe o segredo do aplicativo. Ele fica no cofre deste computador."
                )
        else:
            data.pop("app_id", None)
            data.pop("tenant_id", None)
            self.secrets.delete(APP_SECRET)
        if changed:
            self._forget(data)
        self._write(data)
        return self.settings()

    def account(self) -> dict[str, Any] | None:
        """Quem está conectado, sem token: nome, e-mail, organização (o domínio), forma e o último uso."""
        data = self._read()
        if data.get("forma") == "aplicativo":
            if not (data.get("app_id") and self.secrets.get(APP_SECRET)):
                return None
            return {
                "forma": "aplicativo",
                "nome": "Aplicativo da organização",
                "email": "",
                "organizacao": data.get("tenant_id", ""),
                "entrou_em": data.get("entrou_em"),
                "ultimo_uso": data.get("ultimo_uso"),
                "dias_sem_uso": 0,
                "vencendo": False,
            }
        if not data.get("email") or not self._cache_path.exists():
            return None
        last = data.get("ultimo_uso") or data.get("entrou_em")
        days = (_now() - datetime.fromisoformat(last)).days if last else 0
        return {
            "forma": "pessoa",
            "nome": data.get("nome", ""),
            "email": data["email"],
            "organizacao": data["email"].split("@")[-1],
            "entrou_em": data.get("entrou_em"),
            "ultimo_uso": data.get("ultimo_uso"),
            "dias_sem_uso": days,
            "vencendo": days >= WARN_DAYS,
        }

    # ------------------------------------------------------------------ o cache cifrado

    def _fernet(self, create: bool) -> Fernet | None:
        key = self.secrets.get(KEY)
        if not key and create:
            key = Fernet.generate_key().decode("ascii")
            self.secrets.set(KEY, key)
        return Fernet(key.encode("ascii")) if key else None

    def _load_cache(self) -> msal.SerializableTokenCache:
        cache = msal.SerializableTokenCache()
        fernet = self._fernet(create=False)
        if fernet is not None and self._cache_path.exists():
            # Outra chave (outro computador) ou arquivo estragado: fica sem acesso e pede para entrar de novo.
            with contextlib.suppress(InvalidToken, ValueError):
                cache.deserialize(fernet.decrypt(self._cache_path.read_bytes()).decode("utf-8"))
        return cache

    def _save_cache(self) -> None:
        cache = self._cache
        if cache is None or not cache.has_state_changed:
            return
        fernet = self._fernet(create=True)
        assert fernet is not None
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self._cache_path.with_suffix(".tmp")
        tmp.write_bytes(fernet.encrypt(cache.serialize().encode("utf-8")))
        tmp.replace(self._cache_path)
        cache.has_state_changed = False

    def _forget(self, data: dict[str, Any]) -> None:
        self._cache_path.unlink(missing_ok=True)
        self.secrets.delete(KEY)
        self._app = self._cache = None
        for key in ("nome", "email", "entrou_em", "ultimo_uso"):
            data.pop(key, None)

    def _public(self) -> Any:
        if self._app is None:
            client_id = self._read().get("client_id") or DEFAULT_CLIENT_ID
            self._cache = self._load_cache()
            self._app = _public_app(client_id, authority=AUTHORITY, token_cache=self._cache)
        return self._app

    # ------------------------------------------------------------------ entrar, sair e pedir o token

    def login(self) -> dict[str, Any]:
        """Abre o login da Microsoft no navegador (RF-6401) e espera a pessoa voltar. Devolve a conta mostrada."""
        with self._lock:
            data = self._read()
            if data.get("forma") == "aplicativo":
                raise InvalidInputError("A conta está configurada para o aplicativo da organização.")
            self._forget(data)
            if _test_base():  # Fabric falso (prints): a conta fixa dele, sem navegador
                result = {"access_token": "teste", "id_token_claims": self._test_account()}
                self._fernet(create=True)
                self._cache_path.parent.mkdir(parents=True, exist_ok=True)
                self._cache_path.write_bytes(b"teste")
                return self._logged(data, result)
            app = self._public()
            result = app.acquire_token_interactive(
                [SCOPES["fabric"]], prompt="select_account", timeout=LOGIN_TIMEOUT_S
            )
            if not result or "access_token" not in result:
                raise self._refused(result)
            self._save_cache()
            return self._logged(data, result)

    def _logged(self, data: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        claims = result.get("id_token_claims") or {}
        email = str(claims.get("preferred_username") or claims.get("upn") or claims.get("email") or "")
        now = _now().isoformat()
        data.update(nome=str(claims.get("name") or email), email=email, entrou_em=now, ultimo_uso=now)
        self._write(data)
        shown = self.account()
        assert shown is not None
        return shown

    @staticmethod
    def _test_account() -> dict[str, Any]:
        res = httpx.get(f"{_test_base()}/teste/conta", timeout=10)
        res.raise_for_status()
        return dict(res.json())

    def logout(self) -> None:
        """Sair da conta (RF-6402): apaga o acesso guardado e a chave dele no cofre."""
        with self._lock:
            data = self._read()
            self._forget(data)
            self._write(data)

    def token(self, resource: str) -> str:
        """Um token para ``fabric``, ``onelake`` ou ``sql``. Sem acesso ou acesso vencido: ``FabricLoginError``."""
        scope = SCOPES[resource]
        with self._lock:
            data = self._read()
            if data.get("forma") == "aplicativo":
                return self._app_token(data, scope)
            if not data.get("email") or not self._cache_path.exists():
                raise FabricLoginError("Entre com a conta da Microsoft na vista Dados › Microsoft Fabric.")
            if _test_base():
                self._touch(data)
                return str(self._test_account()["token"])
            app = self._public()
            accounts = app.get_accounts()
            result = app.acquire_token_silent([scope], account=accounts[0] if accounts else None)
            if not result or "access_token" not in result:
                raise FabricLoginError(
                    "O acesso ao Fabric venceu. Entre de novo na vista Dados › Microsoft Fabric.",
                    _why(result),
                )
            self._save_cache()
            self._touch(data)
            return str(result["access_token"])

    def _app_token(self, data: dict[str, Any], scope: str) -> str:
        secret = self.secrets.get(APP_SECRET)
        if not (data.get("app_id") and secret):
            raise FabricLoginError("Configure o aplicativo da organização na janela Microsoft Fabric….")
        app = _confidential_app(
            data["app_id"],
            authority=f"https://login.microsoftonline.com/{data['tenant_id']}",
            client_credential=secret,
        )
        result = app.acquire_token_for_client(scopes=[scope])
        if not result or "access_token" not in result:
            raise FabricLoginError(
                "O aplicativo da organização foi recusado: confira o ID do aplicativo, o tenant e o segredo na "
                "janela Microsoft Fabric….",
                _why(result),
            )
        self._touch(data)
        return str(result["access_token"])

    def _touch(self, data: dict[str, Any]) -> None:
        """Guarda o último uso no máximo uma vez por hora (o aviso dos 75 dias, RF-6403)."""
        last = data.get("ultimo_uso")
        now = _now()
        if not last or (now - datetime.fromisoformat(last)).total_seconds() > 3600:
            data["ultimo_uso"] = now.isoformat()
            if data.get("forma") == "aplicativo" and not data.get("entrou_em"):
                data["entrou_em"] = data["ultimo_uso"]
            self._write(data)

    @staticmethod
    def _refused(result: dict[str, Any] | None) -> FabricLoginError:
        why = _why(result)
        if any(code in why for code in _BLOCKED_APP):
            return FabricLoginError(
                "A sua organização não permite o login por este aplicativo. Peça a quem administra o ID do próprio "
                "aplicativo da organização e informe-o na janela Microsoft Fabric….",
                why,
            )
        if result and result.get("error") in ("access_denied", "authorization_pending", "timeout"):
            return FabricLoginError("O login não foi concluído. Tente de novo.", why)
        return FabricLoginError("Não deu para entrar com a conta da Microsoft. Tente de novo.", why)
