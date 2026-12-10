"""Funções do PRO.DATA em SQL: o código copiado precisa rodar sozinho num DuckDB limpo (RF-2005).

O preâmbulo traz só o que é usado. Conversões espelham ``engine/convert.py``, com as mesmas listas de palavras e de
formatos; os testes de equivalência comparam as duas implementações.
"""

from __future__ import annotations

import re
import threading

import duckdb

from prodata.engine.convert import (
    BR_ONLY,
    DATE_FORMATS,
    DATETIME_FORMATS,
    FALSE_WORDS,
    HOURS_MINUTES,
    TRUE_WORDS,
    UNIT_FACTOR,
    UNIT_TEXT,
    US_ONLY,
)
from prodata.engine.formula import ALTERYX_FUNCTIONS
from prodata.engine.formula_time import TYPED_VARIANTS
from prodata.ingestion.temporal import AMPM, CLOCK, DATE_BR, DATE_ISO, HOURS_TEXT


def _words(words: list[str]) -> str:
    return ", ".join("'" + w + "'" for w in words)


_FORMATS = ", ".join("'" + f + "'" for f in [*DATE_FORMATS, *DATETIME_FORMATS])
_DATETIME_ONLY = ", ".join("'" + f + "'" for f in DATETIME_FORMATS)
_DATE_ONLY = ", ".join("'" + f + "'" for f in DATE_FORMATS)
_FACTORS = " ".join(f"WHEN '{unit}' THEN {factor}" for unit, factor in UNIT_FACTOR.items())


def _group(pattern: str, group: int) -> str:
    """O grupo da expressão regular, nulo quando não casa (o ``regexp_extract`` do DuckDB devolve texto vazio)."""
    return f"NULLIF(regexp_extract(t, '{pattern}', {group}), '')"


def _int(pattern: str, group: int) -> str:
    return f"TRY_CAST({_group(pattern, group)} AS BIGINT)"


def _iso_day(pattern: str, year: int, month: int, day: int) -> str:
    return (
        f"TRY_CAST(try_strptime({_group(pattern, year)} || '-' || lpad({_group(pattern, month)}, 2, '0') || '-' || "
        f"lpad({_group(pattern, day)}, 2, '0'), '%Y-%m-%d') AS DATE)"
    )


