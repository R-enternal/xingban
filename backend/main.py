import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date
from html import escape
import json
import logging
from secrets import token_urlsafe
import sqlite3
from collections.abc import Sequence
from typing import Callable, Optional

from fastapi import Depends, FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import UUID4
from starlette.exceptions import HTTPException

from agent.memory import MemoryScope
from agent.loop import access_guard
from agent.courses import course_for
from agent.service import Agent, AgentUnavailable, StageRecord, render_summary
from agent.transport import BailianTransport, MockTransport, Transport
from agent.web import WebScope
from backend.accounts import Account, COOKIE_NAME, account_id, local_date, years_old
from backend.family import Family, DEVICE
from backend.memory import Memories
from backend.practice import install_practice
from backend.config import ROOT, Settings, model_transport, web_search
from backend.history import HistoryScope
from backend.schemas import (
    AccountResponse, BirthdayRequest, ChatRequest, ChatResponse, ErrorResponse, HealthResponse,
    ImportRequest, LocalChatRequest, LocalSessionResponse, MemoryEntry, MemoryList, MemorySettings, MemoryUpdate,
    FeedbackRequest, NewSession, SessionList, SessionResponse,
)
from backend.storage import ChatContext, ConversationConflict, Run, Session, Storage, Turn

logger = logging.getLogger(__name__)
WEB_DIR = ROOT / "web"
SUMMARY_SLACK = 6


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str):
        super().__init__(error)
        self.response = ErrorResponse(code=status, message=message, error=error)


def error_response(error: ErrorResponse) -> JSONResponse:
    return JSONResponse(status_code=error.code, content=error.model_dump())


