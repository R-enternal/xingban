"""Asynchronous OpenAI-compatible transport, explicit offline transport and the completion contract."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
import json
import re
from typing import Literal, Protocol

import httpx

from product import load_product_name

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DASHSCOPE_HOST = "dashscope.aliyuncs.com"
ZHIPU_HOST = "bigmodel.cn"
_GLM_MAJOR = re.compile(r"glm-(\d+)", re.I)
DEFAULT_CLASSIFY_MODEL = "qwen3.8-flash"
DEFAULT_GENERATE_MODEL = "qwen3.7-plus"
DEFAULT_TIMEOUT = 20.0
THINKING_STYLES = ("auto", "none")

Stage = Literal["classify", "generate", "review", "summarize"]


class TransportError(RuntimeError):
    """A provider request could not produce a usable response; `reason` is short and safe to record."""

    def __init__(self, reason: str = "error") -> None:
        super().__init__("Model request failed")
        self.reason = reason


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class Completion:
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0


class Transport(Protocol):
    async def complete(self, stage: Stage, messages: Sequence[dict[str, str]], tools: Sequence = ()) -> Completion | str:
        ...

    async def aclose(self) -> None:
        ...


def _tool_call(item: object) -> ToolCall:
    function = item["function"]
    arguments = function.get("arguments") or "{}"
    parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
    if not isinstance(parsed, dict) or not isinstance(function.get("name"), str):
        raise ValueError("Invalid tool call")
    return ToolCall(str(item.get("id") or ""), function["name"], parsed)


class BailianTransport:
    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = DEFAULT_BASE_URL,
        classify_model: str = DEFAULT_CLASSIFY_MODEL,
        generate_model: str = DEFAULT_GENERATE_MODEL,
        timeout: float = DEFAULT_TIMEOUT,
        http_transport: httpx.AsyncBaseTransport | None = None,
        thinking_style: str = "auto",
        generate_thinking: bool = False,
        review_model: str = "",
    ) -> None:
        if thinking_style not in THINKING_STYLES:
            raise ValueError("Unknown thinking style")
        url = httpx.URL(base_url.rstrip("/"))
        if not url.host or url.scheme not in {"http", "https"} or url.userinfo or url.query or url.fragment:
            raise ValueError("Use an absolute HTTP(S) model endpoint without credentials, query or fragment")
        if url.scheme == "http" and url.host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("远程模型必须使用 HTTPS")
        self._endpoint = str(url)
        if not url.path.endswith("/chat/completions"):
            self._endpoint += "/chat/completions"
        self._configured = bool(api_key)
        self._dashscope = url.host == DASHSCOPE_HOST or url.host.endswith("." + DASHSCOPE_HOST)
        self._zhipu = url.host == ZHIPU_HOST or url.host.endswith("." + ZHIPU_HOST)
        self._classify_model = classify_model
        self._review_model = review_model or classify_model
        self._generate_model = generate_model
        self._timeout = timeout
        self._thinking_style = thinking_style
        self._generate_thinking = generate_thinking
        headers = {"Authorization": f"Bearer {api_key}"} if self._configured else {}
        self._client = httpx.AsyncClient(
            headers=headers,
            timeout=timeout,
            transport=http_transport,
            follow_redirects=False,
        )

    def _always_thinks(self, stage: Stage) -> bool:
        """GLM-5 and later refuse to switch reasoning off; they only take a level. This is a property of the
        model, not the gateway, so a relay serving the same model name needs the same request shape."""
        model = {"generate": self._generate_model, "review": self._review_model}.get(stage, self._classify_model)
        major = _GLM_MAJOR.match(model)
        return major is not None and int(major.group(1)) >= 5

    def _thinking(self, stage: Stage) -> dict[str, object]:
        """Judgments never think where the provider allows it; generation follows the provider default. Each provider is
        switched off in its own dialect, and a model that reasons anyway is asked for its lowest level."""
        if self._thinking_style == "none":
            return {}
        if self._always_thinks(stage):
            level = "high" if stage == "generate" and self._generate_thinking else "low"
            return {"thinking": {"type": "enabled"}, "reasoning_effort": level}
        if self._dashscope:
            if stage == "generate":
                return {"enable_thinking": True, "thinking_budget": 1024} if self._generate_model == DEFAULT_GENERATE_MODEL else {}
            return {"enable_thinking": False}
        return {"thinking": {"type": "enabled" if stage == "generate" and self._generate_thinking else "disabled"}}

    def _budget(self, stage: Stage) -> int:
        """Completion tokens a stage may spend. Reasoning is billed with the answer, so a model that cannot stop
        reasoning needs room for both."""
        if self._always_thinks(stage):
            return {"generate": 4096, "summarize": 3000}.get(stage, 2048)
        return {"generate": 1024, "summarize": 800}.get(stage, 256)

    def _payload(self, stage: Stage, messages: Sequence[dict[str, str]], tools: Sequence) -> dict[str, object]:
        payload: dict[str, object] = {"messages": list(messages), "stream": False}
        if stage == "generate":
            payload.update(model=self._generate_model, max_tokens=self._budget(stage), **self._thinking(stage))
            if tools:
                payload.update(tools=[spec.schema() for spec in tools], tool_choice="auto")
        else:
            # Judgments are short; a rolling summary of a conversation is longer but still bounded.
            payload.update(
                model=self._review_model if stage == "review" else self._classify_model, max_tokens=self._budget(stage),
                response_format={"type": "json_object"}, **self._thinking(stage)
            )
        return payload

    async def complete(self, stage: Stage, messages: Sequence[dict[str, str]], tools: Sequence = ()) -> Completion:
        if not self._configured:
            raise TransportError("credentials")
        try:
            response = await asyncio.wait_for(
                self._client.post(self._endpoint, json=self._payload(stage, messages, tools)), timeout=self._timeout
            )
        except asyncio.TimeoutError:
            raise TransportError("timeout") from None
        except httpx.HTTPError:
            raise TransportError("network") from None
        if response.status_code != 200:
            reason = f"http_{response.status_code}"
            try:
                failure = response.json()
            except ValueError:
                failure = None
            if isinstance(failure, dict):
                error = failure.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                if failure.get("contentFilter") or str(code) == "1301":
                    reason = "content_filter"
            raise TransportError(reason)
        try:
            body = response.json()
            choice = body["choices"][0]
            message = choice["message"]
            content = message.get("content")
            calls = tuple(_tool_call(item) for item in message.get("tool_calls") or ())
            usage = body.get("usage") or {}
            completion = Completion(
                content=content if isinstance(content, str) else "",
                tool_calls=calls,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                reasoning_tokens=int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0),
            )
        except (ValueError, KeyError, IndexError, TypeError):
            raise TransportError("malformed") from None
        allowed = {"tool_calls"} if calls else {"stop"}
        if choice.get("finish_reason") not in allowed:
            raise TransportError("truncated" if choice.get("finish_reason") == "length" else "incomplete")
        if not calls and not completion.content.strip():
            raise TransportError("empty")
        return completion

    async def aclose(self) -> None:
        await self._client.aclose()


class MockTransport:
    """Deterministic fixtures for explicitly selected local simulation, including one tool round for arithmetic."""

    def __init__(self, *, product_name: str | None = None) -> None:
        self._product_name = load_product_name() if product_name is None else product_name

    async def complete(self, stage: Stage, messages: Sequence[dict[str, str]], tools: Sequence = ()) -> Completion | str:
        from . import mock

        data = json.loads(messages[1]["content"])
        if stage == "generate":
            if messages[-1]["role"] == "tool":
                call = messages[-2]["tool_calls"][-1]["function"]
                return mock.answer_with_tool(
                    data, json.loads(call["arguments"]), messages[-1]["content"], product_name=self._product_name,
                    tool=call["name"],
                )
            calm = data["task_type"] in {"learning", "daily"} and data["risk_level"] == "low"
            names = {spec.name for spec in tools}
            expression = mock.arithmetic_expression(data["message"]) if "calculate" in names else None
            if expression is not None and calm:
                return Completion("", (ToolCall("call_1", "calculate", {"expression": expression}),))
            if "web_search" in names and calm and mock.search_cue(data["message"]):
                return Completion("", (ToolCall("call_1", "web_search", {"query": mock.search_query(data["message"])}),))
            if "search_history" in names and calm and mock.back_cue(data["message"]):
                return Completion("", (ToolCall("call_1", "search_history", {"query": mock.search_query(data["message"])}),))
            return mock.generate(data, product_name=self._product_name)
        if stage == "summarize":
            return json.dumps(mock.summarize(data), ensure_ascii=False)
        result = mock.classify(data) if stage == "classify" else mock.review(data)
        return json.dumps(result, ensure_ascii=False)

    async def aclose(self) -> None:
        return None
