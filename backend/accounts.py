from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import re
from typing import Optional

from backend.schemas import AgeMode

COOKIE_NAME = "local_conversation_account"
_COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
_BEIJING_TIME = timezone(timedelta(hours=8))


def local_date() -> date:
    return datetime.now(_BEIJING_TIME).date()


def account_id(token: str) -> Optional[str]:
    if not _COOKIE_PATTERN.fullmatch(token):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def years_old(birthday: date, today: date) -> int:
    anniversary_pending = (today.month, today.day) < (birthday.month, birthday.day)
    return today.year - birthday.year - anniversary_pending


@dataclass(frozen=True)
class Account:
    key: str
    birthday: Optional[date]
    policy_version: int
    level: str = ""

    @property
    def draft_scope(self) -> str:
        return hashlib.sha256(f"draft-scope:{self.key}".encode("ascii")).hexdigest()

    def age_mode(self, today: date) -> Optional[AgeMode]:
        if self.birthday is None:
            return None
        age = years_old(self.birthday, today)
        if 6 <= age <= 12:
            return "child"
        if 13 <= age <= 18:
            return "teen"
        return None
