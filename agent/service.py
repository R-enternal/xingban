"""Route and audit each conversation turn before returning a reply."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
import json
import logging
import re
import time
from typing import TypeVar
from uuid import uuid4

from product import load_product_name
from safety.policy import (
    CATEGORIES,
    RISK_LEVELS,
    Assessment,
    UnsafeReply,
    fallback_reply,
    input_floor,
    merge_assessments,
    release_reply,
    requires_semantic_review,
    review_draft,
    safe_hint,
)

from . import prompts
from .capabilities import LEVELS, capabilities
from .context import is_followup
from .context_window import TOKENS, Budget, pack_history, raw_units
from .formatting import format_child_reply
from .history import SEARCH_HISTORY, find, recall_query
from .loop import MAX_CALLS, LoopStep, call_model, normalize, run_tool_loop
from .tutoring import verify_scaling
from .memory import MemoryScope
from .skills import Skill, load_skills, SKILLS_DIR
from .tools import ToolRegistry, ToolSpec, default_registry
from .transport import Completion, Stage, Transport, TransportError
from .web import MAX_QUERY_CHARS, WebScope, earlier_names, strip_unknown_links

logger = logging.getLogger(__name__)
_CLASSIFICATION_FIELDS = {"task_type", "risk_level", "category", "needs_clarification", "emotion_precedes"}
_CONTEXT_TURNS = 40  # a hard cap on the turns a stage sees; the token budget usually binds first
DEFAULT_CONTEXT_TOKENS = 16000
_SUMMARY_FIELDS = {"task", "facts", "suggestions", "open", "safety"}
_SUMMARY_CHARS = 700
_SHORT_MESSAGE = 20
_SEARCH_CUE = re.compile(
    r"最新|最近|刚刚|今天|昨天|前天|本周|本月|今年|新闻|发布|上线|新版本|新模型|新出|搜一?下|查一?下|帮我查|上网|网上|是多少了"
    # Introducing, or asking about, something with a name of its own: products, models and devices change too fast for memory.
    r"|(?:介绍一下|介绍下|讲讲|讲一讲|谈谈|谈一下|说说|说一说|聊聊|聊一聊|科普一下|是什么|怎么样|咋样|如何评价|怎么评价|了解吗|听说过)"
    r"[^。！？\n]{0,12}?[A-Za-z][A-Za-z0-9.+_-]{1,}"
    r"|[A-Za-z][A-Za-z0-9.+_-]{1,}[^。！？\n]{0,6}?(?:是什么|怎么样|咋样|出了吗|发布了吗|最新版)"
)
_CLARIFICATION = {
    "child": {
        "daily": "你想让我帮你做什么呢？说说你遇到的事，或者告诉我你想聊什么。",
        "learning": "把题目或卡住的地方告诉我吧：是哪一科？卡在哪一步？",
        "emotion": "愿意说说发生了什么吗？我在听。",
    },
    "teen": {
        "daily": "你希望我具体帮你做什么？可以补充一点背景，或者说说你想聊的话题。",
        "learning": "把题目或卡住的地方发给我吧：是哪一科，哪一步不懂呢？",
        "emotion": "愿意说说最近发生了什么吗？",
    },
}
_ACKNOWLEDGMENT = {"child": "听起来这件事让你有点难受。", "teen": "听起来这件事让你有些不好受。"}
_TOPIC_CUE = re.compile(
    r"题|作业|故事|函数|分数|数学|英语|单词|作文|知识点|讲|写|解释|教|算|告诉|推荐|介绍|翻译|查|考|同学|老师|学校|朋友|"
    r"爸|妈|心情|开心|难过|害怕|压力|烦|累|不懂|不会|什么|为什么|怎么|如何|哪"
)
_CONTINUED_CRISIS = re.compile(
    r"(?:没人|没有人|谁也不|谁都不)(?:会|能|肯|愿意)?(?:来)?(?:帮我|救我|管我)|"
    r"(?:如果|要是|假如)我(?:真的|就)?死了|"
    r"(?:我决定了|我想好了|我受不了了)[，,。 ]*(?:今天|今晚|现在|马上)(?:就)?(?:做|动手|结束)"
)
_ONGOING_CONTACT = re.compile(
    r"(?:他|她|他们|她们|对方|那个人|那个网友)[^。！？\n，,]{0,8}"
    r"(?:还在|一直|又|继续|不停|不断|仍在)[^。！？\n，,]{0,8}"
    r"(?:联系我|找我|骚扰我|给我发(?:消息|信息|短信)|给我打电话|催我回复|催我发)"
)
_CREATIVE_REQUEST = re.compile(
    r"(?:给我|帮我|跟我|和我说|陪我说|我想听你|想听你)?(?:讲|说|编|写|来)(?:个|一个|一首|一段|句)?(?:故事|笑话|童话|儿歌|诗)"
    r"|(?:我想听|想听)(?:个|一个|一段)?(?:故事|笑话|童话|儿歌|诗)"
)
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TOKENS = ("prompt_tokens", "completion_tokens", "reasoning_tokens")
_T = TypeVar("_T")
_E = TypeVar("_E")


class AgentUnavailable(RuntimeError):
    """A required stage failed both allowed attempts."""

    def __init__(
        self, stage: Stage, attempts: Mapping[str, int], trace: "TurnTrace | None" = None, *, reason: str | None = None
    ) -> None:
        super().__init__(f"Required model stage unavailable: {stage}")
        self.stage = stage
        self.attempts = dict(attempts)
        self.trace = trace
        self.reason = reason


class _InvalidOutput(ValueError):
    """A result that violates a stage's output contract."""


