"""Mede, num processo limpo, quanto a memória sobe ao ler uma página ordenada (com o perfil) ou só o perfil de um
resultado do grande volume no disco (spec 053, T05), pelo mesmo caminho da tela (``ResultCache`` e ``results``).
Uso: ``python tests/medir_tela.py pagina|perfil LINHAS PASTA``; imprime os bytes."""

from __future__ import annotations

import sys
from pathlib import Path

import polars as pl

from prodata.engine import results
from prodata.engine.cache import ResultCache
from prodata.engine.metrics import MemorySampler

WF, NODE = "medir", "caixa"


def main() -> None:
    kind, rows, folder = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
    cache = ResultCache(folder / f"cache_{rows}")
    path = cache.table_path(WF, NODE, "out")
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        # Contar os valores diferentes guarda os valores diferentes: aqui eles não crescem com a tabela (o código
        # repete, como o de um cliente), para medir a leitura, e não essa contagem.
        n = pl.int_range(0, rows)
        pl.LazyFrame().select(
            (n % 200_000).alias("cliente"),
            pl.format("U{}", n % 4).alias("uf"),
            ((n * 7919) % 100_003 / 10).alias("valor"),
            pl.format("linha {}", n % 5000).alias("obs"),
        ).sink_ipc(path, compression="zstd")
    cache.put_written(
        WF, NODE, ["out"], fingerprint="x", extra={}, elapsed_ms=1.0, port_bytes={"out": 0}, summary=None
    )
    sampler = MemorySampler()
    sampler.start()
    if kind == "pagina":
        results.page(cache, WF, NODE, "out", sort_col="valor", sort_desc=True, limit=50)
    else:
        cache.profile(WF, NODE, "out")
    print(sampler.stop().peak_delta)


if __name__ == "__main__":
    main()