# Spec 062: hora, duração e data com hora em texto, com as expressões regulares do motor (ingestion/temporal.py e
# engine/convert.py). Os segundos de cada formato, depois as conversões; ``t`` já vem sem espaços nas pontas.
TIME_MACROS: tuple[str, ...] = (
    f"""pd_relogio_seg(t) AS CASE WHEN regexp_matches(t, '{CLOCK}') THEN
      (CASE WHEN {_group(CLOCK, 1)} = '-' THEN -1 ELSE 1 END)
      * ({_int(CLOCK, 2)} * 3600 + {_int(CLOCK, 3)} * 60 + COALESCE({_int(CLOCK, 4)}, 0)) END""",
    f"""pd_h_seg(t) AS CASE WHEN regexp_matches(t, '{HOURS_TEXT}') AND {_int(HOURS_TEXT, 1)} < 24 THEN
      {_int(HOURS_TEXT, 1)} * 3600 + COALESCE({_int(HOURS_TEXT, 2)}, 0) * 60 END""",
    f"""pd_ampm_seg(t) AS CASE WHEN regexp_matches(t, '{AMPM}') AND {_int(AMPM, 1)} BETWEEN 1 AND 12 THEN
      ({_int(AMPM, 1)} % 12 + CASE WHEN lower({_group(AMPM, 4)}) = 'p' THEN 12 ELSE 0 END) * 3600
      + {_int(AMPM, 2)} * 60 + COALESCE({_int(AMPM, 3)}, 0) END""",
    """pd_hora_seg(t) AS COALESCE(
      CASE WHEN pd_relogio_seg(t) >= 0 AND pd_relogio_seg(t) < 86400 THEN pd_relogio_seg(t) END,
      pd_h_seg(t), pd_ampm_seg(t))""",
    f"""pd_texto_data_hora(t) AS CAST(COALESCE({_iso_day(DATE_BR, 3, 2, 1)}, {_iso_day(DATE_ISO, 1, 2, 3)}) AS TIMESTAMP)
      + to_seconds(pd_hora_seg(COALESCE({_group(DATE_BR, 4)}, {_group(DATE_ISO, 4)})))""",
    f"""pd_para_data_hora(x) AS COALESCE(
      try_strptime(pd_limpo(x), [{_DATETIME_ONLY}]),
      pd_texto_data_hora(pd_limpo(x)),
      CAST(try_strptime(pd_limpo(x), [{_DATE_ONLY}]) AS TIMESTAMP))""",
    """pd_para_hora(x) AS CASE WHEN pd_hora_seg(pd_limpo(x)) IS NOT NULL
      THEN TIME '00:00:00' + to_seconds(pd_hora_seg(pd_limpo(x))) END""",
    f"""pd_duracao_seg(t) AS COALESCE(
      CAST(pd_relogio_seg(t) AS DOUBLE),
      CASE WHEN regexp_matches(t, '{HOURS_MINUTES}') THEN CAST({_int(HOURS_MINUTES, 1)} * 3600
        + CASE WHEN {_int(HOURS_MINUTES, 1)} < 0 THEN -{_int(HOURS_MINUTES, 2)} ELSE {_int(HOURS_MINUTES, 2)} END * 60
        AS DOUBLE) END,
      CASE WHEN regexp_matches(t, '{UNIT_TEXT}') THEN TRY_CAST(replace({_group(UNIT_TEXT, 1)}, ',', '.') AS DOUBLE)
        * CASE lower({_group(UNIT_TEXT, 2)}) {_FACTORS} END END)""",
    "pd_micros(s) AS to_microseconds(CAST(round(s * 1000000) AS BIGINT))",
    "pd_para_duracao(x) AS pd_micros(pd_duracao_seg(pd_limpo(x)))",
    "pd_hora_de_seg(s) AS CASE WHEN s >= 0 AND s < 86400 THEN TIME '00:00:00' + pd_micros(s) END",
    """pd_duracao_texto(x) AS CASE WHEN x IS NULL THEN NULL ELSE
      (CASE WHEN epoch(x) < 0 THEN '-' ELSE '' END)
      || CAST(CAST(trunc(abs(epoch(x))) AS BIGINT) // 3600 AS VARCHAR) || ':'
      || lpad(CAST((CAST(trunc(abs(epoch(x))) AS BIGINT) % 3600) // 60 AS VARCHAR), 2, '0') || ':'
      || lpad(CAST(CAST(trunc(abs(epoch(x))) AS BIGINT) % 60 AS VARCHAR), 2, '0') END""",
)

