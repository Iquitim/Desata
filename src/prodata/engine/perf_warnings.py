"""Avisos de desempenho (spec 051, RF-5141..5146): cada um com o critério escrito, o número e a sugestão.

Nada é heurística escondida: os limites estão aqui, em constantes nomeadas, e no guia numa tabela. A tela mostra o
aviso no verso da caixa, no painel de desempenho e no Log.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence

from prodata.domain.execution import ExecutionReport, PerfWarning
from prodata.domain.workflow import Workflow

MULTIPLY_FACTOR = 2.0  # saída com mais de 2× as linhas da maior entrada…
MULTIPLY_MIN_EXTRA = 100_000  # …e pelo menos 100 mil linhas a mais
DOMINANT_SHARE = 0.5  # uma caixa com mais de 50% do tempo do fluxo…
DOMINANT_MIN_MS = 2_000  # …e mais de 2 s
MEMORY_SHARE = 0.8  # pico do programa acima de 80% do limite de memória dos resultados
SLOWER_FACTOR = 2.0  # execução com mais de 2× a mediana das últimas execuções…
SLOWER_MIN_EXTRA_MS = 5_000  # …e mais de 5 s a mais
SLOWER_HISTORY = 5  # as últimas 5

_MULTIPLY_HINT = "Confira a chave: valores repetidos nos dois lados multiplicam as linhas. Tire os repetidos antes, com Unique."
_MULTIPLY_HINTS = {
    "transform.join_multi": "Confira a chave: um valor repetido em mais de uma entrada multiplica as linhas. Tire os repetidos antes, com Unique.",
    "transform.union": "Saíram mais linhas do que a soma das entradas: confira o que chega no Union.",
}

_fmt = lambda n: f"{n:,.0f}".replace(",", ".")  # noqa: E731 (número inteiro no padrão brasileiro)


def _dec(value: float) -> str:
    """Uma casa decimal com a vírgula brasileira (3,0; 2,5)."""
    return f"{value:.1f}".replace(".", ",")


def _mb(n: int) -> str:
    return f"{n / 2**30:.1f} GB".replace(".", ",") if n >= 2**30 else f"{n / 2**20:.0f} MB"


STACKING = frozenset(
    {"transform.union"}
)  # empilham as entradas: a saída é a soma delas, e isso não é multiplicar


def _inputs(workflow: Workflow, report: ExecutionReport, node_id: str) -> list[int]:
    rows = []
    for edge in workflow.edges:
        if edge.target == node_id and (src := report.node_results.get(edge.source)):
            anchor = src.anchors.get(edge.source_handle)
            if anchor is not None and anchor.kind == "data":
                rows.append(anchor.row_count)
    return rows


def rows_baseline(node_type: str, inputs: Sequence[int]) -> int:
    """Com o que comparar a saída para dizer que multiplicou: a soma das entradas no Union (empilha), a maior nas
    outras (o Join e o Multiple Join multiplicam pela chave repetida)."""
    return (sum(inputs) if node_type in STACKING else max(inputs, default=0)) if inputs else 0


def check(
    report: ExecutionReport, workflow: Workflow, memory_limit: int, previous_totals: Sequence[float] = ()
) -> list[PerfWarning]:
    """Os avisos desta execução. ``previous_totals``: tempo total das execuções anteriores (histórico, RF-5145)."""
    out: list[PerfWarning] = []
    names = {n.id: n.label or n.type for n in workflow.nodes}
    types = {n.id: n.type for n in workflow.nodes}
    executed = {k: r for k, r in report.node_results.items() if r.status == "executed"}
    total = report.total_elapsed_ms
    for node_id, result in executed.items():
        m = result.metrics
        # a maior tabela que saiu, não a soma das portas: a saída U do Join repete L, J e R empilhadas
        rows_out = max((a.row_count for a in result.anchors.values() if a.kind == "data"), default=0)
        biggest = rows_baseline(types.get(node_id, ""), _inputs(workflow, report, node_id))
        if biggest and rows_out > MULTIPLY_FACTOR * biggest and rows_out - biggest >= MULTIPLY_MIN_EXTRA:
            out.append(PerfWarning(
                kind="multiplicou", node_id=node_id, numbers={"entrada": biggest, "saida": rows_out},
                text=f"{names[node_id]}: as linhas se multiplicaram ({_fmt(biggest)} → {_fmt(rows_out)}, {_dec(rows_out / biggest)}×).",
                hint=_MULTIPLY_HINTS.get(types.get(node_id, ""), _MULTIPLY_HINT),
            ))  # fmt: skip
        if total and result.elapsed_ms > DOMINANT_SHARE * total and result.elapsed_ms > DOMINANT_MIN_MS:
            out.append(PerfWarning(
                kind="dominante", node_id=node_id, numbers={"ms": result.elapsed_ms, "total_ms": total},
                text=f"{names[node_id]} levou {result.elapsed_ms / total:.0%} do tempo do fluxo ({_dec(result.elapsed_ms / 1000)} s).",
                hint="Filtre ou resuma antes desta caixa, ou ponha um ponto de cache antes dela para não refazer o que vem antes.",
            ))  # fmt: skip
        if m is not None and m.spilled:
            out.append(PerfWarning(
                kind="disco", node_id=node_id, numbers={"bytes": sum(p.bytes for p in m.ports.values())},
                text=f"O resultado de {names[node_id]} ({_mb(sum(p.bytes for p in m.ports.values()))}) foi para o disco para liberar memória.",
                hint="Normal em tabelas grandes: ele volta do disco quando alguém precisa. Um ponto de cache evita refazer a caixa.",
            ))  # fmt: skip
    peaks = [r.metrics.peak_bytes for r in executed.values() if r.metrics]
    if peaks and memory_limit and max(peaks) > MEMORY_SHARE * memory_limit:
        out.append(PerfWarning(
            kind="memoria", node_id=None, numbers={"pico": max(peaks), "limite": memory_limit},
            text=f"O programa chegou a {_mb(max(peaks))}, perto do limite de memória dos resultados ({_mb(memory_limit)}).",
            hint="Filtre as linhas e escolha as colunas logo depois de ler, ou use o modo grande volume.",
        ))  # fmt: skip
    return out + slower_than_usual(report, previous_totals)


def slower_than_usual(report: ExecutionReport, previous_totals: Sequence[float]) -> list[PerfWarning]:
    """RF-5145: mais de 2× a mediana das últimas 5 execuções e mais de 5 s a mais (precisa de 2 anteriores)."""
    total = report.total_elapsed_ms
    recent = list(previous_totals)[-SLOWER_HISTORY:]
    if len(recent) < 2:
        return []
    median = statistics.median(recent)
    if not (total > SLOWER_FACTOR * median and total - median > SLOWER_MIN_EXTRA_MS):
        return []
    return [PerfWarning(
        kind="mais_lenta", node_id=None, numbers={"ms": total, "mediana_ms": median},
        text=f"Esta execução levou {_dec(total / 1000)} s, {_dec(total / median)}× a mediana das últimas ({_dec(median / 1000)} s).",
        hint="Veja o que mudou: uma fonte maior, uma caixa nova ou outra execução ao mesmo tempo.",
    )]  # fmt: skip
