"""O catálogo de dados públicos para a tela (spec 049): visão geral, busca, atualização e preferências.

Nada aqui acessa a rede ao ser criado (RF-4983): o cliente do catálogo só nasce quando a tela pede Atualizar, uma
busca ao vivo ou a situação dos órgãos, com o catálogo aberto.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from prodata.catalog import cache, curated, health, holidays, hosts, portals, sources
from prodata.catalog.download import DownloadManager
from prodata.catalog.http import CatalogClient, CatalogError
from prodata.catalog.index import AGENCY_BY_ID, CatalogStore
from prodata.catalog.model import SourceNotFoundError
from prodata.catalog.readers import bcb_olinda, ckan, files, receita
from prodata.catalog.saved import News, SavedSources

RECENTS = 20


class Preferences:
    """Favoritos e recentes deste computador (RF-4905): não vão para o fluxo nem para o espaço da equipe."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            return {"favoritos": [], "recentes": []}
        return {"favoritos": list(data.get("favoritos", [])), "recentes": list(data.get("recentes", []))}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return self._load()

    def toggle_favorite(self, source_id: str) -> bool:
        with self._lock:
            data = self._load()
            on = source_id not in data["favoritos"]
            data["favoritos"] = (
                [*data["favoritos"], source_id] if on else [f for f in data["favoritos"] if f != source_id]
            )
            self._save(data)
            return on

    def add_recent(self, source_id: str) -> None:
        with self._lock:
            data = self._load()
            data["recentes"] = [source_id, *[r for r in data["recentes"] if r != source_id]][:RECENTS]
            self._save(data)


CNPJ_ID = "receita.cnpj/dados-abertos"