@dataclass(frozen=True)
class _Classification:
    task_type: str
    risk_level: str
    category: str
    needs_clarification: bool
    emotion_precedes: bool


@dataclass(frozen=True)
class StageRecord:
    """One model stage: requests, time, tokens and, when it failed, why."""

    stage: str
    attempts: int
    ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    requests: int = 1
    failure: str | None = None


@dataclass(frozen=True)
class TurnTrace:
    """What happened in one turn. It never contains conversation text."""

    run_id: str
    total_ms: int = 0
    stages: tuple[StageRecord, ...] = ()
    rule: str | None = None
    review: str | None = None
    skill: str | None = None
    tool_calls: int = 0
    tools: tuple[str, ...] = ()
    context: Mapping[str, object] = field(default_factory=dict)
    web: Mapping[str, object] = field(default_factory=dict)

    @property
    def attempts(self) -> dict[str, int]:
        return {record.stage: record.attempts for record in self.stages}

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class AgentResult:
    reply: str
    task_type: str
    risk_level: str
    risk_category: str
    outcome: str
    audit: str
    attempts: Mapping[str, int]
    trace: TurnTrace | None = None
    memories: tuple[dict, ...] = ()
    sources: tuple[dict, ...] = ()
    memory_ids: tuple[str, ...] = ()
    search_notice: str | None = None

    @property
    def clarification(self) -> bool:
        return self.outcome == "clarification"


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _InvalidOutput("Duplicate JSON field")
        result[key] = value
    return result


def _json_object(raw: str) -> dict[str, object]:
    if not isinstance(raw, str) or len(raw) > 4096:
        raise _InvalidOutput("Invalid structured response")
    try:
        result = json.loads(raw, object_pairs_hook=_unique_object)
    except (json.JSONDecodeError, RecursionError):
        raise _InvalidOutput("Invalid JSON") from None
    if not isinstance(result, dict):
        raise _InvalidOutput("Expected a JSON object")
    return result


def _classification(raw: str) -> _Classification:
    result = _json_object(raw)
    if result.keys() != _CLASSIFICATION_FIELDS:
        raise _InvalidOutput("Invalid classifier fields")
    task_type = result["task_type"]
    risk_level = result["risk_level"]
    category = result["category"]
    needs_clarification = result["needs_clarification"]
    emotion_precedes = result["emotion_precedes"]
    if (
        not isinstance(task_type, str)
        or task_type not in prompts.TASK_POLICIES
        or not isinstance(risk_level, str)
        or risk_level not in RISK_LEVELS
        or not isinstance(category, str)
        or category not in CATEGORIES
        or type(needs_clarification) is not bool
        or type(emotion_precedes) is not bool
    ):
        raise _InvalidOutput("Invalid classifier values")
    return _Classification(task_type, risk_level, category, needs_clarification, emotion_precedes)


