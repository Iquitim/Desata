"""Datas, horas e durações nas fórmulas (spec 062, RF-6221..6226).

- As unidades de data ganham hora, minuto e segundo; uma unidade desconhecida é erro em português.
- ``typed_sql`` olha o tipo de cada argumento de data (``DESCRIBE`` no DuckDB) e escolhe a variante da macro: somar
  horas a uma data e hora continua data e hora, e uma Data continua Data quando a unidade é de dia para cima.
- Comparar data e hora com data compara pelo dia, como no Filter.
- Funções novas: ToTime, ToDuration, DateOf, TimeOf, DateTime, DurationBetween e TotalHours/Minutes/Seconds.

Este módulo não importa ``formula``: é ele que entra no ``formula`` (as macros e a documentação).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

_UNITS: list[tuple[str, tuple[str, ...]]] = [
    ("day", ("day", "days", "dia", "dias", "d")),
    ("week", ("week", "weeks", "semana", "semanas")),
    ("month", ("month", "months", "mes", "mês", "meses")),
    ("quarter", ("quarter", "quarters", "trimestre", "trimestres")),
    ("year", ("year", "years", "ano", "anos")),
    ("hour", ("hour", "hours", "hora", "horas", "h")),
    ("minute", ("minute", "minutes", "minuto", "minutos", "min")),
    ("second", ("second", "seconds", "segundo", "segundos", "seg", "s")),
]
_BUCKETS: list[tuple[str, tuple[str, ...]]] = [
    ("15min", ("15 minutos", "15 min", "15min", "15 minutes")),
    ("30min", ("30 minutos", "30 min", "30min", "30 minutes")),
]
ACCEPTED = "segundo, minuto, hora, dia, semana, mês, trimestre ou ano"
SUB_DAY = frozenset(alias for unit, aliases in _UNITS[5:] for alias in aliases) | frozenset(
    alias for _, aliases in _BUCKETS for alias in aliases
)


def _quoted(words: tuple[str, ...]) -> str:
    return ", ".join("'" + w + "'" for w in words)


def _unit(buckets: bool = False) -> str:
    """A unidade ``u`` normalizada para o DuckDB; desconhecida vira erro com as aceitas."""
    pairs = (_BUCKETS if buckets else []) + _UNITS
    whens = " ".join(f"WHEN lower(trim(u)) IN ({_quoted(aliases)}) THEN '{unit}'" for unit, aliases in pairs)
    extra = " (no DateTrunc, também ''15 minutos'' e ''30 minutos'')" if buckets else ""
    message = f"'Unidade \"' || coalesce(u, '') || '\" desconhecida. Use: {ACCEPTED}{extra}.'"
    return f"CASE {whens} ELSE error({message}) END"


UNIT = _unit()
TRUNC_UNIT = _unit(buckets=True)


def _micros(seconds: str) -> str:
    """Segundos (inteiros ou com fração) como INTERVAL, em decimal para não estourar o inteiro de 32 bits."""
    return f"to_microseconds(CAST(round(CAST(({seconds}) AS DOUBLE) * 1000000) AS BIGINT))"


# Quantidade ``n`` na unidade ``u`` como INTERVAL; as de dia para cima em número inteiro, como sempre foram.
_INTERVAL = (
    f"CASE {UNIT} WHEN 'day' THEN to_days(CAST(n AS INTEGER)) WHEN 'week' THEN to_days(7 * CAST(n AS INTEGER)) "
    "WHEN 'month' THEN to_months(CAST(n AS INTEGER)) WHEN 'quarter' THEN to_months(3 * CAST(n AS INTEGER)) "
    "WHEN 'year' THEN to_years(CAST(n AS INTEGER)) "
    f"WHEN 'hour' THEN {_micros('n * 3600')} WHEN 'minute' THEN {_micros('n * 60')} "
    f"WHEN 'second' THEN {_micros('n')} END"
)
_TRUNC_TS = (
    f"CASE {TRUNC_UNIT} WHEN '15min' THEN time_bucket(INTERVAL 15 MINUTE, CAST(d AS TIMESTAMP)) "
    "WHEN '30min' THEN time_bucket(INTERVAL 30 MINUTE, CAST(d AS TIMESTAMP)) "
    f"ELSE date_trunc(CASE WHEN {TRUNC_UNIT} IN ('15min', '30min') THEN 'minute' ELSE {TRUNC_UNIT} END, "
    "CAST(d AS TIMESTAMP)) END"
)
_DURATION_SECONDS = (
    f"CASE {UNIT} WHEN 'second' THEN 1 WHEN 'minute' THEN 60 WHEN 'hour' THEN 3600 WHEN 'day' THEN 86400 "
    "WHEN 'week' THEN 604800 ELSE error('ToDuration aceita segundo, minuto, hora, dia ou semana.') END"
)

# As macros de data, já com as unidades novas. As de nome simples são as de sempre (devolvem Data); as variantes
# entram pelo ``typed_sql``.
DATE_FUNCTIONS: dict[str, tuple[str, str]] = {
    "dateadd": (
        "ax_dateadd",
        f"ax_dateadd(d, n, u) AS CAST(date_add(CAST(d AS TIMESTAMP), {_INTERVAL}) AS DATE)",
    ),
    "datetrunc": (
        "ax_datetrunc",
        f"ax_datetrunc(u, d) AS CAST(date_trunc({UNIT}, CAST(d AS TIMESTAMP)) AS DATE)",
    ),
    "date_diff": (
        "ax_datediff",
        f"ax_datediff(u, a, b) AS date_diff({UNIT}, CAST(a AS TIMESTAMP), CAST(b AS TIMESTAMP))",
    ),
    "dateparse": (
        "ax_dateparse",
        "ax_dateparse(x, f) AS CAST(TRY_STRPTIME(trim(CAST(x AS VARCHAR)), f) AS DATE)",
    ),
    # Funções novas (RF-6224). O ToTime aceita também "14h30" e "9h".
    "totime": (
        "ax_totime",
        "ax_totime(x) AS COALESCE(TRY_CAST(x AS TIME), TRY_CAST(regexp_replace(regexp_replace("
        r"trim(CAST(x AS VARCHAR)), '^(\d{1,2})h$', '\1:00'), '^(\d{1,2})h(\d{2})$', '\1:\2') AS TIME))",
    ),
    "toduration": (
        "ax_toduration",
        f"ax_toduration(x, u := 'segundo') AS COALESCE({_micros(f'TRY_CAST(x AS DOUBLE) * ({_DURATION_SECONDS})')}, "
        "TRY_CAST(x AS INTERVAL), TRY_CAST(CAST(x AS VARCHAR) AS INTERVAL))",
    ),
    "dateof": ("ax_dateof", "ax_dateof(x) AS CAST(x AS DATE)"),
    "timeof": ("ax_timeof", "ax_timeof(x) AS CAST(x AS TIME)"),
    "datetime": ("ax_datetime", "ax_datetime(d, t) AS CAST(d AS DATE) + ax_totime(t)"),
    "durationbetween": (
        "ax_durationbetween",
        "ax_durationbetween(a, b) AS CAST(b AS TIMESTAMP) - CAST(a AS TIMESTAMP)",
    ),
    "totalhours": ("ax_totalhours", "ax_totalhours(x) AS epoch(x) / 3600"),
    "totalminutes": ("ax_totalminutes", "ax_totalminutes(x) AS epoch(x) / 60"),
    "totalseconds": ("ax_totalseconds", "ax_totalseconds(x) AS epoch(x)"),
}

# Variantes por tipo do argumento: _d devolve Data (a de sempre), _ts data e hora, _t hora.
TYPED_VARIANTS: dict[str, str] = {
    "ax_dateadd_d": DATE_FUNCTIONS["dateadd"][1].replace("ax_dateadd(", "ax_dateadd_d(", 1),
    "ax_dateadd_ts": f"ax_dateadd_ts(d, n, u) AS date_add(CAST(d AS TIMESTAMP), {_INTERVAL})",
    "ax_dateadd_t": f"ax_dateadd_t(d, n, u) AS CAST(d AS TIME) + {_INTERVAL}",
    "ax_datetrunc_d": DATE_FUNCTIONS["datetrunc"][1].replace("ax_datetrunc(", "ax_datetrunc_d(", 1),
    "ax_datetrunc_ts": f"ax_datetrunc_ts(u, d) AS {_TRUNC_TS}",
    "ax_dateparse_d": DATE_FUNCTIONS["dateparse"][1].replace("ax_dateparse(", "ax_dateparse_d(", 1),
    "ax_dateparse_ts": "ax_dateparse_ts(x, f) AS TRY_STRPTIME(trim(CAST(x AS VARCHAR)), f)",
}

# --- O tipo pelo argumento -----------------------------------------------------------------------------------------

Describe = Callable[[str], "str | None"]
"""Tipo DuckDB de uma expressão sobre a tabela ``t`` (``None`` quando não dá para saber)."""

_TOKEN = re.compile(
    r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|\s+|[A-Za-z_]\w*|\d+(?:\.\d+)?|<=|>=|<>|!=|::|.""", re.S
)
_TYPED = frozenset({"ax_dateadd", "ax_datetrunc", "ax_dateparse"})  # as macros que têm variante por tipo
_COMPARE = frozenset({"=", "<>", "!=", "<", "<=", ">", ">="})
_STOP_LEFT = frozenset({"and", "or", "not", "when", "then", "else"})
_STOP_RIGHT = frozenset({"and", "or", "when", "then", "else", "is", "between", "in", "like", "ilike"})
_ISO_DAY = re.compile(r"^'\d{4}-\d{2}-\d{2}'$")
_TIME_FORMAT = re.compile(r"%[HMSIp]")


