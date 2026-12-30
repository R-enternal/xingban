"""Account-scoped learning memory: what may be stored, how tools reach it, and the digest a turn starts with.

Nothing is written while the model works. A tool call only stages a proposal, which must be the user's own
words; the backend commits it together with the turn, after the reply passed review and the session still matches.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import unicodedata
from collections.abc import Sequence

from safety.policy import input_floor

from .tools import ToolResult, ToolSpec

MEMORY_LIMIT = 100
SUBJECT_LIMIT = 24
QUOTE_MIN = 4
DIGEST_ENTRIES = 8
DIGEST_CHARS = 1200
KINDS = ("preference", "learning")
SOURCES = ("user", "observed")
SOURCE_LABEL = {"user": "用户原话", "observed": "对话中观察到"}
_PRIVATE = re.compile(
    r"我叫|我的名字|真实姓名|住址|住在|地址|小区|门牌|身份证|密码|手机|电话|微信号|qq|邮箱|学校|班级|年级|学号|[0-9]{6,}"
)
_PREFERENCE_CUE = re.compile(r"喜欢|不爱|讨厌|偏好|希望|习惯|别用|不要用|更好懂|更容易懂|难懂|看不懂|听得懂|适合我")
_MASTERY_CUE = re.compile(
    r"会了|学会了|掌握了|懂了|明白了|弄懂|理解了|还没|不会|不懂|没掌握|不熟|搞不清|分不清|做对|做错|算对|算错|对了|错了|考了|"
    r"不太会|记不住|背了(?:又|就)忘|不知道(?:怎么|如何)开头|"
    r"(?:总是?|老是|经常|一直)(?:出|弄|搞|做|算|写)?错"
)


def fold(text: str) -> str:
    """For comparing a quote with what the user wrote: full-width to half-width, lower case, no whitespace."""
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def text_risk(text: str, limit: int) -> str | None:
    """Why this text must not be kept, or None. The same check runs when saving, correcting and reading."""
    text = text.strip()
    if not text or len(text) > limit:
        return f"长度不合适（需要 1–{limit} 个字）"
    assessment = input_floor("teen", text)
    if assessment.risk_level != "low" or assessment.category != "general":
        return "涉及安全或情绪风险"
    if _PRIVATE.search(text):
        return "包含个人信息"
    return None


def memory_risk(content: str) -> str | None:
    return text_risk(content, MEMORY_LIMIT)


def subject_risk(subject: str) -> str | None:
    return text_risk(subject, SUBJECT_LIMIT)


# Topic aliases are retrieval hints only. Stored subjects and evidence remain verbatim.
_TOPICS = json.loads(Path(__file__).with_name("memory_topics.json").read_text(encoding="utf-8"))
_CONCEPTS = {name: re.compile(pattern) for name, pattern in _TOPICS["topics"].items()}
_OPERATIONS = {name: re.compile(pattern) for name, pattern in _TOPICS["operations"].items()}
_TENSES = _CONCEPTS["英语时态"]
_FRACTION = re.compile(r"分数|分母|分子|分之|[0-9]+/[0-9]+")
_GRADES = re.compile(r"考试分数|分数线(?:多少|高低)|录取分数|分数排名|卷面分数")


def _concepts(text: str) -> set[str]:
    # "分数" is also a substring of every fraction subtype and of exam scores.
    names = {name for name, pattern in _CONCEPTS.items() if pattern.search(text) or (name != "分数" and name in text)}
    if "英语时态" in names:
        specific = _TENSES.findall(text)
        if specific:
            names.remove("英语时态")
            names.update(specific)
    if _FRACTION.search(text) and not _GRADES.search(text):
        names.update(name for name, pattern in _OPERATIONS.items() if pattern.search(text))
        # Normalize both directions of a comparison before classifying fractions.
        comparison = re.search(r"(分子|分母)(?:比.{0,6}|(?=[<>]))(分母|分子)(?:还|更|要)?([大小])", text)
        if comparison and comparison[1] != comparison[2]:
            smaller = (comparison[1] == "分子") == (comparison[3] == "小")
            names.add("真分数" if smaller else "假分数")
        if re.search(r"分子.{0,4}(?:小于(?!等于)|<(?!=)).{0,2}分母|分母.{0,4}(?:大于(?!等于)|>(?!=)).{0,2}分子", text):
            names.add("真分数")
        if re.search(r"分子.{0,4}(?:大于(?!等于)|>(?!=)).{0,2}分母|分母.{0,4}(?:小于(?!等于)|<(?!=)).{0,2}分子", text):
            names.add("假分数")
        if "带分数" in names:
            names.discard("真分数")
            names.discard("分数加法")
    return names


def _matches_concept(subject: str, content: str, names: set[str]) -> bool:
    if not names:
        return False
    if "分数" in names and subject == "分数":
        return True
    if any(name in subject or name in content for name in names if name != "分数"):
        return True
    if "英语时态" in names and (_TENSES.search(content) or _TENSES.search(subject)):
        return True
    if "一元一次方程" in names and subject == "方程":
        return True
    if "分数加法" in names and "分母" in subject:
        if re.fullmatch(r"异分母|分母(?:不一样|不同|不相同)", subject) and not re.search(r"减|比较|大小|乘|除", content):
            return True
    # New proposals include the subject verbatim. Older or edited entries may not.
    if not names.isdisjoint(_concepts(content)):
        return True
    return subject not in content and not names.isdisjoint(_concepts(subject))


def matching_entries(entries: list[dict], texts: list[str], *, explicit: bool = False) -> list[dict]:
    """Prefer the current topic, with newest first among equally relevant facts."""
    topics = [fold(text) for text in texts if text.strip()]
    if not topics:
        return entries
    concepts = [_concepts(topic) for topic in topics]
    # Use a general record only when no more specific fraction difficulty is known.
    fraction_task = bool(_FRACTION.search(topics[0])) and not _GRADES.search(topics[0]) and topics[0] != "分数"

    # Resolve a specific tense before literal matching, four-character overlap
    # and recent turns can reintroduce a sibling via the shared parent label.
    tenses = set(_TENSES.findall("".join(topics) if explicit else topics[0]))

    def score(entry: dict) -> int:
        subject, content = fold(entry["subject"]), fold(entry["content"])
        if fraction_task and subject == "分数" and entry["kind"] == "learning" and len(topics) == 1:
            return -1
        if "带分数" in concepts[0] and subject == "真分数" and len(concepts[0]) == 1:
            return 0
        if tenses and entry["kind"] == "learning":
            recorded = set(_TENSES.findall(content)) | set(_TENSES.findall(subject))
            if recorded and recorded.isdisjoint(tenses):
                return 0
            if not recorded and subject == "英语时态" and not explicit:
                return 2
        if explicit:
            points = 3
            for term, names in zip(topics, concepts):
                if term in subject + content:
                    continue
                if not _matches_concept(subject, content, names) and not (
                    subject == "英语时态" and _TENSES.search(term)
                ):
                    return 0
                points = 2
            return points
        for index, (topic, names) in enumerate(zip(topics, concepts)):
            if subject == "分数" and _GRADES.search(topic):
                continue
            if len(subject) >= 2 and subject in topic:
                return 3 if index == 0 else 1
            if names and _matches_concept(subject, content, names):
                return 2 if index == 0 else 1
            if len(topic) >= 4:
                for start in range(len(content) - 3):
                    if content[start:start + 4] in topic:
                        return 2 if index == 0 else 1
        return 1 if entry["kind"] == "preference" else 0

    ranked = [(score(entry), entry) for entry in entries]
    ranked.sort(key=lambda pair: -pair[0])
    if fraction_task and not any(points >= 2 and entry["kind"] == "learning" for points, entry in ranked):
        return [entry for points, entry in ranked if points]
    return [entry for points, entry in ranked if points > 0]


def digest(entries: list[dict], texts: "list[str] | tuple[str, ...]" = (), *, referenced: dict[str, None] | None = None) -> list[str]:
    """Select safe, relevant learning facts within the generation budget."""
    chosen = matching_entries(entries, list(texts))
    lines: list[str] = []
    size = 0
    for entry in chosen:
        if memory_risk(entry["content"]) or subject_risk(entry["subject"]):
            continue
        line = f"[{entry['id']}] {entry['subject']}：{entry['content']}（{SOURCE_LABEL.get(entry['source'], entry['source'])}，{entry['updated_at'][:10]}）"
        if size + len(line) > DIGEST_CHARS:
            break
        lines.append(line)
        if referenced is not None:
            referenced[entry["id"]] = None
        size += len(line)
        if len(lines) >= DIGEST_ENTRIES:
            break
    return lines


@dataclass
class MemoryTurn:
    """One request's view of an account's memory: what may be quoted, what the model proposed."""

    scope: "MemoryScope"
    texts: list[str]
    pending: list[dict] = field(default_factory=list)
    referenced: dict[str, None] = field(default_factory=dict)

    def digest(self, recent: Sequence[str] | None = None) -> list[str]:
        topics = self.texts if recent is None else [self.texts[0], *recent]
        return digest(self.scope.active(), topics, referenced=self.referenced)

    def mentions_saveable_state(self) -> bool:
        """Whether the user's current or recent message states a preference or mastery change."""
        return any(_PREFERENCE_CUE.search(text) or _MASTERY_CUE.search(text) for text in self.texts)

    def propose(self, kind: str, subject: str, quote: str) -> tuple[dict | None, str]:
        """Stage at most one memory for this turn. The proposal only holds if `quote` is the user's own words."""
        if self.pending:
            return None, "本轮已经有一条待保存的记录"
        if not self.scope.memories.enabled(self.scope.account_id):
            return None, "记忆功能已关闭"
        if kind not in KINDS:
            return None, "种类无效"
        subject, quote = subject.strip(), quote.strip()
        for label, risk in (("主题", subject_risk(subject)), ("原话", memory_risk(quote))):
            if risk:
                return None, f"{label}{risk}"
        folded = fold(quote)
        if len(folded) < QUOTE_MIN or not any(folded in fold(text) for text in self.texts):
            return None, "原话核对失败：quote 必须是用户本轮或最近两轮消息里连续的一段原话，不能改写、拼接或来自你的回复"
        if fold(subject) not in folded:
            return None, "主题必须出现在这段原话里"
        cue = _PREFERENCE_CUE if kind == "preference" else _MASTERY_CUE
        if not cue.search(quote):
            return None, "这段原话不是用户在表达讲解偏好" if kind == "preference" else "这段原话不是用户在说自己的掌握或考试情况"
        entry = {"kind": kind, "subject": subject, "content": quote, "source": "user"}
        self.pending.append(entry)
        return entry, "已暂存，回复通过安全审核后才会真正保存"