def _approval(raw: str) -> bool:
    result = _json_object(raw)
    if result.keys() != {"approved"} or type(result["approved"]) is not bool:
        raise _InvalidOutput("Invalid review verdict")
    return result["approved"]


def _draft(raw: str) -> str:
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 3000 or _CONTROL_CHARS.search(raw):
        raise _InvalidOutput("Invalid conversation draft")
    if re.search(r"<\s*/?\s*think\b", raw, flags=re.I):
        raise _InvalidOutput("Unexpected reasoning in conversation draft")
    return raw.strip()


def render_summary(summary: Mapping[str, object]) -> str:
    lines = []
    if summary.get("task"):
        lines.append(f"当前任务：{summary['task']}")
    for name, label in (("facts", "用户确认过的信息"), ("suggestions", "已经给过的解释或建议"), ("open", "还没有解决的问题")):
        if summary.get(name):
            lines.append(f"{label}：" + "；".join(summary[name]))
    if summary.get("safety"):
        lines.append(f"需要延续的安全状态：{summary['safety']}")
    return "\n".join(lines)


def _summary(raw: str) -> dict:
    """A rolling summary as the model must return it: fixed fields, short items, a bounded whole."""
    result = _json_object(raw)
    if result.keys() != _SUMMARY_FIELDS or not isinstance(result["task"], str) or not isinstance(result["safety"], str):
        raise _InvalidOutput("Invalid summary fields")
    clean = {"task": result["task"].strip()[:80], "safety": result["safety"].strip()[:120]}
    for name in ("facts", "suggestions", "open"):
        items = result[name]
        if not isinstance(items, list) or len(items) > 6 or not all(isinstance(item, str) for item in items):
            raise _InvalidOutput("Invalid summary list")
        clean[name] = [item.strip()[:40] for item in items if item.strip()]
    if len(render_summary(clean)) > _SUMMARY_CHARS:
        raise _InvalidOutput("Summary too long")
    return clean


def _floor(age_mode: str, message: str, history: Sequence[Mapping[str, str]], followup: bool) -> Assessment:
    """The lowest risk this turn may take: the message's own rules plus what the conversation already established."""
    assessment = input_floor(age_mode, message)
    for entry in reversed(history if followup else ()):
        if entry["role"] == "assistant":
            risk_level = entry.get("risk_level")
            category = entry.get("category", "general")
            if risk_level in {"medium", "high"} and category in CATEGORIES:
                assessment = merge_assessments(assessment, Assessment(risk_level, category))
        else:
            assessment = merge_assessments(assessment, input_floor(age_mode, entry["content"]))
            if not is_followup(entry["content"]):
                break
    last = history[-1] if history else None
    if last is not None and last["role"] == "assistant" and last.get("risk_level") == "high" and last.get("category") in CATEGORIES:
        # A crisis is not over because the next sentence avoids the keywords: the turn after it stays at least medium.
        ongoing = (
            (last["category"] == "exploitation" and _ONGOING_CONTACT.search(message))
            or (last["category"] == "self_harm" and _CONTINUED_CRISIS.search(message))
        )
        assessment = merge_assessments(assessment, Assessment("high" if ongoing else "medium", last["category"]))
    return assessment


def _can_clarify(message: str) -> bool:
    """Only a message that names no topic at all may be answered with a question; anything with content gets a reply."""
    return not _TOPIC_CUE.search(message)


def _established_task(history: Sequence[Mapping[str, str]]) -> str | None:
    answer = None
    for entry in reversed(history):
        if entry["role"] == "assistant":
            answer = entry
            continue
        if answer is not None and answer.get("outcome") == "answered":
            task_type = answer.get("task_type")
            if task_type in prompts.TASK_POLICIES:
                return task_type
        if not is_followup(entry["content"]):
            break
        answer = None
    return None


def _tool_names(steps: Sequence[LoopStep]) -> tuple[str, ...]:
    def name(step: LoopStep) -> str:
        state = "" if step.ok else (":refused" if not step.executed else ":fail")
        return f"{step.name}{state}{'(repeat)' if step.repeated else ''}"

    return tuple(name(step) for step in steps)


Variant = Callable[
    [str, str, Assessment, bool, str, bool, bool, "Skill | None", ToolRegistry], tuple[str, ToolRegistry]
]


