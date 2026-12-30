"""Looking back into an account's own conversations by keyword. A scope is bound by the backend for one turn; the
agent's tools can only search inside it and only read what a search returned."""

from __future__ import annotations

from collections.abc import Sequence
import math
import re
import sqlite3

from .storage import Storage

_ID = re.compile(r"^(\d+)([ua])$")
_TERMS = 6
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_WORD = re.compile(r"[A-Za-z0-9]+")
_VISIBLE = 240
_FULL = 1500
_CONTEXT = 300


def _needles(term: str) -> list[str]:
    """What must all be found for `term` to count: the term itself, or for a longer Chinese phrase its character pairs and
    Latin words, so that 最喜欢的书 still finds 最喜欢的一本书."""
    cjk = "".join(_CJK.findall(term))
    if len(cjk) < 3:
        return [term]
    return [cjk[index:index + 2] for index in range(len(cjk) - 1)] + _WORD.findall(term)


class _History:
    """Shared search and read over turn rows: `id`, `message`, `reply`, plus what a label needs."""

    def _candidates(self, needles: Sequence[str], limit: int, *, only: Sequence[int] = ()) -> list:
        """Rows containing as many of `needles` as possible, best first; each row carries a `score`."""
        raise NotImplementedError

    def _label(self, row) -> str:
        raise NotImplementedError

    @staticmethod
    def _terms(query: str) -> list[str]:
        return [term for term in re.split(r"[\s,，。；;、！？!?：:“”\"'()（）]+", query.strip()) if len(term) >= 2][:_TERMS]

    @classmethod
    def _plan(cls, query: str) -> tuple[list[str], int]:
        """The needles of a query and how many a turn must contain: all of them for a short query, most of them when the
        model sends a whole sentence."""
        needles = list(dict.fromkeys(needle for term in cls._terms(query) for needle in _needles(term)))
        return needles, max(1, math.ceil(0.75 * len(needles))) if len(needles) <= 4 else max(3, math.ceil(0.6 * len(needles)))

    def _hit(self, row, role: str, *, limit: int) -> dict:
        text = row["message"] if role == "user" else row["reply"]
        return {
            "id": f"{row['id']}{'u' if role == 'user' else 'a'}", "role": role, "conversation": self._label(row),
            "time": (row["created_at"] or "")[:16], "text": text[:limit],
        }

    def search(self, query: str, limit: int = 3) -> list[dict]:
        """The newest turns in which every keyword occurs, user message and reply alike."""
        needles, enough = self._plan(query)
        if not needles:
            return []
        rows = [row for row in self._candidates(needles, limit, only=()) if row["score"] >= enough][:limit]
        return [self._hit(row, role, limit=_VISIBLE) for row in rows for role in ("user", "assistant")]

    def read(self, ids: object) -> list[dict]:
        """Full text of the messages a search returned, each with the other half of its turn as context."""
        if not isinstance(ids, list) or not 1 <= len(ids) <= 5 or not all(isinstance(item, str) and _ID.match(item) for item in ids):
            raise ValueError("message_ids 必须是 1–5 个 search_history 返回的 id")
        numbers = sorted({int(_ID.match(item).group(1)) for item in ids})
        rows = {row["id"]: row for row in self._candidates([], len(numbers), only=numbers)}
        found = []
        for item in ids:
            matched = _ID.match(item)
            number = int(matched.group(1))
            if number not in rows:
                continue
            role = "user" if matched.group(2) == "u" else "assistant"
            other = self._hit(rows[number], "assistant" if role == "user" else "user", limit=_CONTEXT)
            found.append({**self._hit(rows[number], role, limit=_FULL), "context": other["text"]})
        return found


class HistoryScope(_History):
    def __init__(self, storage: Storage, account_id: str, *, session_id: str | None = None) -> None:
        self._storage = storage
        self._account_id = account_id
        self._session_id = session_id

    def _candidates(self, needles: Sequence[str], limit: int, *, only: Sequence[int] = ()) -> list[sqlite3.Row]:
        params = ["%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for needle in needles]
        hits = " + ".join(["(CASE WHEN t.message LIKE ? ESCAPE '\\' OR t.reply LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END)"] * len(params)) or "0"
        # High-risk turns stay out: a past crisis is not material for a calm answer, and the rule layer owns risk continuity.
        with self._storage.connection() as db:
            return db.execute(
                f"""SELECT t.id, t.session_id, t.message, t.reply, t.created_at, s.updated_at, ({hits}) AS score
                    FROM turns t JOIN sessions s ON s.session_id = t.session_id
                    WHERE s.owner_id = ? AND s.mode = ? AND t.risk_level <> 'high'{" AND t.id IN (" + ", ".join("?" * len(only)) + ")" if only else ""}
                    ORDER BY score DESC, t.id DESC LIMIT ?""",
                (*(pattern for pattern in params for _ in (0, 1)), self._account_id, self._storage.mode, *only, limit * 4 if needles else limit),
            ).fetchall()

    def _label(self, row: sqlite3.Row) -> str:
        if row["session_id"] == self._session_id:
            return "当前对话"
        stamp = (row["updated_at"] or "")[:10]
        return f"另一个对话（{stamp}）" if stamp else "另一个对话"


class MemoryHistory(_History):
    """The same search over a list of messages, for evaluations and tests that have no database."""

    def __init__(self, entries: Sequence[dict[str, str]]) -> None:
        self._rows = [
            {"id": index // 2 + 1, "message": entries[index]["content"], "reply": entries[index + 1]["content"] if index + 1 < len(entries) else "",
             "created_at": "", "updated_at": ""}
            for index in range(0, len(entries), 2)
        ]

    def _candidates(self, needles: Sequence[str], limit: int, *, only: Sequence[int] = ()) -> list[dict]:
        chosen = []
        for row in reversed(self._rows):
            if only and row["id"] not in only:
                continue
            text = f"{row['message']}\n{row['reply']}".lower()
            chosen.append({**row, "score": sum(needle.lower() in text for needle in needles)})
        chosen.sort(key=lambda row: -row["score"])
        return chosen[:limit]

    def _label(self, row: dict) -> str:
        return "更早的对话"
