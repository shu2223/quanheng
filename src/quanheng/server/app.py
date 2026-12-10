"""Assembling the FastAPI application."""

import html
import sys
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.routing import Match, Mount
from starlette.types import ASGIApp, Message, Receive, Scope, Send

import quanheng
from quanheng import zh
from quanheng.errors import PatchError, ScaleError, UnconfirmedInputError
from quanheng.llm.client import OpenAIClient
from quanheng.llm.errors import LlmError, OutputRejected
from quanheng.llm.errors import Refused as LlmRefused
from quanheng.llm.settings import LlmConfig, SettingsProblem, SettingsStore
from quanheng.server.api import router
from quanheng.server.body import BodyLimit
from quanheng.server.common import Refused
from quanheng.server.llm import router as llm_router
from quanheng.server.problem_routes import router as problem_router
from quanheng.server.problems import ProblemNotFound, ProblemStore
from quanheng.server.schemas import ApiError, Issue
from quanheng.server.security import LocalOnly
from quanheng.server.store import (
    MAX_BYTES,
    DecisionStore,
    NotFound,
    TooLarge,
    Unencodable,
    Unreadable,
)

STATIC_DIR = Path(__file__).parent / "static"
TOKEN_PLACEHOLDER = "__QUANHENG_TOKEN__"
_VALUE_ERROR_PREFIX = "Value error, "

# The interface loads nothing from other origins and must never be framed by another page.
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    ]
)
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": CSP,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    token: str
    allowed_origins: frozenset[str]
    static_dir: Path = field(default=STATIC_DIR)
    llm_env: LlmConfig | SettingsProblem | None = None


