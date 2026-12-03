"""A saída lida lote a lote, para a tela (spec 053, RF-5316): Resultado, Perfil e valores distintos.

Do disco, o ``pyarrow`` lê um lote do Arrow por vez (os lotes que a gravação já deixa no arquivo), só com as colunas
pedidas; da memória, fatias da tabela. As contas juntam os resultados de cada lote, as mesmas para as duas origens.
O motor em partes do Polars não serve aqui: medido, o ``scan_ipc`` num Arrow comprimido descomprime as colunas
inteiras, e as agregações dele crescem com a tabela.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import polars as pl
import pyarrow as pa

BATCH_ROWS = 100_000  # fatias da tabela que está na memória (do disco, os lotes do próprio arquivo)


@dataclass(frozen=True)
class Parts:
    """Uma saída que se lê lote a lote: a tabela na memória ou o Arrow do disco, com um filtro opcional."""

    frame: pl.DataFrame | None
    path: Path | None
    schema: pl.Schema
    predicate: pl.Expr | None = None

    @classmethod
    def of(cls, frame: pl.DataFrame) -> Parts:
        return cls(frame, None, frame.schema)

    @classmethod
    def on_disk(cls, path: Path) -> Parts:
        """Lê só o esquema agora (um arquivo que não abre dá erro aqui)."""
        with pa.OSFile(str(path), "rb") as handle:
            empty = pl.from_arrow(pa.ipc.open_file(handle).schema.empty_table())
        assert isinstance(empty, pl.DataFrame)
        return cls(None, path, empty.schema)

    @property
    def columns(self) -> list[str]:
        return self.schema.names()

    def where(self, predicate: pl.Expr) -> Parts:
        """As mesmas partes, só com as linhas que passam."""
        both = predicate if self.predicate is None else self.predicate & predicate
        return Parts(self.frame, self.path, self.schema, both)

    def total_rows(self) -> int:
        """As linhas antes do filtro, sem ler os dados (do disco, pelos metadados)."""
        if self.frame is not None:
            return self.frame.height
        assert self.path is not None
        with pa.OSFile(str(self.path), "rb") as handle:
            return int(pa.ipc.open_file(handle).count_rows())

    def batches(self, columns: list[str] | None = None) -> Iterator[pl.DataFrame]:
        """Os lotes, só com ``columns`` (todas, sem dizer) e só com as linhas que passam no filtro."""
        wanted = self.columns if columns is None else columns
        needed = wanted
        if self.predicate is not None:
            extra = [c for c in dict.fromkeys(self.predicate.meta.root_names()) if c not in wanted]
            needed = [*wanted, *extra]
        for raw in self._raw(needed):
            yield raw if self.predicate is None else raw.filter(self.predicate).select(wanted)

    def _raw(self, columns: list[str]) -> Iterator[pl.DataFrame]:
        if self.frame is not None:
            yield from self.frame.select(columns).iter_slices(BATCH_ROWS)
            return
        assert self.path is not None
        with pa.OSFile(str(self.path), "rb") as handle:
            reader = pa.ipc.open_file(handle)
            for i in range(reader.num_record_batches):
                frame = pl.from_arrow(reader.get_batch(i).select(columns))
                assert isinstance(frame, pl.DataFrame)
                yield frame


def page(
    parts: Parts, offset: int, limit: int, sort_col: str | None, descending: bool
) -> tuple[pl.DataFrame, int]:
    """As linhas da página e quantas linhas passam no filtro. Com ordem, cada lote entrega os melhores candidatos e
    fica guardado só o que cabe até o fim da página; os empates ficam na ordem de chegada, como o ``sort`` com
    ``maintain_order`` na memória."""
    keep = offset + limit
    if not sort_col:
        found, rows, pieces = 0, 0, []
        for batch in parts.batches():
            start = max(0, offset - found)
            if start < batch.height and rows < limit:
                piece = batch.slice(start, limit - rows)
                pieces.append(piece)
                rows += piece.height
            found += batch.height
            if parts.predicate is None and rows >= limit:  # sem filtro, o total vem dos metadados
                return pl.concat(pieces), parts.total_rows()
        return (pl.concat(pieces) if pieces else parts.schema.to_frame()), found
    best: pl.DataFrame | None = None
    found = 0
    for batch in parts.batches():
        found += batch.height
        # os candidatos de antes vêm na frente: com a ordenação estável, os empates ficam na ordem de chegada
        joined = batch if best is None else pl.concat([best, batch])
        best = joined.sort(sort_col, descending=descending, nulls_last=True, maintain_order=True).head(keep)
    if best is None:
        return parts.schema.to_frame(), 0
    return best.slice(offset, limit), found


class Counter:
    """Contagem de valores juntada de tempos em tempos (guarda os valores diferentes, nunca a tabela)."""

    def __init__(self) -> None:
        self._pieces: list[pl.DataFrame] = []
        self._rows = 0
        self._merged = 0

    def add(self, values: pl.Series) -> None:
        counts = values.rename("v").value_counts(name="c")
        self._pieces.append(counts)
        self._rows += counts.height
        if self._rows > max(2 * self._merged, BATCH_ROWS):
            self._merge()

    def _merge(self) -> None:
        if len(self._pieces) > 1:
            self._pieces = [pl.concat(self._pieces).group_by("v").agg(pl.col("c").sum())]
        self._merged = self._rows = self._pieces[0].height if self._pieces else 0

    def result(self) -> pl.DataFrame:
        """Valor e contagem (o vazio entra como um valor)."""
        self._merge()
        return (
            self._pieces[0]
            if self._pieces
            else pl.DataFrame({"v": [], "c": []}, schema={"v": pl.Null, "c": pl.UInt32})
        )
