"""O texto de uma consulta em peças (spec 070, RF-7001): palavras, nomes entre aspas, textos, números e sinais.

Cada banco tem o seu jeito de escrever texto e comentário. O leitor recebe as regras de um banco e nunca confunde o que
está dentro de um texto, de um nome entre aspas ou de um comentário com comando. Ele não interpreta SQL: só separa.
"""

from __future__ import annotations

from dataclasses import dataclass

WORD = "word"  # palavra solta: comando, nome sem aspas, função
NAME = "name"  # nome entre aspas, colchetes ou crases
TEXT = "text"  # texto entre aspas simples
NUMBER = "number"
SYMBOL = "symbol"
EXEC_COMMENT = "exec_comment"  # /*! … */ do MySQL: o banco executa o que está dentro
OPEN = "open"  # texto, nome ou comentário que não fecha


@dataclass(frozen=True)
class Dialect:
    """As regras de escrita de um banco."""

    name: str
    label: str
    backslash: bool = False  # \' escapa a aspa dentro do texto (MySQL)
    dollar: bool = False  # $$texto$$ e $marca$texto$marca$ (Postgres)
    e_strings: bool = False  # E'…' com barra invertida (Postgres)
    hash_comment: bool = False  # # até o fim da linha (MySQL)
    dash_needs_space: bool = False  # -- só é comentário com espaço depois (MySQL)
    brackets: bool = False  # [nome] (SQL Server)
    backtick: bool = False  # `nome` (MySQL)
    nested: bool = False  # /* /* */ */ (Postgres e SQL Server)
    executable: bool = False  # /*! … */ (MySQL)


POSTGRES = Dialect("postgres", "PostgreSQL", dollar=True, e_strings=True, nested=True)
MSSQL = Dialect("mssql", "SQL Server", brackets=True, nested=True)
MYSQL = Dialect(
    "mysql", "MySQL", backslash=True, hash_comment=True, dash_needs_space=True, backtick=True, executable=True
)
ANSI = Dialect("ansi", "SQL padrão (Oracle e outros)")
# O banco de uma conexão ODBC pode ser qualquer um: a consulta precisa ser segura em todas as leituras.
READINGS: dict[str, tuple[Dialect, ...]] = {
    "postgres": (POSTGRES,),
    "mssql": (MSSQL,),
    "fabric": (MSSQL,),
    "odbc": (ANSI, MYSQL, MSSQL, POSTGRES),
}


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int
    column: int

    @property
    def upper(self) -> str:
        return self.text.upper()

    def value(self) -> str:
        """O conteúdo de um texto entre aspas simples, sem as aspas e com '' virando '."""
        body = self.text[self.text.index("'") + 1 : -1] if "'" in self.text else self.text
        return body.replace("''", "'")


class _Reader:
    def __init__(self, text: str, dialect: Dialect) -> None:
        self.s, self.d, self.i = text, dialect, 0
        self.tokens: list[Token] = []

    def where(self, at: int) -> tuple[int, int]:
        line = self.s.count("\n", 0, at) + 1
        return line, at - (self.s.rfind("\n", 0, at) + 1) + 1

    def add(self, kind: str, start: int, end: int) -> None:
        self.tokens.append(Token(kind, self.s[start:end], *self.where(start)))
        self.i = end

    def quoted(self, start: int, close: str, escapes: bool) -> int:
        """O fim de um trecho entre aspas que começa em ``start``; -1 quando não fecha. Aspa dobrada continua."""
        i = start + 1
        while i < len(self.s):
            ch = self.s[i]
            if escapes and ch == "\\":
                i += 2
                continue
            if ch == close:
                if self.s.startswith(close * 2, i) and close != "]":
                    i += 2
                    continue
                if close == "]" and self.s.startswith("]]", i):
                    i += 2
                    continue
                return i + 1
            i += 1
        return -1

    def block_comment(self, start: int) -> int:
        depth, i = 0, start
        while i < len(self.s):
            if self.s.startswith("/*", i):
                depth = depth + 1 if (self.d.nested or depth == 0) else depth
                i += 2
            elif self.s.startswith("*/", i):
                depth -= 1
                i += 2
                if depth == 0:
                    return i
            else:
                i += 1
        return -1

    def dollar_end(self, start: int) -> int:
        end = self.s.find("$", start + 1)
        tag = self.s[start : end + 1] if end > 0 else ""
        if not tag or not all(c.isalnum() or c == "_" for c in tag[1:-1]) or tag[1:2].isdigit():
            return 0  # não é uma marca: $1 (parâmetro) ou um $ solto
        close = self.s.find(tag, end + 1)
        return -1 if close < 0 else close + len(tag)

    def fail(self, start: int) -> None:
        self.add(OPEN, start, len(self.s))

    def step(self) -> None:
        s, d, i = self.s, self.d, self.i
        ch = s[i]
        if ch.isspace():
            self.i += 1
        elif (
            s.startswith("--", i) and not (d.dash_needs_space and i + 2 < len(s) and not s[i + 2].isspace())
        ) or (d.hash_comment and ch == "#"):
            end = s.find("\n", i)
            self.i = len(s) if end < 0 else end
        elif s.startswith("/*", i):
            end = self.block_comment(i)
            if end < 0:
                self.fail(i)
            elif d.executable and s.startswith("/*!", i):
                self.add(EXEC_COMMENT, i, end)
            else:
                self.i = end
        elif ch == "'" or (d.e_strings and ch in "eE" and s.startswith("'", i + 1)):
            quote = i + 1 if ch != "'" else i
            end = self.quoted(quote, "'", d.backslash or ch != "'")
            self.fail(i) if end < 0 else self.add(TEXT, i, end)
        elif ch == '"' or (d.backtick and ch == "`") or (d.brackets and ch == "["):
            end = self.quoted(i, {"[": "]"}.get(ch, ch), d.backslash and ch == '"')
            self.fail(i) if end < 0 else self.add(NAME, i, end)
        elif d.dollar and ch == "$" and (end := self.dollar_end(i)):
            self.fail(i) if end < 0 else self.add(TEXT, i, end)
        elif ch.isalpha() or ch == "_" or ord(ch) > 127:
            end = i
            while end < len(s) and (s[end].isalnum() or s[end] in "_$#@" or ord(s[end]) > 127):
                end += 1
            self.add(WORD, i, end)
        elif ch.isdigit():
            end = i
            while end < len(s) and (s[end].isalnum() or s[end] == "."):
                end += 1
            self.add(NUMBER, i, end)
        else:
            self.add(SYMBOL, i, i + 1)


def tokens(text: str, dialect: Dialect) -> list[Token]:
    """As peças da consulta, sem os comentários comuns (o comentário executável do MySQL fica, para ser barrado)."""
    reader = _Reader(text, dialect)
    while reader.i < len(text):
        reader.step()
    return reader.tokens