class CatalogService:
    def __init__(self, root: Path, forbidden: Callable[[], list[Path]] | None = None) -> None:
        self.root = root
        self.downloads = DownloadManager(root, forbidden or (lambda: [root]))
        self.store = CatalogStore(root)
        self.prefs = Preferences(root / "preferencias.json")
        self.health = health.HealthStore(root)
        self.saved = SavedSources(root)
        self.news = News(root)
        self._job_lock = threading.Lock()
        self._job: dict[str, Any] = {"rodando": False, "orgaos": {}, "inicio": None, "fim": None}

    # ---------------------------------------------------------------- visão geral

    def overview(self) -> dict[str, Any]:
        state = self.store.state()
        prefs = self.prefs.get()
        counts: dict[str, int] = {}
        for source in curated.SOURCES:
            counts[source.categoria] = counts.get(source.categoria, 0) + 1
        counts["series"] = state["ipea"].quantidade
        # Os serviços de que cada categoria depende: o ponto de situação dela é o pior deles (RF-4902).
        services_of: dict[str, list[str]] = {"series": ["ipea"]}
        for source in curated.SOURCES:
            bucket = services_of.setdefault(source.categoria, [])
            if source.servico not in bucket:
                bucket.append(source.servico)
        categories = [
            {"id": c.id, "nome": c.nome, "icone": c.icone, "quantidade": counts.get(c.id, 0),
             "servicos": services_of.get(c.id, [])}
            for c in curated.CATEGORIES
        ]  # fmt: skip
        portal_rows = [
            {
                "id": p.id,
                "nome": p.nome,
                "orgao": p.orgao,
                "esfera": p.esfera,
                "nota": p.nota,
                "pagina": p.pagina,
                "servico": hosts.PORTAL_SERVICE[p.id],
                **_state_json(state[p.id]),
            }
            for p in portals.PORTALS
        ]
        # Os 27 estados e as 27 capitais, sempre listados, com a situação conferida (RF-4949, RF-4950); as
        # prefeituras que não são capitais ficam no mapa (RF-4958).
        place_rows = [
            {"id": pl.id, "uf": pl.uf, "nome": pl.nome, "ibge": pl.ibge, "esfera": pl.esfera, "capital": pl.capital,
             "situacao": pl.situacao, "portal": pl.portal, "pagina": pl.pagina, "motivo": pl.motivo,
             "conferido": portals.CHECKED, "mapa": pl in portals.MAP_CITIES}
            for pl in (*portals.PLACES, *portals.MAP_CITIES)
        ]  # fmt: skip
        agencies = {a: _state_json(state[a]) for a in ("bcb", "ibge", "ipea")}
        read = [s.lido_em for s in state.values() if s.lido_em]
        return {
            "categorias": categories,
            "portais": portal_rows,
            "lugares": place_rows,
            "orgaos": agencies,
            "lido_em": min(read).isoformat() if read else None,
            "desatualizado": self.store.stale(),
            "favoritos": len(prefs["favoritos"]),
            "recentes": len(prefs["recentes"]),
            "destaques": len(curated.SOURCES),
            "atualizacao": self.refresh_status(),
        }

    # ---------------------------------------------------------------- busca

    def search(
        self,
        query: str = "",
        *,
        agency: str | None = None,
        category: str | None = None,
        periodicity: str | None = None,
        special: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if special in ("favoritos", "recentes"):
            wanted = self.prefs.get()[special]
            found = {e["id"]: e for e in self.store.search(query, limit=100_000)}
            rows = [found[i] for i in wanted if i in found]
            return rows[:limit]
        if special == "destaques":
            return [
                e for e in self.store.search(query, agency=agency, periodicity=periodicity) if e["destaque"]
            ][:limit]
        return self.store.search(
            query, agency=agency, category=category, periodicity=periodicity, limit=limit
        )

    # ---------------------------------------------------------------- detalhe e prévia (RF-4911..4915)

    def describe(self, source_id: str) -> dict[str, Any]:
        with CatalogClient(timeout=30) as client:
            return sources.describe(client, source_id)

    def preview(self, source_id: str, choices: dict[str, Any]) -> dict[str, Any]:
        with CatalogClient(timeout=90) as client:
            return sources.preview(client, source_id, choices, self.root)

    def file_preview(
        self, source_id: str, resource_id: str, options: dict[str, Any], member: str
    ) -> dict[str, Any]:
        """A prévia obrigatória do arquivo de um portal (RF-4938), com as opções que a pessoa trocou."""
        parts = sources.check_id(source_id)
        if parts[0] != "ckan" or len(parts) != 3:
            raise SourceNotFoundError("Só arquivos de portais têm prévia de arquivo.")
        with CatalogClient(timeout=180) as client:
            detail = ckan.dataset(client, parts[1], parts[2])
            resource = next((a for a in detail["arquivos"] if a["id"] == resource_id), None)
            if resource is None:
                raise SourceNotFoundError("O portal não tem mais este arquivo.")
            if resource["situacao"] != "legivel":
                raise SourceNotFoundError(resource["motivo"] or "Este arquivo não tem prévia.")
            return files.preview(
                client, resource["url"], self.root, resource["formato"], options=options, member=member
            )

    def odata(self, source_id: str, resource_id: str) -> dict[str, Any]:
        parts = sources.check_id(source_id)
        if parts[0] != "ckan" or len(parts) != 3:
            raise SourceNotFoundError("Só conjuntos de portais têm serviço OData.")
        with CatalogClient(timeout=60) as client:
            detail = ckan.dataset(client, parts[1], parts[2])
            resource = next((a for a in detail["arquivos"] if a["id"] == resource_id), None)
            if resource is None or resource["situacao"] != "odata":
                raise SourceNotFoundError("Este arquivo não é um serviço OData do Banco Central.")
            return sources.odata_entries(client, resource["url"])

    def currencies(self) -> list[dict[str, str]]:
        with CatalogClient(timeout=30) as client:
            return bcb_olinda.currencies(client)

    # ---------------------------------------------------------------- vista Dados e Dados novos (RF-4915, RF-4935)

    def saved_list(self) -> list[dict[str, Any]]:
        """As fontes guardadas na vista Dados, com a última leitura, a situação do órgão e o aviso Dados novos."""
        health_data = self.health.load()
        rows = []
        for item in self.saved.list():
            fonte = item["fonte"]
            source_id = str(fonte.get("id", ""))
            try:
                service = sources.service_of(source_id)
            except SourceNotFoundError:
                service = ""
            rows.append({**item, "servico": service, "situacao": health.summary(health_data, service) if service else None,
                         "novidade": self.news.state(source_id, fonte.get("escolhas") or {})})  # fmt: skip
        return rows

    def saved_add(self, fonte: dict[str, Any]) -> dict[str, Any]:
        sources.check_id(str(fonte.get("id", "")))
        return self.saved.add(fonte)

    def saved_update(self, key: str, fonte: dict[str, Any]) -> dict[str, Any]:
        sources.check_id(str(fonte.get("id", "")))
        try:
            return self.saved.update(key, fonte)
        except KeyError:
            raise SourceNotFoundError("Essa fonte não está mais na vista Dados.") from None

    def saved_delete(self, key: str) -> None:
        self.saved.delete(key)

    def news_state(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self.news.state(str(i.get("id", "")), dict(i.get("escolhas") or {})) for i in items]

    def news_check(self, ids: list[str]) -> None:
        """Pergunta a cada órgão a última atualização (com o catálogo aberto; no máximo a cada 6 horas por fonte)."""
        now = datetime.now()
        wanted = [i for i in dict.fromkeys(ids) if i and self.news.due(i, now)]
        if not wanted:
            return
        with CatalogClient(timeout=20) as client:
            for source_id in wanted[:40]:
                if source_id == CNPJ_ID:  # mês novo do CNPJ (RF-4956): o mês mais recente da pasta da Receita
                    with contextlib.suppress(SourceNotFoundError, CatalogError):
                        self.news.record(CNPJ_ID, receita.months(client)[-1], "mês publicado", now)
                    continue
                try:
                    info = sources.describe(client, source_id)
                except SourceNotFoundError, CatalogError:
                    continue
                if info.get("avisos") and not info.get("atualizado"):
                    continue  # o órgão não respondeu: não grava nada, confere de novo na próxima
                self.news.record(
                    source_id, info.get("atualizado"), str(info.get("atualizado_rotulo", "")), now
                )

    # ---------------------------------------------------------------- municípios do IBGE (RF-4962)

    def municipality_list(self) -> pl.DataFrame:
        """Os municípios do IBGE: a última leitura guardada ou, sem ela, lidos agora (e guardados)."""
        saved = cache.load(self.root, "ibge.localidades/municipios", {})
        if saved is not None:
            return saved.frame
        with CatalogClient(timeout=60) as client:
            result = sources.read(client, "ibge.localidades/municipios", {}, self.root)
        cache.save(
            self.root, "ibge.localidades/municipios", {}, result.frame, datetime.now(), result.warnings
        )
        return result.frame

    # ---------------------------------------------------------------- CNPJ (RF-4951..4953)

    def downloads_state(self) -> dict[str, Any]:
        """Os downloads deste computador, os parados no meio e o mês mais novo que a Receita informou (sem rede)."""
        return {"downloads": self.downloads.jobs(), "pendentes": self.downloads.pending(),
                "mes_mais_novo": self.news.load().get(CNPJ_ID, {}).get("atualizado")}  # fmt: skip

    def cnpj(self, month: str | None = None) -> dict[str, Any]:
        """O mês da Receita (o mais recente, se não pedir outro), as partes com o tamanho e o que já foi baixado."""
        with CatalogClient(timeout=30) as client:
            info = receita.summary(client, month)
        self.news.record(CNPJ_ID, info["mais_recente"], "mês publicado", datetime.now())
        return {**info, "downloads": self.downloads.jobs()}

    # ---------------------------------------------------------------- situação dos órgãos (RF-4921..4924)

    def health_state(self) -> dict[str, Any]:
        """O que foi conferido por último, sem conferir de novo (abre na hora, sem rede)."""
        data = self.health.load()
        return {
            "sem_conexao": bool(data.get("sem_conexao")),
            "conferido_em": data.get("conferido_em"),
            "servicos": {sid: health.summary(data, sid) for sid in hosts.SERVICES},
        }

    def check_health(self, force: bool = False, services: list[str] | None = None) -> dict[str, Any]:
        """Confere em paralelo (até 5 s): com o catálogo aberto, a cada 5 minutos, ou quando pedem Conferir de novo."""
        self.health.check(lambda: CatalogClient(timeout=health.TIMEOUT), services, force=force)
        return self.health_state()

    # ---------------------------------------------------------------- feriados editáveis (RF-4945..4947)

    def holidays_view(self, place: str, year: int) -> dict[str, Any]:
        with self._job_lock:
            edits = holidays.load_edits(self.root)
        return {
            "local": place,
            "ano": year,
            "revisado_em": holidays.program_revision(),
            "linhas": holidays.editor_rows(place, year, edits),
            "cobertura": "Nacionais, bancários, estaduais e capitais completos; outros municípios: os que você cadastrar.",
        }

    def _edit(self, change: Callable[[holidays.Edits], None]) -> None:
        with self._job_lock:
            edits = holidays.load_edits(self.root)
            change(edits)
            holidays.save_edits(self.root, edits)

    def holiday_include(self, data: dict[str, Any]) -> None:
        slug = re.sub(r"[^a-z0-9]+", "-", holidays_slug(data.get("nome", ""))).strip("-")[:40] or "feriado"
        holiday = holidays.Holiday.from_json(
            {
                **data,
                "id": f"meu/{slug}-{uuid.uuid4().hex[:6]}",
                "tipo": data.get("tipo") or "meu",
                "fonte": "você",
            },
            origem="meu",
        )
        self._edit(lambda e: e.include(holiday))

    def holiday_correct(self, holiday_id: str, fields: dict[str, Any]) -> None:
        clean = {k: v for k, v in fields.items() if v not in ("",)}
        if "unico" in clean and isinstance(clean["unico"], str):
            clean["unico"] = date.fromisoformat(clean["unico"])

        def change(edits: holidays.Edits) -> None:
            mine = next((h for h in edits.incluidos if h.id == holiday_id), None)
            if mine is not None:
                edits.include(replace(mine, **clean))
                return
            base = holidays.find_base(holiday_id)
            if base is None:
                raise SourceNotFoundError("Esse feriado não existe mais na base.")
            edits.correct(base, **clean)

        self._edit(change)

    def holiday_stop(self, holiday_id: str, from_year: int) -> None:
        if holidays.find_base(holiday_id) is None and not holiday_id.startswith("meu/"):
            raise SourceNotFoundError("Esse feriado não existe na base.")
        self._edit(lambda e: e.stop(holiday_id, from_year))

    def holiday_restore(self, holiday_id: str) -> None:
        self._edit(lambda e: e.restore(holiday_id))

    def holiday_keep_mine(self, holiday_id: str) -> None:
        """O programa também mudou este feriado: a pessoa fica com a dela, agora contra a versão nova do programa."""

        def change(edits: holidays.Edits) -> None:
            base = holidays.find_base(holiday_id)
            if base is None or holiday_id not in edits.corrigidos:
                raise SourceNotFoundError("Não há correção sua para esse feriado.")
            fields, _old = edits.corrigidos[holiday_id]
            edits.corrigidos[holiday_id] = (fields, base.fingerprint())

        self._edit(change)

    def holiday_edits(self) -> holidays.Edits:
        with self._job_lock:
            return holidays.load_edits(self.root)

    def holiday_replace(self, edits: holidays.Edits) -> None:
        """Trazer da equipe: as edições da lista da equipe passam a ser as deste computador."""
        with self._job_lock:
            holidays.save_edits(self.root, edits)

    # ---------------------------------------------------------------- atualizar (RF-4933)

    def refresh_status(self) -> dict[str, Any]:
        with self._job_lock:
            return json.loads(json.dumps(self._job, default=str))

    def start_refresh(self, agencies: list[str] | None = None) -> dict[str, Any]:
        """Lê de novo os catálogos dos órgãos em segundo plano. Uma atualização por vez."""
        chosen = [a for a in (agencies or list(AGENCY_BY_ID)) if a in AGENCY_BY_ID]
        # Só órgãos desconhecidos: nada a ler (a lista vazia não pode virar "todos" lá adiante).
        if not chosen:
            return {"rodando": False, "orgaos": {}, "inicio": None, "fim": None}
        with self._job_lock:
            if self._job["rodando"]:
                return json.loads(json.dumps(self._job, default=str))
            self._job = {
                "rodando": True,
                "orgaos": {a: "esperando" for a in chosen},
                "inicio": datetime.now().isoformat(),
                "fim": None,
            }
        threading.Thread(
            target=self._run_refresh, args=(chosen,), name="catalogo-atualizar", daemon=True
        ).start()
        return self.refresh_status()

    def _progress(self, agency: str, state: str) -> None:
        with self._job_lock:
            self._job["orgaos"][agency] = state

    def _run_refresh(self, chosen: list[str]) -> None:
        try:
            with CatalogClient(timeout=120) as client:
                self.store.refresh(client, chosen, progress=self._progress)
        finally:
            with self._job_lock:
                self._job["rodando"] = False
                self._job["fim"] = datetime.now().isoformat()


def holidays_slug(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def _state_json(state: Any) -> dict[str, Any]:
    return {
        "quantidade": state.quantidade,
        "lido_em": state.lido_em.isoformat() if state.lido_em else None,
        "erro": state.erro,
        "erro_em": state.erro_em.isoformat() if state.erro_em else None,
        "aviso": state.aviso,
    }
