from dataclasses import dataclass, field
import math
import os
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlsplit

from agent.transport import THINKING_STYLES, BailianTransport
from agent.web import BingSearch, BochaSearch, HttpPageReader, ScriptedSearch, TavilySearch
from dotenv import dotenv_values
from product import load_product_name

ROOT = Path(__file__).resolve().parent.parent
Mode = Literal["cloud", "mock"]
WEB_SEARCH_MODES = ("none", "demo", "bing", "bing-opt-in", "tavily", "bocha")
# What the offline demonstration finds: clearly marked as a stand-in, on an address that resolves to nothing private.
DEMO_RESULTS = {
    "星伴": [{"title": "星伴使用说明（离线演示）", "url": "https://example.com/xingban-demo",
              "snippet": "当前运行在离线演示模式，没有接入搜索服务；这条结果只用于演示搜索流程。", "published": ""}],
}


def web_search(settings: "Settings") -> Optional[tuple[object, Optional[object]]]:
    """The search service and page reader exactly as configured; None where this deployment has no search."""
    if settings.web_search == "none":
        return None
    if settings.web_search == "demo":
        return ScriptedSearch(DEMO_RESULTS), None
    if settings.web_search in {"bing", "bing-opt-in"}:
        # No key needed: it reads Bing's results page. For demonstrations and development, see BingSearch.
        return BingSearch(timeout=min(settings.timeout, 6.0)), HttpPageReader(timeout=settings.timeout)
    if not settings.web_search_key:
        return None
    options = {"timeout": settings.timeout}
    if settings.web_search_url:
        options["base_url"] = settings.web_search_url
    provider = (TavilySearch if settings.web_search == "tavily" else BochaSearch)(settings.web_search_key, **options)
    return provider, HttpPageReader(timeout=settings.timeout)


def model_transport(settings: "Settings") -> Optional[BailianTransport]:
    """The cloud model client exactly as configured, or None when no credential was provided."""
    if not settings.api_key:
        return None
    return BailianTransport(
        api_key=settings.api_key, base_url=settings.base_url, classify_model=settings.classify_model,
        generate_model=settings.generate_model, timeout=settings.timeout, thinking_style=settings.thinking_style,
        generate_thinking=settings.generate_thinking, review_model=settings.review_model,
    )


@dataclass(frozen=True)
class Settings:
    mode: Mode = "cloud"
    db_path: Path = ROOT / "data" / "xingban.sqlite3"
    api_key: str = field(default="", repr=False)
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    classify_model: str = "qwen3.8-flash"
    generate_model: str = "qwen3.7-plus"
    timeout: float = 20.0
    thinking_style: str = "auto"
    generate_thinking: bool = False
    product_name: str = field(default_factory=load_product_name)
    context_tokens: int = 16000
    web_search: str = "none"
    web_search_key: str = field(default="", repr=False)
    web_search_url: str = ""
    turn_timeout: float = 45.0
    review_model: str = ""

    @classmethod
    def load(cls, env_path: Optional[Path] = None) -> "Settings":
        if env_path is None:
            env_path = ROOT / Path(os.environ.get("XINGBAN_ENV_FILE", ".env"))
        file_values = dotenv_values(env_path, interpolate=False)

        def value(name: str, default: str = "") -> str:
            return os.environ.get(name, file_values.get(name) or default).strip()

        api_key = value("DASHSCOPE_API_KEY")
        mode = value("XINGBAN_MODE", "cloud" if api_key else "mock")
        if mode not in {"mock", "cloud"}:
            raise ValueError("XINGBAN_MODE 必须为 cloud 或 mock")
        thinking_style = value("XINGBAN_THINKING_STYLE", "auto")
        if thinking_style not in THINKING_STYLES:
            raise ValueError("XINGBAN_THINKING_STYLE 必须为 auto 或 none")
        generate_thinking = value("XINGBAN_GENERATE_THINKING", "off")
        if generate_thinking not in {"on", "off"}:
            raise ValueError("XINGBAN_GENERATE_THINKING 必须为 on 或 off")
        context_tokens = value("XINGBAN_CONTEXT_TOKENS", str(cls.context_tokens))
        if not context_tokens.isdigit() or int(context_tokens) < 4000:
            raise ValueError("XINGBAN_CONTEXT_TOKENS 必须是不小于 4000 的整数")
        web_search = value("XINGBAN_WEB_SEARCH", "none")
        if web_search not in WEB_SEARCH_MODES:
            raise ValueError("XINGBAN_WEB_SEARCH 必须为 none、demo、bing、bing-opt-in、tavily 或 bocha")

        try:
            timeout = float(value("XINGBAN_MODEL_TIMEOUT", "20"))
        except ValueError:
            raise ValueError("XINGBAN_MODEL_TIMEOUT 必须为正数（秒）") from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("XINGBAN_MODEL_TIMEOUT 必须为正数（秒）")

        try:
            turn_timeout = float(value("XINGBAN_TURN_TIMEOUT", str(cls.turn_timeout)))
        except ValueError:
            raise ValueError("XINGBAN_TURN_TIMEOUT 必须为正数（秒）") from None
        if not math.isfinite(turn_timeout) or turn_timeout <= 0:
            raise ValueError("XINGBAN_TURN_TIMEOUT 必须为正数（秒）")

        base_url = value("XINGBAN_BAILIAN_BASE_URL", cls.base_url).rstrip("/")
        try:
            url = urlsplit(base_url)
            is_loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
            valid_url = (
                (url.scheme == "https" or (is_loopback and url.scheme == "http"))
                and url.hostname
                and not (url.username or url.password or url.query or url.fragment)
                and not url.path.endswith("/chat/completions")
            )
        except ValueError:
            valid_url = False
        if not valid_url and mode == "cloud":
            raise ValueError("远程模型必须使用可信的 HTTPS 基础地址，HTTP 仅限本机回环地址。")

        search_url = value("XINGBAN_WEB_SEARCH_URL")
        if search_url:
            try:
                target = urlsplit(search_url)
                valid_search = (
                    target.scheme == "https" and target.hostname and target.username is None
                    and target.password is None and not (target.query or target.fragment)
                    and target.port != 0
                )
            except ValueError:
                valid_search = False
            if not valid_search:
                raise ValueError("搜索服务地址必须使用 HTTPS，且不能包含凭据、查询参数或片段。")

        return cls(
            mode=mode,
            db_path=ROOT / Path(value("XINGBAN_DB_PATH", "data/xingban.sqlite3")).expanduser(),
            api_key=api_key,
            base_url=base_url,
            classify_model=value("XINGBAN_CLASSIFY_MODEL", cls.classify_model),
            review_model=value("XINGBAN_REVIEW_MODEL", ""),
            generate_model=value("XINGBAN_GENERATE_MODEL", cls.generate_model),
            timeout=timeout,
            turn_timeout=turn_timeout,
            thinking_style=thinking_style,
            generate_thinking=generate_thinking == "on",
            context_tokens=int(context_tokens),
            web_search=web_search,
            web_search_key=value("XINGBAN_WEB_SEARCH_KEY"),
            web_search_url=search_url,
        )
