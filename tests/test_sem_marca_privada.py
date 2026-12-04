"""Spec 059 (RF-5924): o repositório público não identifica a marca privada.

Nenhum arquivo versionado cita o nome da organização da marca privada, o site, o identificador do instalador ou as
cores próprias dela. Os termos ficam em base64 para este teste não ser, ele mesmo, uma menção. O verbo, numa frase como
"a trava protege o arquivo", não conta: só o nome próprio e o id da marca em contexto de código ou de caminho.
"""

from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _b64(text: str) -> str:
    return base64.b64decode(text).decode()


NAME = _b64("UHJvdGVnZQ==")  # o nome próprio
BRAND_ID = _b64("cHJvdGVnZQ==")  # o id da marca
LITERALS = tuple(
    _b64(t).lower()
    for t in (
        "cHJvdGVnZS5jb20uYnI=",  # site
        "NkMxQzdFMEItNEY5Qi00QjJBLTlDMUUtN0UzQjlEMkE1RjEw",  # identificador do instalador
        "IzA0MzE1NA==",  # cor da barra
        "Izk1NzkzYw==",  # cor da organização
    )
)
# O nome próprio no meio da frase ("Grupo X", "da X") é menção; no começo da frase seguido de minúscula é o verbo.
_NAME = re.compile(rf"(?<![A-Za-z]){NAME}(?![A-Za-z])")
_STARTS = '.!?:;|>("*-#'
_LOWER_WORD = re.compile(r" [a-záéíóúâêôãõç]")
# O id em contexto de código ou caminho: `x`, "x", 'x', /x/, --marca x, marcas/x, x_algo.
_ID = re.compile(rf"([/`'\"=_\\-]{BRAND_ID}(?![a-z])|(?<![a-z]){BRAND_ID}[/`'\"_\\-]|--marca {BRAND_ID}\b)")
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".woff2", ".zip", ".exe", ".arrow", ".parquet",
                 ".xlsx", ".xls", ".modelo", ".db", ".duckdb"}  # fmt: skip


def _tracked() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True, timeout=60
        ).stdout
    except OSError, subprocess.SubprocessError:
        pytest.skip("sem git: o teste confere os arquivos versionados")
    return [ROOT / name for name in out.decode("utf-8").split("\0") if name]


def mentions(text: str) -> list[str]:
    found: list[str] = []
    lower = text.lower()
    found += [f"literal {t[:3]}…" for t in LITERALS if t in lower]
    for line in text.splitlines():
        for m in _NAME.finditer(line):
            before, after = line[: m.start()].rstrip(), line[m.end() :]
            sentence_start = before == "" or before[-1] in _STARTS
            if not (sentence_start and _LOWER_WORD.match(after)):
                found.append(f"nome: {line.strip()[:80]}")
                break
        if _ID.search(line):
            found.append(f"id: {line.strip()[:80]}")
    return found


def test_verb_and_mentions_are_told_apart() -> None:
    """Prova do detector: o verbo passa; o nome próprio, o id em código e os literais não."""
    for ok in (
        f"{NAME} o arquivo contra gravação parcial.",
        f"- {NAME} as caixas em disco deste fluxo.",
        f"A trava {BRAND_ID} o índice.",
        f'"""{NAME} as caixas em disco enquanto ele executa."""',
    ):
        assert mentions(ok) == [], ok
    for bad in (
        f"identidade visual Grupo {NAME}",
        f"a marca da {NAME} fica fora",
        f"uv run python packaging/build.py --marca {BRAND_ID}",
        f'brand.load("{BRAND_ID}")',
        f"src/prodata/marcas/{BRAND_ID}/marca.toml",
        f"site = '{_b64('cHJvdGVnZS5jb20uYnI=')}'",
    ):
        assert mentions(bad), bad


def test_tracked_guides_are_only_of_package_brands() -> None:
    """O guia em PDF de uma marca fora do pacote nunca fica versionado: só vai para a release quando anexado."""
    from prodata.brand import MARCAS_DIR, load

    public = {load(p.name).nome_curto for p in MARCAS_DIR.iterdir() if (p / "marca.toml").is_file()}
    guides = [p for p in _tracked() if p.name.endswith("-Guia-do-Produto.pdf")]
    strays = [p.name for p in guides if p.name.removesuffix("-Guia-do-Produto.pdf") not in public]
    assert guides and not strays, strays


def test_public_repository_does_not_identify_the_private_brand() -> None:
    found: list[str] = []
    for path in _tracked():
        found += [f"caminho {m}" for m in mentions(path.relative_to(ROOT).as_posix())]
        if path.suffix.lower() in SKIP_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        found += [f"{path.relative_to(ROOT).as_posix()}: {m}" for m in mentions(text)]
    assert not found, "\n".join(found[:80])