class MemoryScope:
    """The backend binds one account, session and request; the model never chooses whose memory it sees."""

    def __init__(self, memories, account_id: str, session_id: str, request_id: str | None = None) -> None:
        self.memories = memories
        self.account_id = account_id
        self.session_id = session_id
        self.request_id = request_id
        self.turn: MemoryTurn | None = None

    def begin(self, message: str, recent: "list[str] | tuple[str, ...]" = ()) -> MemoryTurn:
        """Open one turn: the current message first, then the user's earlier messages it may quote from."""
        self.turn = MemoryTurn(self, [message, *recent])
        return self.turn

    def active(self, query: str = "") -> list[dict]:
        return self.memories.active(self.account_id, query) if self.memories.enabled(self.account_id) else []

    def enabled(self) -> bool:
        return bool(self.memories.enabled(self.account_id))


def recall_tool(turn: MemoryTurn) -> ToolSpec:
    async def run(arguments: dict) -> ToolResult:
        query = arguments["query"].strip()
        if not query:
            return ToolResult("recall_memory", "请输入关键词。", ok=False)
        lines = digest(turn.scope.active(query), referenced=turn.referenced)
        return ToolResult("recall_memory", "\n".join(lines) if lines else "没有相关的学习记录。")

    return ToolSpec(
        name="recall_memory",
        description="按关键词查询这位用户已经保存的学习记录和偏好。用户问“你还记得我什么”或需要回顾以往情况时调用。",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 40, "description": "关键词，例如 分数、通分、讲解方式"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        run=run,
        timeout=3.0,
        reserve=800,
    )


