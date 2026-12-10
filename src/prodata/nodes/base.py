"""Registro declarativo de ferramentas.

Uma ferramenta é uma função decorada com ``@tool``, que recebe um ``NodeContext`` e
a configuração já validada, e devolve um ``NodeOutput``. O modelo de configuração
(Pydantic) é a única fonte de verdade para validação, valores padrão e formulário.
"""

from __future__ import annotations

import builtins
import re
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from pydantic.fields import FieldInfo

from prodata.connectors.api_store import ApiStore
from prodata.connectors.queries import QueryStore
from prodata.connectors.store import ConnectionStore
from prodata.domain.display_formats import DisplayFormat, effective_formats
from prodata.domain.execution_settings import MAX_LIMIT_MEMORY_MB, MAX_LIMIT_SECONDS
from prodata.errors import InvalidInputError
from prodata.forms import ui
from prodata.ingestion.datasets import DatasetStore

CATEGORIES: list[dict[str, str]] = [
    {"id": "inout", "label": "Entrada e saída"},
    {"id": "prep", "label": "Preparação"},
    {"id": "transform", "label": "Combinar e transformar"},
    {"id": "control", "label": "Conferência e reúso"},
    {"id": "bi", "label": "BI e indicadores"},
    {"id": "ml", "label": "Machine Learning"},
    {"id": "advanced", "label": "Avançado"},  # caixa Python (spec 065)
]


# Campos de execução herdados por toda caixa (spec 052, RF-5211, RF-5232): vão sempre por último no Avançado.
EXECUTION_CONFIG_FIELDS = ("limit_seconds", "limit_memory_mb", "isolate")


class ToolConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    limit_seconds: int = Field(
        0,
        ge=0,
        le=MAX_LIMIT_SECONDS,
        title="Tempo máximo (segundos)",
        description="0 = usa o limite do fluxo. Quando passa, esta caixa para.",
        json_schema_extra=ui(group="Avançado"),
    )
    limit_memory_mb: int = Field(
        0,
        ge=0,
        le=MAX_LIMIT_MEMORY_MB,
        title="Memória máxima (MB)",
        description="0 = usa o limite do fluxo (ou metade da RAM na caixa isolada).",
        json_schema_extra=ui(group="Avançado"),
    )
    isolate: bool = Field(
        False,
        title="Rodar isolada",
        description="Executa esta caixa num processo separado: Parar encerra na hora e o limite de memória é exato.",
        json_schema_extra=ui(group="Avançado"),
    )


class SchemaPolicy(BaseModel):
    """O que fazer quando a fonte muda de formato numa execução sem ninguém olhando (spec 046, RF-4607)."""

    on_new_columns: Literal["seguir", "parar"] = Field(
        "seguir",
        title="Se aparecer coluna nova",
        description=(
            "Vale para execuções agendadas e pela linha de comando. Uma coluna usada no fluxo que sumiu "
            "sempre para a execução antes de gravar qualquer saída."
        ),
        json_schema_extra=ui(
            group="Avançado", labels={"seguir": "Seguir com o fluxo", "parar": "Parar a execução"}
        ),
    )


@dataclass(frozen=True)
class Port:
    id: str
    label: str
    title: str
    kind: Literal["data", "model"] = "data"
    required: bool = True
    # Entrada extra (spec 021): só aparece ligada, ou como a próxima livre quando a configuração bate com ``when``.
    when: dict[str, Any] | None = None
    # Ponto de várias entradas (spec 060): as portas do mesmo grupo (in1, in2…) viram um ponto só na tela, e cada
    # fio ligado nele fica com a próxima porta livre. A ordem das entradas é o número da porta.
    group: str | None = None
    # Rótulo vindo da configuração (spec 065): "nomes[1]" mostra o nome que a pessoa deu à saída, no lugar do número.
    label_from: str | None = None


