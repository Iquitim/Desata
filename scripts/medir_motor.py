"""Medição de referência do motor (spec 051, RF-5161, RF-5162): o "antes e depois" de cada spec de desempenho.

    uv run python scripts/medir_motor.py                       # 1 mi de linhas, rótulo "0.9.7-base"
    uv run python scripts/medir_motor.py --linhas 10000000 --rotulo depois-053
    uv run python scripts/medir_motor.py --comparar docs/desempenho/0.9.7-base.json

Gera dados fixos (sementes fixas, fora do repositório, numa pasta temporária), monta fluxos típicos por código e mede
cada um com o executor do programa: tempo total, pico de memória e CPU, e o tempo de cada caixa. Grava em
``docs/desempenho/<rótulo>-<milhares de linhas>k.json`` (a versão do programa vai dentro). Com ``--comparar``, aponta o que piorou mais de 10%.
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
    return {"vendas_csv": vendas_csv, "vendas_pq": vendas_pq, "produtos": produtos}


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
    return [tipico, parquet]


def medir(linhas: int, rotulo: str) -> dict[str, Any]:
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
    nomes: dict[str, str] = {}
    for chave, caminho in arquivos.items():
        shutil.copy2(caminho, services.settings.datasets_dir / caminho.name)
        nomes[chave] = caminho.name
    resultado: dict[str, Any] = {
        "versao": __version__, "rotulo": rotulo, "linhas": linhas, "quando": time.strftime("%Y-%m-%d %H:%M"),
        "computador": {"sistema": platform.platform(), "processador": platform.processor(), "nucleos": os.cpu_count(),
                       "python": sys.version.split()[0], "polars": pl.__version__},
        "fluxos": [],
    }  # fmt: skip
    with MemorySampler() as sampler:
        for raw in fluxos(nomes):
            wf = Workflow.model_validate(raw)
            services.cache.prune(wf.id, set())  # sempre a frio: nada guardado de antes
            sampler.start()
            report = services.runner.run(wf)
            leitura = sampler.stop()
            caixas = {k: {"status": r.status, "ms": r.elapsed_ms} for k, r in report.node_results.items()}
            erros = {k: r.error for k, r in report.node_results.items() if r.status == "error"}
            resultado["fluxos"].append({
                "id": wf.id, "nome": wf.name, "total_ms": report.total_elapsed_ms, "pico_mb": round(leitura.peak_bytes / 2**20, 1),
                "subiu_mb": round(leitura.peak_delta / 2**20, 1), "cpu_s": round(leitura.cpu_s, 2), "caixas": caixas, "erros": erros,
            })  # fmt: skip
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


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_: None)(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--linhas", type=int, default=1_000_000)
    parser.add_argument("--rotulo", default="0.9.7-base")
    parser.add_argument("--comparar", type=Path, default=None, help="medição anterior para comparar")
    args = parser.parse_args()
    resultado = medir(args.linhas, args.rotulo)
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