# Em ordem de dependência. O nome é a parte antes do parêntese.
PRODATA_MACROS: tuple[str, ...] = (
    r"pd_limpo(x) AS regexp_replace(CAST(x AS VARCHAR), '^\s+|\s+$', '', 'g')",
    r"pd_so_numero(x) AS regexp_replace(pd_limpo(x), '(?i)r\$|\s', '', 'g')",
    # Padrão brasileiro: ponto é milhar, vírgula é decimal (o americano está logo abaixo).
    r"pd_numero_br(n) AS replace(replace(n, '.', ''), ',', '.')",
    "pd_para_decimal(x) AS TRY_CAST(pd_numero_br(pd_so_numero(x)) AS DOUBLE)",
    "pd_para_inteiro(x) AS TRY_CAST(trunc(pd_para_decimal(x)) AS BIGINT)",
    # Formato americano e as evidências de cada padrão (spec 048, RF-4836): o Select em "Automático" soma as
    # evidências da coluna inteira (janela) e escolhe, como o convert do motor.
    r"pd_numero_us(n) AS replace(n, ',', '')",
    "pd_para_decimal_us(x) AS TRY_CAST(pd_numero_us(pd_so_numero(x)) AS DOUBLE)",
    f"pd_evid_us(x) AS CASE WHEN regexp_matches(pd_so_numero(x), '{US_ONLY}') THEN 1 ELSE 0 END",
    f"pd_evid_br(x) AS CASE WHEN regexp_matches(pd_so_numero(x), '{BR_ONLY}') THEN 1 ELSE 0 END",
    f"""pd_para_booleano(x) AS CASE
      WHEN lower(pd_limpo(x)) IN ({_words(TRUE_WORDS)}) THEN TRUE
      WHEN lower(pd_limpo(x)) IN ({_words(FALSE_WORDS)}) THEN FALSE
    END""",
    f"""pd_para_data(x) AS COALESCE(
      CAST(try_strptime(pd_limpo(x), [{_FORMATS}]) AS DATE),
      CAST(try_strptime(pd_limpo(x) || '-01', '%Y-%m-%d') AS DATE)
    )""",
    "pd_texto_decimal(x) AS CASE WHEN isnan(CAST(x AS DOUBLE)) THEN 'NaN' ELSE CAST(x AS VARCHAR) END",
    "pd_data_excel(x) AS DATE '1899-12-30' + CAST(trunc(x) AS INTEGER)",
    "pd_titulo(x) AS array_to_string(list_transform(string_split(lower(x), ' '), lambda w: upper(w[1:1]) || w[2:]), ' ')",
    "pd_distintos(l) AS list_filter(l, lambda x, i: list_position(l, x) = i)",
    # Mais frequente; no empate, o menor (como o Summarize).
    "pd_moda(h) AS list_sort(list_transform(map_entries(h), lambda e: {'n': -CAST(e.value AS BIGINT), 'v': e.key}))[1].v",
)


def _macro_table() -> dict[str, str]:
    table = {
        definition.split("(", 1)[0]: definition
        for definition in (*PRODATA_MACROS, *TIME_MACROS, *TYPED_VARIANTS.values())
    }
    for name, definition in ALTERYX_FUNCTIONS.values():
        table[name] = definition
    return table


MACROS = _macro_table()
_NAME = re.compile(r"\b(pd_[a-z_]+|ax_[a-z_0-9]+)\s*\(", re.IGNORECASE)


def macros_used(sql: str) -> list[str]:
    """Macros citadas e as que elas usam, cada uma depois das suas dependências."""
    ordered: list[str] = []

    def visit(text: str) -> None:
        for match in _NAME.finditer(text):
            name = match.group(1).lower()
            if name in MACROS and name not in ordered:
                visit(MACROS[name].split(" AS ", 1)[1])
                ordered.append(name)

    visit(sql)
    return ordered


def preamble(sql: str) -> str:
    """Comandos que criam as macros usadas (vazio se não há nenhuma)."""
    return "\n".join(f"CREATE OR REPLACE TEMPORARY MACRO {MACROS[name]};" for name in macros_used(sql))


_base: duckdb.DuckDBPyConnection | None = None
_base_lock = threading.Lock()


def macro_cursor() -> duckdb.DuckDBPyConnection:
    """Cursor isolado sobre uma base que já tem as macros: criá-las a cada geração custava mais que o resto."""
    global _base
    with _base_lock:
        if _base is None:
            base = duckdb.connect(":memory:")
            install_all(base, temporary=False)
            _base = base
        return _base.cursor()


def install_all(con: object, *, temporary: bool = True) -> None:
    """Cria todas as macros numa conexão, em ordem de dependência."""
    kind = "TEMPORARY MACRO" if temporary else "MACRO"
    for name in macros_used(" ".join(f"{n}(" for n in MACROS)):
        con.execute(f"CREATE OR REPLACE {kind} {MACROS[name]}")  # type: ignore[attr-defined]
