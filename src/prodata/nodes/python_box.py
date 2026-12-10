"""Caixa Python (spec 065, RF-6501, RF-6502, RF-6509, RF-6524): código da pessoa que devolve até 5 tabelas.

O código nunca roda no processo do programa: sempre num processo novo (``engine/python_run``), e só depois de
aprovado neste computador (``services/python_approvals``, conferido pelo runner). Aqui ficam a declaração da caixa,
o pedido montado a partir do contexto e o que sobe para a tela (notas, mensagens, o esquema de cada saída).
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any, Literal

import polars as pl
from pydantic import BaseModel, Field, field_validator

from prodata.engine import limits, python_run, python_text
from prodata.errors import InvalidInputError
from prodata.forms import ui
from prodata.nodes.base import NodeContext, NodeOutput, Port, ToolConfig, group_ports, in_group, tool
from prodata.services import python_libs

MAX_INPUTS = MAX_OUTPUTS = 5
TOOL_TYPE = "code.python"
CONSTANT_REF = re.compile(r"""constantes\s*\[\s*(['"])([A-Za-z_][A-Za-z0-9_]{0,63})\1\s*\]""")
STARTER = """# entrada[1] é a tabela que chega na entrada #1 (polars). Devolva com saida[1] = tabela.
tabela = entrada[1]
saida[1] = tabela
"""


class Library(BaseModel):
    nome: str = Field("", max_length=200)
    versao: str = ""


class PythonConfig(ToolConfig):
    codigo: str = Field(STARTER, title="Código", json_schema_extra=ui(widget="python_box"))
    saidas: int = Field(1, ge=1, le=MAX_OUTPUTS, title="Saídas", json_schema_extra=ui(widget="hidden"))
    nomes: list[str] = Field(
        default_factory=list, max_length=MAX_OUTPUTS, json_schema_extra=ui(widget="hidden")
    )
    formato: Literal["polars", "pandas"] = Field(
        "polars", title="Tabelas em", json_schema_extra=ui(widget="hidden")
    )
    arquivos: list[str] = Field(default_factory=list, max_length=200, json_schema_extra=ui(widget="hidden"))
    por_arquivo: bool = Field(False, json_schema_extra=ui(widget="hidden"))
    bibliotecas: list[Library] = Field(default_factory=list, json_schema_extra=ui(widget="hidden"))
    amostra: int = Field(1000, ge=10, le=1_000_000, json_schema_extra=ui(widget="hidden"))

    @field_validator("nomes")
    @classmethod
    def _names(cls, names: list[str]) -> list[str]:
        clean = [re.sub(r"\s+", "_", n.strip()) for n in names]
        named = [n for n in clean if n]
        if len(named) != len(set(named)):
            raise ValueError("Duas saídas com o mesmo nome: dê um nome diferente a cada uma.")
        return clean


def output_name(cfg: PythonConfig, slot: int) -> str:
    return cfg.nomes[slot - 1] if slot <= len(cfg.nomes) and cfg.nomes[slot - 1] else ""


def _annotate(cfg: PythonConfig) -> str:
    names = [output_name(cfg, i) or f"#{i}" for i in range(1, cfg.saidas + 1)]
    files = f" · {len(cfg.arquivos)} arquivo(s)" if cfg.arquivos else ""
    return f"Python → {', '.join(names)}{files}"


def constant_refs(code: str) -> set[str]:
    """As constantes que o código lê com ``constantes["nome"]`` (para o resolvedor de constantes, spec 041)."""
    return {m.group(2) for m in CONSTANT_REF.finditer(code)}


def files_of(cfg: PythonConfig) -> dict[str, str]:
    """Nome curto → caminho, com as pastas abertas (RF-6531). Caminho que não existe é erro claro."""
    paths: list[Path] = []
    for raw in cfg.arquivos:
        path = Path(raw)
        if not path.is_absolute():
            raise InvalidInputError(f"O caminho {raw} não é absoluto. Escolha o arquivo de novo.")
        if path.is_dir():
            paths += python_text.folder_files(path)
        elif path.is_file():
            paths.append(path)
        else:
            raise InvalidInputError(f"Arquivo não encontrado: {raw}.")
    return python_text.named(paths)


def _constant_value(value: Any) -> Any:
    kind, text = getattr(value, "type", "text"), getattr(value, "value", value)
    if kind == "number":
        number = float(str(text).replace(",", "."))
        return int(number) if number.is_integer() else number
    return text  # data em AAAA-MM-DD, texto como está


def build_request(
    ctx: NodeContext, cfg: PythonConfig, libraries_dir: Path | None = None
) -> python_run.Request:
    ports = in_group(ctx.inputs, "in")
    return python_run.Request(
        code=cfg.codigo,
        inputs=[ctx.inputs[p] for p in ports],
        input_names=[ctx.input_labels.get(p, "") or f"entrada_{i}" for i, p in enumerate(ports, start=1)],
        outputs=cfg.saidas,
        output_names=[output_name(cfg, i) for i in range(1, cfg.saidas + 1)],
        pandas=cfg.formato == "pandas",
        constants={k: _constant_value(v) for k, v in ctx.constants.items()},
        files=files_of(cfg),
        per_file=cfg.por_arquivo,
        libraries_dir=str(libraries_dir) if libraries_dir else "",
    )


def to_output(cfg: PythonConfig, answer: python_run.Answer) -> NodeOutput:
    """As tabelas nas portas ``out1``..``out5``; o que não foi devolvido vira tabela vazia com aviso."""
    tables: dict[str, pl.DataFrame] = {}
    warnings = list(answer.notes)
    for slot in range(1, cfg.saidas + 1):
        frame = answer.tables.get(slot)
        if frame is None:
            label = output_name(cfg, slot) or f"#{slot}"
            warnings.append(f"A saída {label} não recebeu tabela: saiu vazia. Use saida[{slot}] = tabela.")
            frame = pl.DataFrame()
        tables[f"out{slot}"] = frame
    schemas = {
        f"out{s}": {c: str(t) for c, t in tables[f"out{s}"].schema.items()} for s in range(1, cfg.saidas + 1)
    }
    extra: dict[str, Any] = {"python": {"mensagens": answer.messages[-500:], "esquemas": schemas}}
    if warnings:
        extra["warnings"] = warnings
    return NodeOutput(tables=tables, extra=extra)


def run_in_process(
    runner: Any, workflow: Any, node: Any, cfg: PythonConfig, ctx: NodeContext, progress: dict[str, Any] | None,
    flow_started: float, default_time_limit_s: int,
) -> NodeOutput:  # fmt: skip
    """No runner: os limites da caixa e do fluxo, o Parar, a pasta das bibliotecas extras."""
    import time

    approvals = getattr(runner, "python_approvals", None)
    if approvals is None:  # sem a lista de aprovações, nada roda (quem decide é o servidor, RF-6511)
        from prodata.services.python_approvals import PythonNotApprovedError

        raise PythonNotApprovedError(workflow.id, node.id)
    approvals.check(workflow.id, node.id, dict(node.config))
    libs = (
        Path(runner.storage_dir) / "python" / "bibliotecas" if getattr(runner, "storage_dir", None) else None
    )
    if absent := python_libs.missing(libs, cfg.bibliotecas):  # antes do processo (RF-6556)
        raise python_libs.MissingLibraryError(absent)
    if progress is not None:
        progress["interruptible"] = True
    mem_mb, mem_scope = limits.node_memory_limit(workflow, cfg)
    timeout_s, time_limit_s, time_scope = limits.node_time_limit(
        workflow, cfg, flow_started or time.perf_counter(), default_time_limit_s
    )
    if not timeout_s:
        timeout_s, time_limit_s, time_scope = (
            float(python_run.DEFAULT_TIME_S),
            python_run.DEFAULT_TIME_S,
            "node",
        )
    answer = python_run.run(
        build_request(ctx, cfg, libs),
        Path(runner.cache.cache_dir),
        memory_mb=mem_mb,
        time_limit_s=time_limit_s,
        timeout_s=timeout_s,
        cancelled=(lambda: bool(progress.get("cancel"))) if progress is not None else None,
        memory_scope=mem_scope,
        time_scope=time_scope,
    )
    return to_output(cfg, answer)


@tool(
    type=TOOL_TYPE,
    name="Python",
    category="advanced",
    icon="terminal",
    description="Seu código Python transforma as tabelas e os arquivos de texto em até 5 tabelas. Roda num processo "
    "separado e só depois de aprovado neste computador.",
    config=PythonConfig,
    inputs=[
        Port(p.id, p.label, p.title, required=False, group=p.group) for p in group_ports("in", MAX_INPUTS)
    ],
    outputs=[
        Port("out1", "1", "Saída 1", label_from="nomes[0]"),
        *(
            Port(
                f"out{i}",
                str(i),
                f"Saída {i}",
                when={"saidas": list(range(i, MAX_OUTPUTS + 1))},
                label_from=f"nomes[{i - 1}]",
            )
            for i in range(2, MAX_OUTPUTS + 1)
        ),
    ],
    annotate=_annotate,
)
def python_box(ctx: NodeContext, cfg: PythonConfig) -> NodeOutput:
    """Fora do runner (testes, prévias): o mesmo processo separado, com os limites padrão."""
    with tempfile.TemporaryDirectory(prefix="prodata-python-") as folder:
        return to_output(cfg, python_run.run(build_request(ctx, cfg), Path(folder)))
