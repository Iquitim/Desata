"""Multiple Join (spec 060, RF-6051..6057): junta 2 a 10 tabelas pela mesma chave, com a entrada num ponto só.

A #1 é a base. As outras entram uma a uma, como Joins em corrente com a mesma chave: só as chaves que estão em todas
(joins internos), tudo da base (joins à esquerda) ou tudo de todas (full outer, com a chave preenchida pela primeira
entrada que tem o valor). A chave aparece uma vez só; coluna com o mesmo nome em mais de uma entrada ganha o prefixo
da entrada. O plano dos nomes (``plan_names``) é o mesmo na memória, no grande volume e no SQL, e a tela repete a conta
para mostrar o que vai ser renomeado antes de executar.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Literal

import polars as pl
from pydantic import BaseModel, Field

from prodata.engine.sql.fragment import Fragment, SqlContext, join_list, q, sql_for
from prodata.forms import ui
from prodata.nodes.base import (
    LazyOutput,
    NodeContext,
    NodeOutput,
    Port,
    ToolConfig,
    group_ports,
    in_group,
    lazy_of,
    tool,
)
from prodata.nodes.combine import _count, multiplication
from prodata.nodes.prep import SelectField, apply_select, apply_select_lazy
from prodata.nodes.prep_sql import select_items

MAX_JOIN_INPUTS = 10
KEEP_LABELS = {
    "all": "Só as chaves que estão em todas (como joins internos)",
    "base": "Tudo da base, a #1 (como joins à esquerda)",
    "any": "Tudo de todas (como um full outer join)",
}
_HOW: dict[str, Literal["inner", "left", "full"]] = {"all": "inner", "base": "left", "any": "full"}


class MultiKey(BaseModel):
    """Uma parte da chave: a coluna de cada entrada, na ordem das entradas (#1, #2…). Vazio = o nome da #1."""

    columns: list[str] = Field(default_factory=list)


class MultiJoinConfig(ToolConfig):
    keys: list[MultiKey] = Field(
        default_factory=lambda: [MultiKey()],
        title="Chave",
        description="Uma linha por parte da chave e uma coluna por entrada. Ao ligar, a coluna com o mesmo nome em "
        "todas as entradas é sugerida.",
        json_schema_extra=ui(widget="multi_keys"),
    )
    keep: Literal["all", "base", "any"] = Field(
        "all", title="O que fica", json_schema_extra=ui(labels=KEEP_LABELS)
    )
    # Select embutido (como no Join, spec 019): manter, renomear, converter e ordenar as colunas do resultado.
    fields: list[SelectField] = Field(
        default_factory=list,
        title="Colunas do resultado",
        description="Colunas não listadas são mantidas como estão.",
        json_schema_extra=ui(widget="select_columns", source="join_multi"),
    )
    order: list[str] = Field(default_factory=list, title="Ordem", json_schema_extra=ui(widget="hidden"))
    prefixes: list[str] = Field(
        default_factory=list,
        title="Prefixos das colunas repetidas",
        description="Um por entrada, na ordem. Vazio = o nome curto da caixa ligada (a #1, a base, fica sem prefixo).",
        json_schema_extra=ui(widget="group_prefixes", group="Avançado"),
    )
    allow_multiply: bool = Field(
        False,
        title="Repetição da chave é esperada",
        description="Sem isso, a caixa avisa quando a chave repete numa entrada (fora a base) e as linhas se multiplicam.",
        json_schema_extra=ui(group="Avançado"),
    )


# ------------------------------------------------------------------ plano dos nomes


def short_prefix(label: str, k: int) -> str:
    """``Metas do mês`` → ``metas_do_mes_``: até 12 letras, sem acento; sem letras, ``t3_``."""
    plain = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:12].strip("_")
    return f"{slug or f't{k}'}_"


@dataclass(frozen=True)
class NamePlan:
    """Para cada entrada: as colunas da chave (na ordem das partes) e o nome que cada coluna leva no resultado."""

    keys: list[list[str]]
    renames: list[dict[str, str]]
    canonical: list[str]  # nome da chave no resultado (o da #1)

    def output(self, columns: list[list[str]]) -> list[str]:
        """As colunas do resultado, na ordem: as da #1 e depois as de cada entrada, sem as chaves repetidas."""
        out: list[str] = []
        for i, cols in enumerate(columns):
            skip = set(self.keys[i]) if i else set()
            out += [self.renames[i][c] for c in cols if c not in skip]
        return out


