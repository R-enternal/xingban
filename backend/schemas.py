from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, UUID4, field_validator

from backend.config import Mode

AgeMode = Literal["child", "teen"]
TaskType = Literal["learning", "emotion", "daily"]
RiskLevel = Literal["low", "medium", "high"]


class NewSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age_mode: AgeMode


class LocalChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: Optional[UUID4] = None
    request_id: Optional[UUID4] = None
    message: str
    without_memory: bool = False
    allow_search: bool = Field(default=False, strict=True)

    @field_validator("message")
    @classmethod
    def valid_message(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 2000:
            raise ValueError("消息须为 1–2000 个字符")
        if "\x00" in value:
            raise ValueError("消息须为有效的文本")
        value.encode("utf-8")
        return value


class ChatRequest(LocalChatRequest):
    age_mode: AgeMode


class BirthdayRequest(BaseModel):
    guardian: Optional[str] = Field(default=None, max_length=12)
    model_config = ConfigDict(extra="forbid")
    birthday: str


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID4


class Source(BaseModel):
    title: str
    url: str


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    sources: Optional[list[Source]] = None




class SessionResponse(BaseModel):
    code: Literal[200] = 200
    session_id: str
    age_mode: AgeMode
    mode: Mode
    messages: list[Message]


class ReplyDetails(BaseModel):
    course: Optional[str] = None
    memory_ids: tuple[str, ...] = ()
    search_notice: Optional[str] = None
    without_memory: bool = False


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Optional[Literal["helpful", "incorrect"]]


class LocalMessage(Message):
    run_id: Optional[str] = None
    feedback: Optional[str] = None
    details: Optional[ReplyDetails] = None


class LocalSessionResponse(SessionResponse):
    messages: list[LocalMessage]
    read_only: bool


class SessionSummary(BaseModel):
    session_id: str
    title: str
    read_only: bool
    updated_at: str


class SessionList(BaseModel):
    code: Literal[200] = 200
    sessions: list[SessionSummary]


class AccountResponse(BaseModel):
    shared: bool = False
    search_opt_in: bool = False
    level: str = ""
    code: Literal[200] = 200
    product_name: str
    draft_scope: str
    mode: Mode
    configured: bool
    birthday: Optional[str]
    age: Optional[int]
    age_mode: Optional[AgeMode]


class ChatResponse(BaseModel):
    code: Literal[200] = 200
    session_id: str
    mode: Mode
    reply: str
    task_type: TaskType
    risk_level: RiskLevel
    outcome: Literal["answered", "clarification", "safety_fallback"]
    run_id: Optional[str] = None
    sources: Optional[list[Source]] = None
    details: Optional[ReplyDetails] = None


MemoryKind = Literal["preference", "learning"]
MemorySource = Literal["user", "observed"]


class MemoryEntry(BaseModel):
    id: str
    kind: MemoryKind
    subject: str
    content: str
    source: MemorySource
    updated_at: str


class MemoryList(BaseModel):
    code: Literal[200] = 200
    memories: list[MemoryEntry]
    enabled: bool


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str
    content: str

    @field_validator("subject", "content")
    @classmethod
    def valid_text(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("内容须为有效的文本")
        return value


class MemorySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class HealthResponse(BaseModel):
    code: Literal[200] = 200
    status: Literal["ok"] = "ok"
    mode: Mode
    configured: bool


class ErrorResponse(BaseModel):
    code: int
    message: str
    error: str
