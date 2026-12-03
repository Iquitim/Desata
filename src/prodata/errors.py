"""Erros de domínio. A API traduz ``code`` em status HTTP; o motor não conhece HTTP."""

from __future__ import annotations


class ProdataError(Exception):
    code = "invalid"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ProdataError):
    code = "not_found"


class ConflictError(ProdataError):
    code = "conflict"


class InvalidInputError(ProdataError):
    code = "invalid"


class TooLargeError(ProdataError):
    code = "too_large"


class MemoryAskError(ProdataError):
    """A leitura deve passar do que cabe na memória: a tela pergunta Parar ou Continuar assim mesmo (spec 049,
    RF-4957; spec 053, RF-5302). A resposta vale só para aquela execução. ``budget``: o que cabe (no CNPJ, 1/4 da
    memória do computador); ``title`` e ``tip``: o título e a dica da janela da pergunta; ``large``: o botão Usar o
    modo grande volume ajuda (a fonte lê em partes, spec 053)."""

    code = "memory"

    def __init__(
        self,
        message: str,
        estimate: int,
        memory: int,
        *,
        budget: int = 0,
        method: str = "",
        title: str = "",
        tip: str = "",
        large: bool = False,
    ) -> None:
        super().__init__(message)
        self.estimate = estimate
        self.memory = memory
        self.budget = budget or memory // 4
        self.method = method
        self.title = title
        self.tip = tip
        self.large = large