def plan_names(columns: list[list[str]], labels: list[str], cfg: MultiJoinConfig) -> NamePlan:
    """Chaves de cada entrada (vazio = o nome da #1) e os prefixos das colunas repetidas (RF-6052, RF-6054)."""
    parts = [k for k in cfg.keys if any(c.strip() for c in k.columns)]
    if not parts:
        raise ValueError("Escolha a chave: a coluna que liga as tabelas.")
    canonical = [k.columns[0].strip() if k.columns and k.columns[0].strip() else "" for k in parts]
    if not all(canonical):
        raise ValueError("Escolha a coluna da chave na entrada #1, a base.")
    keys: list[list[str]] = []
    for i, cols in enumerate(columns):
        mine = [(k.columns[i].strip() if i < len(k.columns) and k.columns[i].strip() else canonical[j])
                for j, k in enumerate(parts)]  # fmt: skip
        if missing := [c for c in mine if c not in cols]:
            raise ValueError(
                f"A chave [{missing[0]}] não existe na entrada #{i + 1} ({labels[i]}). Escolha a coluna dela na chave."
            )
        keys.append(mine)
    # Coluna (fora a chave) presente em mais de uma entrada; a chave da #1 conta como presente na base.
    seen = Counter(c for i, cols in enumerate(columns) for c in set(cols) - (set(keys[i]) if i else set()))
    used_prefixes: set[str] = set()
    renames: list[dict[str, str]] = []
    taken: set[str] = set()
    for i, cols in enumerate(columns):
        custom = cfg.prefixes[i].strip() if i < len(cfg.prefixes) else ""
        prefix = custom or ("" if i == 0 else short_prefix(labels[i], i + 1))
        if prefix and prefix in used_prefixes:
            prefix = f"{prefix.rstrip('_')}{i + 1}_"
        used_prefixes.add(prefix)
        mapping: dict[str, str] = {}
        for c in cols:
            if i and c in keys[i]:
                mapping[c] = canonical[keys[i].index(c)]
                continue
            name = f"{prefix}{c}" if prefix and seen[c] > 1 else c
            while name in taken:
                name = f"{name}_{i + 1}"
            mapping[c] = name
            taken.add(name)
        renames.append(mapping)
    return NamePlan(keys, renames, canonical)


# ------------------------------------------------------------------ execução


def _family(dtype: pl.DataType) -> str:
    if dtype.is_numeric():
        return "número"
    if dtype.is_temporal():
        return "data"
    if dtype == pl.Boolean:
        return "verdadeiro/falso"
    return "texto" if dtype in (pl.String, pl.Categorical) else str(dtype)


def _key_types(schemas: list[pl.Schema], plan: NamePlan, labels: list[str]) -> list[pl.DataType]:
    """O tipo de cada parte da chave no resultado: números juntos viram o maior (decimal, se algum for), datas o da
    #1. Texto com número, ou data com texto, para a caixa com as entradas e as colunas nomeadas (RF-6052)."""
    out: list[pl.DataType] = []
    for j, canonical in enumerate(plan.canonical):
        types = [schemas[i][plan.keys[i][j]] for i in range(len(schemas))]
        base = types[0]
        for i, mine in enumerate(types[1:], start=1):
            same_family = (base.is_numeric() and mine.is_numeric()) or (
                base.is_temporal() and mine.is_temporal()
            )
            if mine != base and not same_family:
                raise ValueError(
                    f"A chave [{canonical}] é {_family(base)} em #1 ({labels[0]}) e [{plan.keys[i][j]}] é "
                    f"{_family(mine)} em #{i + 1} ({labels[i]}): converta uma delas antes, com o Select (Tipo)."
                )
        if all(t == base for t in types):
            out.append(base)
        elif base.is_numeric():
            out.append(pl.Float64() if any(t.is_float() for t in types) else pl.Int64())
        else:
            out.append(base)
    return out


def _aligned(frames: list[pl.LazyFrame], plan: NamePlan, labels: list[str]) -> list[pl.LazyFrame]:
    """Cada entrada com a chave no nome e no tipo do resultado e os prefixos aplicados."""
    schemas = [f.collect_schema() for f in frames]
    types = _key_types(schemas, plan, labels)
    out = []
    for i, frame in enumerate(frames):
        casts = [
            pl.col(col).cast(types[j]) for j, col in enumerate(plan.keys[i]) if schemas[i][col] != types[j]
        ]
        frame = frame.with_columns(casts) if casts else frame
        out.append(frame.rename(plan.renames[i]))
    return out