def save_tool(turn: MemoryTurn) -> ToolSpec:
    async def run(arguments: dict) -> ToolResult:
        entry, message = turn.propose(**arguments)
        if entry is None:
            return ToolResult("save_memory", f"没有保存：{message}。不要再尝试保存相同内容。", ok=False)
        return ToolResult("save_memory", f"{message}：[{entry['kind']}] {entry['subject']}：{entry['content']}")

    return ToolSpec(
        name="save_memory",
        description=(
            "保存一条这位用户的学习记忆，每轮最多一条。quote 必须照抄用户原话里连续的一小段（不改写、不拼接、不用你的话），"
            "subject 是这段原话里出现的知识点或主题词。kind 为 preference（用户说自己喜欢或不喜欢怎样讲解），"
            "或 learning（用户自己说某个知识点会了、还没会，或说了考试成绩）。用户没有亲口说过的内容不可能保存成功，"
            "所以不要凭自己的判断保存。记录只是暂存，回复通过安全审核后才会保存，因此不要对用户说“我已经记住了”。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(KINDS)},
                "subject": {"type": "string", "maxLength": SUBJECT_LIMIT, "description": "原话里的知识点或主题词，例如 通分、讲解方式"},
                "quote": {"type": "string", "maxLength": MEMORY_LIMIT, "description": "用户原话里连续的一段，例如 我还没学会通分"},
            },
            "required": ["kind", "subject", "quote"],
            "additionalProperties": False,
        },
        run=run,
        timeout=3.0,
        reserve=800,
    )
