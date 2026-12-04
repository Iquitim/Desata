"""Publicação temporária de uma marca que fica fora do repositório público (spec 059, RF-5931..5933).

    uv run python packaging/marca_privada.py anexar --marca <id> [--tag vX.Y.Z] [--marcas <pasta>] [--sim]
    uv run python packaging/marca_privada.py retirar --marca <id> [--tag vX.Y.Z] [--marcas <pasta>] [--sim]
    uv run python packaging/marca_privada.py listar

``anexar`` envia à release o instalador, o portátil e o guia da marca, já gerados (``dist/`` e ``docs/guia/``), sem
mudar as notas. ``retirar`` apaga da release (ou de todas, sem ``--tag``) os anexos que começam pelo nome curto da
marca. ``listar`` mostra os anexos que não são de uma marca do pacote público. Usa o ``gh`` já autenticado; nenhuma
credencial passa por aqui. ``--sim`` só mostra o que faria.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prodata.brand import EXTRA_ENV, MARCAS_DIR, Brand, BrandError, is_external, load  # noqa: E402

DIST = ROOT / "dist"
GUIDES = ROOT / "docs" / "guia"
SHARED = ("contexto-ia.md",)  # anexo comum a todas as marcas


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def gh(*args: str) -> str:
    exe = shutil.which("gh")
    if exe is None:
        raise SystemExit("Precisa do GitHub CLI (gh) instalado e autenticado.")
    run = subprocess.run(  # noqa: S603 (argumentos fixos deste script; sem shell)
        [exe, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if run.returncode != 0:
        raise SystemExit(f"gh {' '.join(args[:3])}…: {run.stderr.strip() or run.stdout.strip()}")
    return run.stdout


def releases() -> list[str]:
    data = json.loads(gh("release", "list", "--limit", "200", "--json", "tagName"))
    return [r["tagName"] for r in data]


def assets(tag: str) -> list[str]:
    return [a["name"] for a in json.loads(gh("release", "view", tag, "--json", "assets"))["assets"]]


def package_prefixes() -> set[str]:
    """Nomes curtos das marcas do pacote público (as que ficam em src/prodata/marcas/)."""
    out = set()
    for folder in MARCAS_DIR.iterdir():
        if (folder / "marca.toml").is_file():
            try:
                out.add(load(folder.name).nome_curto)
            except BrandError:
                continue
    return out


def private_brand(brand_id: str) -> Brand:
    try:
        brand = load(brand_id)
    except BrandError as exc:
        raise SystemExit(str(exc)) from exc
    if not is_external(brand):
        raise SystemExit(
            f"A marca '{brand_id}' é do pacote público: os arquivos dela já vão em toda release."
        )
    return brand


def files_of(brand: Brand, ver: str) -> list[Path]:
    return [
        DIST / f"{brand.nome_curto}-{ver}-setup.exe",
        DIST / f"{brand.nome_curto}-{ver}-portable.zip",
        GUIDES / f"{brand.nome_curto}-Guia-do-Produto.pdf",
    ]


def attach(brand: Brand, tag: str, dry: bool) -> None:
    ver = version()
    if tag != f"v{ver}":
        raise SystemExit(
            f"A tag {tag} não é a da versão do código ({ver}): gere os arquivos da versão certa."
        )
    if tag not in releases():
        raise SystemExit(f"A release {tag} não existe no GitHub.")
    files = files_of(brand, ver)
    missing = [f.name for f in files if not f.is_file()]
    if missing:
        raise SystemExit("Faltam arquivos (rode o build e o gerar_pdf da marca): " + ", ".join(missing))
    print(f"Anexar à release {tag}:")
    for f in files:
        print(f"  {f.name}  ({f.stat().st_size / 2**20:.0f} MB)")
    if dry:
        print("(--sim: nada enviado)")
        return
    gh("release", "upload", tag, *map(str, files), "--clobber")
    print("Anexados. Para tirar: marca_privada.py retirar --marca", brand.id, "--tag", tag)


def detach(brand: Brand, tag: str | None, dry: bool) -> None:
    prefix = f"{brand.nome_curto}-"
    plan = {t: [a for a in assets(t) if a.startswith(prefix)] for t in ([tag] if tag else releases())}
    plan = {t: names for t, names in plan.items() if names}
    if not plan:
        print(f"Nenhum anexo da marca {brand.id} {'em ' + tag if tag else 'nas releases'}.")
        return
    for t, names in plan.items():
        print(f"Tirar de {t}: {', '.join(names)}")
    if dry:
        print("(--sim: nada apagado)")
        return
    for t, names in plan.items():
        for name in names:
            gh("release", "delete-asset", t, name, "-y")
    print(f"Tirados {sum(map(len, plan.values()))} anexos de {len(plan)} releases.")


def listing() -> None:
    public = package_prefixes()
    found = False
    for t in releases():
        others = [a for a in assets(t) if a not in SHARED and not any(a.startswith(f"{p}-") for p in public)]
        if others:
            found = True
            print(f"{t}: {', '.join(others)}")
    if not found:
        print("Nenhuma release tem anexos de marcas fora do pacote público.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("anexar", "retirar"):
        p = sub.add_parser(name)
        p.add_argument("--marca", required=True, help="id da marca (pasta em --marcas ou em PRODATA_MARCAS)")
        p.add_argument("--tag", default=None, help="release (anexar: padrão v<versão do código>)")
        p.add_argument(
            "--marcas", type=Path, default=None, help=f"pasta das marcas fora do repositório ({EXTRA_ENV})"
        )
        p.add_argument("--sim", action="store_true", help="só mostra o que faria")
    sub.add_parser("listar")
    args = parser.parse_args(argv)
    if getattr(args, "marcas", None) is not None:
        if not args.marcas.is_dir():
            raise SystemExit(f"--marcas: a pasta {args.marcas} não existe.")
        os.environ[EXTRA_ENV] = str(args.marcas.resolve())
    if args.cmd == "listar":
        listing()
    elif args.cmd == "anexar":
        attach(private_brand(args.marca), args.tag or f"v{version()}", args.sim)
    else:
        detach(private_brand(args.marca), args.tag, args.sim)


if __name__ == "__main__":
    main()
