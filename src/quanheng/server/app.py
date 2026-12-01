"""Assembling the FastAPI application."""

import html
import sys
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import quanheng
from quanheng import zh
from quanheng.errors import PatchError, UnconfirmedInputError
from quanheng.server.api import Refused, router
from quanheng.server.problems import ProblemNotFound, ProblemStore
from quanheng.server.schemas import ApiError, Issue
from quanheng.server.security import LocalOnly
from quanheng.server.store import MAX_BYTES, DecisionStore, NotFound, TooLarge, Unencodable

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


def _error(status: int, error: ApiError) -> JSONResponse:
    return JSONResponse(error.model_dump(mode="json"), status_code=status)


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
    app.include_router(router)

    @app.exception_handler(Refused)
    async def _refused(_: Request, exc: Refused) -> JSONResponse:
        return _error(exc.status, exc.error)

    @app.exception_handler(UnconfirmedInputError)
    async def _unconfirmed(_: Request, exc: UnconfirmedInputError) -> JSONResponse:
        # Cells alone keep the sentence they always had; a reference value or an order of
        # levels that a problem file suggested is not a "value" and is named as what it is.
        only_cells = all(target.startswith("scores.") for target in exc.targets)
        message = zh.API_UNCONFIRMED if only_cells else zh.API_UNCONFIRMED_SUGGESTIONS
        return _error(409, ApiError(code="unconfirmed", message=message, targets=exc.targets))

    @app.exception_handler(PatchError)
    async def _patch(_: Request, exc: PatchError) -> JSONResponse:
        return _error(400, ApiError(code="patch", message=str(exc)))

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
        return _error(404, ApiError(code="not_found", message=zh.API_NOT_FOUND))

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

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        issues = []
        for err in exc.errors():
            loc = [str(part) for part in err.get("loc", ())]
            if loc[:1] == ["body"]:
                loc = loc[1:]
            message = str(err.get("msg", "")).removeprefix(_VALUE_ERROR_PREFIX)
            issues.append(Issue(loc=".".join(loc), message=message))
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
        app.mount("/", StaticFiles(directory=settings.static_dir), name="static")

    app.add_middleware(LocalOnly, token=settings.token, allowed_origins=settings.allowed_origins)
    return app
