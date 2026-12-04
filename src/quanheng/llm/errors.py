"""What can go wrong between asking a language model and having something fit to show."""

from quanheng.errors import QuanhengError
from quanheng.llm.zh import transport as zh


class LlmError(QuanhengError):
    """Base class.

    `code` and `status` are what the service answers with; `message` is for people.
    """

    code = "llm_error"
    status = 502

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class NotConfigured(LlmError):
    """No language model is set up, or what is set up cannot be used; `problem` says why."""

    code = "llm_not_configured"
    status = 409

    def __init__(self, problem: str | None = None) -> None:
        self.problem = problem
        said = zh.NOT_CONFIGURED if problem is None else zh.NOT_CONFIGURED_BECAUSE
        super().__init__(said.format(problem=problem))


class EnvManaged(LlmError):
    """The settings come from the environment and cannot be changed through the service."""

    code = "llm_env_managed"
    status = 409

    def __init__(self) -> None:
        super().__init__(zh.ENV_MANAGED)


class Unreachable(LlmError):
    """No answer came: `kind` is one of the keys of `zh.UNREACHABLE`."""

    code = "llm_unreachable"

    def __init__(self, kind: str) -> None:
        self.kind = kind if kind in zh.UNREACHABLE else "other"
        super().__init__(zh.UNREACHABLE[self.kind])


class Refused(LlmError):
    """The provider answered with a status other than 200.

    `said` is the provider's own text, already cleaned for showing (and never part of
    `message`): it is not ours, and it may say anything.
    """

    code = "llm_refused"

    def __init__(self, http_status: int, said: str | None = None) -> None:
        self.http_status = http_status
        self.said = said
        if http_status in zh.REFUSED_HINTS:
            hint = zh.REFUSED_HINTS[http_status]
        else:
            hint = zh.REFUSED_HINT_SERVER if http_status >= 500 else zh.REFUSED_HINT_OTHER
        super().__init__(zh.REFUSED.format(status=http_status, hint=hint))


class BadAnswer(LlmError):
    """The provider answered 200 with something that is no chat completion."""

    code = "llm_bad_answer"

    def __init__(self, what: str) -> None:
        self.what = what
        super().__init__(zh.BAD_ANSWER.format(what=what))


class OutputRejected(LlmError):
    """The model answered, and its answer did not pass a feature's check.

    `rule` is the rule of the design it broke ("E4", "W6", "R1" for the shape of the answer);
    `reason` is a sentence written by code that says what kind of thing was wrong. Nothing of
    the rejected answer is kept here: it is thrown away.
    """

    code = "llm_output_rejected"
    status = 422

    def __init__(self, rule: str, reason: str) -> None:
        self.rule = rule
        self.reason = reason
        super().__init__(zh.OUTPUT_REJECTED)
