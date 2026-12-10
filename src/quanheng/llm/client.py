"""OpenAI-compatible chat-completions client over the Python standard library.

This is the only module in ``quanheng.llm`` that opens network connections. Everything
sent and received is bounded in bytes and total time, redirects are refused, loopback
hosts bypass system proxies, plain ``http`` connections verify the peer address is
loopback before sending a byte, and every transport error becomes an ``LlmError``.
"""

import http.client
import ipaddress
import json
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from typing import IO, Any, NoReturn

from quanheng import __version__
from quanheng.llm.chat import Message
from quanheng.llm.errors import BadAnswer, Refused, Unreachable
from quanheng.llm.settings import LlmConfig, is_loopback_host
from quanheng.llm.zh import transport as zh
from quanheng.problem import chars

MAX_RESPONSE_BYTES = 1_048_576
MAX_ERROR_READ_BYTES = 65_536
MAX_ERROR_CHARS = 300
_CHUNK_BYTES = 65_536
# How long one address may take to answer: a name with many dead addresses must not hold a
# worker for the whole deadline once per address. The reply itself may take the full deadline.
_CONNECT_TIMEOUT = 15.0
DEFAULT_USER_AGENT = f"quanheng/{__version__}"


class _RedirectError(Exception):
    """Raised immediately by `_NoRedirect` when the provider replies with 3xx."""


class _NotLocalError(OSError):
    """Raised when an ``http://`` connection resolved to a non-loopback peer."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every 3xx redirect without touching the target URL."""

    def _reject(self, fp: IO[bytes]) -> NoReturn:
        fp.close()
        raise _RedirectError()

    def http_error_302(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
    ) -> IO[bytes]:
        self._reject(fp)

    http_error_301 = http_error_302
    http_error_303 = http_error_302
    http_error_307 = http_error_302
    http_error_308 = http_error_302


def _peer_ip(sock: socket.socket) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """The address a connected socket is connected to, an IPv4 one in IPv6 dress undressed."""
    peer = str(sock.getpeername()[0]).split("%")[0]
    addr = ipaddress.ip_address(peer)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def _connect_within(connection: http.client.HTTPConnection) -> None:
    """`connection.connect()` with the connect step capped, the socket left with its timeout."""
    wanted = connection.timeout
    if isinstance(wanted, int | float):
        connection.timeout = min(float(wanted), _CONNECT_TIMEOUT)
    try:
        http.client.HTTPConnection.connect(connection)
    finally:
        connection.timeout = wanted
    if connection.sock is not None and isinstance(wanted, int | float):
        connection.sock.settimeout(wanted)


class _LoopbackHTTPConnection(http.client.HTTPConnection):
    """Plain ``http`` connection that verifies the connected peer is loopback before writing."""

    def connect(self) -> None:
        _connect_within(self)
        try:
            if self.sock is None or not _peer_ip(self.sock).is_loopback:
                raise _NotLocalError()
        except _NotLocalError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise _NotLocalError() from exc


class _SafeHTTPSConnection(http.client.HTTPSConnection):
    """``https`` connection that gives up on a dead address and never talks to a link-local one
    (169.254.169.254 and its like are where a cloud machine keeps its credentials)."""

    def connect(self) -> None:
        wanted = self.timeout
        if isinstance(wanted, int | float):
            self.timeout = min(float(wanted), _CONNECT_TIMEOUT)
        try:
            super().connect()
        finally:
            self.timeout = wanted
        try:
            if self.sock is None or _peer_ip(self.sock).is_link_local:
                raise _NotLocalError()
        except _NotLocalError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise _NotLocalError() from exc
        if isinstance(wanted, int | float):
            self.sock.settimeout(wanted)


class _SafeHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_SafeHTTPSConnection, req, context=getattr(self, "_context", None))


class _LoopbackHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_LoopbackHTTPConnection, req)


def _set_socket_timeout(fp: object, timeout: float) -> None:
    """Cap the underlying socket's timeout to ``timeout`` when exposed by `urllib`."""
    inner = getattr(fp, "fp", fp)
    raw = getattr(inner, "raw", None)
    sock = getattr(raw, "_sock", None)
    if sock is not None and hasattr(sock, "settimeout"):
        sock.settimeout(timeout)


def _scrub_key(text: str, api_key: str) -> str:
    """Replace every substring of `text` matching >= 4 consecutive chars of `api_key`.

    A key shorter than that has no four characters to match; where it stands as a whole, as
    the bearer token or in quotes, it is masked all the same.
    """
    if 0 < len(api_key) < 4:
        for shape in (f"Bearer {api_key}", f'"{api_key}"', f"'{api_key}'"):
            text = text.replace(shape, "Bearer ***" if shape.startswith("Bearer") else "***")
        return text
    if len(api_key) < 4 or not text:
        return text
    four_grams = {api_key[i : i + 4] for i in range(len(api_key) - 3)}
    masked = [False] * len(text)
    for i in range(len(text) - 3):
        if text[i : i + 4] in four_grams:
            masked[i : i + 4] = [True, True, True, True]
    if not any(masked):
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if masked[i]:
            out.append("***")
            while i < n and masked[i]:
                i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _scrub_provider_text(text: str, api_key: str) -> str | None:
    """Clean a provider error body for safe collapsed display (design 7.3)."""
    scrubbed = _scrub_key(text, api_key)
    scrubbed = scrubbed.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    cleaned = "".join(c for c in scrubbed if chars.kind_of(c) is None)
    cleaned = _scrub_key(cleaned, api_key).strip()
    if not cleaned:
        return None
    return cleaned[:MAX_ERROR_CHARS].strip() or None


