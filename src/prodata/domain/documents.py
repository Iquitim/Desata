"""CNPJ numérico e alfanumérico (spec 058): a regra num lugar só.

Desde julho de 2026, a Receita Federal emite CNPJ com letras e números nas 12 primeiras posições; os 2 dígitos
verificadores continuam numéricos, calculados por módulo 11 com o valor de cada caractere igual ao código ASCII menos
48 (o número vale ele mesmo; A vale 17, B 18…). Os CNPJs só com números continuam valendo pela mesma conta.
Minúsculas são aceitas e tratadas como maiúsculas (decisão do usuário em 2026-12-03). A cópia da tela fica em
``web/js/quality_rules.js`` (``validCnpj``), conferida com os mesmos casos (``tests/cnpj_casos.json``).
"""

from __future__ import annotations

import re

_WEIGHTS_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_WEIGHTS_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PUNCTUATION = re.compile(r"[.\-/\s]")
CNPJ_SHAPE = re.compile(r"[A-Z0-9]{12}\d{2}")


def normalize_cnpj(text: str) -> str:
    """Sem pontos, barra, traço e espaços, em maiúsculas: ``12.abc.345/01de-35`` vira ``12ABC34501DE35``."""
    return _PUNCTUATION.sub("", str(text).strip().upper())


def _check_digit(chars: str, weights: tuple[int, ...]) -> int:
    rest = sum((ord(c) - 48) * w for c, w in zip(chars, weights, strict=True)) % 11
    return 0 if rest < 2 else 11 - rest


def cnpj_check_digits(base12: str) -> str:
    """Os dois dígitos verificadores das 12 primeiras posições (já em maiúsculas)."""
    first = _check_digit(base12, _WEIGHTS_1)
    return f"{first}{_check_digit(base12 + str(first), _WEIGHTS_2)}"


def valid_cnpj(text: str) -> bool:
    """Numérico ou alfanumérico, com ou sem pontuação, em maiúsculas ou minúsculas. Catorze caracteres iguais têm
    dígito verificador certo, mas não são CNPJ."""
    raw = normalize_cnpj(text)
    if not CNPJ_SHAPE.fullmatch(raw) or len(set(raw)) == 1:
        return False
    return cnpj_check_digits(raw[:12]) == raw[12:]
