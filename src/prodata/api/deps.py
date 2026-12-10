"""Acesso tipado aos serviços montados em ``app.state`` pelo ``create_app``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from prodata.catalog.service import CatalogService
from prodata.config import Settings
from prodata.connectors import ConnectionStore
from prodata.connectors.api_store import ApiStore
from prodata.connectors.fabric_store import FabricStore
from prodata.connectors.jira_store import JiraStore
from prodata.connectors.queries import QueryStore
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.scheduling.service import SchedulingService
from prodata.services.constants import ConstantStore
from prodata.services.organization import OrganizationStore
from prodata.services.perf_settings import PerfSettings
from prodata.services.python_approvals import PythonApprovals
from prodata.services.python_libs import PythonLibs
from prodata.services.recovery import RecoveryStore
from prodata.services.run_history import RunHistory
from prodata.services.source_catalog import SourceCatalog
from prodata.services.trust import TrustRegistry
from prodata.services.usage import UsageIndex
from prodata.services.versions import VersionStore
from prodata.services.workflows import WorkflowRepository
from prodata.team.service import TeamService


@dataclass
class Services:
    settings: Settings
    datasets: DatasetStore
    cache: ResultCache
    runner: WorkflowRunner
    workflows: WorkflowRepository
    connections: ConnectionStore
    queries: QueryStore
    apis: ApiStore
    jira: JiraStore
    trust: TrustRegistry
    usage: UsageIndex
    constants: ConstantStore
    organization: OrganizationStore
    schedules: SchedulingService
    versions: VersionStore
    recovery: RecoveryStore
    history: RunHistory
    team: TeamService
    catalog: CatalogService
    perf: PerfSettings  # spec 054: o perfil do programa e a memória para os resultados
    sources: SourceCatalog  # spec 066: colunas, linhas e quando cada fonte foi lida
    python_approvals: PythonApprovals  # spec 065: códigos Python aprovados neste computador
    python_libs: PythonLibs  # spec 065: bibliotecas extras da caixa Python
    fabric: FabricStore  # spec 064: conta, fontes e navegação do Microsoft Fabric


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]
