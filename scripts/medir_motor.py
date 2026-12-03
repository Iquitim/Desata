"""Medição de referência do motor (spec 051, RF-5161, RF-5162): o "antes e depois" de cada spec de desempenho.

    uv run python scripts/medir_motor.py                       # 1 mi de linhas, rótulo "0.9.7-base"
    uv run python scripts/medir_motor.py --linhas 10000000 --rotulo depois-053
    uv run python scripts/medir_motor.py --comparar docs/desempenho/0.9.7-base.json
    uv run python scripts/medir_motor.py --linhas 10000000 --rotulo 053 --modo ambos   # CA-02 da spec 053
    uv run python scripts/medir_motor.py --linhas 30000000 --rotulo 053 --modo ambos   # (os dois tamanhos)
    uv run python scripts/medir_motor.py --linhas 5000000 --rotulo 054 --modo perfis   # os três perfis (spec 054)

Gera dados fixos (sementes fixas, fora do repositório, numa pasta temporária), monta fluxos típicos por código e mede
cada um com o executor do programa: tempo total, pico de memória e CPU, e o tempo de cada caixa. Grava em
``docs/desempenho/<rótulo>-<milhares de linhas>k.json`` (a versão do programa vai dentro). Com ``--comparar``, aponta o que piorou mais de 10%.

``--modo`` (spec 053): ``memory``, ``large`` ou ``ambos``. Em ``ambos``, cada modo roda num processo separado (a
memória de um não contamina o outro), as tabelas gravadas são comparadas e o CA-02 é conferido (decisão de 2026-12-03): o fluxo ler →
filtrar → resumir → gravar Parquet dá a mesma tabela; com 30 mi de linhas ou mais, usa no grande volume menos de 1/10
da memória do modo memória; e, com as medições de 10 mi e de 30 mi gravadas, a memória do grande volume sobe menos de
300 MB de uma para a outra.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "desempenho"
WORSE = 0.10


def gerar(pasta: Path, linhas: int) -> dict[str, Path]:
    """Vendas (CSV e Parquet) e produtos (para o Join), sempre iguais para o mesmo número de linhas."""
    pasta.mkdir(parents=True, exist_ok=True)
    vendas_csv, vendas_pq, produtos = (
        pasta / f"vendas_{linhas}.csv",
        pasta / f"vendas_{linhas}.parquet",
        pasta / "produtos.csv",
    )
    lados = pasta / f"lados_{linhas}.parquet"
    if not lados.is_file():  # o Join de N × N da spec 054 (CA-05): cada chave uma vez de cada lado
        k = pl.int_range(0, linhas, eager=True)
        pl.DataFrame({"chave": k, "valor_l": (k * 3 % 1000).cast(pl.Float64)}).write_parquet(
            pasta / f"esquerda_{linhas}.parquet"
        )
        pl.DataFrame({"chave": (k * 7919) % linhas, "valor_r": (k % 97).cast(pl.Int32)}).write_parquet(lados)
    if not vendas_pq.is_file():
        i = pl.int_range(0, linhas, eager=True)
        df = pl.DataFrame({"id": i}).with_columns(
            loja=(pl.col("id").hash(1) % 200).cast(pl.Int32),
            produto=(pl.col("id").hash(2) % 5000).cast(pl.Int32),
            data=(pl.date(2024, 1, 1) + pl.duration(days=(pl.col("id").hash(3) % 730).cast(pl.Int64))),
            quantidade=(pl.col("id").hash(4) % 20 + 1).cast(pl.Int32),
            valor=((pl.col("id").hash(5) % 100_000) / 100).cast(pl.Float64),
            canal=pl.when(pl.col("id").hash(6) % 3 == 0).then(pl.lit("loja")).otherwise(pl.lit("site")),
        )
        df.write_parquet(vendas_pq)
        df.write_csv(vendas_csv)
        pl.DataFrame({"produto": pl.int_range(0, 5000, eager=True).cast(pl.Int32)}).with_columns(
            categoria=pl.format("cat_{}", pl.col("produto") % 40),
            custo=(pl.col("produto") % 500 / 10).cast(pl.Float64),
        ).write_csv(produtos)
    return {"vendas_csv": vendas_csv, "vendas_pq": vendas_pq, "produtos": produtos,
            "esquerda": pasta / f"esquerda_{linhas}.parquet", "direita": lados}  # fmt: skip


def _n(node_id: str, type_: str, x: int, **config: Any) -> dict[str, Any]:
    return {"id": node_id, "type": type_, "label": node_id, "x": x, "y": 0, "config": config}


def _e(a: str, b: str, handle: str = "out", target: str = "in") -> dict[str, str]:
    return {
        "id": f"{a}_{b}_{target}",
        "source": a,
        "sourceHandle": handle,
        "target": b,
        "targetHandle": target,
    }


def fluxos(arquivos: dict[str, str]) -> list[dict[str, Any]]:
    """Fluxos típicos: ler, filtrar, calcular, juntar, resumir, ordenar e gravar."""
    tipico = {
        "id": "medicao_tipico", "name": "Típico (CSV)", "nodes": [
            _n("ler", "io.input_data", 0, dataset=arquivos["vendas_csv"]),
            _n("filtrar", "prep.filter", 200, mode="expression", expression="[quantidade] >= 3"),
            _n("calcular", "prep.formula", 400, formulas=[{"column": "total", "expression": "[valor] * [quantidade]", "type": "Float64"}]),
            _n("produtos", "io.input_data", 400, dataset=arquivos["produtos"]),
            _n("juntar", "transform.join", 600, keys=[{"left": "produto", "right": "produto"}]),
            _n("resumir", "transform.summarize", 800, group_by=["loja", "categoria"],
               aggregations=[{"column": "total", "agg": "sum", "alias": "faturamento"}, {"column": "id", "agg": "count", "alias": "vendas"}]),
            _n("ordenar", "prep.sort", 1000, sorts=[{"column": "faturamento", "descending": True}]),
            _n("gravar", "io.output_data", 1200, filename="medicao_tipico", format="parquet", if_exists="replace"),
        ], "edges": [
            _e("ler", "filtrar"), _e("filtrar", "calcular", "T"), _e("calcular", "juntar", "out", "L"),
            _e("produtos", "juntar", "out", "R"), _e("juntar", "resumir", "J"), _e("resumir", "ordenar"), _e("ordenar", "gravar"),
        ],
    }  # fmt: skip
    parquet = {
        "id": "medicao_parquet", "name": "Parquet e ordenação", "nodes": [
            _n("ler", "io.input_data", 0, dataset=arquivos["vendas_pq"]),
            _n("ordenar", "prep.sort", 200, sorts=[{"column": "valor", "descending": True}]),
            _n("unicos", "prep.unique", 400, keys=["loja", "produto"]),
            _n("gravar", "io.output_data", 600, filename="medicao_parquet", format="parquet", if_exists="replace"),
        ], "edges": [_e("ler", "ordenar"), _e("ordenar", "unicos"), _e("unicos", "gravar", "U")],
    }  # fmt: skip
    ca02 = {
        "id": "medicao_ca02", "name": "Ler, filtrar, resumir, gravar (CA-02)", "nodes": [
            _n("ler", "io.input_data", 0, dataset=arquivos["vendas_csv"]),
            _n("filtrar", "prep.filter", 200, column="quantidade", operator=">=", value="3"),
            _n("resumir", "transform.summarize", 400, group_by=["loja", "canal"],
               aggregations=[{"column": "valor", "agg": "sum", "alias": "faturamento"}, {"agg": "count_all"}]),
            _n("gravar", "io.output_data", 600, filename="medicao_ca02", format="parquet", if_exists="replace"),
        ], "edges": [_e("ler", "filtrar"), _e("filtrar", "resumir", "T"), _e("resumir", "gravar")],
    }  # fmt: skip
    juntar = {
        "id": "medicao_join", "name": "Join N × N (054, CA-05)", "nodes": [
            _n("esq", "io.input_data", 0, dataset=arquivos["esquerda"]),
            _n("dir", "io.input_data", 0, dataset=arquivos["direita"]),
            _n("juntar", "transform.join", 200, keys=[{"left": "chave", "right": "chave"}]),
            _n("gravar", "io.output_data", 400, filename="medicao_join", format="parquet", if_exists="replace"),
        ], "edges": [_e("esq", "juntar", "out", "L"), _e("dir", "juntar", "out", "R"), _e("juntar", "gravar", "J")],
    }  # fmt: skip
    return [tipico, parquet, ca02, juntar]


def medir(
    linhas: int, rotulo: str, modo: str = "auto", saidas: Path | None = None, perfil: str = "balanced"
) -> dict[str, Any]:
    os.environ.setdefault("PRODATA_SECRETS_BACKEND", "memory")
    from prodata import __version__
    from prodata.config import Settings
    from prodata.domain.workflow import Workflow
    from prodata.engine.metrics import MemorySampler, process_memory
    from prodata.main import build_services

    dados = Path(tempfile.gettempdir()) / "prodata-medicao"
    arquivos = gerar(dados / "fontes", linhas)
    storage = Path(tempfile.mkdtemp(prefix="prodata-medicao-"))
    services = build_services(Settings(storage_dir=storage))
    from prodata.engine import profiles
    from prodata.engine.cache import total_memory

    services.cache.set_limit(
        profiles.results_memory(perfil, total_memory())
    )  # a memória do perfil (spec 054)
    nomes: dict[str, str] = {}
    for chave, caminho in arquivos.items():
        shutil.copy2(caminho, services.settings.datasets_dir / caminho.name)
        nomes[chave] = caminho.name
    resultado: dict[str, Any] = {
        "versao": __version__, "rotulo": rotulo, "linhas": linhas, "modo": modo, "perfil": perfil,
        "quando": time.strftime("%Y-%m-%d %H:%M"),
        "computador": {"sistema": platform.platform(), "processador": platform.processor(), "nucleos": os.cpu_count(),
                       "python": sys.version.split()[0], "polars": pl.__version__},
        "fluxos": [],
    }  # fmt: skip
    with MemorySampler() as sampler:
        for raw in fluxos(nomes):
            wf = Workflow.model_validate({**raw, "execution": {"mode": modo, "profile": perfil}})
            services.cache.prune(wf.id, set())  # sempre a frio: nada guardado de antes
            sampler.start()
            report = services.runner.run(wf)
            leitura = sampler.stop()
            caixas = {k: {"status": r.status, "ms": r.elapsed_ms, "motor": r.extra.get("motor")}
                      for k, r in report.node_results.items()}  # fmt: skip
            erros = {k: r.error for k, r in report.node_results.items() if r.status == "error"}
            resultado["fluxos"].append({
                "id": wf.id, "nome": wf.name, "total_ms": report.total_elapsed_ms, "pico_mb": round(leitura.peak_bytes / 2**20, 1),
                "subiu_mb": round(leitura.peak_delta / 2**20, 1), "cpu_s": round(leitura.cpu_s, 2), "caixas": caixas, "erros": erros,
            })  # fmt: skip
            if saidas is not None:  # a tabela gravada, para comparar os modos
                saidas.mkdir(parents=True, exist_ok=True)
                for gravado in services.settings.exports_dir.glob(f"{wf.id}*.parquet"):
                    shutil.copy2(gravado, saidas / gravado.name)
    resultado["memoria_final_mb"] = round(process_memory() / 2**20, 1)
    shutil.rmtree(storage, ignore_errors=True)
    return resultado


def comparar(atual: dict[str, Any], antes_path: Path) -> list[str]:
    antes = {f["id"]: f for f in json.loads(antes_path.read_text(encoding="utf-8"))["fluxos"]}
    piorou = []
    for f in atual["fluxos"]:
        b = antes.get(f["id"])
        if not b:
            continue
        for chave, nome in (("total_ms", "tempo"), ("pico_mb", "pico de memória")):
            if b[chave] and f[chave] > b[chave] * (1 + WORSE):
                piorou.append(
                    f"{f['nome']}: {nome} de {b[chave]} para {f[chave]} (+{(f[chave] / b[chave] - 1) * 100:.0f}%)"
                )
    return piorou


def _same(a: pl.DataFrame, b: pl.DataFrame) -> bool:
    """A mesma tabela, a menos da ordem das linhas e do último dígito das somas de decimais (a soma em paralelo
    muda a ordem das parcelas: diferença relativa perto de 1e-15)."""
    from polars.testing import assert_frame_equal

    keys = [c for c, dtype in a.schema.items() if not dtype.is_float()]
    try:
        assert_frame_equal(a.sort(keys), b.sort(keys), check_exact=False, rel_tol=1e-9)
    except AssertionError:
        return False
    return True


CA02_LINHAS = (10_000_000, 30_000_000)


CA02_SUBIDA_MB = 300


def crescimento(rotulo: str) -> tuple[float, str] | None:
    """CA-02 da spec 053: quantos MB a memória do grande volume sobe de 10 mi para 30 mi de linhas (as duas medições
    gravadas); com o aviso, se passar de 300 MB."""
    arquivos = [OUT / f"{rotulo}-{n // 1000}k-modos.json" for n in CA02_LINHAS]
    if not all(a.is_file() for a in arquivos):
        return None
    menor, maior = (json.loads(a.read_text(encoding="utf-8"))["ca02_mb"]["grande"] for a in arquivos)
    subiu = round(maior - menor, 1)
    return subiu, (
        f"CA-02: de 10 mi para 30 mi, o grande volume subiu {subiu} MB, não menos de {CA02_SUBIDA_MB} MB"
        if subiu >= CA02_SUBIDA_MB
        else ""
    )


def ambos(linhas: int, rotulo: str) -> tuple[dict[str, Any], list[str]]:
    """Os dois modos, cada um num processo separado; as tabelas gravadas comparadas e o CA-02 conferido."""
    import subprocess

    pasta = Path(tempfile.mkdtemp(prefix="prodata-modos-"))
    por_modo: dict[str, dict[str, Any]] = {}
    for modo in ("memory", "large"):
        destino = pasta / f"{modo}.json"
        subprocess.run(  # noqa: S603
            [sys.executable, __file__, "--linhas", str(linhas), "--rotulo", rotulo, "--modo", modo,
             "--json", str(destino), "--saidas", str(pasta / modo)],
            check=False,
        )  # fmt: skip
        por_modo[modo] = json.loads(destino.read_text(encoding="utf-8"))
    avisos = []
    for gravado in sorted((pasta / "memory").glob("*.parquet")):
        outro = pasta / "large" / gravado.name
        if not outro.is_file() or not _same(pl.read_parquet(gravado), pl.read_parquet(outro)):
            avisos.append(f"{gravado.name}: a tabela do grande volume é diferente da do modo memória")
    memoria = {f["id"]: f for f in por_modo["memory"]["fluxos"]}
    grande = {f["id"]: f for f in por_modo["large"]["fluxos"]}
    ca02 = (grande["medicao_ca02"]["subiu_mb"], memoria["medicao_ca02"]["subiu_mb"])
    if linhas >= CA02_LINHAS[1] and not ca02[0] < ca02[1] / 10:
        avisos.append(
            f"CA-02: o grande volume subiu {ca02[0]} MB, não menos de 1/10 dos {ca02[1]} MB do modo memória"
        )
    shutil.rmtree(pasta, ignore_errors=True)
    return {"rotulo": rotulo, "linhas": linhas, "modos": por_modo, "ca02_mb": {"grande": ca02[0], "memoria": ca02[1]},
            "avisos": avisos}, avisos  # fmt: skip


def perfis(linhas: int, rotulo: str) -> tuple[dict[str, Any], list[str]]:
    """Os três perfis, cada um num processo; as tabelas gravadas comparadas; o CA-05 (o Join no DuckDB na Alta
    performance) e o CA-06 (o pico no Baixo consumo abaixo de 1/8 da RAM) conferidos."""
    import subprocess

    from prodata.engine.cache import total_memory

    pasta = Path(tempfile.mkdtemp(prefix="prodata-perfis-"))
    por_perfil: dict[str, dict[str, Any]] = {}
    for perfil in ("balanced", "high", "low"):
        destino = pasta / f"{perfil}.json"
        subprocess.run(  # noqa: S603
            [sys.executable, __file__, "--linhas", str(linhas), "--rotulo", rotulo, "--perfil", perfil,
             "--json", str(destino), "--saidas", str(pasta / perfil)],
            check=False,
        )  # fmt: skip
        por_perfil[perfil] = json.loads(destino.read_text(encoding="utf-8"))
    avisos = []
    for gravado in sorted((pasta / "balanced").glob("*.parquet")):
        for outro in ("high", "low"):
            other = pasta / outro / gravado.name
            if not other.is_file() or not _same(pl.read_parquet(gravado), pl.read_parquet(other)):
                avisos.append(f"{gravado.name}: a tabela no perfil {outro} é diferente da do Equilibrado")
    alta = {f["id"]: f for f in por_perfil["high"]["fluxos"]}
    motor = (alta["medicao_join"]["caixas"]["juntar"].get("motor") or {}).get("nome")
    if motor != "DuckDB":
        avisos.append(f"CA-05: o Join na Alta performance rodou em {motor or 'Polars'}, não no DuckDB")
    baixo = max(f["pico_mb"] for f in por_perfil["low"]["fluxos"])
    oitavo = round(total_memory() / 8 / 2**20, 1)
    if not baixo < oitavo:
        avisos.append(
            f"CA-06: o pico no Baixo consumo foi {baixo} MB, não abaixo de 1/8 da RAM ({oitavo} MB)"
        )
    shutil.rmtree(pasta, ignore_errors=True)
    return {"rotulo": rotulo, "linhas": linhas, "perfis": por_perfil, "ca06": {"pico_mb": baixo, "oitavo_mb": oitavo},
            "avisos": avisos}, avisos  # fmt: skip


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_: None)(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--linhas", type=int, default=1_000_000)
    parser.add_argument("--rotulo", default="0.9.7-base")
    parser.add_argument("--comparar", type=Path, default=None, help="medição anterior para comparar")
    parser.add_argument("--modo", choices=["auto", "memory", "large", "ambos", "perfis"], default="auto")
    parser.add_argument("--perfil", choices=["balanced", "high", "low"], default="balanced")
    parser.add_argument("--json", type=Path, default=None, help=argparse.SUPPRESS)  # usado pelo --modo ambos
    parser.add_argument("--saidas", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.modo == "ambos":
        junto, avisos = ambos(args.linhas, args.rotulo)
        OUT.mkdir(parents=True, exist_ok=True)
        destino = OUT / f"{args.rotulo}-{args.linhas // 1000}k-modos.json"
        destino.write_text(json.dumps(junto, ensure_ascii=False, indent=2), encoding="utf-8")
        for modo, dados in junto["modos"].items():
            for f in dados["fluxos"]:
                print(f"[{modo}] {f['nome']}: {f['total_ms'] / 1000:.2f} s · subiu {f['subiu_mb']} MB · CPU {f['cpu_s']} s"
                      + (f" · ERROS {f['erros']}" if f["erros"] else ""))  # fmt: skip
        print(
            f"CA-02: grande volume {junto['ca02_mb']['grande']} MB contra {junto['ca02_mb']['memoria']} MB no modo memória"
        )
        if (cresceu := crescimento(args.rotulo)) is not None:
            print(f"CA-02: de 10 mi para 30 mi, o grande volume subiu {cresceu[0]} MB")
            avisos += [cresceu[1]] if cresceu[1] else []
        print("\n".join(avisos) if avisos else "Mesmas tabelas nos dois modos; CA-02 cumprido.")
        print(f"Gravado: {destino}")
        return 1 if avisos else 0
    if args.modo == "perfis":
        junto, avisos = perfis(args.linhas, args.rotulo)
        OUT.mkdir(parents=True, exist_ok=True)
        destino = OUT / f"{args.rotulo}-{args.linhas // 1000}k-perfis.json"
        destino.write_text(json.dumps(junto, ensure_ascii=False, indent=2), encoding="utf-8")
        for perfil, dados in junto["perfis"].items():
            for f in dados["fluxos"]:
                print(f"[{perfil}] {f['nome']}: {f['total_ms'] / 1000:.2f} s · pico {f['pico_mb']} MB (+{f['subiu_mb']})"
                      + (f" · ERROS {f['erros']}" if f["erros"] else ""))  # fmt: skip
        print("\n".join(avisos) if avisos else "Mesmas tabelas nos três perfis; CA-05 e CA-06 cumpridos.")
        print(f"Gravado: {destino}")
        return 1 if avisos else 0
    modo = "auto" if args.modo == "perfis" else args.modo
    resultado = medir(args.linhas, args.rotulo, modo, args.saidas, args.perfil)
    if args.json is not None:
        args.json.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    destino = OUT / f"{args.rotulo}-{args.linhas // 1000}k.json"  # a versão do programa vai dentro
    destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in resultado["fluxos"]:
        print(f"{f['nome']}: {f['total_ms'] / 1000:.2f} s · pico {f['pico_mb']} MB (+{f['subiu_mb']}) · CPU {f['cpu_s']} s"
              + (f" · ERROS {f['erros']}" if f["erros"] else ""))  # fmt: skip
    print(f"Gravado: {destino}")
    if args.comparar:
        piorou = comparar(resultado, args.comparar)
        print("Piorou mais de 10%:" if piorou else "Nada piorou mais de 10%.")
        for linha in piorou:
            print(f"  {linha}")
        return 1 if piorou else 0
    return 1 if any(f["erros"] for f in resultado["fluxos"]) else 0


if __name__ == "__main__":
    sys.exit(main())