@dataclass(frozen=True)
class _Tok:
    text: str
    start: int

    @property
    def end(self) -> int:
        return self.start + len(self.text)

    @property
    def word(self) -> str:
        return self.text.lower()


def _tokens(sql: str) -> list[_Tok]:
    return [_Tok(m.group(0), m.start()) for m in _TOKEN.finditer(sql) if not m.group(0).isspace()]


def _opens(tok: _Tok) -> bool:
    return tok.text == "(" or tok.word == "case"


def _closes(tok: _Tok) -> bool:
    return tok.text == ")" or tok.word == "end"


def _arguments(toks: list[_Tok], open_at: int) -> tuple[list[tuple[int, int]], int]:
    """Os argumentos (início e fim em tokens) do parêntese em ``open_at`` e onde ele fecha."""
    depth, first, spans = 0, open_at + 1, []
    for k in range(open_at, len(toks)):
        if _opens(toks[k]):
            depth += 1
        elif _closes(toks[k]):
            depth -= 1
            if depth == 0:
                if k > first:
                    spans.append((first, k))
                return spans, k
        elif toks[k].text == "," and depth == 1:
            spans.append((first, k))
            first = k + 1
    raise ValueError("Parêntese sem fechamento.")


def _text(sql: str, toks: list[_Tok], span: tuple[int, int]) -> str:
    return sql[toks[span[0]].start : toks[span[1] - 1].end]


