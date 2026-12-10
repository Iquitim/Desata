"""XML no Input Data (spec 065, RF-6545): o elemento que se repete vira uma linha.

Segurança: o arquivo é lido em pedaços por um ``XMLPullParser`` e recusado se tiver ``<!DOCTYPE`` ou ``<!ENTITY``
em qualquer ponto: nenhuma entidade externa é buscada e nenhuma expansão de entidade acontece. Os atributos e os
filhos simples viram colunas; filhos repetidos ou com filhos viram texto JSON.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element, ParseError, XMLPullParser

import polars as pl

from prodata.errors import InvalidInputError

CHUNK = 1 << 20
TREE_ELEMENTS = 20_000  # a árvore e a sugestão olham o começo do arquivo
FORBIDDEN = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_FORBIDDEN_TEXT = (
    "{} tem uma declaração DOCTYPE ou ENTITY: por segurança, o programa não lê XML com entidades. Peça o "
    "arquivo sem essa declaração."
)


def local(tag: str) -> str:
    """O nome sem o espaço de nomes: ``{http://...}nota`` → ``nota``."""
    return tag.rsplit("}", 1)[-1]


def _events(path: Path) -> Iterator[tuple[str, Element]]:
    parser: XMLPullParser[Element] = XMLPullParser(events=("start", "end"))
    tail = b""
    try:
        with path.open("rb") as fh:
            while chunk := fh.read(CHUNK):
                if FORBIDDEN.search(tail + chunk):  # a sobra do pedaço anterior pega o que caiu na divisa
                    raise InvalidInputError(_FORBIDDEN_TEXT.format(path.name))
                tail = (tail + chunk)[-16:]
                parser.feed(chunk)
                yield from parser.read_events()  # type: ignore[misc]
            parser.close()
            yield from parser.read_events()  # type: ignore[misc]
    except ParseError as exc:
        if _has_forbidden(path):  # a declaração no meio do arquivo: o leitor recusa antes de chegar nela
            raise InvalidInputError(_FORBIDDEN_TEXT.format(path.name)) from exc
        raise InvalidInputError(f"{path.name} não é um XML válido: {exc}.") from exc


def _has_forbidden(path: Path) -> bool:
    tail = b""
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            if FORBIDDEN.search(tail + chunk):
                return True
            tail = (tail + chunk)[-16:]
    return False


def tree(path: Path) -> dict[str, Any]:
    """Os 3 primeiros níveis, na ordem em que aparecem, com o caminho e a contagem de cada elemento, e o elemento
    sugerido (o que se repete mais perto da raiz)."""
    stack: list[str] = []
    counts: Counter[tuple[str, ...]] = Counter()
    seen = 0
    for event, elem in _events(path):
        if event == "start":
            stack.append(local(elem.tag))
            if len(stack) <= 3:
                counts[tuple(stack)] += 1
            seen += 1
            if seen >= TREE_ELEMENTS:
                break
        else:
            stack.pop()
            if len(stack) >= 1:
                elem.clear()
    nodes: list[dict[str, Any]] = [
        {"caminho": "/".join(p), "nivel": len(p), "elemento": p[-1], "vezes": n} for p, n in counts.items()
    ]
    repeated = [(n, len(p), p[-1]) for p, n in counts.items() if n > 1 and len(p) > 1]
    best = max(repeated, key=lambda r: (-r[1], r[0]))[2] if repeated else ""  # o mais perto da raiz
    return {"niveis": nodes, "sugerido": best}


def _value(elem: Element) -> Any:
    if len(elem) == 0:
        return (
            (elem.text or "").strip()
            if not elem.attrib
            else {**elem.attrib, "texto": (elem.text or "").strip()}
        )
    out: dict[str, Any] = dict(elem.attrib)
    for child in elem:
        out.setdefault(local(child.tag), []).append(_value(child))
    return {k: v[0] if isinstance(v, list) and len(v) == 1 else v for k, v in out.items()}


def _row(elem: Element) -> dict[str, str | None]:
    row: dict[str, str | None] = {local(k): v for k, v in elem.attrib.items()}
    groups: dict[str, list[Element]] = {}
    for child in elem:
        groups.setdefault(local(child.tag), []).append(child)
    for name, children in groups.items():
        key = name if name not in row else f"{name}_filho"
        simple = len(children) == 1 and len(children[0]) == 0 and not children[0].attrib
        row[key] = (
            (children[0].text or "").strip() if simple
            else json.dumps([_value(c) for c in children] if len(children) > 1 else _value(children[0]),
                            ensure_ascii=False)
        )  # fmt: skip
    if len(elem) == 0 and (elem.text or "").strip():
        row["texto"] = (elem.text or "").strip()
    return row


def read_xml(path: Path, element: str = "", n_rows: int | None = None) -> pl.DataFrame:
    """Uma linha por ocorrência do elemento (sem ele: o sugerido)."""
    wanted = element.strip() or tree(path)["sugerido"]
    if not wanted:
        raise InvalidInputError(f"{path.name}: nenhum elemento se repete. Escolha o elemento no Como ler.")
    rows: list[dict[str, str | None]] = []
    inside = 0
    for event, elem in _events(path):
        name = local(elem.tag)
        if event == "start":
            inside += name == wanted
            continue
        if name == wanted:
            inside -= 1
            if inside == 0:  # o mais de fora, quando o elemento aparece dentro dele mesmo
                rows.append(_row(elem))
                elem.clear()
                if n_rows is not None and len(rows) >= n_rows:
                    break
    if not rows:
        raise InvalidInputError(f"{path.name}: o elemento {wanted} não aparece no arquivo.")
    columns = list(dict.fromkeys(k for r in rows for k in r))
    return pl.DataFrame(
        {c: [r.get(c) for r in rows] for c in columns}, schema=dict.fromkeys(columns, pl.String)
    )
