"""Janela do desktop (spec 057): abrir um fluxo pedido pelo Windows e a associação da versão portátil."""

from __future__ import annotations

import hmac
import sys
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from prodata.brand import marca
from prodata.desktop_open import HEADER
from prodata.errors import InvalidInputError, NotFoundError
from prodata.services.workflows import is_flow_file

router = APIRouter(prefix="/api/desktop", tags=["desktop"])


class OpenRequest(BaseModel):
    path: str = Field(min_length=3, max_length=1024)


@router.post("/abrir")
def open_from_windows(
    req: OpenRequest, request: Request, token: Annotated[str | None, Header(alias=HEADER)] = None
) -> dict[str, bool]:
    """Outro processo (dois cliques no arquivo) pede para esta janela abrir o fluxo numa aba (RF-5713, RF-5714)."""
    expected: str | None = getattr(request.app.state, "window_secret", None)
    if not expected or not token or not hmac.compare_digest(token, expected):
        raise NotFoundError("Não há janela para abrir o arquivo.")  # sem dizer se existe: nada a descobrir
    path = Path(req.path)
    if not path.is_absolute() or not path.is_file() or not is_flow_file(path.name):
        raise InvalidInputError(f"Não é um arquivo de fluxo que exista: {path.name}")
    request.app.state.open_path(str(path.resolve()))
    return {"ok": True}


@router.get("/associacao")
def association(request: Request) -> dict[str, Any]:
    """Portátil (RF-5717..5720): se é portátil, se o arquivo da marca abre com esta cópia e se avisa agora."""
    from prodata import desktop_assoc as assoc

    state = request.app.state
    portable = assoc.is_frozen() and assoc.is_portable()
    here = portable and assoc.registered_here(marca(), Path(sys.executable))
    notice = bool(getattr(state, "association_notice", False))
    state.association_notice = False  # o aviso de primeira vez aparece uma vez
    return {"portable": portable, "registered_here": here, "notice": notice, "ext": marca().flow_ext}


@router.delete("/associacao")
def undo_association() -> dict[str, bool]:
    """Desfazer a associação (RF-5720): só na portátil, só o que é da marca."""
    from prodata import desktop_assoc as assoc

    if not (assoc.is_frozen() and assoc.is_portable()):
        raise InvalidInputError("Só a versão portátil desfaz a associação; a instalada sai na desinstalação.")
    assoc.unregister(marca())
    return {"ok": True}
