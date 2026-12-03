"""Configurações de execução do fluxo (spec 052 RF-5231..5233, spec 053 e spec 054).

Guardadas em ``Workflow.execution``, mas omitidas do arquivo quando estão no padrão para não alterar a assinatura nem
a base dos fluxos existentes.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ExecutionMode = Literal["auto", "memory", "large"]
ExecutionProfile = Literal["program", "balanced", "high", "low"]

# RF-5233: na tela, sem limite de tempo; execução agendada, 2 horas por fluxo.
SCHEDULED_DEFAULT_SECONDS = 7200
MAX_LIMIT_SECONDS = 86_400  # até 24 horas
MAX_LIMIT_MEMORY_MB = 1_048_576  # até 1 TB


class ExecutionSettings(BaseModel):
    """Limites e preferências de execução do fluxo."""

    limit_seconds: int = Field(
        0,
        ge=0,
        le=MAX_LIMIT_SECONDS,
        description="Tempo máximo do fluxo em segundos. 0 = padrão (sem limite na tela; 2 h no agendador).",
    )
    limit_memory_mb: int = Field(
        0,
        ge=0,
        le=MAX_LIMIT_MEMORY_MB,
        description="Memória máxima por caixa em MB. 0 = padrão (metade da RAM na caixa isolada).",
    )
    mode: ExecutionMode = Field(
        "auto",
        description="Modo de execução: auto (Automático), memory (Memória), large (Grande volume, spec 053).",
    )
    profile: ExecutionProfile = Field(
        "program",
        description=(
            "Perfil: program (o do programa, padrão), balanced (Equilibrado), high (Alta performance), "
            "low (Baixo consumo, spec 054)."
        ),
    )

    def is_default(self) -> bool:
        return (
            self.limit_seconds == 0
            and self.limit_memory_mb == 0
            and self.mode == "auto"
            and self.profile == "program"
        )