def _is_timestamp(kind: str | None) -> bool:
    return bool(kind) and str(kind).upper().startswith("TIMESTAMP")


class FormulaError(ValueError):
    """Expressão inválida (o ``formula`` usa a mesma classe)."""


def _literal(text: str) -> str | None:
    """O conteúdo de um texto escrito na fórmula ('assim'); ``None`` quando é coluna ou conta."""
    return text[1:-1].replace("''", "'") if len(text) >= 2 and text[0] == text[-1] == "'" else None


def _unit_literal(text: str) -> str | None:
    literal = _literal(text)
    return None if literal is None else literal.strip().lower()


_KNOWN = frozenset(alias for _, aliases in _UNITS for alias in aliases)
_KNOWN_TRUNC = _KNOWN | frozenset(alias for _, aliases in _BUCKETS for alias in aliases)
_UNIT_AT = {"ax_dateadd": (2, _KNOWN), "ax_datetrunc": (0, _KNOWN_TRUNC), "ax_datediff": (0, _KNOWN)}


def _check_unit(name: str, args: list[str]) -> None:
    """Unidade escrita na fórmula e desconhecida: o erro já na validação, sem esperar uma linha com dados."""
    at, known = _UNIT_AT[name]
    unit = _unit_literal(args[at]) if len(args) > at else None
    if unit is not None and unit not in known:
        extra = " (no DateTrunc, também '15 minutos' e '30 minutos')" if name == "ax_datetrunc" else ""
        raise FormulaError(f'Unidade "{unit}" desconhecida. Use: {ACCEPTED}{extra}.')


