"""What this layer asks of a language model: messages in, one text out."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


class ChatClient(Protocol):
    """Anything that answers a conversation with one text.

    `deadline` is how many seconds this one call may take in all. A client raises an
    `LlmError` when it cannot answer; it never returns part of an answer.
    """

    def complete(self, messages: Sequence[Message], *, deadline: float) -> str: ...