def _error(status: int, error: ApiError, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(error.model_dump(mode="json"), status_code=status, headers=headers)


def _under_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class _Pages(Mount):
    """The built interface at "/", for every path but those under ``/api``.

    Mounted at "/", the files would answer every path, those under ``/api`` included: a
    route asked with the wrong method would be looked for as a file. Under ``/api`` there
    are routes only, and what none of them answers is said like every other error there.
    """

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        path = scope.get("path", "")
        # The page is served at "/" only, with the token in it: the template that lies in the
        # folder under another name has the placeholder, and no security headers.
        if _under_api(path) or path.rstrip("/").lower() == "/index.html":
            return Match.NONE, {}
        return super().matches(scope)


class _WithStaticHeaders:
    """Adds to every file the interface serves the headers that stop a browser guessing."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "no-referrer")
            await send(message)

        await self.app(scope, receive, send_with)


def _not_built_page() -> str:
    title = html.escape(zh.UI_NOT_BUILT_TITLE)
    body = html.escape(zh.UI_NOT_BUILT_BODY)
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        f"<title>{title}</title>"
        '<body style="font:16px/1.6 -apple-system,system-ui,sans-serif;max-width:36em;'
        'margin:15vh auto;padding:0 16px">'
        f"<h1 style='font-size:22px'>{title}</h1><p>{body}</p></body></html>"
    )


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(
        title="Quanheng",
        version=quanheng.__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # One schema per class. Otherwise two classes of the same name, one only read and one
        # only written, would be told apart as "-Input" and "-Output", which says nothing
        # about which is which (see `quanheng.server.openapi`).
        separate_input_output_schemas=False,
    )
    app.state.store = DecisionStore(settings.data_dir)
    app.state.problems = ProblemStore(settings.data_dir)
    app.state.llm = SettingsStore(settings.data_dir, settings.llm_env)
    app.state.llm_client = lambda cfg: OpenAIClient(
        cfg, user_agent=f"quanheng/{quanheng.__version__}"
    )
    app.include_router(router)
    app.include_router(problem_router)
    app.include_router(llm_router)

    @app.exception_handler(LlmError)
    async def _llm_error(_: Request, exc: LlmError) -> JSONResponse:
        issues: list[Issue] = []
        if isinstance(exc, LlmRefused) and exc.said:
            issues = [Issue(loc="provider", message=exc.said, code="llm_refused")]
        elif isinstance(exc, OutputRejected):
            issues = [Issue(loc=exc.rule, message=exc.reason, code=exc.rule)]
        return _error(exc.status, ApiError(code=exc.code, message=exc.message, issues=issues))

    @app.exception_handler(Refused)
    async def _refused(_: Request, exc: Refused) -> JSONResponse:
        return _error(exc.status, exc.error)

    @app.exception_handler(UnconfirmedInputError)
    async def _unconfirmed(_: Request, exc: UnconfirmedInputError) -> JSONResponse:
        # Cells alone keep the sentence they always had; a reference value or an order of
        # levels that a problem file suggested is not a "value" and is named as what it is.
        only_cells = not any(target.startswith("criteria.") for target in exc.targets)
        message = zh.API_UNCONFIRMED if only_cells else zh.API_UNCONFIRMED_SUGGESTIONS
        return _error(409, ApiError(code="unconfirmed", message=message, targets=exc.targets))

    @app.exception_handler(PatchError)
    async def _patch(_: Request, exc: PatchError) -> JSONResponse:
        issues = [Issue(loc=loc, message=message, code="patch") for loc, message in exc.issues]
        return _error(400, ApiError(code="patch", message=exc.message, issues=issues))

    @app.exception_handler(ScaleError)
    async def _scale(_: Request, exc: ScaleError) -> JSONResponse:
        issues = [
            Issue(loc=target, message=message, code="scale")
            for target, message in zip(exc.targets, exc.messages, strict=True)
        ]
        return _error(400, ApiError(code="invalid", message=zh.API_SCALE, issues=issues))

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
        return _error(404, ApiError(code="not_found", message=zh.API_NOT_FOUND))

    @app.exception_handler(Unreadable)
    async def _unreadable(_: Request, exc: Unreadable) -> JSONResponse:
        # The file is there, so it is not "not found"; what is in it cannot be shown as it is.
        return _error(409, ApiError(code="unreadable", message=zh.API_DECISION_UNREADABLE))

    @app.exception_handler(ProblemNotFound)
    async def _problem_not_found(_: Request, exc: ProblemNotFound) -> JSONResponse:
        return _error(404, ApiError(code="not_found", message=zh.API_PROBLEM_NOT_FOUND))

    @app.exception_handler(TooLarge)
    async def _too_large(_: Request, exc: TooLarge) -> JSONResponse:
        message = zh.API_TOO_LARGE.format(limit=f"{MAX_BYTES:,}")
        return _error(413, ApiError(code="too_large", message=message))

    @app.exception_handler(Unencodable)
    async def _unencodable(_: Request, exc: Unencodable) -> JSONResponse:
        return _error(400, ApiError(code="invalid", message=zh.API_UNENCODABLE))

    @app.exception_handler(OSError)
    async def _storage(_: Request, exc: OSError) -> JSONResponse:
        # A folder that cannot be written, a full disk, something else where a file should
        # be. The answer says what kind of trouble it is and nothing about this machine;
        # which file it was is said where the service was started.
        print(zh.SERVE_STORAGE_ERROR.format(error=exc), file=sys.stderr, flush=True)
        return _error(500, ApiError(code="storage", message=zh.API_STORAGE))

    def allowed(path: str) -> str:
        """The methods the routes at this path answer, as the Allow header lists them."""
        methods = {
            method
            for route in (*router.routes, *problem_router.routes, *llm_router.routes)
            if isinstance(route, APIRoute) and route.path_regex.fullmatch(path)
            for method in route.methods or ()
        }
        return ", ".join(sorted(methods))

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException) -> Response:
        path = request.scope.get("path", "")
        if not _under_api(path):
            return await http_exception_handler(request, exc)
        if exc.status_code == 404:
            return _error(404, ApiError(code="not_found", message=zh.API_NO_SUCH_ROUTE))
        if exc.status_code == 405:
            message = zh.API_METHOD_NOT_ALLOWED.format(method=request.method)
            error = ApiError(code="method_not_allowed", message=message)
            return _error(405, error, headers={"Allow": allowed(path)})
        return _error(exc.status_code, ApiError(code="invalid", message=zh.API_INVALID))

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        issues = []
        for err in exc.errors():
            loc = [str(part) for part in err.get("loc", ())]
            if loc[:1] == ["body"]:
                loc = loc[1:]
            message = str(err.get("msg", "")).removeprefix(_VALUE_ERROR_PREFIX)
            issues.append(Issue(loc=".".join(loc), message=message, code=str(err.get("type", ""))))
        return _error(422, ApiError(code="invalid", message=zh.API_INVALID, issues=issues))

    index = settings.static_dir / "index.html"
    not_built = _not_built_page()

    @app.get("/", include_in_schema=False)
    def _index() -> HTMLResponse:
        # Read on every request: a rebuild renames the hashed assets the page points to.
        try:
            page = index.read_text(encoding="utf-8")
        except OSError:
            return HTMLResponse(not_built, headers=PAGE_HEADERS)
        return HTMLResponse(page.replace(TOKEN_PLACEHOLDER, settings.token), headers=PAGE_HEADERS)

    if settings.static_dir.is_dir():
        app.router.routes.append(
            _Pages(
                "/",
                app=_WithStaticHeaders(StaticFiles(directory=settings.static_dir)),
                name="static",
            )
        )

    # The last one added is the first to see a request: the access checks come before all.
    app.add_middleware(BodyLimit)
    app.add_middleware(LocalOnly, token=settings.token, allowed_origins=settings.allowed_origins)
    return app
