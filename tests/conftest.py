from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from prodata.catalog import http as catalog_http
from prodata.config import Settings
from prodata.connectors import api as api_module
from prodata.connectors import api_policy
from prodata.connectors.api_store import ApiStore
from prodata.connectors.secrets import MemorySecretStore
from prodata.domain.workflow import Workflow
from prodata.engine.cache import ResultCache
from prodata.engine.runner import WorkflowRunner
from prodata.ingestion import DatasetStore
from prodata.main import create_app
from prodata.samples.apis import seed_example_apis
from prodata.samples.datasets import ensure_sample_datasets
from prodata.samples.pdfs import seed_example_pdfs
from prodata.samples.workflows import demo_workflow
from prodata.services import updates as updates_module

REGIOES = {"SP": "Sudeste", "RJ": "Sudeste", "MG": "Sudeste", "PR": "Sul", "BA": "Nordeste"}
UFS = ["AC", "BA", "DF", "GO", "MG", "PE", "PR", "RJ", "RS", "SC", "SP"]


def fake_ibge(request: httpx.Request) -> httpx.Response:
    """Respostas no formato do IBGE: nenhum teste sai para a rede."""
    if request.url.path.endswith("/estados"):
        return httpx.Response(
            200,
            json=[
                {
                    "id": i,
                    "sigla": uf,
                    "nome": f"Estado {uf}",
                    "regiao": {"id": 1, "nome": REGIOES.get(uf, "Outra")},
                }
                for i, uf in enumerate(UFS)
            ],
        )
    if "/municipios" in request.url.path:
        uf = request.url.path.split("/")[-2]
        return httpx.Response(
            200, json=[{"municipio-id": f"{uf}{i}", "municipio-nome": f"Cidade {i}"} for i in range(3)]
        )
    return httpx.Response(404)


def _catalog_offline(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("sem rede nos testes", request=request)


CATALOG_FIXTURES = Path(__file__).parent / "fixtures" / "catalogo"


def catalog_fixture(name: str) -> bytes:
    """Uma resposta de verdade, reduzida, gravada por scripts/conferir_catalogo.py --gravar."""
    return (CATALOG_FIXTURES / name).read_bytes()


@pytest.fixture
def catalog_server(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[httpx.Request]]:
    """Instala um órgão simulado para o catálogo: ``catalog_server(handler)`` devolve os pedidos recebidos."""

    def install(handler: Callable[[httpx.Request], httpx.Response]) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        monkeypatch.setattr(catalog_http, "_transport", httpx.MockTransport(record))
        monkeypatch.setattr(catalog_http, "RETRY_WAIT", 0.0)
        return seen

    return install


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(api_module, "_transport", httpx.MockTransport(fake_ibge))
    # O catálogo de dados públicos (spec 049) também não sai: cada teste que precisa põe o próprio transporte.
    monkeypatch.setattr(catalog_http, "_transport", httpx.MockTransport(_catalog_offline))
    monkeypatch.setattr(updates_module, "_transport", httpx.MockTransport(_catalog_offline))  # spec 075
    # Nem consulta de nome sai da máquina, e a política instalada nesta máquina não interfere.
    monkeypatch.setattr(api_policy, "resolve", lambda _host: ["93.184.216.34"])
    monkeypatch.setenv(api_policy.POLICY_ENV, str(tmp_path / "sem-politica.json"))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        storage_dir=tmp_path / "storage",
        max_upload_mb=1,
        log_level="WARNING",
        secrets_backend="memory",
        allowed_hosts=["testserver"],
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def store(tmp_path: Path) -> Iterator[DatasetStore]:
    root = tmp_path / "datasets"
    ensure_sample_datasets(root)
    datasets = DatasetStore(root, max_bytes=1024 * 1024)
    seed_example_pdfs(datasets.pdfs)  # o exemplo lê os PDFs da Receita Federal (spec 037)
    yield datasets
    datasets.pdfs.close()  # o processo do leitor de PDF não fica sobrando


@pytest.fixture
def runner(tmp_path: Path, store: DatasetStore) -> WorkflowRunner:
    exports = tmp_path / "exports"
    exports.mkdir()
    apis = ApiStore(tmp_path / "apis.json", MemorySecretStore())
    seed_example_apis(apis)
    return WorkflowRunner(ResultCache(tmp_path / "cache"), store, exports, apis=apis)


@pytest.fixture
def demo() -> Workflow:
    return Workflow.model_validate(demo_workflow())


def pytest_addoption(parser: pytest.Parser) -> None:
    # Não é -m "not lento": com -m, o pytest-testmon desliga a seleção dos testes afetados (spec 043).
    parser.addoption(
        "--sem-lentos", action="store_true", help="pula os testes marcados lento (rodada rápida)"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Spec 043: quem executa o fluxo de exemplo inteiro (fixture demo) é lento e fica fora da rodada rápida."""
    for item in items:
        if "demo" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.lento)
    if config.getoption("--sem-lentos"):
        slow = [i for i in items if i.get_closest_marker("lento")]
        if slow:
            config.hook.pytest_deselected(items=slow)
            items[:] = [i for i in items if not i.get_closest_marker("lento")]