def _chain(frames: list[pl.LazyFrame], keys: list[str], keep: str) -> list[pl.LazyFrame]:
    """O resultado depois de cada junção (o último é o final); a #1 é o começo."""
    steps = [frames[0]]
    how = _HOW[keep]
    for frame in frames[1:]:
        steps.append(
            steps[-1].join(
                frame,
                on=keys,
                how=how,
                coalesce=True,
                maintain_order="left_right",
            )
        )
    return steps


def _rows(lf: pl.LazyFrame) -> int:
    return int(lf.select(pl.len()).collect(engine="streaming").item())


def _stats(
    frames: list[pl.LazyFrame],
    steps: list[pl.LazyFrame],
    keys: list[str],
    labels: list[str],
    cfg: MultiJoinConfig,
) -> tuple[dict[str, object], list[str]]:
    """Casaram X de Y por entrada, chaves vazias, multiplicação e entradas sem nada em comum (RF-6055, RF-6056)."""
    present = [f.select(keys).drop_nulls().unique() for f in frames]
    common = present[0]
    for other in present[1:]:
        common = common.join(other, on=keys, how="semi")
    entries: list[dict[str, object]] = []
    warnings: list[str] = []
    for i, frame in enumerate(frames):
        total = _rows(frame)
        nulls = _rows(frame.filter(pl.any_horizontal(pl.col(k).is_null() for k in keys)))
        matched = _rows(frame.join(common, on=keys, how="semi"))
        entry: dict[str, object] = {
            "k": i + 1,
            "label": labels[i],
            "rows": total,
            "matched": matched,
            "null_keys": nulls,
        }
        if i:
            others = pl.concat([p for j, p in enumerate(present) if j != i]).unique()
            if total - nulls and not _rows(frame.join(others, on=keys, how="semi")):
                warnings.append(
                    f"A entrada #{i + 1} ({labels[i]}) não tem nenhuma chave em comum com as outras: confira a chave."
                )
            # As linhas que casaram e quantas viraram, como no Join: sem as que ficam sem par em "tudo da base/de todas".
            before = steps[i - 1]
            inner = before.join(frame, on=keys, how="inner")  # plano: só é contado se a chave repete
            stats = multiplication(before, frame, keys, keys, lambda: _rows(inner))  # noqa: B023 (usado já)
            if stats:
                entry["multiplied"] = stats
                if not cfg.allow_multiply:
                    warnings.append(
                        f"A chave repete em #{i + 1} ({labels[i]}) em {_count(stats['repeated_keys'])} valor(es): "
                        f"{_count(stats['left_rows'])} linhas viraram {_count(stats['joined_rows'])}. Se ela é um "
                        "cadastro, use Unique antes; somas feitas depois contam em dobro. Se é esperado, marque em "
                        "Avançado."
                    )
        if nulls:
            warnings.append(
                f"{_count(nulls)} linha(s) de #{i + 1} ({labels[i]}) com a chave vazia: chave vazia nunca casa."
            )
        entries.append(entry)
    return {"entries": entries, "keys": keys, "keep": cfg.keep}, warnings


def _inputs(ctx: NodeContext, lazy: bool) -> tuple[list[pl.LazyFrame], list[str], list[list[str]]]:
    entries = ctx.lazy_group("in") if lazy else [(p, f.lazy()) for p, f in ctx.group("in")]
    if len(entries) < 2:
        raise ValueError("Ligue ao menos duas tabelas no ponto de entrada.")
    frames = [f for _, f in entries]
    labels = [ctx.label_of(p) for p, _ in entries]
    return frames, labels, [list(f.collect_schema()) for f in frames]


MULTIPLY = 2  # mais de 2× a maior entrada: o mesmo limite do aviso de desempenho (perf_warnings)


