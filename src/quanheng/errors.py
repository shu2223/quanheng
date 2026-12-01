class QuanhengError(Exception):
    """Base class of all errors raised by the Quanheng engine."""


class UnconfirmedInputError(QuanhengError):
    """Raised when something an LLM proposed has not been confirmed by the user.

    That is a quoted or LLM-inferred value, or a reference value or an order of levels that
    a problem file suggested.
    """

    def __init__(self, targets: list[str]) -> None:
        self.targets = targets
        super().__init__("unconfirmed inputs: " + ", ".join(targets))


class PatchError(QuanhengError):
    """Raised when a patch cannot be applied to a model."""


class ModelFileError(QuanhengError):
    """Raised when a model file cannot be read or is invalid."""
