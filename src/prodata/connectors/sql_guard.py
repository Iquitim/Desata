"""A segurança das consultas de banco (spec 070): o que barra e o que pesa, com a linha e como resolver.

Barrar (RF-7002..7005): tudo que altera o banco, a sessão ou o servidor, mesmo dentro de um ``SELECT``. Avisar (RF-7011):
o que lê demais ou trava demais. Conferir nunca acessa o banco. Numa conexão ODBC, em que o banco pode ser qualquer um,
a consulta é lida de cada jeito possível e precisa passar em todos.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from prodata.connectors import sql_text as st

Level = Literal["ok", "warn", "block"]
RANK = {"tip": 0, "ok": 0, "warn": 1, "block": 2}

WRITE = {
    "INSERT", "UPDATE", "DELETE", "MERGE", "UPSERT", "REPLACE_INTO", "DROP", "ALTER", "CREATE", "TRUNCATE", "GRANT",
    "REVOKE", "DENY", "EXEC", "EXECUTE", "CALL", "INTO", "COPY", "VACUUM", "REINDEX", "CLUSTER", "LOCK", "SET",
    "DECLARE", "BACKUP", "RESTORE", "SHUTDOWN", "KILL", "DBCC", "WAITFOR", "RECONFIGURE", "WRITETEXT", "UPDATETEXT",
    "CHECKPOINT", "REVERT", "COMMIT", "ROLLBACK", "SAVEPOINT", "PRAGMA", "ATTACH", "DETACH", "HANDLER", "RENAME",
    "REFRESH", "NOTIFY", "LISTEN", "PREPARE", "DEALLOCATE", "COMMENT_ON",
}  # fmt: skip
PAIRS = {
    ("NEXT", "VALUE"): "NEXT VALUE FOR muda a sequência a cada leitura.",
    ("BEGIN", "TRAN"): "BEGIN TRAN abre uma transação que pode segurar travas.",
    ("BEGIN", "TRANSACTION"): "BEGIN TRANSACTION abre uma transação que pode segurar travas.",
    ("BEGIN", "DISTRIBUTED"): "BEGIN DISTRIBUTED abre uma transação que pode segurar travas.",
    ("SAVE", "TRAN"): "SAVE TRAN mexe na transação.",
    ("SAVE", "TRANSACTION"): "SAVE TRANSACTION mexe na transação.",
    ("FOR", "SHARE"): "FOR SHARE trava as linhas lidas até o fim da transação.",
    ("FOR", "KEY"): "FOR KEY SHARE trava as linhas lidas até o fim da transação.",
    ("DISABLE", "TRIGGER"): "DISABLE TRIGGER desliga uma regra do banco.",
    ("ENABLE", "TRIGGER"): "ENABLE TRIGGER liga uma regra do banco.",
}
FUNCTIONS = {
    "pg_terminate_backend": "encerra a sessão de outra pessoa",
    "pg_cancel_backend": "cancela a consulta de outra pessoa",
    "pg_reload_conf": "recarrega a configuração do servidor",
    "pg_rotate_logfile": "mexe nos arquivos de log do servidor",
    "pg_switch_wal": "força a troca do arquivo de log do banco",
    "pg_switch_xlog": "força a troca do arquivo de log do banco",
    "pg_create_restore_point": "cria um ponto de restauração",
    "pg_promote": "promove um servidor réplica",
    "pg_start_backup": "inicia um backup",
    "pg_stop_backup": "encerra um backup",
    "pg_backup_start": "inicia um backup",
    "pg_backup_stop": "encerra um backup",
    "pg_sleep": "espera de propósito, segurando a conexão",
    "pg_sleep_for": "espera de propósito, segurando a conexão",
    "pg_sleep_until": "espera de propósito, segurando a conexão",
    "pg_advisory_lock": "cria uma trava que só sai quando a sessão acaba",
    "pg_advisory_xact_lock": "cria uma trava até o fim da transação",
    "pg_advisory_lock_shared": "cria uma trava que só sai quando a sessão acaba",
    "pg_advisory_xact_lock_shared": "cria uma trava até o fim da transação",
    "pg_try_advisory_lock": "cria uma trava que só sai quando a sessão acaba",
    "pg_try_advisory_xact_lock": "cria uma trava até o fim da transação",
    "pg_notify": "envia um aviso a outros programas ligados ao banco",
    "set_config": "muda uma configuração da sessão",
    "setval": "muda o valor de uma sequência",
    "nextval": "avança uma sequência, mesmo só lendo",
    "lo_import": "lê um arquivo do servidor para dentro do banco",
    "lo_export": "grava um arquivo no servidor",
    "lo_unlink": "apaga um objeto grande do banco",
    "lo_create": "cria um objeto grande no banco",
    "lo_creat": "cria um objeto grande no banco",
    "lo_from_bytea": "cria um objeto grande no banco",
    "lo_put": "grava num objeto grande do banco",
    "lo_truncate": "corta um objeto grande do banco",
    "pg_file_write": "grava um arquivo no servidor",
    "pg_file_rename": "renomeia um arquivo no servidor",
    "pg_file_unlink": "apaga um arquivo no servidor",
    "pg_stat_reset": "zera as estatísticas do banco",
    "pg_stat_reset_shared": "zera as estatísticas do banco",
    "pg_stat_reset_single_table_counters": "zera as estatísticas de uma tabela",
    "pg_stat_statements_reset": "zera as estatísticas das consultas",
    "pg_drop_replication_slot": "apaga uma replicação",
    "pg_create_physical_replication_slot": "cria uma replicação",
    "pg_create_logical_replication_slot": "cria uma replicação",
    "dblink_exec": "executa um comando em outro banco",
    "dblink_send_query": "dispara uma consulta em outro banco sem esperar",
    "sleep": "espera de propósito, segurando a conexão",
    "benchmark": "repete uma conta milhões de vezes, de propósito",
    "get_lock": "cria uma trava que só sai quando a sessão acaba",
    "release_lock": "mexe nas travas de outra sessão",
    "release_all_locks": "mexe nas travas da sessão",
    "load_file": "lê um arquivo do servidor",
    "sys_exec": "roda um programa no servidor",
    "sys_eval": "roda um programa no servidor",
}
ORACLE_SAFE = {"dbms_lob", "dbms_random", "dbms_utility", "dbms_crypto", "dbms_assert"}
INNER = {
    "openquery": "OPENQUERY",
    "openrowset": "OPENROWSET",
    "opendatasource": "OPENDATASOURCE",
    "dblink": "dblink",
}
HARD_LOCKS = {"TABLOCKX", "XLOCK", "UPDLOCK"}
LONG_LOCKS = {"TABLOCK", "HOLDLOCK", "SERIALIZABLE", "REPEATABLEREAD", "PAGLOCK"}
DIRTY = {"NOLOCK", "READUNCOMMITTED"}
LIMITS = {"TOP", "LIMIT", "FETCH", "ROWNUM", "TABLESAMPLE", "SAMPLE"}
CLAUSES = {"WHERE", "GROUP", "ORDER", "HAVING", "UNION", "EXCEPT", "INTERSECT", "LIMIT", "WINDOW", "QUALIFY", "ON",
           "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "CROSS", "OFFSET", "FETCH", "FOR", "OPTION"}  # fmt: skip
WRAPPERS = {"YEAR", "MONTH", "DAY", "UPPER", "LOWER", "TRIM", "LTRIM", "RTRIM", "CAST", "CONVERT", "TO_CHAR",
            "DATE", "DATE_TRUNC", "DATEPART", "FORMAT", "SUBSTRING", "SUBSTR", "COALESCE", "ISNULL", "NVL"}  # fmt: skip
COLUMN_TIP = 'Se for o nome de uma coluna, escreva entre aspas ("{w}") ou com o nome da tabela (t.{w}).'


@dataclass
class Finding:
    level: Literal["block", "warn", "tip"]
    code: str
    title: str
    detail: str = ""
    fix: str = ""
    line: int = 0
    column: int = 0
    reading: str = ""  # a leitura do ODBC em que apareceu (vazio: em todas)


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)

    @property
    def level(self) -> Level:
        top = max((RANK[f.level] for f in self.findings), default=0)
        return ("ok", "warn", "block")[top]

    @property
    def blocked(self) -> Finding | None:
        return next((f for f in self.findings if f.level == "block"), None)

    @property
    def heavy(self) -> list[Finding]:
        """O que a opção Exigir filtro ou limite barra (RF-7014)."""
        return [f for f in self.findings if f.code in ("sem_filtro", "cruzamento")]

    def as_json(self) -> dict[str, Any]:
        return {"level": self.level, "findings": [asdict(f) for f in self.findings]}


# ------------------------------------------------------------------ as regras


class _Query:
    """As peças de uma leitura, com o que as regras precisam: vizinhos, profundidade e onde cada uma está."""

    def __init__(self, toks: list[st.Token]) -> None:
        self.toks = toks
        self.depth: list[int] = []
        level = 0
        for t in toks:
            if t.text == ")":
                level -= 1
            self.depth.append(level)
            if t.text == "(":
                level += 1

    def word(self, i: int) -> str:
        t = self.toks[i] if 0 <= i < len(self.toks) else None
        return t.upper if t is not None and t.kind == st.WORD else ""

    def text(self, i: int) -> str:
        return self.toks[i].text if 0 <= i < len(self.toks) else ""

    def bare(self, i: int) -> bool:
        """Palavra solta, que não é parte de um nome com ponto (t.lock, lock.tabela)."""
        return self.toks[i].kind == st.WORD and self.text(i - 1) != "." and self.text(i + 1) != "."

    def words(self) -> set[str]:
        return {t.upper for t in self.toks if t.kind == st.WORD}


def _at(t: st.Token, level: Literal["block", "warn", "tip"], code: str, title: str, **rest: str) -> Finding:
    return Finding(level, code, title, line=t.line, column=t.column, **rest)


def _shape(q: _Query) -> Iterator[Finding]:
    toks = q.toks
    if all(t.text == ";" for t in toks):
        yield Finding("block", "vazia", "Escreva uma consulta SQL.")
        return
    for i, t in enumerate(toks):
        if t.kind == st.OPEN:
            yield _at(t, "block", "aberto", "Texto, nome ou comentário aberto sem fechar.",
                      fix="Feche a aspa, o colchete ou o comentário: o que vem depois ficaria escondido.")  # fmt: skip
        elif t.kind == st.EXEC_COMMENT:
            yield _at(t, "block", "comentario_executavel", "Comentário executável (/*! … */): o MySQL roda o que está dentro.",
                      fix="Tire o ponto de exclamação ou o comentário.")  # fmt: skip
        elif t.text == ";" and any(x.text != ";" for x in toks[i + 1 :]):
            yield _at(t, "block", "varias", "Use uma única instrução SQL (sem ';' no meio).",
                      detail="Depois do ';' começaria outro comando, que não passaria por esta conferência.")  # fmt: skip
    if q.word(0) not in ("SELECT", "WITH"):
        yield _at(toks[0], "block", "comeco", "Somente consultas SELECT ou WITH são permitidas (conexões são somente leitura).")  # fmt: skip


def _without_where(q: _Query, i: int) -> bool:
    """O UPDATE ou DELETE em ``i`` não tem WHERE até o fim do comando (RF-7023)."""
    for j in range(i + 1, len(q.toks)):
        if q.text(j) == ";":
            return True
        if q.word(j) == "WHERE":
            return False
    return True


def _column_like(q: _Query, i: int) -> bool:
    """A palavra está onde cabe um nome de coluna (``SELECT lock, …``), e não onde começa um comando."""
    before, after = q.text(i - 1).upper(), q.text(i + 1).upper()
    return before in (",", "SELECT", "DISTINCT", "BY", "(", "=", "AS") or after in (",", ")", "=", "AS")


def _commands(q: _Query) -> Iterator[Finding]:
    for i, t in enumerate(q.toks):
        if t.kind != st.WORD or not q.bare(i):
            continue
        word = t.upper
        if (word, q.word(i + 1)) in PAIRS:
            yield _at(t, "block", "comando", f"Comando não permitido em conexão somente leitura: {word} {q.word(i + 1)}",
                      detail=PAIRS[(word, q.word(i + 1))])  # fmt: skip
        elif word in WRITE:
            detail = ""
            if word in ("UPDATE", "DELETE") and _without_where(q, i):
                what = "altera" if word == "UPDATE" else "apaga"
                detail = f"Sem WHERE, o {word} {what} TODAS as linhas da tabela."
            fix = COLUMN_TIP.format(w=t.text.lower()) if _column_like(q, i) else ""
            yield _at(t, "block", "comando", f"Comando não permitido em conexão somente leitura: {word}",
                      detail=detail, fix=fix)  # fmt: skip


def _functions(q: _Query, kind: str) -> Iterator[Finding]:
    for i, t in enumerate(q.toks):
        if t.kind != st.WORD:
            continue
        name = t.text.lower()
        called = q.text(i + 1) == "("
        if called and name in FUNCTIONS:
            yield _at(t, "block", "funcao", f"A função {t.text} {FUNCTIONS[name]}.",
                      fix="Ela age no banco mesmo dentro de um SELECT: tire-a da consulta.")  # fmt: skip
        elif name.startswith("xp_") or (name.startswith("utl_") and q.text(i + 1) == "."):
            yield _at(t, "block", "funcao", f"{t.text} acessa o sistema do servidor, fora das tabelas.")
        elif name.startswith("dbms_") and q.text(i + 1) == "." and name not in ORACLE_SAFE:
            yield _at(t, "block", "funcao", f"O pacote {t.text} pode agir no banco.",
                      fix=f"Só leitura aceita: {', '.join(sorted(ORACLE_SAFE))}.")  # fmt: skip
        elif called and name in INNER:
            yield from _inner(q, i, kind)


def _inner(q: _Query, i: int, kind: str) -> Iterator[Finding]:
    """OPENQUERY, OPENROWSET e dblink: a consulta de dentro roda em outro banco, e também precisa ser de leitura."""
    t, depth = q.toks[i], q.depth[i + 1]
    inside = []
    for j in range(i + 2, len(q.toks)):
        if q.depth[j] == depth and q.text(j) == ")":
            break
        inside.append(q.toks[j])
    if t.text.lower() == "openrowset" and any(x.upper == "BULK" for x in inside):
        return  # OPENROWSET(BULK …) lê um arquivo: é leitura
    texts = [x for x in inside if x.kind == st.TEXT]
    if not texts:
        yield _at(t, "block", "dentro", f"{INNER[t.text.lower()]} sem a consulta de dentro escrita como texto.",
                  detail="Só dá para conferir uma consulta fixa.")  # fmt: skip
        return
    inner = check(texts[-1].value(), "odbc")
    if found := inner.blocked:
        yield _at(t, "block", "dentro", f"A consulta de dentro do {INNER[t.text.lower()]} não é só de leitura: {found.title}",
                  detail="Ela roda em outro banco, sem passar pela trava desta conexão.")  # fmt: skip


def _locks(q: _Query) -> Iterator[Finding]:
    for i, t in enumerate(q.toks):
        if t.kind != st.WORD or not q.bare(i) or q.text(i + 1) == "(":
            continue
        if t.upper in HARD_LOCKS:
            yield _at(
                t, "block", "trava", f"{t.upper} trava as linhas para escrita.", fix="Tire a dica de trava."
            )
        elif t.upper in LONG_LOCKS:
            yield _at(t, "warn", "trava_longa", f"{t.upper} segura uma trava enquanto lê.",
                      detail="Quem precisa gravar nessa tabela espera a consulta acabar.", fix="Tire a dica, se não for necessária.")  # fmt: skip
        elif t.upper in DIRTY:
            yield _at(t, "warn", "leitura_suja", f"{t.upper} lê dados ainda não confirmados.",
                      detail="Não trava ninguém, mas a mesma linha pode vir duas vezes ou faltar.",
                      fix="Use só quando um número aproximado basta.")  # fmt: skip


def _comma_join(q: _Query, start: int) -> bool:
    """O FROM em ``start`` lista tabelas com vírgula e não tem WHERE no mesmo nível."""
    depth, comma = q.depth[start], False
    for j in range(start + 1, len(q.toks)):
        if q.depth[j] < depth or (q.depth[j] == depth and q.text(j) == ")"):
            break
        if q.depth[j] != depth:
            continue
        word = q.word(j)
        if word == "WHERE":
            return False
        if word in CLAUSES - {"WHERE"} and word not in ("ON",):
            break
        comma = comma or q.text(j) == ","
    if not comma:
        return False
    return not any(q.word(j) == "WHERE" and q.depth[j] == depth for j in range(start, len(q.toks)))


def _weight(q: _Query) -> Iterator[Finding]:
    words = q.words()
    froms = [i for i, t in enumerate(q.toks) if t.upper == "FROM" and t.kind == st.WORD]
    if froms and "WHERE" not in words and not words & LIMITS:
        yield _at(q.toks[froms[0]], "warn", "sem_filtro", "Lê as tabelas inteiras: não há WHERE nem limite de linhas.",
                  detail="Numa tabela grande, a consulta pesa no banco e demora.",
                  fix="Filtre no WHERE (pelo período, por exemplo) ou limite as linhas.")  # fmt: skip
    for i, t in enumerate(q.toks):
        if t.upper == "CROSS" and q.word(i + 1) == "JOIN":
            yield _at(t, "warn", "cruzamento", "CROSS JOIN cruza todas as linhas de uma tabela com todas da outra.",
                      fix="Confira se é isso mesmo; senão, use JOIN … ON.")  # fmt: skip
        elif t.upper == "FROM" and _comma_join(q, i):
            yield _at(t, "warn", "cruzamento", "Tabelas separadas por vírgula, sem condição no WHERE: cruza tudo com tudo.",
                      fix="Junte com JOIN … ON, ou diga no WHERE como as linhas se ligam.")  # fmt: skip
        elif t.text == "*" and (q.word(i - 1) in ("SELECT", "DISTINCT") or q.text(i - 1) == "."):
            yield _at(t, "tip", "todas_colunas", "SELECT * traz todas as colunas.",
                      fix="Liste só as colunas de que você precisa: a leitura fica mais leve.")  # fmt: skip
        elif t.upper == "LIKE" and q.toks[i + 1 : i + 2] and q.toks[i + 1].kind == st.TEXT and q.toks[i + 1].value().startswith("%"):  # fmt: skip
            yield _at(t, "warn", "curinga", "LIKE começando com % não usa índice: lê a coluna inteira.",
                      fix="Se der, procure pelo começo do texto ('abc%').")  # fmt: skip
        elif t.upper in WRAPPERS and q.text(i + 1) == "(" and _in_where(q, i):
            yield _at(t, "tip", "funcao_no_filtro", f"{t.upper}(…) em volta da coluna, no filtro, impede o uso de índice.",
                      fix="Compare a coluna direto: data >= '2026-01-01' AND data < '2027-01-01' em vez de YEAR(data) = 2026.")  # fmt: skip
    if "RECURSIVE" in words and not words & LIMITS:
        yield Finding("warn", "recursao", "Consulta recursiva sem limite de linhas.",
                      fix="Garanta uma condição de parada ou limite as linhas.")  # fmt: skip
    if "ORDER" in words and not words & LIMITS:
        yield Finding("tip", "ordem", "Ordenar sem limite faz o banco ordenar tudo.",
                      fix="O programa pode ordenar depois, na caixa Sort, sem pesar no banco.")  # fmt: skip


def _in_where(q: _Query, i: int) -> bool:
    """A peça ``i`` está no WHERE (ou no HAVING) do mesmo nível ou de um nível acima."""
    for j in range(i - 1, -1, -1):
        word = q.word(j)
        if word in ("WHERE", "HAVING") and q.depth[j] <= q.depth[i]:
            return True
        if word in ("SELECT", "FROM", "GROUP", "ORDER") and q.depth[j] <= q.depth[i]:
            return False
    return False


def _reading(text: str, dialect: st.Dialect, kind: str) -> list[Finding]:
    q = _Query(st.tokens(text, dialect))
    found = list(_shape(q))
    if not any(f.code == "vazia" for f in found):
        found += [*_commands(q), *_functions(q, kind), *_locks(q), *_weight(q)]
    return found


def check(query: str, kind: str | None = None) -> Report:
    """O que a consulta tem de perigoso ou pesado. ``kind``: o banco da conexão (``None``: qualquer um, como o ODBC)."""
    readings = st.READINGS.get(kind or "odbc", st.READINGS["odbc"])
    results = [_reading(query or "", d, kind or "odbc") for d in readings]
    seen: dict[tuple[str, int, int, str], Finding] = {}
    for dialect, found in zip(readings, results, strict=True):
        for f in found:
            key = (f.code, f.line, f.column, f.title)
            if key in seen:
                continue
            everywhere = all(
                any((g.code, g.line, g.column, g.title) == key for g in other) for other in results
            )
            if not everywhere:
                f.reading = dialect.label
            seen[key] = f
    ordered = sorted(seen.values(), key=lambda f: (-RANK[f.level], f.line, f.column))
    return Report(ordered)