def create_app(
    settings: Optional[Settings] = None, *, transport: Optional[Transport] = None,
    today: Callable[[], date] = local_date,
) -> FastAPI:
    config = settings if settings is not None else Settings.load()
    store = Storage(config.db_path, config.mode, today)
    family = Family(store, ApiError)
    memories = Memories(store)
    configured = bool(transport is not None or config.mode == "mock" or config.api_key)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await run_in_threadpool(store.initialize)
        await run_in_threadpool(family.initialize)
        model = transport
        if model is None:
            if config.mode == "mock":
                model = MockTransport(product_name=config.product_name)
            else:
                model = model_transport(config) or BailianTransport(api_key=None)
        app.state.agent = Agent(model, product_name=config.product_name, context_tokens=config.context_tokens)
        app.state.web = web_search(config)
        logger.info("service started mode=%s configured=%s web_search=%s", config.mode, configured, config.web_search)
        try:
            yield
        finally:
            await model.aclose()
            for part in app.state.web or ():
                if part is not None:
                    await part.aclose()

    app = FastAPI(title=f"{config.product_name} API", version="2.0.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/") or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError):
        return error_response(exc.response)

    @app.exception_handler(ConversationConflict)
    async def handle_conflict(_request: Request, exc: ConversationConflict):
        error = str(exc)
        status, message = {
            "chat_rate_limit": (429, "发送太快了，请稍等一分钟再试。"),
            "account_changed": (409, "本机账户已变化，请刷新页面后继续。"),
            "session_not_found": (404, "这个会话已无法访问，可以开始新对话。"),
            "birthday_required": (409, "请先在账户信息中填写符合 6–18 岁范围的生日。"),
            "birthday_out_of_range": (422, "目前仅支持 6–18 岁，请核对生日。"),
            "age_policy_changed": (409, "这个会话只能查看。请用当前账户年龄开始新对话。"),
        }[error]
        return error_response(ErrorResponse(code=status, error=error, message=message))

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, exc: RequestValidationError):
        fields = {e["loc"][-1] for e in exc.errors() if e["loc"]}
        if "message" in fields:
            message = "请输入 1–2000 个字符的聊天内容。"
        elif fields & {"guardian","student","pin"}:
            message = "请使用 6–12 位数字作为口令。"
        elif "birthday" in fields:
            return error_response(ErrorResponse(code=422, error="invalid_birthday", message="请输入有效的出生日期。"))
        elif fields & {"subject", "content", "enabled"}:
            message = "学习记录的主题不超过 24 个字，内容不超过 100 个字，请重新填写。"
        elif "age_mode" in fields and _request.url.path.startswith("/api/local/"):
            message = "年龄由账户生日计算，请移除请求里的年龄模式。"
        elif "age_mode" in fields:
            message = "请选择儿童模式或青少年模式。"
        else:
            message = "请求格式有误，请重新操作。"
        return error_response(ErrorResponse(code=422, error="invalid_request", message=message))

    @app.exception_handler(HTTPException)
    async def handle_http_error(_request: Request, exc: HTTPException):
        detail = exc.detail if _request.url.path == "/api/local/practice" and exc.status_code in (409,422) else "这个地址暂时无法使用。"
        return error_response(ErrorResponse(code=exc.status_code, error="http_error", message=detail))

    @app.exception_handler(sqlite3.Error)
    async def handle_database_error(_request: Request, _exc: sqlite3.Error):
        logger.error("database operation failed")
        return error_response(ErrorResponse(code=503, error="storage_unavailable", message="会话暂时无法访问，请稍后再试。"))

    def session_payload(session: Optional[Session]) -> SessionResponse:
        if session is None:
            raise ApiError(404, "session_not_found", "这个会话已无法访问，可以开始新对话。")
        return SessionResponse(
            session_id=session.session_id,
            age_mode=session.age_mode,
            mode=config.mode,
            messages=session.messages(),
        )

    def local_session_payload(session: Optional[Session], account: Account) -> LocalSessionResponse:
        if session is None:
            raise ConversationConflict("session_not_found")
        return LocalSessionResponse(
            session_id=session.session_id, age_mode=session.age_mode, mode=config.mode,
            messages=session.messages(), read_only=not session.can_write(account, today()),
        )

    def resolve_account(request: Request) -> Optional[Account]:
        return family.resolve(request)

    def require_account(request: Request) -> Account:
        account = resolve_account(request)
        if account is None:
            raise ApiError(401, "account_required", "请刷新页面以打开本机账户。")
        expected_scope = request.headers.get("X-Local-Account")
        if (expected_scope is not None or DEVICE in request.cookies) and expected_scope != account.draft_scope:
            raise ConversationConflict("account_changed")
        return account

    def legacy_only(request: Request) -> None:
        if COOKIE_NAME in request.cookies or DEVICE in request.cookies:
            raise ApiError(403, "legacy_account_isolated", "此接口用于独立 API 客户端。本机账户请使用对话页。")

    def account_payload(account: Account, shared=False, search=True) -> AccountResponse:
        current_date = today()
        return AccountResponse(
            product_name=config.product_name, mode=config.mode, configured=configured,
            draft_scope=account.draft_scope, birthday=account.birthday.isoformat() if account.birthday else None,
            age=years_old(account.birthday, current_date) if account.birthday else None,
            age_mode=account.age_mode(current_date), level=account.level, shared=shared,
            search_opt_in=bool(search and config.web_search == "bing-opt-in"),
        )

    def chat_payload(session: Session, turn: Turn) -> ChatResponse:
        return ChatResponse(
            session_id=session.session_id,
            mode=config.mode,
            reply=turn.reply,
            task_type=turn.task_type,
            risk_level=turn.risk_level,
            outcome=turn.outcome,
            run_id=turn.run_id,
            sources=json.loads(turn.sources) if turn.sources else None,
            details=json.loads(turn.details) if turn.details else None,
        )

    @app.get("/api/health", response_model=HealthResponse)
    async def health():
        return HealthResponse(mode=config.mode, configured=configured)

    @app.get("/api/local/account", response_model=AccountResponse)
    def local_account(request: Request, response: Response):
        account = resolve_account(request)
        if DEVICE in request.cookies:
            return account_payload(account, True, family.current(request).get("search"))
        token = request.cookies.get(COOKIE_NAME)
        if account is None:
            token = token_urlsafe(32)
            account = store.create_account(account_id(token))
        response.set_cookie(COOKIE_NAME, token, max_age=400 * 24 * 60 * 60, httponly=True,
                            secure=request.url.scheme == "https", samesite="strict")
        return account_payload(account)

    def scoped_account(request: Request, account: Account = Depends(require_account)) -> Account:
        if request.headers.get("X-Local-Account") != account.draft_scope:
            raise ConversationConflict("account_changed")
        return account

    family.install(app, scoped_account, config)
    install_practice(app, store, scoped_account)

    @app.get("/api/local/account/export")
    def export_local_account(account: Account = Depends(scoped_account)):
        data = store.export_account(account.key)
        with store.connection() as db:
            data["permissions"] = [dict(row) for row in db.execute(
                "SELECT changed_at,cloud,search,provider,engine FROM permissions WHERE account_id=?", (account.key,))]
        return {"code": 200, "data": data}

    @app.delete("/api/local/account")
    def delete_local_account(request: Request, response: Response, account: Account = Depends(scoped_account)):
        if DEVICE in request.cookies:
            raise ApiError(403, "guardian", "请在家庭档案中由监护人删除。")
        store.delete_account(account.key)
        response.delete_cookie(COOKIE_NAME, httponly=True, samesite="strict")
        return {"code": 200}

    @app.put("/api/local/account", response_model=AccountResponse)
    def update_local_account(request: Request, data: BirthdayRequest, account: Account = Depends(require_account)):
        shared = DEVICE in request.cookies
        if shared:
            family.guardian(request, data.guardian)
        try:
            birthday = date.fromisoformat(data.birthday)
            if birthday.isoformat() != data.birthday:
                raise ValueError
        except ValueError:
            raise ApiError(422, "invalid_birthday", "请输入有效的出生日期。") from None
        if birthday > today():
            raise ApiError(422, "birthday_future", "生日不能晚于今天。")
        return account_payload(store.save_birthday(account.key, birthday), shared,
                               not shared or family.current(request).get("search"))

    @app.get("/api/local/sessions", response_model=SessionList)
    def list_local_sessions(account: Account = Depends(require_account)):
        return SessionList(sessions=store.list_sessions(account))

    @app.get("/api/local/session/{session_id}", response_model=LocalSessionResponse)
    def get_local_session(session_id: UUID4, account: Account = Depends(require_account)):
        return local_session_payload(store.get(str(session_id), account.key), account)

    @app.put("/api/local/session/{session_id}/feedback/{run_id}")
    def rate_reply(session_id: UUID4, run_id: str, data: FeedbackRequest, account: Account = Depends(scoped_account)):
        store.rate_reply(account, str(session_id), run_id, data.value)
        return {"code": 200, "feedback": data.value}

    @app.delete("/api/local/session/{session_id}/messages", response_model=LocalSessionResponse)
    def clear_local_session(session_id: UUID4, account: Account = Depends(require_account)):
        return local_session_payload(store.clear(str(session_id), account.key), account)

    @app.post("/api/local/import", response_model=LocalSessionResponse)
    def import_legacy_session(data: ImportRequest, account: Account = Depends(require_account)):
        return local_session_payload(store.claim_legacy(account, str(data.session_id)), account)

    def memory_payload(account: Account) -> MemoryList:
        return MemoryList(
            memories=[MemoryEntry(**entry) for entry in memories.active(account.key)], enabled=memories.enabled(account.key)
        )

    @app.get("/api/local/memories", response_model=MemoryList)
    def list_memories(account: Account = Depends(require_account)):
        return memory_payload(account)

    @app.get("/api/local/memories/wiki", response_class=PlainTextResponse)
    def memory_wiki(account: Account = Depends(require_account)):
        return PlainTextResponse(memories.wiki(account.key), media_type="text/markdown; charset=utf-8")

    @app.put("/api/local/memories/{memory_id}", response_model=MemoryList)
    def correct_memory(memory_id: str, data: MemoryUpdate, account: Account = Depends(require_account)):
        try:
            memories.correct(account.key, memory_id, data.subject, data.content)
        except KeyError:
            raise ApiError(404, "memory_not_found", "这条记录已经不存在，请刷新后重试。") from None
        except ValueError as error:
            raise ApiError(422, "memory_unsuitable", f"这条内容不能保存：{error}。") from None
        return memory_payload(account)

    @app.delete("/api/local/memories/{memory_id}", response_model=MemoryList)
    def delete_memory(memory_id: str, account: Account = Depends(require_account)):
        memories.delete(account.key, memory_id)
        return memory_payload(account)

    @app.put("/api/local/memory-settings", response_model=MemoryList)
    def memory_settings(data: MemorySettings, account: Account = Depends(require_account)):
        memories.set_enabled(account.key, data.enabled)
        return memory_payload(account)

    @app.post("/api/session", response_model=SessionResponse, dependencies=[Depends(legacy_only)])
    def new_session(data: NewSession):
        return session_payload(store.create(data.age_mode))

    @app.get("/api/session/{session_id}", response_model=SessionResponse, dependencies=[Depends(legacy_only)])
    def get_session(session_id: UUID4):
        return session_payload(store.get(str(session_id)))

    @app.delete("/api/session/{session_id}/messages", response_model=SessionResponse, dependencies=[Depends(legacy_only)])
    def clear_session(session_id: UUID4):
        return session_payload(store.clear(str(session_id)))

    # This desktop service runs one event loop. Expire each account's window even if it never chats again.
    chat_counts: dict[str, int] = {}
    active_searches: dict[tuple[str, str], WebScope] = {}

    @app.get("/api/local/chat/{request_id}/progress")
    async def chat_progress(request_id: UUID4, request: Request, account: Account = Depends(require_account)):
        if request.app.state.web is None:
            return {"code": 200, "phase": "offline"}
        scope = active_searches.get((account.key, str(request_id)))
        phase = "thinking"
        if scope is not None:
            if scope.searching:
                phase = "searching"
            elif scope.searches:
                phase = "reading" if scope.results else "unverified"
        return {"code": 200, "phase": phase}

    @app.post("/api/local/chat", response_model=ChatResponse)
    async def local_chat(data: LocalChatRequest, request: Request, account: Account = Depends(require_account)):
        deadline = asyncio.get_running_loop().time() + config.turn_timeout
        request_id = str(data.request_id) if data.request_id else None
        session_id = str(data.session_id) if data.session_id else None
        shared = DEVICE in request.cookies
        grants = family.current(request)
        if shared:
            def check_session():
                if family.current(request) is not grants or grants.get("key") != account.key:
                    raise ApiError(409, "account_changed", "档案或授权已变化，本次操作已停止。")
            check_session()
            access_guard.set(check_session)
        if shared and config.mode == "cloud" and not grants.get("cloud"):
            raise ApiError(403, "guardian", "云端对话已关闭。可先本地练习，或请监护人在家庭档案中授权。")
        if config.mode == "cloud" and account.key not in chat_counts:
            chat_counts[account.key] = 0
            asyncio.get_running_loop().call_later(60, chat_counts.pop, account.key, None)
        count = chat_counts.get(account.key, 0)
        if config.mode == "cloud" and count < 20:
            chat_counts[account.key] += 1
        context = await run_in_threadpool(store.chat_context, account, session_id, request_id, replay_only=count >= 20)
        if context.prior is not None:
            if count < 20 and account.key in chat_counts:
                chat_counts[account.key] -= 1
            return replay(context.session, data.message, context.prior, without_memory=data.without_memory)
        session, summary = context.session, context.summary
        summary_stages: list[StageRecord] = []
        if len(context.pending) >= SUMMARY_SLACK:
            session, summary = await summarize_fold(request.app.state.agent, context, summary_stages)
        else:
            # A few turns short of a fold: they stay visible to the agent instead of being summarized one at a time.
            session = replace(session, turns=context.pending + context.session.turns)
        search_allowed = not shared or grants.get("search")
        if config.web_search == "bing-opt-in":
            search_allowed = search_allowed and data.allow_search
        return await complete_chat(
            data.message, session, request_id, request.app.state.agent, account, earlier=summary,
            history_scope=HistoryScope(store, account.key, session_id=session.session_id),
            web=request.app.state.web if search_allowed else None,
            summary_stages=summary_stages, without_memory=data.without_memory, deadline=deadline,
        )

    async def summarize_fold(agent: Agent, context: ChatContext, stages: list[StageRecord]) -> tuple[Session, Optional[str]]:
        """Turns that left the live window become part of the rolling summary. If that fails they stay visible this turn instead."""
        try:
            # Do not let an optional summary consume the budget for the actual answer.
            folded = await asyncio.wait_for(
                agent.summarize(context.session.age_mode, context.summary, context.pending_messages(), stages=stages),
                timeout=config.turn_timeout / 3,
            )
        except (AgentUnavailable, asyncio.TimeoutError):
            logger.warning("summarize unavailable: %s turns stay in the live window", len(context.pending))
            return replace(context.session, turns=context.pending + context.session.turns), context.summary
        summary = render_summary(folded)
        await run_in_threadpool(store.save_summary, context.session.session_id, context.pending[-1].id, summary)
        return context.session, summary

    @app.post("/api/chat", response_model=ChatResponse, dependencies=[Depends(legacy_only)])
    async def chat(data: ChatRequest, request: Request):
        deadline = asyncio.get_running_loop().time() + config.turn_timeout
        request_id = str(data.request_id) if data.request_id else None
        if data.session_id is None:
            session = await run_in_threadpool(store.create, data.age_mode)
            prior = None
        else:
            session, prior = await run_in_threadpool(store.chat_snapshot, str(data.session_id), request_id)
            if session is None:
                raise ApiError(404, "session_not_found", "这个会话已无法访问，可以开始新对话。")
            if session.age_mode != data.age_mode:
                raise ApiError(409, "age_mode_conflict", "这个会话属于另一年龄模式，请开始新对话。")
        if prior is not None:
            return replay(session, data.message, prior)
        return await complete_chat(data.message, session, request_id, request.app.state.agent,
                                   web=None if config.web_search=="bing-opt-in" else request.app.state.web,
                                   deadline=deadline)

    def replay(session: Session, message: str, turn: Turn, *, without_memory: bool = False) -> ChatResponse:
        previously_skipped = bool(turn.details and json.loads(turn.details).get("without_memory"))
        if turn.message != message or previously_skipped != without_memory:
            raise ApiError(409, "request_id_conflict", "这条消息的编号已使用，请重新发送。")
        return chat_payload(session, turn)

    async def complete_chat(
        message: str, session: Session, request_id: Optional[str], agent: Agent,
        account: Optional[Account] = None, *, earlier: Optional[str] = None, history_scope: Optional[HistoryScope] = None,
        web: Optional[tuple[object, object]] = None, summary_stages: Sequence[StageRecord] = (),
        without_memory: bool = False, deadline: float,
    ):
        progress_key = (account.key, request_id) if account and request_id else None
        scope = None
        try:
            memory = MemoryScope(memories, account.key, session.session_id, request_id) if account and not without_memory else None
            history = session.messages(for_agent=True)
            if without_memory:
                # A retry must not carry the previous personalized answer back as context.
                history_scope = None
                if session.turns and session.turns[-1].message == message and session.turns[-1].risk_level == "low":
                    history = history[:-2]
            # A search may only be sent generic keywords: the conversation is withheld from it by the scope.
            scope = (
                WebScope(web[0], web[1], private_texts=[message, *(entry["content"] for entry in history)])
                if web is not None else None
            )
            if scope is not None and history and history[-1]["role"] == "assistant":
                # What the previous answer already found can be opened again; the model is told these addresses below.
                scope.carry(history[-1].get("sources") or ())
            if scope is not None and progress_key:
                active_searches[progress_key] = scope
            # Finish the model work within the shared budget. Never cancel an in-flight SQLite commit.
            result = await asyncio.wait_for(
                agent.respond(session.age_mode, message, history, memory=memory, earlier=earlier,
                              web=scope, history_scope=history_scope, **({"level": account.level} if account and account.level else {})),
                timeout=max(0.001, deadline - asyncio.get_running_loop().time()),
            )
        except asyncio.TimeoutError:
            logger.warning("chat deadline exceeded mode=%s", config.mode)
            raise ApiError(504, "turn_timeout", "这次等待太久了，请再试一次。") from None
        except AgentUnavailable as exc:
            stage = exc.stage
            await run_in_threadpool(
                store.record,
                Run(session.age_mode, "model_unavailable", stage, exc.attempts, trace=exc.trace.to_json() if exc.trace else None),
            )
            logger.warning("model unavailable mode=%s stage=%s", config.mode, stage)
            if not configured:
                raise ApiError(503, "model_not_configured", "云端模型尚未配置，请让服务启动者检查设置。") from None
            prompts = {
                "classify": "暂时没能判断如何回应，请稍后再试。",
                "generate": "暂时没能生成回复，请稍后再试。",
                "review": "暂时没能完成安全检查，请稍后再试。",
            }
            raise ApiError(503, "model_unavailable", config.product_name + prompts[stage]) from None
        finally:
            if progress_key and scope is not None and active_searches.get(progress_key) is scope:
                active_searches.pop(progress_key)

        if result.trace is not None and summary_stages:
            # The fold ran before this turn was timed; its cost belongs to the request the user is waiting for.
            result = replace(
                result,
                trace=replace(
                    result.trace, stages=(*summary_stages, *result.trace.stages),
                    total_ms=result.trace.total_ms + sum(stage.ms for stage in summary_stages),
                ),
                attempts={**dict(result.attempts), **{stage.stage: stage.attempts for stage in summary_stages}},
            )
        details = {}
        if account and result.task_type == "learning" and result.risk_level == "low" and result.outcome == "answered":
            lesson = course_for(message)
            if lesson:
                details["course"] = lesson
        if result.memory_ids:
            details["memory_ids"] = result.memory_ids
        if result.search_notice:
            details["search_notice"] = result.search_notice
        if without_memory:
            details["without_memory"] = True
        turn = Turn(
            message, result.reply, result.task_type, result.risk_level, result.risk_category, result.outcome,
            sources=json.dumps(result.sources, ensure_ascii=False) if result.sources else None,
            details=json.dumps(details, ensure_ascii=False) if details else None,
        )
        trace = result.trace.to_json() if result.trace else None
        run = Run(session.age_mode, result.outcome, "complete", result.attempts, result.task_type, result.risk_level, result.audit, trace)
        # Memories the agent staged are committed only here, in the same transaction as the approved turn.
        commit = (
            (lambda db: memories.commit(
                db, account.key, session_id=session.session_id, request_id=request_id, proposals=list(result.memories)
            ))
            if account is not None and result.memories else None
        )
        access_guard.get()()
        status, stored = await run_in_threadpool(store.finish, session, request_id, turn, run, after_save=commit)
        if status == "policy_changed":
            raise ConversationConflict("age_policy_changed")
        if status == "stale" or stored is None:
            raise ApiError(409, "session_changed", "对话已经变化，请刷新后重新发送。")
        return replay(session, message, stored, without_memory=without_memory)

    @app.get("/", include_in_schema=False)
    def index():
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8").replace("__PRODUCT_NAME__", escape(config.product_name))
        return HTMLResponse(
            html,
            headers={"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"},
        )

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        return Response(status_code=204)

    @app.get("/docs", include_in_schema=False)
    def swagger():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title=f"{escape(app.title)} · Swagger UI",
                                   swagger_favicon_url="/favicon.ico")

    @app.get("/redoc", include_in_schema=False)
    def redoc():
        return get_redoc_html(openapi_url=app.openapi_url, title=f"{escape(app.title)} · ReDoc",
                              redoc_favicon_url="/favicon.ico")

    app.mount("/static", StaticFiles(directory=WEB_DIR, check_dir=False), name="static")
    return app


app = create_app()
