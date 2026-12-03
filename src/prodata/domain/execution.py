"""Resultado de uma execução de workflow."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

NodeStatus = Literal["executed", "cached", "error", "skipped", "disabled"]


class ColumnSummary(BaseModel):
    name: str
    type: str
    ok_pct: float


class AnchorSummary(BaseModel):
    kind: Literal["data", "model"]
    row_count: int
    col_count: int
    columns: list[ColumnSummary] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


Origin = Literal["executed", "cache", "frozen", "held", "disk"]


class PortMetrics(BaseModel):
    """Uma saída da caixa (spec 051): tamanho exato do resultado e onde ele está agora."""

    rows: int = 0
    cols: int = 0
    bytes: int = 0
    in_memory: bool = False
    on_disk: bool = False


class NodeMetrics(BaseModel):
    """Desempenho da caixa (spec 051, RF-5101..5103). O pico vem do programa inteiro: aproximado, salvo
    ``peak_exact`` (caixa num processo separado, spec 052)."""

    cpu_ms: float = 0.0
    peak_bytes: int = 0
    peak_delta: int = 0
    peak_exact: bool = False
    input_rows: int = 0
    ports: dict[str, PortMetrics] = Field(default_factory=dict)
    origin: Origin = "executed"
    spilled: bool = False  # o resultado saiu da memória (ficou só no disco) durante a execução
    # Quando a caixa começou, em ms desde o início do fluxo (spec 054): a linha do tempo em faixas mostra as que
    # rodaram juntas lado a lado.
    started_ms: float = 0.0


class NodeResult(BaseModel):
    status: NodeStatus
    elapsed_ms: float = 0.0
    anchors: dict[str, AnchorSummary] = Field(default_factory=dict)
    annotation: str = ""
    error: str | None = None
    error_field: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)
    metrics: NodeMetrics | None = None  # spec 051


class EdgeTelemetry(BaseModel):
    kind: Literal["data", "model"]
    row_count: int


class LogEntry(BaseModel):
    node_id: str
    node_name: str
    status: NodeStatus
    elapsed_ms: float
    message: str


class PerfWarning(BaseModel):
    """Aviso de desempenho (spec 051, RF-5141..5146): o critério, o número e a sugestão."""

    kind: Literal[
        "multiplicou", "dominante", "memoria", "disco", "mais_lenta", "colunas"
    ]  # colunas: spec 053
    node_id: str | None = None
    numbers: dict[str, float] = Field(default_factory=dict)
    text: str
    hint: str


class ExecutionReport(BaseModel):
    workflow_id: str
    total_elapsed_ms: float
    node_results: dict[str, NodeResult]
    edge_telemetry: dict[str, EdgeTelemetry]
    bi_widgets: list[dict[str, Any]]
    logs: list[LogEntry]
    perf_warnings: list[PerfWarning] = Field(default_factory=list)  # spec 051
    # O modo usado (memory, large), o escolhido no fluxo (auto, memory, large) e o motivo (spec 053, RF-5311).
    run_mode: dict[str, str] = Field(default_factory=dict)
