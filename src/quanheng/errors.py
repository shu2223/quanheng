class QuanhengError(Exception):
    """Base class of all errors raised by the Quanheng engine."""


class UnconfirmedInputError(QuanhengError):
    """Raised when something proposed by an external source has not been confirmed by the user.

    That is an imported value, or a reference value or an order of levels that a problem
    file suggested.
    """

    def __init__(self, targets: list[str]) -> None:
        self.targets = targets
        super().__init__("unconfirmed inputs: " + ", ".join(targets))


class PatchError(QuanhengError):
    """Raised when a patch cannot be applied to a model.

    `issues` are (place, message) pairs when the patched model is no decision; the text of
    the error is the message with one line for each of them.
    """

    def __init__(self, message: str, issues: list[tuple[str, str]] | None = None) -> None:
        self.message = message
        self.issues = issues or []
        lines = [f"{place}：{said}" if place else said for place, said in self.issues]
        super().__init__("\n".join([message, *lines]))


class ScaleError(QuanhengError):
    """Raised when a value lies too far from its criterion's reference values to be scored.

    `targets` are the cells, such as ``scores.a.size``; `messages` says why, one for each.
    """

    def __init__(self, targets: list[str], messages: list[str]) -> None:
        self.targets = targets
        self.messages = messages
        super().__init__("\n".join(messages))


class ModelFileError(QuanhengError):
    """Raised when a model file cannot be read or is invalid."""


class DraftIncompleteError(QuanhengError):
    """Raised when a decision draft still has gaps and so is not a decision yet."""

    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__("the draft is not filled in: " + ", ".join(missing))


class InstantiateError(QuanhengError):
    """Raised when no decision draft can be built from a problem file with what was given."""
