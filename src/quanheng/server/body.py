"""One limit on the body of every JSON request, enforced while the body arrives.

FastAPI reads a JSON body whole, then parses it, before a route sees any of it. So the body
is read here first, and no further than the limit: a request that goes past it is answered
413 at once, and the rest of it is never read. The routes that take a problem file have a
lower limit of their own (`quanheng.problem.limits.MAX_BYTES`) and read their body
themselves, the same way.
"""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from quanheng import zh
from quanheng.server.schemas import ApiError
from quanheng.server.store import MAX_BYTES

# The largest decision a file may hold is MAX_BYTES as the service writes it (indented). As
# a request it is compact; but a client may write every character outside ASCII as an
# escape, six bytes for the three of UTF-8. Twice the limit leaves room for that and for the
# rest of the request around the decision.
MAX_BODY = 2 * MAX_BYTES
# These take the text of a problem or market file, not JSON, and limit it themselves.
FILE_ROUTES = frozenset(
    {
        ("POST", "/api/problems"),
        ("POST", "/api/problems/check"),
        ("POST", "/api/markets"),
        ("POST", "/api/markets/check"),
    }
)


def _too_large(limit: int) -> bytes:
    message = zh.API_BODY_TOO_LARGE.format(limit=f"{limit:,}")
    return ApiError(code="too_large", message=message).model_dump_json().encode("utf-8")


class BodyLimit:
    """Reads the body of each request under ``/api`` before the application does."""

    def __init__(self, app: ASGIApp, *, limit: int = MAX_BODY) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "") if scope["type"] == "http" else ""
        under_api = path == "/api" or path.startswith("/api/")
        if not under_api or (scope["method"], path) in FILE_ROUTES:
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isascii() and declared.isdigit() and int(declared) > self.limit:
            await self._refuse(send)
            return
        arrived: list[Message] = []
        size = 0
        while True:
            message = await receive()
            arrived.append(message)
            if message["type"] != "http.request":  # the client went away
                break
            size += len(message.get("body", b""))
            if size > self.limit:
                await self._refuse(send)
                return
            if not message.get("more_body", False):
                break

        async def replay() -> Message:
            return arrived.pop(0) if arrived else await receive()

        await self.app(scope, replay, send)

    async def _refuse(self, send: Send) -> None:
        body = _too_large(self.limit)
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
