"""Conta da Microsoft para o Fabric (spec 064, RF-6401..6403): login, cache cifrado, sair e aplicativo da organização."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import pytest

from prodata.connectors import fabric_auth
from prodata.connectors.fabric_auth import FabricAccount, FabricLoginError
from prodata.connectors.secrets import MemorySecretStore
from prodata.errors import InvalidInputError

TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOi.token-de-teste-que-nao-pode-vazar"
CLAIMS = {
    "name": "Ana Souza",
    "preferred_username": "ana@exemplo.com.br",
    "tid": "tenant-1",
    "oid": "conta-1",
}


class FakePublic:
    """O mínimo do ``msal.PublicClientApplication`` que a conta usa, com o cache de verdade do msal."""

    instances: ClassVar[list[FakePublic]] = []
    expired: ClassVar[bool] = False
    interactive_error: ClassVar[dict[str, str] | None] = None

    def __init__(self, client_id: str, authority: str, token_cache: Any) -> None:
        self.client_id, self.authority, self.cache = client_id, authority, token_cache
        self.scopes: list[list[str]] = []
        FakePublic.instances.append(self)

    def get_accounts(self) -> list[dict[str, str]]:
        return [{"username": a["username"]} for a in self.cache.find(self.cache.CredentialType.ACCOUNT)]

    def acquire_token_interactive(self, scopes: list[str], **_kw: Any) -> dict[str, Any]:
        self.scopes.append(scopes)
        if FakePublic.interactive_error:
            return FakePublic.interactive_error
        self.cache.add(_cache_event(scopes))
        return {"access_token": TOKEN, "id_token_claims": CLAIMS}

    def acquire_token_silent(self, scopes: list[str], account: Any) -> dict[str, Any] | None:
        self.scopes.append(scopes)
        if FakePublic.expired or account is None:
            return {
                "error": "invalid_grant",
                "error_description": "AADSTS700082: The refresh token has expired",
            }
        return {"access_token": TOKEN + scopes[0][-12:], "id_token_claims": CLAIMS}

    def remove_account(self, account: Any) -> None:
        for a in list(self.cache.find(self.cache.CredentialType.ACCOUNT)):
            self.cache.remove_account(a)


class FakeConfidential:
    def __init__(self, client_id: str, authority: str, client_credential: str, **_kw: Any) -> None:
        self.client_id, self.authority, self.secret = client_id, authority, client_credential

    def acquire_token_for_client(self, scopes: list[str]) -> dict[str, Any]:
        if self.secret != "segredo-certo":
            return {
                "error": "invalid_client",
                "error_description": "AADSTS7000215: Invalid client secret provided.",
            }
        return {"access_token": "token-do-aplicativo"}


def _cache_event(scopes: list[str]) -> dict[str, Any]:
    return {
        "client_id": fabric_auth.DEFAULT_CLIENT_ID,
        "scope": scopes,
        "token_endpoint": "https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token",
        "response": {
            "access_token": TOKEN,
            "refresh_token": "refresh-que-nao-pode-vazar",
            "expires_in": 3600,
            "token_type": "Bearer",
            "client_info": "eyJ1aWQiOiJjb250YS0xIiwidXRpZCI6InRlbmFudC0xIn0",
            "id_token_claims": CLAIMS,
        },
    }


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FabricAccount:
    FakePublic.instances, FakePublic.expired, FakePublic.interactive_error = [], False, None
    monkeypatch.setattr(fabric_auth, "_public_app", FakePublic)
    monkeypatch.setattr(fabric_auth, "_confidential_app", FakeConfidential)
    return FabricAccount(tmp_path / "fabric", MemorySecretStore())


def test_login_shows_the_account_and_the_domain(account: FabricAccount) -> None:
    assert account.account() is None
    shown = account.login()
    assert shown["nome"] == "Ana Souza" and shown["email"] == "ana@exemplo.com.br"
    assert shown["organizacao"] == "exemplo.com.br" and shown["forma"] == "pessoa"
    assert FakePublic.instances[-1].authority.endswith("/organizations")  # o tenant vem do login
    assert FakePublic.instances[-1].client_id == fabric_auth.DEFAULT_CLIENT_ID
    assert account.account() == shown


def test_cache_is_encrypted_with_the_key_in_the_vault(tmp_path: Path, account: FabricAccount) -> None:
    account.login()
    saved = (tmp_path / "fabric" / "acesso.bin").read_bytes()
    assert b"refresh-que-nao-pode-vazar" not in saved and TOKEN.encode() not in saved
    key = account.secrets.get(fabric_auth.KEY)
    assert key and key.encode() not in saved
    for f in (tmp_path / "fabric").rglob("*"):  # nenhum outro arquivo guarda o acesso
        if f.is_file() and f.name != "acesso.bin":
            text = f.read_text(encoding="utf-8")
            assert "refresh-que-nao-pode-vazar" not in text and TOKEN not in text
    # Outro começo do programa, mesma pasta e mesmo cofre: entra sem login.
    again = FabricAccount(tmp_path / "fabric", account.secrets)
    assert again.token("onelake").startswith(TOKEN)
    assert FakePublic.instances[-1].scopes[-1] == [fabric_auth.SCOPES["onelake"]]


def test_without_the_vault_key_the_cache_is_not_readable(tmp_path: Path, account: FabricAccount) -> None:
    account.login()
    other = FabricAccount(tmp_path / "fabric", MemorySecretStore())  # cofre de outro computador
    with pytest.raises(FabricLoginError):
        other.token("fabric")


def test_logout_removes_the_file_and_the_key(tmp_path: Path, account: FabricAccount) -> None:
    account.login()
    account.logout()
    assert not (tmp_path / "fabric" / "acesso.bin").exists()
    assert account.secrets.get(fabric_auth.KEY) is None
    assert account.account() is None
    with pytest.raises(FabricLoginError, match="Entre"):
        account.token("fabric")


def test_expired_access_asks_to_log_in_again_without_the_raw_text(account: FabricAccount) -> None:
    account.login()
    FakePublic.expired = True
    with pytest.raises(FabricLoginError) as info:
        account.token("sql")
    assert "venceu" in info.value.message and "AADSTS" not in info.value.message
    assert "AADSTS700082" in (info.value.details or "")  # o texto técnico fica nos detalhes


def test_blocked_default_app_points_to_the_own_app_id(account: FabricAccount) -> None:
    FakePublic.interactive_error = {
        "error": "invalid_client",
        "error_description": "AADSTS65002: Consent between first party application ... must be configured",
    }
    with pytest.raises(FabricLoginError) as info:
        account.login()
    assert "ID do próprio aplicativo" in info.value.message


def test_own_public_app_id_is_used(account: FabricAccount) -> None:
    account.save_settings({"forma": "pessoa", "client_id": "11111111-2222-3333-4444-555555555555"})
    account.login()
    assert FakePublic.instances[-1].client_id == "11111111-2222-3333-4444-555555555555"
    with pytest.raises(InvalidInputError):
        account.save_settings({"forma": "pessoa", "client_id": "não é um id"})


def test_organization_app_keeps_the_secret_in_the_vault(tmp_path: Path, account: FabricAccount) -> None:
    app = {
        "forma": "aplicativo",
        "app_id": "aaaaaaaa-0000-0000-0000-000000000001",
        "tenant_id": "exemplo.com.br",
    }
    account.save_settings({**app, "segredo": "segredo-errado"})
    with pytest.raises(FabricLoginError, match="aplicativo da organização"):
        account.token("fabric")
    account.save_settings({**app, "segredo": "segredo-certo"})
    assert account.token("fabric") == "token-do-aplicativo"
    settings = (tmp_path / "fabric" / "conta.json").read_text(encoding="utf-8")
    assert "segredo-certo" not in settings and account.secrets.get(fabric_auth.APP_SECRET) == "segredo-certo"
    shown = account.account()
    assert shown is not None and shown["forma"] == "aplicativo" and "segredo" not in json.dumps(shown)
    assert account.settings()["tem_segredo"] is True
    account.save_settings({"forma": "pessoa"})  # voltar para a pessoa apaga o segredo do cofre
    assert account.secrets.get(fabric_auth.APP_SECRET) is None


def test_last_use_and_the_75_day_warning(account: FabricAccount, monkeypatch: pytest.MonkeyPatch) -> None:
    account.login()
    shown = account.account()
    assert shown is not None and shown["vencendo"] is False
    later = datetime.now(UTC) + timedelta(days=76)
    monkeypatch.setattr(fabric_auth, "_now", lambda: later)
    shown = account.account()
    assert shown is not None and shown["vencendo"] is True and shown["dias_sem_uso"] == 76
    account.token("fabric")  # usar de novo renova a contagem
    shown = account.account()
    assert shown is not None and shown["vencendo"] is False


def test_fake_fabric_login_for_the_prints(account: FabricAccount, monkeypatch: pytest.MonkeyPatch) -> None:
    """Com o Fabric falso (fora do executável), Entrar usa a conta fixa dele e não abre o navegador."""
    monkeypatch.setattr(fabric_auth, "_test_base", lambda: "http://127.0.0.1:1")
    monkeypatch.setattr(
        fabric_auth.httpx,
        "get",
        lambda url, timeout: fabric_auth.httpx.Response(
            200, json={**CLAIMS, "token": "token-falso"}, request=fabric_auth.httpx.Request("GET", url)
        ),
    )
    shown = account.login()
    assert shown["email"] == "ana@exemplo.com.br" and not FakePublic.instances  # nenhum msal criado
    assert account.token("onelake") == "token-falso"
    account.logout()
    assert account.account() is None
