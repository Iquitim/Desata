# PyInstaller: aplicativo de desktop em pasta única (spec 008). Uso: uv run python packaging/build.py [--marca <id>]
# ruff: noqa
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

from prodata.brand import is_external, marca

HERE = SPECPATH  # noqa: F821 (injetado pelo PyInstaller)
BRAND = marca()  # escolhida pelo build.py em PRODATA_MARCA (spec 036)
# A marca do pacote fica gravada nele: o programa instalado tem uma marca só.
ACTIVE = Path(workpath) / "_ativa.txt"  # noqa: F821
ACTIVE.parent.mkdir(parents=True, exist_ok=True)
ACTIVE.write_text(BRAND.id, encoding="utf-8")


def _other_brand(dest: str) -> bool:
    parts = Path(dest).parts
    return "marcas" in parts and parts[parts.index("marcas") + 1:][:1] not in ((BRAND.id,), ())


def _external_brand() -> list[tuple[str, str]]:
    """Marca fora do repositório (PRODATA_MARCAS, spec 059): a pasta dela vai para dentro do programa, como as outras."""
    if not is_external(BRAND):
        return []
    return [
        (str(f), str(Path("prodata/marcas", BRAND.id, f.relative_to(BRAND.dir).parent)))
        for f in sorted(BRAND.dir.rglob("*"))
        if f.is_file() and f.name != "LEIA-ME.md" and not any(part.startswith(".") for part in f.relative_to(BRAND.dir).parts)
    ]


# A caixa Python (spec 065, RF-6507) oferece a biblioteca padrão inteira, e o PyInstaller só leva o que acha nos
# import do programa. Ficam de fora só a interface gráfica do Python, os testes dele e o instalador do pip.
_STDLIB_OUT = {"tkinter", "idlelib", "turtle", "turtledemo", "test", "lib2to3", "ensurepip", "pydoc_data", "this", "antigravity"}


def _stdlib() -> list[str]:
    names: list[str] = []
    for name in sorted(sys.stdlib_module_names - _STDLIB_OUT):
        try:
            names += collect_submodules(name, filter=lambda m: ".test" not in m and ".tests" not in m)
        except Exception:  # módulo de outro sistema (fcntl, termios…): não existe no Windows
            pass
    return names or sorted(sys.stdlib_module_names - _STDLIB_OUT)


hiddenimports = (
    collect_submodules("prodata")  # ferramentas são registradas por import
    + collect_submodules("uvicorn")  # loops/protocolos escolhidos em tempo de execução
    + collect_submodules("webview")
    + collect_submodules("sklearn.ensemble")
    + collect_submodules("sklearn.linear_model")
    + collect_submodules("sqlglot")  # dialetos escolhidos por nome (spec 033)
    + collect_submodules("skops")  # arquivo .modelo, sem pickle (spec 033)
    + _stdlib()  # biblioteca padrão para a caixa Python (spec 065)
    + collect_submodules("pandas")  # entradas e saídas em pandas na caixa Python (spec 065)
    + collect_submodules("pip")  # instalar bibliotecas extras, só rodas (spec 065)
    + collect_submodules("msal")  # login da Microsoft para o Fabric (spec 064)
    + collect_submodules("mssql_python") + ["mssql_py_core", "mssql_python_odbc"]  # SQL endpoint do Fabric (spec 064)
    + ["keyring.backends.Windows", "sklearn.utils._typedefs", "sklearn.neighbors._partition_nodes", "pyodbc"]
)

def _package_dir(name: str) -> Path:
    import importlib.util

    spec = importlib.util.find_spec(name)
    assert spec is not None and spec.origin, name
    return Path(spec.origin).parent


def _runtime_dists() -> list[str]:
    """As dependências do programa, sem as de desenvolvimento, pela árvore do ``prodata`` instalado."""
    import importlib.metadata as md
    import re

    seen: set[str] = set()
    names: list[str] = []
    todo = ["prodata"]
    while todo:
        name = todo.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        if key != "prodata":
            names.append(dist.metadata["Name"])
        todo += [re.split(r"[ ;<>=!~\[(]", r, maxsplit=1)[0] for r in dist.requires or [] if "extra ==" not in r]
    return sorted(names)