def _variant(name: str, args: list[str], describe: Describe) -> str:
    """O sufixo da variante (``_d``, ``_ts`` ou ``_t``) para a macro ``name`` com estes argumentos."""
    if name == "ax_dateparse":  # RF-6223: pelo formato, quando ele está escrito na fórmula
        literal = _literal(args[1]) if len(args) > 1 else None
        return "_d" if literal is not None and not _TIME_FORMAT.search(literal) else "_ts"
    date_at, unit_at = (0, 2) if name == "ax_dateadd" else (1, 0)
    if len(args) <= max(date_at, unit_at):
        return "_d"  # argumentos de menos: a mensagem é a do DuckDB
    kind = (describe(args[date_at]) or "").upper()
    unit = _unit_literal(args[unit_at])
    if name == "ax_dateadd" and kind in ("TIME", "TIME_NS"):
        return "_t"
    # Data e hora continua data e hora; uma Data (ou texto) com hora, minuto ou unidade calculada também vira.
    if kind.startswith("TIMESTAMP") or unit is None or unit in SUB_DAY:
        return "_ts"
    return "_d"


def _typed_functions(sql: str, describe: Describe) -> str:
    """De dentro para fora: o último ``ax_dateadd(`` ainda sem variante é o mais de dentro (ou um vizinho)."""
    while True:
        toks = _tokens(sql)
        calls = [
            k for k in range(len(toks) - 1) if toks[k + 1].text == "(" and toks[k + 1].start == toks[k].end
        ]
        for k in calls:
            if toks[k].word in _UNIT_AT:
                _check_unit(toks[k].word, [_text(sql, toks, s) for s in _arguments(toks, k + 1)[0]])
        found = [k for k in calls if toks[k].word in _TYPED]
        if not found:
            return sql
        k = found[-1]
        spans, _ = _arguments(toks, k + 1)
        args = [_text(sql, toks, s) for s in spans]
        name = toks[k].word
        sql = sql[: toks[k].start] + name + _variant(name, args, describe) + sql[toks[k].end :]


def _operand(toks: list[_Tok], at: int, step: int) -> tuple[int, int] | None:
    """Os tokens do operando à esquerda (``step=-1``) ou à direita (``+1``) do comparador em ``at``."""
    depth, k, last = 0, at + step, None
    stops = _STOP_LEFT if step < 0 else _STOP_RIGHT
    while 0 <= k < len(toks):
        tok = toks[k]
        inner = _closes(tok) if step < 0 else _opens(tok)
        outer = _opens(tok) if step < 0 else _closes(tok)
        if inner:
            depth += 1
        elif outer:
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and (tok.text == "," or tok.word in stops or tok.text in _COMPARE):
            break
        last = k
        k += step
    if last is None:
        return None
    return (last, at) if step < 0 else (at + 1, last + 1)


def _by_day(sql: str, describe: Describe) -> str:
    """RF-6226: data e hora comparada com data (ou com '2026-12-08') compara pelo dia, como no Filter."""
    count = sum(1 for t in _tokens(sql) if t.text in _COMPARE)
    for index in range(count - 1, -1, -1):  # do fim para o começo: o que muda fica depois dos que faltam
        toks = _tokens(sql)
        at = [k for k, t in enumerate(toks) if t.text in _COMPARE][index]
        left, right = _operand(toks, at, -1), _operand(toks, at, 1)
        if left is None or right is None:
            continue
        texts = (_text(sql, toks, left), _text(sql, toks, right))
        kinds = [describe(text) for text in texts]
        day = [
            (kind or "").upper() == "DATE" or bool(_ISO_DAY.match(text))
            for kind, text in zip(kinds, texts, strict=True)
        ]
        stamp = [_is_timestamp(kind) for kind in kinds]
        for side, other, span in ((0, 1, left), (1, 0, right)):
            if stamp[side] and day[other]:
                start, end = toks[span[0]].start, toks[span[1] - 1].end
                sql = f"{sql[:start]}CAST({sql[start:end]} AS DATE){sql[end:]}"
                break
    return sql


def typed_sql(sql: str, describe: Describe) -> str:
    """O SQL do ``transpile`` com as macros de data na variante do tipo do argumento e as comparações pelo dia."""
    return _by_day(_typed_functions(sql, describe), describe)
