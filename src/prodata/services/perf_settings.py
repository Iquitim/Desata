"""Desempenho do programa (spec 054, RF-5431, RF-5434, RF-5435): o perfil do programa e a memória para os resultados.

Fica em ``<dados>/desempenho.json``, neste computador: a tela, a linha de comando e os agendamentos leem o mesmo. A
memória para os resultados vem, nesta ordem: da variável ``PRODATA_CACHE_MEMORY_MB`` (testes e servidores), do valor
personalizado, do perfil do programa.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from prodata.engine import profiles
from prodata.errors import InvalidInputError

MIN_MB = 512
MAX_SHARE = 0.75  # da RAM


class PerfSettings:
    def __init__(self, path: Path, ram: int, env_mb: int = 0) -> None:
        self.path = path
        self.ram = ram
        self.env_mb = env_mb
        self._lock = threading.Lock()

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    @property
    def profile(self) -> str:
        value = self._read().get("perfil")
        return value if value in profiles.PROFILES else "balanced"

    @property
    def custom_mb(self) -> int | None:
        value = self._read().get("memoria_resultados_mb")
        return int(value) if isinstance(value, int) and value > 0 else None

    def max_mb(self) -> int:
        return int(self.ram * MAX_SHARE) // 2**20

    def results_memory(self) -> int:
        """A memória para os resultados em bytes: a variável, o personalizado ou o do perfil do programa."""
        if self.env_mb:
            return self.env_mb * 2**20
        if (custom := self.custom_mb) is not None:
            return custom * 2**20
        return profiles.results_memory(self.profile, self.ram)

    def update(self, profile: str | None, custom_mb: int | None, clear_custom: bool = False) -> None:
        if profile is not None and profile not in profiles.PROFILES:
            raise InvalidInputError("Perfil desconhecido.")
        if custom_mb is not None and not MIN_MB <= custom_mb <= self.max_mb():
            raise InvalidInputError(
                f"A memória para os resultados vai de {MIN_MB} MB a {self.max_mb()} MB (75% da RAM)."
            )
        with self._lock:
            data = self._read()
            if profile is not None:
                data["perfil"] = profile
            if clear_custom:
                data.pop("memoria_resultados_mb", None)
            elif custom_mb is not None:
                data["memoria_resultados_mb"] = custom_mb
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)

    def describe(self) -> dict[str, Any]:
        """O que a tela mostra: o perfil, a memória (e de onde vem), os limites do controle e cada perfil aqui."""
        custom = self.custom_mb
        source = "variavel" if self.env_mb else ("personalizado" if custom is not None else "perfil")
        return {
            "perfil": self.profile,
            "memoria_resultados": self.results_memory(),
            "origem_memoria": source,
            "memoria_personalizada_mb": custom,
            "minimo_mb": MIN_MB,
            "maximo_mb": self.max_mb(),
            "ram": self.ram,
            "nucleos": profiles.cores(),
            "perfis": {p: profiles.effect(p, self.ram) for p in profiles.PROFILES},
        }