datas = (
    [d for d in collect_data_files("prodata") if not _other_brand(d[1]) and not d[0].endswith("LEIA-ME.md")]  # interface web e só a marca escolhida
    + [(str(ACTIVE), "prodata/marcas")]
    + _external_brand()
    + collect_data_files("webview")
    + collect_data_files("sklearn")
    + collect_data_files("pypdfium2_raw") + collect_data_files("pypdfium2")  # versão do PDFium (spec 037)
    + collect_data_files("pip")  # certificados do pip para baixar do índice (spec 065)
    + collect_data_files("pandas")
    + collect_data_files("mssql_python_odbc")  # licença do driver ODBC 18 que vai junto (spec 064)
    # Bibliotecas que leem a própria versão ou usam entry points (keyring acha o cofre do Windows assim).
    + [m for pkg in ("connectorx", "keyring", "polars", "duckdb", "fastexcel", "pywebview", "fastapi",
                     "uvicorn", "pydantic", "scikit-learn", "pyarrow", "xlsxwriter", "pypdfium2", "pandas", "pip", "numpy")
       for m in copy_metadata(pkg)]
    # As outras dependências do programa: a caixa Python sabe o que já vem no pacote e o pip não troca (spec 065).
    + [m for pkg in _runtime_dists() for m in copy_metadata(pkg)]
)

a = Analysis(  # noqa: F821
    # Dois pontos de entrada no mesmo pacote: a janela e a linha de comando (spec 033).
    [f"{HERE}/launcher.py", f"{HERE}/launcher_cli.py"],
    pathex=[],
    binaries=collect_dynamic_libs("pypdfium2_raw")  # pdfium.dll: leitor de PDF (spec 037)
    # Driver ODBC 18 do mssql-python, na mesma pasta relativa: o driver é achado por mssql_python_odbc/libs (spec 064)
    + collect_dynamic_libs("mssql_python_odbc") + collect_dynamic_libs("mssql_python")
    # ddbc_bindings.*.pyd é carregado pelo caminho, da pasta do próprio mssql_python (não por import)
    + [(str(f), "mssql_python") for f in _package_dir("mssql_python").glob("ddbc_bindings*.pyd")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "IPython", "pytest", "mypy", "ruff", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
# Tela de abertura (spec 018): aparece logo no clique, antes de carregar o motor de dados.
# O desktop.py atualiza o texto de andamento e fecha a tela quando a janela principal aparece.
splash = Splash(  # noqa: F821
    f"{HERE}/splash.png",
    binaries=a.binaries,
    datas=a.datas,
    text_pos=(203, 262),
    text_size=10,
    text_color=str(BRAND.light().barra_suave).upper(),
    text_default="Abrindo…",
    always_on_top=False,
)
window_scripts = [s for s in a.scripts if s[0] != "launcher_cli"]
cli_scripts = [s for s in a.scripts if s[0] != "launcher"]
exe = EXE(  # noqa: F821
    pyz,
    splash,
    window_scripts,
    [],
    exclude_binaries=True,
    name=BRAND.nome_curto,
    console=False,  # sem janela de terminal
    icon=f"{HERE}/prodata.ico",
    version=f"{HERE}/version_info.txt",
)
# Linha de comando (spec 033): mesmo pacote, com console e sem tela de abertura. Serve ao Agendador do Windows.
cli_exe = EXE(  # noqa: F821
    pyz,
    cli_scripts,
    [],
    exclude_binaries=True,
    name="prodata-cli",
    console=True,
    icon=f"{HERE}/prodata.ico",
    version=f"{HERE}/version_info.txt",
)
# Execução agendada (spec 044, RF-4436): o mesmo da linha de comando, sem console nem tela de abertura.
task_exe = EXE(  # noqa: F821
    pyz,
    cli_scripts,
    [],
    exclude_binaries=True,
    name="prodata-tarefa",
    console=False,
    icon=f"{HERE}/prodata.ico",
    version=f"{HERE}/version_info.txt",
)
coll = COLLECT(  # noqa: F821
    exe, cli_exe, task_exe, a.binaries, a.datas, splash.binaries, name=BRAND.nome_curto
)