def _read_error_said(exc: urllib.error.HTTPError, api_key: str, *, end: float) -> str | None:
    fp = exc.fp
    chunks: list[bytes] = []
    total = 0
    try:
        reader = getattr(fp, "read1", exc.read) if fp is not None else exc.read
        while total < MAX_ERROR_READ_BYTES:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            _set_socket_timeout(fp, remaining)
            chunk = reader(MAX_ERROR_READ_BYTES - total)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    except (OSError, http.client.HTTPException):
        return None
    if not chunks:
        return None
    return _scrub_provider_text(b"".join(chunks).decode("utf-8", errors="replace"), api_key)


def _parse_completion(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BadAnswer(zh.BAD_ANSWER_NOT_JSON) from exc
    try:
        data: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BadAnswer(zh.BAD_ANSWER_NOT_JSON) from exc
    if not isinstance(data, dict):
        raise BadAnswer(zh.BAD_ANSWER_NO_CONTENT)
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise BadAnswer(zh.BAD_ANSWER_NO_CONTENT)
    first = choices[0]
    if not isinstance(first, dict):
        raise BadAnswer(zh.BAD_ANSWER_NO_CONTENT)
    message = first.get("message")
    if not isinstance(message, dict):
        raise BadAnswer(zh.BAD_ANSWER_NO_CONTENT)
    content = message.get("content")
    if not isinstance(content, str) or not content:
        raise BadAnswer(zh.BAD_ANSWER_NO_CONTENT)
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in content):
        raise BadAnswer(zh.BAD_ANSWER_NOT_JSON)
    return content


def _map_url_error(exc: urllib.error.URLError) -> Unreachable:
    reason = exc.reason
    if isinstance(reason, _NotLocalError):
        return Unreachable("not_local")
    if isinstance(reason, ssl.SSLError):
        return Unreachable("tls")
    if isinstance(reason, socket.gaierror):
        return Unreachable("dns")
    if isinstance(reason, ConnectionRefusedError):
        return Unreachable("refused")
    if isinstance(reason, TimeoutError):
        return Unreachable("timeout")
    return Unreachable("other")


class OpenAIClient:
    """`ChatClient` speaking OpenAI-compatible ``POST {base_url}/chat/completions``."""

    def __init__(self, config: LlmConfig, *, user_agent: str = DEFAULT_USER_AGENT) -> None:
        self._config = config
        self._user_agent = user_agent

    def complete(self, messages: Sequence[Message], *, deadline: float) -> str:
        split = urllib.parse.urlsplit(self._config.base_url)
        scheme = split.scheme.lower()
        hostname = split.hostname
        if (
            not hostname
            or "?" in self._config.base_url
            or "#" in self._config.base_url
            or split.username is not None
            or split.password is not None
            or "@" in split.netloc
        ):
            raise Unreachable("other")
        if scheme == "http":
            if not is_loopback_host(hostname):
                raise Unreachable("not_local")
        elif scheme != "https":
            raise Unreachable("other")

        target_url = f"{self._config.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self._config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "User-Agent": self._user_agent,
        }
        if self._config.api_key:
            headers["Authorization"] = f"Bearer {self._config.api_key}"
        req = urllib.request.Request(target_url, data=body, headers=headers, method="POST")

        handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
        if scheme == "http":
            handlers.append(_LoopbackHTTPHandler())
        else:
            handlers.append(_SafeHTTPSHandler())
        if is_loopback_host(hostname):
            handlers.append(urllib.request.ProxyHandler({}))
        opener = urllib.request.build_opener(*handlers)

        end = time.monotonic() + deadline
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise Unreachable("timeout")

        try:
            with opener.open(req, timeout=remaining) as resp:
                reader = getattr(resp, "read1", resp.read)
                chunks: list[bytes] = []
                total = 0
                while True:
                    remaining = end - time.monotonic()
                    if remaining <= 0:
                        raise Unreachable("timeout")
                    _set_socket_timeout(resp, remaining)
                    chunk = reader(_CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_RESPONSE_BYTES:
                        raise BadAnswer(zh.BAD_ANSWER_TOO_LARGE)
                    chunks.append(chunk)
                raw = b"".join(chunks)
        except (Unreachable, Refused, BadAnswer):
            raise
        except _RedirectError as exc:
            raise Unreachable("redirect") from exc
        except _NotLocalError as exc:
            raise Unreachable("not_local") from exc
        except urllib.error.HTTPError as exc:
            try:
                if 300 <= exc.code < 400:
                    raise Unreachable("redirect") from exc
                said = _read_error_said(exc, self._config.api_key, end=end)
                raise Refused(exc.code, said) from exc
            finally:
                exc.close()
        except ssl.SSLError as exc:
            raise Unreachable("tls") from exc
        except socket.gaierror as exc:
            raise Unreachable("dns") from exc
        except ConnectionRefusedError as exc:
            raise Unreachable("refused") from exc
        except TimeoutError as exc:
            raise Unreachable("timeout") from exc
        except urllib.error.URLError as exc:
            raise _map_url_error(exc) from exc
        except (http.client.HTTPException, OSError, UnicodeError, ValueError) as exc:
            raise Unreachable("other") from exc

        return _parse_completion(raw)