def count_steps(aligned: list[pl.LazyFrame], keys: list[str], keep: str) -> list[int]:
    """As linhas depois de cada junção, pela repetição da chave e sem fazer a junção (RF-6059): [#1, #1+#2, …].
    Cada valor da chave conta as linhas dele em cada entrada; quem não casa conta 1 no "tudo da base" e no "tudo de
    todas"; chave vazia nunca casa (no "tudo de todas" ela entra sozinha, uma linha por linha)."""

    def counts(frame: pl.LazyFrame) -> tuple[pl.LazyFrame, int]:
        key_frame = frame.select(keys)
        empty = _rows(key_frame.filter(pl.any_horizontal(pl.col(k).is_null() for k in keys)))
        return key_frame.drop_nulls().group_by(keys).len("n"), empty

    acc, empty = counts(aligned[0])
    extra = 0 if keep == "all" else empty
    steps = [_rows(aligned[0])]
    for frame in aligned[1:]:
        mine, empty = counts(frame)
        mine = mine.rename({"n": "c"})
        if keep == "all":
            acc = acc.join(mine, on=keys, how="inner").select(*keys, n=pl.col("n") * pl.col("c"))
        elif keep == "base":
            acc = acc.join(mine, on=keys, how="left").select(*keys, n=pl.col("n") * pl.col("c").fill_null(1))
        else:
            acc = acc.join(mine, on=keys, how="full", coalesce=True).select(
                *keys, n=pl.col("n").fill_null(1) * pl.col("c").fill_null(1)
            )
            extra += empty
        steps.append(int(acc.select(pl.col("n").sum()).collect().item() or 0) + extra)
    return steps


def estimate(
    tables: list[pl.DataFrame] | list[pl.LazyFrame], labels: list[str], cfg: MultiJoinConfig
) -> dict[str, object]:
    """Quantas linhas vão sair e qual entrada multiplica, antes de executar (RF-6059). ``tables`` na ordem #1, #2…;
    como plano, a tabela que está no disco é lida aos poucos, sem vir inteira para a memória."""
    frames = [t.lazy() for t in tables]
    plan = plan_names([list(f.collect_schema()) for f in frames], labels, cfg)
    aligned = _aligned(frames, plan, labels)
    steps = count_steps(aligned, plan.canonical, cfg.keep)
    sizes = [_rows(f) for f in frames]
    # a entrada que multiplica: a que mais aumenta o resultado em relação ao passo anterior e à própria entrada
    worst = None
    for i in range(1, len(steps)):
        before, after = steps[i - 1], steps[i]
        if after > MULTIPLY * max(before, sizes[i]) and (worst is None or after / max(before, 1) > worst[2]):
            worst = (i + 1, before, after / max(before, 1), after)
    return {
        "rows": steps[-1],
        "steps": steps,
        "sizes": sizes,
        "biggest": max(sizes),
        "multiplied": steps[-1] > MULTIPLY * max(sizes),
        "culprit": {"k": worst[0], "before": worst[1], "after": worst[3]} if worst else None,
    }


def _labels_fingerprint(ctx: NodeContext, cfg: MultiJoinConfig) -> str:
    """O prefixo padrão vem do nome da caixa ligada: renomear a caixa muda o resultado."""
    return "|".join(f"{p}={ctx.label_of(p)}" for p in in_group(ctx.input_labels, "in"))


@tool(
    type="transform.join_multi",
    name="Multiple Join",
    category="transform",
    icon="venn",
    description="Junta várias tabelas pela mesma chave, num ponto de entrada só: a #1 é a base. Como Joins em "
    "corrente, com a chave uma vez só e prefixo nas colunas repetidas.",
    config=MultiJoinConfig,
    explainer="join_multi",
    inputs=group_ports("in", MAX_JOIN_INPUTS, "Tabela"),
    outputs=[Port("out", "J", "Combinados")],
    annotate=lambda c: " + ".join(k.columns[0] for k in c.keys if k.columns and k.columns[0]) or "",
    fingerprint=_labels_fingerprint,
)
def join_multi(ctx: NodeContext, cfg: MultiJoinConfig) -> NodeOutput:
    frames, labels, columns = _inputs(ctx, lazy=False)
    plan = plan_names(columns, labels, cfg)
    aligned = _aligned(frames, plan, labels)
    steps = _chain(aligned, plan.canonical, cfg.keep)
    stats, warnings = _stats(aligned, steps, plan.canonical, labels, cfg)
    result = steps[-1].collect()
    stats["columns"] = result.columns
    result, select_warnings = apply_select(result, cfg.fields, cfg.order)
    extra: dict[str, object] = {"multi_join": stats}
    if warnings or select_warnings:
        extra["warnings"] = [*warnings, *select_warnings]
    return NodeOutput(tables={"out": result}, extra=extra)