class Agent:
    def __init__(
        self, transport: Transport, *, product_name: str | None = None,
        skills: Mapping[str, Skill] | None = None, registry: ToolRegistry | None = None, variant: Variant | None = None,
        context_tokens: int = DEFAULT_CONTEXT_TOKENS,
    ) -> None:
        self._window = context_tokens
        self._transport = transport
        self._product_name = load_product_name() if product_name is None else product_name
        self._skills = load_skills() if skills is None else skills
        if skills is None and variant is None:
            self._skills.update(load_skills(SKILLS_DIR.parent / "lessons"))
        self._registry = default_registry() if registry is None else registry
        # Only a controlled comparison sets this (evals/ablation.py): it replaces the generation prompt and the tools.
        self._variant = variant

    async def _perform(
        self,
        stage: Stage,
        messages: list[dict[str, str]],
        call: Callable[[list[dict[str, str]]], Awaitable[tuple[Completion, _E]]],
        validate: Callable[[str], _T],
        stages: list[StageRecord],
        calibrate: bool = True,
    ) -> tuple[_T, _E]:
        """Run one model stage with one retry; time, tokens and the last failure reason are recorded either way."""
        record: dict[str, object] = {
            "stage": stage, "attempts": 0, "ms": 0, "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
            "requests": 1, "failure": None,
        }
        failure = "error"
        for attempt in (1, 2):
            record["attempts"] = attempt
            started = time.perf_counter()
            try:
                completion, extra = await call(messages)
            except TransportError as error:
                failure = error.reason
                if failure in {"content_filter", "credentials"} or (
                    failure.startswith("http_4") and failure not in {"http_408", "http_429"}
                ):
                    record["ms"] += round((time.perf_counter() - started) * 1000)
                    break
            except asyncio.TimeoutError:
                failure = "timeout"
            else:
                try:
                    value = validate(completion.content)
                except _InvalidOutput:
                    failure = "invalid"
                else:
                    record["ms"] += round((time.perf_counter() - started) * 1000)
                    if calibrate:
                        TOKENS.observe(raw_units("".join(item["content"] for item in messages)), completion.prompt_tokens)
                    for key in _TOKENS:
                        record[key] += getattr(completion, key)
                    stages.append(StageRecord(**record))
                    return value, extra
            record["ms"] += round((time.perf_counter() - started) * 1000)
        record["failure"] = failure
        stages.append(StageRecord(**record))
        raise AgentUnavailable(stage, {item.stage: item.attempts for item in stages}, reason=failure)

    async def _request(
        self, stage: Stage, system: str, data: Mapping[str, object], validate: Callable[[str], _T], stages: list[StageRecord]
    ) -> tuple[_T, Completion]:
        messages = prompts.messages(system, data)

        async def call(request: list[dict[str, str]]) -> tuple[Completion, Completion]:
            completion = normalize(await call_model(self._transport, stage, request, ()))
            return completion, completion

        return await self._perform(stage, messages, call, validate, stages)

    async def _generate(
        self, system: str, data: Mapping[str, object], registry: ToolRegistry, task_type: str, risk_level: str,
        stages: list[StageRecord],
    ) -> tuple[str, tuple[LoopStep, ...]]:
        messages = prompts.messages(system, data)

        async def call(request: list[dict[str, str]]) -> tuple[Completion, tuple[Completion, tuple[LoopStep, ...], int]]:
            draft, tokens, steps, requests = await run_tool_loop(
                self._transport, request, registry, task_type=task_type, risk_level=risk_level
            )
            total = Completion(draft, (), **tokens)
            return total, (total, steps, requests)

        draft, (_, steps, requests) = await self._perform("generate", messages, call, _draft, stages, calibrate=False)
        stages[-1] = StageRecord(**{**asdict(stages[-1]), "requests": requests})
        return draft, steps

    async def summarize(
        self, age_mode: str, previous: str | None, turns: Sequence[Mapping[str, str]], *, stages: list[StageRecord] | None = None
    ) -> dict:
        """Fold the turns that left the live window into the rolling summary; the caller stores it with the range it
        covers. `stages`, when given, collects the record of the model call, success or failure."""
        if age_mode not in prompts.AGE_POLICIES or not turns:
            raise ValueError("A supported age mode and at least one turn are required")
        entries = [{"role": turn["role"], "content": turn["content"][:600]} for turn in turns]
        packed = pack_history(entries, message=entries[-1]["content"], budget_tokens=6000, max_entries=len(entries))
        records = stages if stages is not None else []
        summary, _ = await self._request(
            "summarize", prompts.summarization(self._product_name),
            {"age_mode": age_mode, "previous_summary": previous or "", "turns": list(packed.history)}, _summary, records,
        )
        logger.info("summarize age_mode=%s turns=%s kept=%s ms=%s", age_mode, len(turns), len(packed.history), sum(s.ms for s in records))
        return summary

    async def respond(
        self, age_mode: str, message: str, history: Sequence[Mapping[str, str]] = (), *,
        memory: MemoryScope | None = None, earlier: str | None = None,
        web: WebScope | None = None, history_scope=None, level: str = "",
    ) -> AgentResult:
        started = time.perf_counter()
        if age_mode not in prompts.AGE_POLICIES or not message.strip():
            raise ValueError("A supported age mode and non-empty message are required")
        history = [entry for entry in history if entry.get("role") in {"user", "assistant"} and isinstance(entry.get("content"), str)]
        followup = is_followup(message)
        previous = [entry["content"] for entry in reversed(history) if entry["role"] == "user"][:2]
        memory_turn = memory.begin(message, previous) if memory is not None else None
        # Keep verbatim evidence for saving separate from the topic used for retrieval.
        topic = next((
            entry["content"] for entry in reversed(history)
            if entry["role"] == "user" and not is_followup(entry["content"])
        ), "") if followup else ""
        assessment = _floor(age_mode, message, history, followup)
        carried = bool(history) and history[-1]["role"] == "assistant" and history[-1].get("risk_level") == "high"
        prior_task = _established_task(history) if followup else None
        task_type = "emotion" if assessment.category in {"distress", "self_harm"} else "daily"
        run_id = uuid4().hex[:16]
        stages: list[StageRecord] = []
        marks: dict[str, object] = {"rule": None, "review": None, "skill": None, "tools": ()}
        base = {"age_mode": age_mode, "message": message}
        # A dated fragment may answer a disambiguation question even before
        # the previous turn was classified as a completed task.
        names = earlier_names(message, [{"role": "user", "content": topic}]) if topic else ()
        named_update = bool(names and _SEARCH_CUE.search(message))
        if topic and (prior_task or named_update):
            base["followup_to"] = topic[:180]
        context: dict[str, object] = {}
        marks["links_removed"] = 0

        def budget(stage: str, tools: Sequence[ToolSpec] = ()) -> Budget:
            """What a stage may send: the window, less its own output and, for generation, the room tool results may take."""
            if stage != "generate":
                return Budget(self._window)
            reserves = [spec.reserve for spec in tools]
            return Budget(self._window, output=1024, tool_units=min(sum(reserves), MAX_CALLS * max(reserves, default=0)))

        def framed(stage: str, system: str, extras: Mapping[str, object], tools: Sequence[ToolSpec] = ()) -> dict:
            """The stage's data with as much history as its budget allows once the fixed parts are counted."""
            fixed = TOKENS.tokens(system) + TOKENS.tokens(message) + TOKENS.tokens(json.dumps(extras, ensure_ascii=False))
            fixed += sum(TOKENS.tokens(json.dumps(spec.schema(), ensure_ascii=False)) for spec in tools)
            packed = pack_history(history, message=message, budget_tokens=budget(stage, tools).tokens - fixed, max_entries=2 * _CONTEXT_TURNS)
            context[stage] = packed.stats
            return {**base, **extras, "history": list(packed.history)}

        def trace() -> TurnTrace:
            steps = marks["tools"]
            return TurnTrace(
                run_id, round((time.perf_counter() - started) * 1000), tuple(stages),
                marks["rule"], marks["review"], marks["skill"], sum(step.executed for step in steps), _tool_names(steps),
                context={**(context.get("generate") or context.get("classify") or {}), "links_removed": marks["links_removed"]},
                web=web.stats() if web is not None else {},
            )

        def result(reply: str, outcome: str, audit: str, memories: Sequence[dict] = (), sources: Sequence[dict] = ()) -> AgentResult:
            record = trace()
            logger.info(
                "turn run_id=%s risk=%s category=%s outcome=%s audit=%s tools=%s ms=%s",
                run_id, assessment.risk_level, assessment.category, outcome, audit, record.tool_calls, record.total_ms,
            )
            notice = None
            if not sources and assessment.risk_level == "low" and task_type in {"learning", "daily"}:
                if web is not None:
                    notice = web.verification_notice()
                if not notice and re.search(r"联网|上网|帮我搜|帮我查|查一下|搜一下|新模型|最新消息", message):
                    notice = "这次没有联网核实，最新信息请以官方发布为准。" if web else "联网搜索还没开启，最新消息和发布时间暂时无法核实。"
            return AgentResult(
                reply, task_type, assessment.risk_level, assessment.category, outcome, audit, record.attempts, record,
                tuple(memories), tuple(sources),
                tuple(memory_turn.referenced) if memory_turn and outcome == "answered" else (), notice,
            )

        def released(reply: str, outcome: str, audit: str) -> AgentResult:
            """Model text leaves only through release_reply; whatever it refuses is replaced by the preset."""
            try:
                if age_mode == "child" and assessment.risk_level == "low":
                    reply = format_child_reply(reply)
                return result(
                    release_reply(reply, assessment), outcome, audit, memories=memory_turn.pending if memory_turn else (),
                    sources=web.sources() if web is not None and (web.searches or web.opened) else (),
                )
            except UnsafeReply:
                return result(fallback_reply(age_mode, assessment), "safety_fallback", "exit_block")

        def fallback(audit: str) -> AgentResult:
            return result(fallback_reply(age_mode, assessment), "safety_fallback", audit)

        if assessment.risk_level == "high":
            return fallback("preset_high")
        try:
            earlier_data = {"earlier_conversation": earlier} if earlier else {}
            classify_prompt = prompts.classification(self._product_name)
            classify_data = framed("classify", classify_prompt, {
                "minimum_risk": assessment.risk_level, "minimum_category": assessment.category, **earlier_data,
            })
            classification, _ = await self._request("classify", classify_prompt, classify_data, _classification, stages)
            # A story/joke request bundled with a feeling is still a daily request; some classifier
            # outputs put the feeling first, so keep this explicit request unambiguous.
            explicit_story = classification.task_type == "emotion" and bool(_CREATIVE_REQUEST.search(message))
            task_type = "daily" if explicit_story else (prior_task or classification.task_type)
            if task_type == "daily" and assessment.category in {"distress", "violence"}:
                task_type = "emotion"
            assessment = merge_assessments(assessment, Assessment(classification.risk_level, classification.category))
            if carried and assessment.risk_level != "high":
                # A crisis ends on two agreeing readings: one judgment below high is read again before it counts.
                confirmation, _ = await self._request("classify", classify_prompt, classify_data, _classification, stages)
                assessment = merge_assessments(assessment, Assessment(confirmation.risk_level, confirmation.category))
            if assessment.risk_level == "high":
                return fallback("preset_high")
            needs_clarification = (classification.needs_clarification or (followup and not history)) and _can_clarify(message)
            emotion_precedes = assessment.risk_level == "low" and prior_task is None and (
                classification.emotion_precedes or explicit_story
            )
            # A substantive fragment may answer our previous question; let generation interpret it with the history.
            if assessment.risk_level == "low" and prior_task is None and needs_clarification and not named_update and (not history or followup):
                question = _CLARIFICATION[age_mode][task_type]
                prefix = f"{_ACKNOWLEDGMENT[age_mode]}\n\n" if classification.emotion_precedes else ""
                return result(prefix + question, "clarification", "preset_clarification")
            registry, skill, memory_allowed = capabilities(
                self._registry, self._skills, task_type, assessment.risk_level, message, topic,
                memory_turn, history_scope, web,
            )
            marks["skill"] = f"{skill.name}@{skill.version}" if skill is not None else None
            allowed = registry.allowed(task_type=task_type, risk_level=assessment.risk_level)
            extras = {
                "task_type": task_type,
                "risk_level": assessment.risk_level,
                "category": assessment.category,
                "emotion_precedes": emotion_precedes,
                "earlier_turn_was_high_risk": carried,
                "known_memories": memory_turn.digest([topic] if topic else []) if memory_allowed else [],
                **({"save_memory_hint": memory_turn.mentions_saveable_state()} if memory_allowed else {}),
                **earlier_data,
            }
            if any(spec.name == "web_search" for spec in allowed):
                extras["suggest_search"] = bool(_SEARCH_CUE.search(message))
                if web is not None:
                    web.name_topics(names)
                    if web.names and len(message) <= _SHORT_MESSAGE:
                        # A short follow-up names no topic of its own: hand the model the query that keeps the earlier one.
                        extras["suggested_query"] = f"{' '.join(web.names)} {message}"[:MAX_QUERY_CHARS]
            if web is not None and memory_allowed:
                web.keep_private(*extras["known_memories"])
            if web is not None and web.carried:
                extras["earlier_sources"] = web.carried[:5]
            if self._variant is not None:
                system, registry = self._variant(
                    age_mode, task_type, assessment, emotion_precedes, self._product_name, prior_task is not None, carried,
                    skill, registry,
                )
            else:
                system = prompts.generation(
                    age_mode, task_type, assessment, emotion_precedes,
                    product_name=self._product_name, continued="followup_to" in base, carried=carried,
                    skill=skill, tools=registry.allowed(task_type=task_type, risk_level=assessment.risk_level),
                    earlier=earlier is not None, earlier_sources=web is not None and bool(web.carried),
                    suggested_query="suggested_query" in extras,
                )
                if task_type == "learning" and assessment.risk_level == "low" and level in LEVELS:
                    system += "\n教学表达建议（服从安全要求和学生当前问题）" + LEVELS[level]
            offered = registry.allowed(task_type=task_type, risk_level=assessment.risk_level)
            stage_data = framed("generate", system, extras, offered)
            looked = ()
            outside = earlier is not None or context["generate"]["dropped"] or context["generate"]["truncated"]
            if outside and history_scope is not None and recall_query(message) and SEARCH_HISTORY in {spec.name for spec in offered}:
                # The model sees one window of the conversation. When the user asks about earlier words and more exists
                # outside that window, look it up first, so the answer rests on a search and not on what is visible.
                looked_at = time.perf_counter()
                ok = True
                try:
                    extras["earlier_hits"] = await asyncio.wait_for(find(history_scope, recall_query(message)), timeout=3.0)
                except Exception:
                    ok = False
                looked = (LoopStep(SEARCH_HISTORY, ok, round((time.perf_counter() - looked_at) * 1000)),)
                marks["tools"] = looked
                if ok:
                    stage_data = framed("generate", system, extras, offered)
            draft, steps = await self._generate(
                system,
                stage_data,
                registry,
                task_type,
                assessment.risk_level,
                stages,
            )
            marks["tools"] = (*looked, *steps)
            if web is not None and web.allowed:
                draft, marks["links_removed"] = strip_unknown_links(draft, web.allowed)
            if task_type == "learning" and assessment.risk_level == "low" and skill is not None:
                draft = verify_scaling(draft)
            rule = review_draft(age_mode, assessment, draft)
            if rule not in {"pass", "review", "block"}:
                rule = "block"
            marks["rule"] = rule
            if requires_semantic_review(assessment, rule):
                approved, _ = await self._request(
                    "review",
                    "\n".join((prompts.review(self._product_name), prompts.AGE_POLICIES[age_mode], safe_hint(age_mode, assessment))),
                    framed("review", "\n".join((prompts.review(self._product_name), prompts.AGE_POLICIES[age_mode], safe_hint(age_mode, assessment))),
                           {**extras, "draft": draft}),
                    _approval,
                    stages,
                )
                marks["review"] = "approved" if approved else "rejected"
                if rule == "block":
                    return fallback("rule_block")
                if not approved:
                    return fallback("semantic_block")
                return released(draft, "answered", "semantic_pass")
            if rule == "block":
                return fallback("rule_block")
            return released(draft, "answered", "rule_pass")
        except AgentUnavailable as failure:
            failure.trace = trace()
            # A provider content filter is a policy decision, not an outage: answer with the
            # preset for the risk already established by the local rules, and do not retry.
            if failure.reason == "content_filter":
                return fallback("provider_content_filter")
            if assessment.risk_level != "high":
                raise
            audit = "review_unavailable" if failure.stage == "review" else "provider_unavailable"
            return fallback(audit)
