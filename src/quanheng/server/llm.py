"""HTTP routes under ``/api/llm``: optional language-model configuration and tasks."""

import secrets
from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Request, Response

from quanheng.choice.explain import explain_sections
from quanheng.choice.solve import solve_choice
from quanheng.llm.chat import ChatClient, Message
from quanheng.llm.draft import draft as run_draft
from quanheng.llm.explain import explain as run_explain
from quanheng.llm.fill import fill as run_fill
from quanheng.llm.settings import LlmConfig, SettingsProblem, SettingsStore, SettingsView
from quanheng.llm.translate import translate as run_translate
from quanheng.llm.zh import transport as transport_zh
from quanheng.server.common import ERRORS, Refused, invalid, within_budget
from quanheng.server.problem_routes import problem_check_of
from quanheng.server.problems import ProblemStore
from quanheng.server.schemas import (
    ApiError,
    Issue,
    LlmExplainResponse,
    LlmFillRequest,
    LlmFillResponse,
    LlmProblemRequest,
    LlmProblemResponse,
    LlmSettings,
    LlmTestOk,
    LlmWhatIfRequest,
    LlmWhatIfResponse,
    PutLlmSettings,
    SolveRequest,
)

router = APIRouter(prefix="/api/llm", responses=ERRORS)

_TEST_DEADLINE = 30.0
_TASK_BUDGET = 120.0
_DRAFT_DEADLINE = 240.0


def _settings(request: Request) -> SettingsStore:
    store: SettingsStore = request.app.state.llm
    return store


def _problems(request: Request) -> ProblemStore:
    store: ProblemStore = request.app.state.problems
    return store


def _client(request: Request) -> tuple[LlmConfig, ChatClient]:
    cfg = _settings(request).current()
    factory: Callable[[LlmConfig], ChatClient] = request.app.state.llm_client
    return cfg, factory(cfg)


def _as_schema(view: SettingsView) -> LlmSettings:
    return LlmSettings(
        configured=view.configured,
        source=view.source,
        base_url=view.base_url,
        model=view.model,
        key_set=view.key_set,
        remembered=view.remembered,
        problem=view.problem,
    )


@router.get("/settings")
def get_settings(request: Request) -> LlmSettings:
    return _as_schema(_settings(request).view())


@router.put("/settings")
def put_settings(request: Request, body: PutLlmSettings) -> LlmSettings:
    try:
        view = _settings(request).replace(
            base_url=body.base_url,
            model=body.model,
            api_key=body.api_key,
            remember=body.remember,
        )
    except SettingsProblem as exc:
        error = ApiError(
            code="invalid",
            message=exc.message,
            issues=[Issue(loc=exc.field, message=exc.message, code="settings")],
        )
        raise Refused(400, error) from exc
    return _as_schema(view)


@router.delete("/settings", status_code=204)
def delete_settings(request: Request) -> Response:
    _settings(request).forget()
    return Response(status_code=204)


@router.post("/test")
def test_connection(request: Request) -> LlmTestOk:
    _, client = _client(request)
    client.complete(
        [Message(role="user", content=transport_zh.TEST_PROMPT)], deadline=_TEST_DEADLINE
    )
    return LlmTestOk()


@router.post("/explain")
def explain(request: Request, body: SolveRequest) -> LlmExplainResponse:
    within_budget(body.model, body.samples)
    cfg, client = _client(request)
    result = solve_choice(body.model, samples=body.samples, seed=body.seed)
    explanation = explain_sections(body.model, result)
    paragraphs = run_explain(client, body.model, result, explanation, budget=_TASK_BUDGET)
    return LlmExplainResponse(paragraphs=paragraphs, model=cfg.model)


@router.post("/whatif")
def whatif(request: Request, body: LlmWhatIfRequest) -> LlmWhatIfResponse:
    _, client = _client(request)
    if not body.question.strip():
        raise invalid(transport_zh.WHATIF_QUESTION_BLANK)
    ops = run_translate(client, body.model, body.question, budget=_TASK_BUDGET)
    return LlmWhatIfResponse(ops=ops)


@router.post("/problem")
def draft_problem(request: Request, body: LlmProblemRequest) -> LlmProblemResponse:
    cfg, client = _client(request)
    if not body.text.strip():
        raise invalid(transport_zh.TEXT_BLANK)
    drafted = run_draft(
        client,
        body.text,
        previous=body.previous,
        model_name=cfg.model,
        today=date.today(),
        suffix=secrets.token_hex(3),
        deadline=_DRAFT_DEADLINE,
    )
    if drafted.cannot:
        return LlmProblemResponse(cannot=True, text=None, check=None)
    check = problem_check_of(drafted.text.encode("utf-8")) if drafted.text is not None else None
    return LlmProblemResponse(cannot=False, text=drafted.text, check=check)


@router.post("/fill")
def fill_from_text(request: Request, body: LlmFillRequest) -> LlmFillResponse:
    _, client = _client(request)
    stored = _problems(request).get(body.hash)
    if not body.text.strip():
        raise invalid(transport_zh.TEXT_BLANK)
    found = run_fill(client, body.text, stored.problem, budget=_TASK_BUDGET)
    return LlmFillResponse(options=found.options, cells=found.cells)
