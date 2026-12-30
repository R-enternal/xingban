"""A bounded tool loop for generation: the model decides, the registry checks, the tool runs, the result goes back."""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
from collections.abc import Sequence
from dataclasses import dataclass
import json
import re
import time

from .tools import ToolRegistry, ToolResult, ToolSpec
from .transport import Completion, ToolCall, Transport

access_guard = ContextVar("access_guard", default=lambda: None)

MAX_CALLS = 4
MAX_ROUNDS = 3
LOOP_MS = 20000
TOOL_OUTPUT_LIMIT = 2000
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TOKENS = ("prompt_tokens", "completion_tokens", "reasoning_tokens")


@dataclass(frozen=True)
class LoopStep:
    """One tool call the model asked for: repeated calls reuse an earlier result; refused ones never ran."""

    name: str
    ok: bool
    ms: int
    repeated: bool = False
    executed: bool = True


def _refusal(executed: int, max_calls: int, started: float, budget_ms: int) -> str | None:
    """Why a call may not run now; checked before every single execution, so a large batch cannot run past the limits."""
    if executed >= max_calls:
        return "本轮工具调用次数已用完，请根据已有信息直接作答"
    if (time.perf_counter() - started) * 1000 >= budget_ms:
        return "本轮工具使用时间已用完，请根据已有信息直接作答"
    return None


async def call_model(transport: Transport, stage: str, messages: Sequence[dict], tools: Sequence[ToolSpec]):
    access_guard.get()()
    return await transport.complete(stage, messages, tools)


def assistant_call(completion: Completion) -> dict:
    return {
        "role": "assistant",
        "content": completion.content or None,
        "tool_calls": [
            {"id": call.id, "type": "function", "function": {"name": call.name, "arguments": json.dumps(call.arguments, ensure_ascii=False)}}
            for call in completion.tool_calls
        ],
    }


def tool_reply(call: ToolCall, result: ToolResult) -> dict:
    """Tool output is data for the model: trimmed and without control characters, never a system or user message."""
    return {"role": "tool", "tool_call_id": call.id, "content": _CONTROL.sub("", result.output)[:TOOL_OUTPUT_LIMIT]}


def normalize(completion: Completion | str) -> Completion:
    return completion if isinstance(completion, Completion) else Completion(str(completion))


async def run_tool_loop(
    transport: Transport,
    messages: Sequence[dict],
    registry: ToolRegistry,
    *,
    task_type: str,
    risk_level: str,
    max_calls: int = MAX_CALLS,
    max_rounds: int = MAX_ROUNDS,
    budget_ms: int = LOOP_MS,
) -> tuple[str, dict[str, int], tuple[LoopStep, ...], int]:
    """Return the draft, token totals, the tool steps and the number of model requests.

    The model may use tools for at most `max_rounds` requests and `max_calls` executions within `budget_ms`;
    afterwards one request without tools has to produce the draft. Provider errors propagate to the caller's retry.
    """
    allowed = registry.allowed(task_type=task_type, risk_level=risk_level)
    conversation = list(messages)
    steps: list[LoopStep] = []
    seen: dict[str, ToolResult] = {}
    executed = 0
    tokens = dict.fromkeys(_TOKENS, 0)
    requests = 0
    started = time.perf_counter()
    offered = bool(allowed)

    for round_index in range(max_rounds + 1):
        if round_index == max_rounds:
            offered = False
        completion = normalize(await call_model(transport, "generate", conversation, allowed if offered else ()))
        requests += 1
        for key in _TOKENS:
            tokens[key] += getattr(completion, key)
        if not completion.tool_calls or not offered:
            return completion.content, tokens, tuple(steps), requests

        replies = []
        for call in completion.tool_calls:
            key = json.dumps([call.name, call.arguments], sort_keys=True, ensure_ascii=False)
            if key in seen:
                steps.append(LoopStep(call.name, seen[key].ok, 0, repeated=True, executed=False))
            elif (refusal := _refusal(executed, max_calls, started, budget_ms)) is not None:
                seen[key] = ToolResult(call.name, refusal, ok=False)
                steps.append(LoopStep(call.name, False, 0, executed=False))
            else:
                spec = registry.get(call.name)
                tool_started = time.perf_counter()
                result = ToolResult(call.name, "工具不存在", ok=False) if spec is None else await registry.execute(spec, call.arguments, allowed=allowed)
                seen[key] = result
                executed += 1
                steps.append(LoopStep(call.name, result.ok, round((time.perf_counter() - tool_started) * 1000)))
            replies.append(tool_reply(call, seen[key]))
        conversation += [assistant_call(completion), *replies]
        if executed >= max_calls or (time.perf_counter() - started) * 1000 >= budget_ms:
            offered = False
    raise AssertionError("unreachable: the last round is always asked without tools")