def group_ports(group: str, count: int, title: str = "Entrada") -> list[Port]:
    """As portas ``<group>1`` a ``<group>N`` de um ponto de várias entradas; só a primeira é obrigatória."""
    return [
        Port(f"{group}{k}", str(k), f"{title} {k}", required=k == 1, group=group) for k in range(1, count + 1)
    ]


def in_group(ports: Any, group: str) -> list[str]:
    """As portas ligadas de um grupo, na ordem do número (``in2`` antes de ``in10``)."""
    pattern = re.compile(rf"^{re.escape(group)}(\d+)$")
    found = [(int(m.group(1)), p) for p in ports if (m := pattern.match(p))]
    return [p for _, p in sorted(found)]


@dataclass
class NodeContext:
    inputs: dict[str, pl.DataFrame]
    models: dict[str, dict[str, Any]]
    datasets: DatasetStore
    exports_dir: Path
    connections: ConnectionStore | None = None
    queries: QueryStore | None = None
    apis: ApiStore | None = None
    # Andamento dentro da caixa, para a barra de status: "37/500 chamadas".
    report: Callable[[str], None] = lambda _text: None
    # Progresso de verdade (spec 053, RF-5331..5333): feitas, total (``None``: sem total) e a unidade.
    report_progress: Callable[[int, int | None, str], None] = lambda _done, _total, _unit: None
    # Constantes que a caixa usa (spec 028), já com o valor: a API lê as dela nos parâmetros fixos.
    constants: dict[str, Any] = field(default_factory=dict)
    jira: Any = None  # JiraStore (spec 030)
    fabric: Any = None  # FabricStore (spec 064)
    # Spec 064, RF-6423: esquema da tabela → as colunas e o filtro que vão para a leitura do Fabric.
    fabric_pushdown: Callable[[pl.Schema], Any] | None = None
    # Spec 033: quem é a caixa, onde ela guarda o que fica entre execuções e o que vem do fluxo que a chamou.
    workflow_id: str = ""
    node_id: str = ""
    state_root: Path | None = None
    # Execução automática (abrir o fluxo, trocar de aba): nada que grave ou gaste deve rodar.
    hold: bool = False
    input_fingerprints: dict[str, str] = field(default_factory=dict)
    run_subflow: Callable[[str], dict[str, pl.DataFrame]] | None = None
    subflow_signature: Callable[[str], str] | None = None
    # Tabelas entregues pelo fluxo que chamou este como subfluxo: porta -> (tabela, assinatura).
    injected: dict[str, tuple[pl.DataFrame, str]] | None = None
    secret_key: Callable[[], bytes] | None = None
    # Amostras que vieram no arquivo do fluxo (spec 040): usadas só quando a fonte não existe neste computador.
    samples: dict[str, Any] = field(default_factory=dict)
    # Catálogo de dados públicos (spec 049): a pasta do catálogo deste computador (leituras guardadas, arquivos dos
    # portais, feriados editados) e, num fluxo do espaço, as edições de feriados da equipe.
    catalog_root: Path | None = None
    team_holidays: Any = None
    # Formato de exibição das colunas (spec 050): o Excel grava o formato de número equivalente.
    column_formats: dict[str, DisplayFormat] = field(default_factory=dict)
    # A pessoa respondeu Continuar assim mesmo: esta leitura pode passar do que cabe (spec 049, RF-4957).
    memory_ok: bool = False
    # O que cabe na memória para os resultados antes desta caixa (spec 053, RF-5302); 0 = sem estimativa (prévia).
    memory_budget: int = 0
    # Quanto o resultado desta caixa ocupou na execução anterior (spec 051): a estimativa do banco (RF-5301).
    previous_bytes: int = 0
    # O fluxo roda no grande volume (spec 053): a pergunta de memória não oferece o modo que já está em uso.
    large_mode: bool = False
    # Estimativas das fontes já feitas nesta execução (o Automático estima antes de decidir o modo): a caixa não
    # estima de novo. ``None`` dentro dos laços, onde a fonte muda a cada volta.
    estimates: dict[str, Any] | None = None
    # Grande volume (spec 053, RF-5312): as entradas como planos (LazyFrame), lidos em partes só quando o plano roda,
    # e o que precisa ficar aberto até lá (as conexões do DuckDB que a Formula e o Filter usam).
    lazy_inputs: dict[str, pl.LazyFrame] = field(default_factory=dict)
    keep_alive: list[Any] = field(default_factory=list)
    # Nome da caixa ligada em cada porta (spec 060): a coluna de origem do Union e os prefixos do Multiple Join.
    input_labels: dict[str, str] = field(default_factory=dict)

    def state_dir(self) -> Path:
        """Pasta desta caixa na pasta de dados do computador. Nunca vai no arquivo do fluxo."""
        if self.state_root is None or not self.workflow_id or not self.node_id:
            raise InvalidInputError("Esta caixa precisa guardar dados entre execuções: salve o fluxo antes.")
        safe = lambda part: "".join(c if c.isalnum() or c in "-_" else "_" for c in part)  # noqa: E731
        folder = self.state_root / safe(self.workflow_id) / safe(self.node_id)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def input(self, port: str = "in") -> pl.DataFrame:
        if port not in self.inputs:
            raise InvalidInputError(f"Conecte a entrada [{port}].")
        return self.inputs[port]

    def group(self, group: str) -> list[tuple[str, pl.DataFrame]]:
        """As entradas ligadas num ponto de várias entradas (spec 060), na ordem."""
        return [(p, self.inputs[p]) for p in in_group(self.inputs, group)]

    def lazy_group(self, group: str) -> list[tuple[str, pl.LazyFrame]]:
        """O mesmo de ``group``, como planos (grande volume)."""
        return [(p, self.lazy_input(p)) for p in in_group({*self.inputs, *self.lazy_inputs}, group)]

    def label_of(self, port: str) -> str:
        return self.input_labels.get(port) or port

    def lazy_input(self, port: str = "in") -> pl.LazyFrame:
        """A entrada como plano (grande volume). Sem plano, a tabela que já está na memória."""
        if port in self.lazy_inputs:
            return self.lazy_inputs[port]
        return self.input(port).lazy()

    def model(self, port: str = "M") -> dict[str, Any]:
        if port not in self.models:
            raise InvalidInputError(f"Conecte um modelo treinado na entrada [{port}].")
        return self.models[port]


