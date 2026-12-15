"""Palavras → linhas, e busca de rótulos nas linhas (spec 037).

As palavras chegam do leitor como ``{"t": texto, "p": página, "b": [x0, y0, x1, y1]}``, com caixa normalizada. As
distâncias horizontais são comparadas com a altura da linha já na mesma escala (usa a proporção da página), para que
"espaço grande" signifique o mesmo em retrato e paisagem.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from prodata.documents.types import normalize

Word = dict[str, Any]
Box = tuple[float, float, float, float]


def union(boxes: Iterable[Sequence[float]]) -> Box:
    items = list(boxes)
    return (
        min(b[0] for b in items),
        min(b[1] for b in items),
        max(b[2] for b in items),
        max(b[3] for b in items),
    )


def norm_word(text: str) -> str:
    """Palavra comparável: sem acento, minúscula, sem pontuação nas pontas ('líquido:' → 'liquido')."""
    return normalize(text).strip(":;,.()[]\"'–-")


def norm_tokens(text: str) -> list[str]:
    return [t for t in (norm_word(w) for w in text.split()) if t]


@dataclass
class Line:
    page: int
    aspect: float  # altura / largura da página
    words: list[Word] = field(default_factory=list)

    @property
    def top(self) -> float:
        return min(w["b"][1] for w in self.words)

    @property
    def bottom(self) -> float:
        return max(w["b"][3] for w in self.words)

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return max(self.bottom - self.top, 1e-4)

    @property
    def box(self) -> Box:
        return union(w["b"] for w in self.words)

    @property
    def text(self) -> str:
        return " ".join(w["t"] for w in self.words)

    def tokens(self) -> list[str]:
        return [norm_word(w["t"]) for w in self.words]

    def gap(self, left: Word, right: Word) -> float:
        """Distância horizontal entre duas palavras, em alturas de linha."""
        return (right["b"][0] - left["b"][2]) / (self.height / self.aspect)


def to_reading(box: Sequence[float], angle: int) -> Box:
    """Caixa na tela → espaço de leitura (texto correndo da esquerda para a direita, linhas de cima para baixo)."""
    x0, y0, x1, y1 = box
    if angle == 90:  # texto descendo na tela: a primeira linha fica à direita
        return y0, 1 - x1, y1, 1 - x0
    if angle == 180:
        return 1 - x1, 1 - y1, 1 - x0, 1 - y0
    if angle == 270:  # texto subindo
        return 1 - y1, x0, 1 - y0, x1
    return x0, y0, x1, y1


def to_screen(box: Sequence[float], angle: int) -> Box:
    """O inverso de :func:`to_reading`."""
    x0, y0, x1, y1 = box
    if angle == 90:
        return 1 - y1, x0, 1 - y0, x1
    if angle == 180:
        return 1 - x1, 1 - y1, 1 - x0, 1 - y0
    if angle == 270:
        return y0, 1 - x1, y1, 1 - x0
    return x0, y0, x1, y1


def group_lines(words: Sequence[Word], pages: Sequence[dict[str, Any]]) -> list[Line]:
    """Agrupa por página e altura: palavras cujo meio está a menos de meia altura do meio da linha ficam juntas.

    Tudo acontece no espaço de leitura da página (``t`` do leitor): numa página girada, "à direita" e "abaixo" seguem
    o texto, não a tela. Cada palavra das linhas leva ``b`` (leitura) e ``d`` (tela, para a origem).
    """
    lines: list[Line] = []
    by_page: dict[int, list[Word]] = {}
    for w in words:
        by_page.setdefault(w["p"], []).append(w)
    for page in sorted(by_page):
        info = pages[page] if page < len(pages) else {"w": 1, "h": 1}
        angle = int(info.get("t", 0))
        aspect = info["h"] / info["w"] if info["w"] else 1.0
        if angle in (90, 270):
            aspect = 1 / aspect
        items = [
            {"t": w["t"], "p": w["p"], "b": to_reading(w["b"], angle), "d": w["b"]} for w in by_page[page]
        ]
        current: Line | None = None
        for w in sorted(items, key=lambda w: (w["b"][1] + w["b"][3]) / 2):
            middle = (w["b"][1] + w["b"][3]) / 2
            height = w["b"][3] - w["b"][1]
            if current is not None and abs(middle - current.middle) < 0.5 * min(height, current.height):
                current.words.append(w)
            else:
                current = Line(page, aspect, [w])
                lines.append(current)
    for line in lines:
        line.words.sort(key=lambda w: w["b"][0])
    return lines


@dataclass(frozen=True)
class LabelHit:
    line: Line
    start: int  # índice da primeira palavra do rótulo na linha
    end: int  # índice depois da última

    @property
    def words(self) -> list[Word]:
        return self.line.words[self.start : self.end]

    @property
    def box(self) -> Box:
        return union(w["b"] for w in self.words)


# Curingas do rótulo (0.9.6): a parte que muda de um PDF para o outro ("julho de 2026" no relatório de julho,
# "agosto de 2026" no de agosto) vale qualquer valor daquele tipo.
MONTHS = frozenset({"janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
                    "novembro", "dezembro", "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"})  # fmt: skip
_YEAR = re.compile(r"^(19|20)\d\d$")
_MON = r"(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-z]*[/.-](\d{2}|\d{4})"  # "jun/26", "dez/2025" (spec 073)
_DATE = re.compile(
    rf"^(\d{{1,2}}[/.-])?\d{{1,2}}[/.-](\d{{2}}|\d{{4}})$|^\d{{4}}-\d{{2}}(-\d{{2}})?$|^{_MON}([-–]{_MON})?$"
)
_NUMBER = re.compile(r"^[-+]?\d[\d.,]*%?$")
WILDCARDS: dict[str, Callable[[str], bool]] = {
    "[mes]": lambda t: t in MONTHS,
    "[ano]": lambda t: bool(_YEAR.match(t)),
    "[data]": lambda t: bool(_DATE.match(t)),
    "[numero]": lambda t: bool(_NUMBER.match(t)),
    "[*]": lambda t: True,
}


def label_matchers(label: str) -> list[Callable[[str], bool]]:
    """Uma comparação por palavra do rótulo: igual (sem acento nem maiúscula) ou o curinga ([mês], [ano]...)."""
    out: list[Callable[[str], bool]] = []
    for raw in label.split():
        key = normalize(raw).strip(":;,.")
        if key in WILDCARDS:
            out.append(WILDCARDS[key])
        elif word := norm_word(raw):
            out.append(word.__eq__)
    return out


def wildcard_of(raw: str) -> str | None:
    """O curinga de uma palavra que muda de um PDF para outro (mês, ano, data, número), ou ``None`` se ela é fixa.
    Um curinga já escrito devolve ele mesmo."""
    if normalize(raw).strip(":;,.") in WILDCARDS:
        return raw
    token = norm_word(raw)
    if token in MONTHS:
        return "[mês]"
    if _YEAR.match(token):
        return "[ano]"
    if _DATE.match(token):
        return "[data]"
    if _NUMBER.match(token):
        return "[número]"
    return None


def stable_phrase(text: str) -> str:
    """O texto sem o que muda de um PDF para outro (spec 073): nas pontas, valor e pontuação solta saem
    ("TOTAL 289.346" → "TOTAL"); no meio, o valor vira curinga. Só valores: devolve vazio."""
    words = [(wildcard_of(raw), raw) for raw in text.split()]
    words = [(w, raw) if w is None else (w, w) for w, raw in words]
    loose = [w is not None or not norm_word(raw) for w, raw in words]
    if all(loose):
        return ""
    first = loose.index(False)
    last = len(loose) - 1 - loose[::-1].index(False)
    return " ".join(raw for _, raw in words[first : last + 1])


def stable_start(text: str, size: int = 2) -> str:
    """O começo de uma linha para "termina em" e "excluir" (comparados no início da linha): as ``size`` primeiras
    palavras, com os valores como curinga e sem valor no fim ("TOTAL 289.346" → "TOTAL"). Vai até a primeira palavra
    fixa, para não virar só curinga."""
    words = [
        (wildcard_of(raw) or raw, wildcard_of(raw) is None and bool(norm_word(raw))) for raw in text.split()
    ]
    fixed = [i for i, (_, ok) in enumerate(words) if ok]
    if not fixed:
        return " ".join(w for w, _ in words[:size])
    cut = words[: max(size, fixed[0] + 1)]
    while not cut[-1][1]:
        cut.pop()
    return " ".join(w for w, _ in cut)


def wildcard_phrase(text: str) -> str:
    """Todos os valores do texto como curinga, sem cortar as pontas (cabeçalho feito só de valores)."""
    return " ".join(wildcard_of(raw) or raw for raw in text.split())


def generalize(label: str) -> tuple[str, list[str]]:
    """Troca o que muda de mês para mês (nome do mês, ano, data) pelo curinga. Devolve o rótulo e o que trocou."""
    words, changed = [], []
    for raw in label.split():
        token = norm_word(raw)
        wild = ("[mês]" if token in MONTHS else "[ano]" if _YEAR.match(token) else "[data]" if _DATE.match(token)
                else None)  # fmt: skip
        if wild and not raw.startswith("["):
            changed.append(f"{raw.strip(':;,.')} → {wild}")
            words.append(wild)
        else:
            words.append(raw)
    return " ".join(words), changed


def find_label(lines: Sequence[Line], label: str) -> list[LabelHit]:
    """Ocorrências do rótulo, palavra por palavra, sem acento nem maiúscula nem pontuação nas pontas; com os
    curingas, a parte que muda vale qualquer valor daquele tipo."""
    wanted = label_matchers(label)
    if not wanted:
        return []
    hits = []
    n = len(wanted)
    for line in lines:
        # só as palavras de verdade: um "-" solto vira token vazio e não pode quebrar o rótulo
        real = [(i, t) for i, t in enumerate(line.tokens()) if t]
        tokens = [t for _, t in real]
        for k in range(len(tokens) - n + 1):
            if all(match(tok) for match, tok in zip(wanted, tokens[k : k + n], strict=True)):
                hits.append(LabelHit(line, real[k][0], real[k + n - 1][0] + 1))
    return hits


def _matches_at(tokens: Sequence[str], at: int, wanted: Sequence[Callable[[str], bool]]) -> bool:
    return all(match(tok) for match, tok in zip(wanted, tokens[at : at + len(wanted)], strict=True))


def line_matches(line: Line, phrases: Sequence[str]) -> bool:
    """A linha contém todas as frases, na ordem (cabeçalho de tabela). As frases aceitam curingas (spec 073)."""
    tokens = [t for t in line.tokens() if t]
    pos = 0
    for phrase in phrases:
        wanted = label_matchers(phrase)
        found = next(
            (i for i in range(pos, len(tokens) - len(wanted) + 1) if _matches_at(tokens, i, wanted)),
            -1,
        )
        if not wanted or found < 0:
            return False
        pos = found + len(wanted)
    return True


def line_starts_with(line: Line, phrases: Sequence[str]) -> bool:
    tokens = [t for t in line.tokens() if t]
    for phrase in phrases:
        wanted = label_matchers(phrase)
        if wanted and len(tokens) >= len(wanted) and _matches_at(tokens, 0, wanted):
            return True
    return False