@lazy_of("transform.join_multi")
def join_multi_lazy(ctx: NodeContext, cfg: MultiJoinConfig) -> LazyOutput:
    frames, labels, columns = _inputs(ctx, lazy=True)
    plan = plan_names(columns, labels, cfg)
    aligned = _aligned(frames, plan, labels)
    steps = _chain(aligned, plan.canonical, cfg.keep)
    stats, warnings = _stats(aligned, steps, plan.canonical, labels, cfg)
    stats["columns"] = list(steps[-1].collect_schema())
    result, select_warnings = apply_select_lazy(steps[-1], cfg.fields, cfg.order)
    extra: dict[str, object] = {"multi_join": stats}
    if warnings or select_warnings:
        extra["warnings"] = [*warnings, *select_warnings]
    return LazyOutput(tables={"out": result}, extra=extra)


def _key_value(key: str, upto: int, keep: str) -> str:
    """A chave das tabelas t1..t``upto``: a da base, ou a primeira preenchida no "tudo de todas" (como o USING)."""
    if keep != "any" or upto == 1:
        return f"t1.{q(key)}"
    return "COALESCE(" + ", ".join(f"t{i}.{q(key)}" for i in range(1, upto + 1)) + ")"


def _on(canonical: list[str], table: int, keep: str) -> str:
    """A condição da tabela ``t<table>`` com o que já foi juntado. ON em vez de USING: o T-SQL do Fabric não tem
    USING, e o ON funciona em todos os dialetos."""
    return " AND ".join(f"{_key_value(k, table - 1, keep)} = t{table}.{q(k)}" for k in canonical)


@sql_for("transform.join_multi")
def join_multi_sql(ctx: SqlContext, cfg: MultiJoinConfig) -> dict[str, Fragment]:
    ports = in_group(ctx.inputs, "in")
    if len(ports) < 2:
        raise ValueError("Ligue ao menos duas tabelas no ponto de entrada.")
    inputs = [ctx.inputs[p] for p in ports]
    labels = [ctx.labels.get(p, p) for p in ports]
    plan = plan_names([list(i.columns) for i in inputs], labels, cfg)
    for i, source in enumerate(inputs[1:], start=1):
        for j, col in enumerate(plan.keys[i]):
            base, mine = inputs[0].kinds[plan.keys[0][j]], source.kinds[col]
            if base != mine:
                raise ValueError(
                    f"A chave [{plan.keys[0][j]}] é {base} em #1 ({labels[0]}) e [{col}] é {mine} em #{i + 1} "
                    f"({labels[i]}): converta uma delas antes, com o Select (Tipo)."
                )
    subs = []
    for i, source in enumerate(inputs):
        cols = join_list(
            [
                f"{q(c)} AS {q(plan.renames[i][c])}" if plan.renames[i][c] != c else q(c)
                for c in source.columns
            ]
        )
        subs.append(f"(SELECT {cols} FROM {q(source.block)}) AS t{i + 1}")
    how = {"all": "INNER JOIN", "base": "LEFT JOIN", "any": "FULL OUTER JOIN"}[cfg.keep]
    sides = (
        "FROM "
        + subs[0]
        + "".join(f"\n{how} {s}\n  ON {_on(plan.canonical, i + 2, cfg.keep)}" for i, s in enumerate(subs[1:]))
    )
    names = plan.output([list(i.columns) for i in inputs])
    kinds = {plan.renames[i][c]: source.kinds[c] for i, source in enumerate(inputs) for c in source.columns}
    keys = {k: _key_value(k, len(inputs), cfg.keep) for k in plan.canonical}
    items, what = select_items([(n, keys.get(n, q(n)), kinds[n]) for n in names], cfg.fields, cfg.order)
    if not items:
        raise ValueError("Todas as colunas foram descartadas: sobrou uma tabela sem colunas.")
    keep = {"all": "só as chaves que estão em todas", "base": "tudo da base", "any": "tudo de todas"}[
        cfg.keep
    ]
    explain = f"Junta {len(inputs)} tabelas por {', '.join(plan.canonical)} ({keep})" + (
        f"; {', '.join(what)}" if what else ""
    )
    return {"out": Fragment(f"SELECT\n  {join_list(items)}\n{sides}", explain)}
