"""Keeping other web pages from calling the local service.

Three checks, each enough to stop a different attack:

1. ``Host`` must be a loopback name. This stops DNS rebinding, where an attacker's domain
   is made to resolve to 127.0.0.1 so the browser treats it as same-origin.
2. A request that carries ``Origin`` must come from this service's own address (or, in
   development mode, from the front-end dev server).
3. Every ``/api/`` request must carry ``X-Quanheng-Token``. The token is random per launch
   and only ever written into the page this service serves; other origins cannot read that
   page, and a custom header forces a CORS preflight that this service never approves.
"""

import json
import secrets

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from quanheng import zh

TOKEN_HEADER = "x-quanheng-token"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def _hostname(host: str) -> str:
    if host.startswith("["):  # [::1]:8765
        name, closed, rest = host.partition("]")
        # Nothing may follow the bracket but a port: "[::1]evil" is not "[::1]".
        if not closed or not (
            rest == "" or (rest.startswith(":") and rest[1:].isascii() and rest[1:].isdigit())
        ):
            return ""
        return name + "]"
    name, sep, port = host.rpartition(":")
    if sep:
        if not (port.isascii() and port.isdigit()):
            return ""
        return name.lower()
    return host.lower()


class LocalOnly:
    def __init__(self, app: ASGIApp, *, token: str, allowed_origins: frozenset[str]) -> None:
        self.app = app
        self.token = token
        self.allowed_origins = allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if not self._allowed(scope["path"], headers):
            body = json.dumps(
                {"code": "forbidden", "message": zh.API_FORBIDDEN}, ensure_ascii=False
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json; charset=utf-8"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)

    def _allowed(self, path: str, headers: Headers) -> bool:
        if _hostname(headers.get("host", "")) not in LOOPBACK_HOSTS:
            return False
        origin = headers.get("origin")
        if origin is not None and origin not in self.allowed_origins:
            return False
        if headers.get("sec-fetch-site") == "cross-site":
            return False
        if path.startswith("/api/") or path == "/api":
            sent = headers.get(TOKEN_HEADER, "")
            return secrets.compare_digest(sent.encode(), self.token.encode())
        return True