@dataclass
class NodeOutput:
    tables: dict[str, pl.DataFrame] = field(default_factory=dict)
    models: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


class NotStreamableError(InvalidInputError):
    """Esta configuração da caixa precisa da tabela inteira (spec 053, RF-5314): a caixa recebe a tabela já reduzida
    pelas anteriores. ``reason`` diz por quê, para a tela mostrar antes de executar."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class LazyOutput:
    """O que a versão em partes de uma caixa devolve (spec 053, RF-5312): planos, ainda sem ler nada."""

    tables: dict[str, pl.LazyFrame] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    # Numa fonte, para o progresso (RF-5331): quantas linhas ela tem (``None``: não se sabe), se o número é uma
    # estimativa e se a leitura pula linhas pelo filtro (o Parquet pula grupos de linhas: aí só a contagem vale).
    rows: int | None = None
    rows_estimated: bool = False
    filter_below: bool = False


RunFn = Callable[[NodeContext, Any], NodeOutput]
LazyFn = Callable[[NodeContext, Any], LazyOutput]


@dataclass(frozen=True)
class ToolSpec:
    type: str
    name: str
    category: str
    icon: str
    description: str
    inputs: tuple[Port, ...]
    outputs: tuple[Port, ...]
    config: builtins.type[ToolConfig]
    run: RunFn
    annotate: Callable[[Any], str] | None = None
    # Valor extra que entra no fingerprint (ex.: assinatura do arquivo lido).
    fingerprint: Callable[[NodeContext, Any], str] | None = None
    # Ferramentas com efeito colateral (gravar arquivo) nunca usam cache.
    side_effect: bool = False
    # Fora da paleta (substituída), mas ainda executa em fluxos antigos.
    hidden: bool = False
    # Esquema visual mostrado no Configurar (spec 015): "crosstab", "transpose", "join".
    explainer: str | None = None
    # Devolve um texto se a caixa só deve rodar a pedido (chamada que pode gravar ou gastar cota): não roda ao abrir o fluxo.
    only_on_request: Callable[[NodeContext, Any], str | None] | None = None
    # Versão em partes (spec 053, RF-5313): mesma lógica, sem materializar. Presente = caixa compatível com o
    # modo grande volume ("lê em partes" no catálogo e no Manual).
    lazy: LazyFn | None = None
    # A configuração que precisa da tabela inteira, conhecida antes de executar (RF-5314): devolve o motivo.
    lazy_refuse: Callable[[Any], str | None] | None = None

    @property
    def streaming(self) -> bool:
        return self.lazy is not None

    def annotation(self, cfg: Any) -> str:
        if self.annotate is None:
            return ""
        try:
            return self.annotate(cfg)[:60]
        except AttributeError, IndexError, KeyError, TypeError:
            return ""

    def describe(self) -> dict[str, Any]:
        from prodata.engine.isolated import can_isolate

        return {
            "type": self.type,
            "name": self.name,
            "category": self.category,
            "icon": self.icon,
            "description": self.description,
            "inputs": [vars(p) for p in self.inputs],
            "outputs": [vars(p) for p in self.outputs],
            "default_config": self.config().model_dump(mode="json"),
            "config_fields": describe_fields(self.config),
            "hidden": self.hidden,
            "explainer": self.explainer,
            "can_isolate": can_isolate(self),
            "streaming": self.streaming,
        }


REGISTRY: dict[str, ToolSpec] = {}


def tool(
    *,
    type: str,
    name: str,
    category: str,
    icon: str,
    description: str,
    config: builtins.type[ToolConfig],
    inputs: list[Port] | None = None,
    outputs: list[Port] | None = None,
    annotate: Callable[[Any], str] | None = None,
    fingerprint: Callable[[NodeContext, Any], str] | None = None,
    side_effect: bool = False,
    hidden: bool = False,
    explainer: str | None = None,
    only_on_request: Callable[[NodeContext, Any], str | None] | None = None,
) -> Callable[[RunFn], RunFn]:
    def register(fn: RunFn) -> RunFn:
        if type in REGISTRY:
            raise RuntimeError(f"Ferramenta duplicada: {type}")
        REGISTRY[type] = ToolSpec(
            type=type,
            name=name,
            category=category,
            icon=icon,
            description=description,
            inputs=tuple(inputs if inputs is not None else [Port("in", "I", "Entrada")]),
            outputs=tuple(outputs if outputs is not None else [Port("out", "O", "Saída")]),
            config=config,
            run=fn,
            annotate=annotate,
            fingerprint=fingerprint,
            side_effect=side_effect,
            hidden=hidden,
            explainer=explainer,
            only_on_request=only_on_request,
        )
        return fn

    return register


def lazy_of(tool_type: str, refuse: Callable[[Any], str | None] | None = None) -> Callable[[LazyFn], LazyFn]:
    """Pendura a versão em partes numa ferramenta já registrada (spec 053, RF-5313). ``refuse``: o motivo quando a
    configuração precisa da tabela inteira (amostra aleatória, Excel…), conhecido antes de executar (RF-5314); a
    versão em partes recusa pela mesma regra."""

    def register(fn: LazyFn) -> LazyFn:
        if tool_type not in REGISTRY:
            raise RuntimeError(f"Ferramenta desconhecida para a versão em partes: {tool_type}")

        def guarded(ctx: NodeContext, cfg: Any) -> LazyOutput:
            if refuse is not None and (reason := refuse(cfg)):
                raise NotStreamableError(reason)
            return fn(ctx, cfg)

        REGISTRY[tool_type] = replace(REGISTRY[tool_type], lazy=guarded, lazy_refuse=refuse)
        return fn

    return register


def whole_table_reason(spec: ToolSpec, cfg: Any) -> str | None:
    """Por que esta caixa, com esta configuração, precisa da tabela inteira; ``None`` quando lê em partes."""
    if spec.lazy is None:
        return "Esta ferramenta ainda não lê em partes."  # o nome da caixa vem ao lado, na tela e na mensagem
    return spec.lazy_refuse(cfg) if spec.lazy_refuse is not None else None


# ---------------------------------------------------------------- descrição de formulários


def _unwrap_optional(annotation: Any) -> Any:
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0]
    return annotation


def _bounds(info: FieldInfo) -> dict[str, float]:
    out: dict[str, float] = {}
    for meta in info.metadata:
        for attr, key in (("ge", "min"), ("gt", "min"), ("le", "max"), ("lt", "max")):
            value = getattr(meta, attr, None)
            if value is not None:
                out[key] = value
    return out


def _describe_field(name: str, info: FieldInfo, default: Any) -> dict[str, Any]:
    extra: dict[str, Any] = dict(info.json_schema_extra) if isinstance(info.json_schema_extra, dict) else {}
    annotation = _unwrap_optional(info.annotation)
    origin = typing.get_origin(annotation)
    spec: dict[str, Any] = {
        "name": name,
        "title": info.title or name.replace("_", " ").capitalize(),
        "help": info.description or "",
        "default": default,
    }

    widget = extra.pop("widget", None)
    if origin is Literal:
        labels = extra.pop("labels", {})
        spec["options"] = [{"value": v, "label": labels.get(v, str(v))} for v in typing.get_args(annotation)]
        widget = widget or "select"
    elif annotation is bool:
        widget = widget or "toggle"
    elif annotation in (int, float):
        widget = widget or "number"
        spec.update(_bounds(info))
        spec["step"] = 1 if annotation is int else extra.pop("step", 0.01)
    elif origin is list:
        (item,) = typing.get_args(annotation) or (str,)
        if isinstance(item, type) and issubclass(item, BaseModel):
            widget = widget or "list"
            item_defaults = item().model_dump(mode="json")
            spec["item_fields"] = [
                _describe_field(n, f, item_defaults.get(n)) for n, f in item.model_fields.items()
            ]
            spec["item_default"] = item_defaults
        else:
            widget = widget or "tags"
    elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
        widget = widget or "object"
    else:
        widget = widget or "text"

    spec["widget"] = widget
    spec.update(extra)  # show_if, group, port, placeholder (ver prodata.forms.ui)
    return spec


def describe_fields(model: type[BaseModel]) -> list[dict[str, Any]]:
    defaults = model().model_dump(mode="json")
    # Campos próprios da ferramenta primeiro; os de execução do ToolConfig ficam por último no grupo Avançado.
    own = [(n, f) for n, f in model.model_fields.items() if n not in EXECUTION_CONFIG_FIELDS]
    common = [(n, model.model_fields[n]) for n in EXECUTION_CONFIG_FIELDS if n in model.model_fields]
    return [_describe_field(n, f, defaults.get(n)) for n, f in [*own, *common]]


def catalog() -> list[dict[str, Any]]:
    order = {c["id"]: i for i, c in enumerate(CATEGORIES)}
    specs = sorted(REGISTRY.values(), key=lambda s: order.get(s.category, 99))
    return [s.describe() for s in specs]


def formats_for(workflow: Any, node_id: str) -> dict[str, DisplayFormat]:
    """Formato de exibição que vale na caixa (spec 050), com a ordem das entradas de cada ferramenta."""

    def ports(type_: str) -> tuple[str, ...]:
        spec = REGISTRY.get(type_)
        return tuple(p.id for p in spec.inputs) if spec else ()

    return effective_formats(workflow.column_formats, workflow.nodes, workflow.edges, node_id, ports)
