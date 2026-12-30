"""Learning memory per local account. The rows here are the authority; digests and the wiki view are derived on demand."""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import unicodedata
from uuid import uuid4

from agent.memory import KINDS, SOURCES, matching_entries, memory_risk, subject_risk

logger = logging.getLogger(__name__)
ACTIVE_LIMIT = 200


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalized(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def _fingerprint(kind: str, subject: str, content: str) -> str:
    return hashlib.sha256("|".join(_normalized(part) for part in (kind, subject, content)).encode("utf-8")).hexdigest()[:32]


def _fields(subject: str, content: str) -> tuple[str, str]:
    """Both fields go through the same check: length, safety floor and private-information patterns."""
    subject, content = subject.strip(), content.strip()
    for label, risk in (("主题", subject_risk(subject)), ("内容", memory_risk(content))):
        if risk:
            raise ValueError(f"{label}{risk}")
    return subject, content


def _validated(kind: str, subject: str, content: str, source: str) -> tuple[str, str]:
    if kind not in KINDS or source not in SOURCES:
        raise ValueError("种类或来源无效")
    return _fields(subject, content)


def _enabled(db, account_id: str) -> bool:
    row = db.execute("SELECT memory_enabled FROM accounts WHERE account_id = ?", (account_id,)).fetchone()
    return bool(row and row["memory_enabled"])


def _insert(db, account_id: str, *, kind: str, subject: str, content: str, source: str, session_id, request_id) -> tuple[dict, bool]:
    """Write one validated fact inside the caller's transaction; repeats return the row that already exists."""
    fingerprint = _fingerprint(kind, subject, content)
    if request_id is not None:
        repeat = db.execute(
            "SELECT * FROM memories WHERE account_id = ? AND request_id = ?", (account_id, request_id)
        ).fetchone()
        if repeat is not None:
            return dict(repeat), False
    known = db.execute(
        "SELECT * FROM memories WHERE account_id = ? AND status = 'active' AND fingerprint = ?", (account_id, fingerprint)
    ).fetchone()
    if known is not None:
        return dict(known), False
    entry = {
        "id": "m" + uuid4().hex[:12], "account_id": account_id, "kind": kind, "subject": subject, "content": content,
        "source": source, "fingerprint": fingerprint, "status": "active", "session_id": session_id,
        "request_id": request_id, "supersedes": None, "created_at": _now(), "updated_at": _now(),
    }
    db.execute(
        """INSERT INTO memories (id, account_id, kind, subject, content, source, fingerprint, status,
                                 session_id, request_id, supersedes, created_at, updated_at)
           VALUES (:id, :account_id, :kind, :subject, :content, :source, :fingerprint, :status,
                   :session_id, :request_id, :supersedes, :created_at, :updated_at)""",
        entry,
    )
    return entry, True


class Memories:
    def __init__(self, storage) -> None:
        self._storage = storage

    def enabled(self, account_id: str) -> bool:
        with self._storage.connection() as db:
            return _enabled(db, account_id)

    def set_enabled(self, account_id: str, enabled: bool) -> None:
        with self._storage.connection() as db:
            db.execute("UPDATE accounts SET memory_enabled = ? WHERE account_id = ?", (int(enabled), account_id))

    def active(self, account_id: str, query: str = "") -> list[dict]:
        """Newest first without a query; otherwise rank matching facts for this account."""
        with self._storage.connection() as db:
            rows = db.execute(
                """SELECT id, kind, subject, content, source, status, session_id, request_id, updated_at FROM memories
                   WHERE account_id = ? AND status = 'active' ORDER BY updated_at DESC, id LIMIT ?""",
                (account_id, ACTIVE_LIMIT),
            ).fetchall()
        entries = [dict(row) for row in rows]
        return matching_entries(entries, query.split(), explicit=True)

    def save(
        self, account_id: str, *, kind: str, subject: str, content: str, source: str,
        session_id: str | None = None, request_id: str | None = None,
    ) -> tuple[dict, bool]:
        """Store one validated fact directly; the model never calls this (its proposals go through `commit`)."""
        subject, content = _validated(kind, subject, content, source)
        with self._storage.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            return _insert(
                db, account_id, kind=kind, subject=subject, content=content, source=source,
                session_id=session_id, request_id=request_id,
            )

    def commit(self, db, account_id: str, *, session_id: str | None, request_id: str | None, proposals: list[dict]) -> list[dict]:
        """Store the proposals the agent staged for a turn, inside the transaction that saves that turn.

        Called only after the reply passed review and the session still matches, so a blocked reply, a stale
        session or a replayed request leaves nothing behind. The switch is read again here, and one bad
        proposal never costs the user its turn.
        """
        stored = []
        if not proposals or not _enabled(db, account_id):
            return stored
        for proposal in proposals:
            try:
                subject, content = _validated(
                    proposal["kind"], proposal["subject"], proposal["content"], proposal.get("source", "user")
                )
                entry, _ = _insert(
                    db, account_id, kind=proposal["kind"], subject=subject, content=content,
                    source=proposal.get("source", "user"), session_id=session_id, request_id=request_id,
                )
            except (KeyError, TypeError, ValueError, sqlite3.Error) as error:
                logger.warning("memory proposal refused account=%s reason=%s", account_id[:8], error)
                continue
            stored.append(entry)
        return stored

    def correct(self, account_id: str, memory_id: str, subject: str, content: str) -> dict:
        """The user rewrites one fact in place, so no old wording survives anywhere."""
        subject, content = _fields(subject, content)
        with self._storage.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT * FROM memories WHERE id = ? AND account_id = ? AND status = 'active'", (memory_id, account_id)
            ).fetchone()
            if old is None:
                raise KeyError(memory_id)
            fingerprint = _fingerprint(old["kind"], subject, content)
            twin = db.execute(
                "SELECT * FROM memories WHERE account_id = ? AND status = 'active' AND fingerprint = ? AND id != ?",
                (account_id, fingerprint, memory_id),
            ).fetchone()
            if twin is not None:
                db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
                return dict(twin)
            updated_at = _now()
            db.execute(
                "UPDATE memories SET subject = ?, content = ?, fingerprint = ?, source = 'user', updated_at = ? WHERE id = ?",
                (subject, content, fingerprint, updated_at, memory_id),
            )
            return {**dict(old), "subject": subject, "content": content, "fingerprint": fingerprint,
                    "source": "user", "updated_at": updated_at}

    def delete(self, account_id: str, memory_id: str) -> bool:
        """Remove the row itself; digests and the wiki view are generated from rows, so nothing derived survives."""
        with self._storage.connection() as db:
            cursor = db.execute("DELETE FROM memories WHERE account_id = ? AND id = ?", (account_id, memory_id))
            return cursor.rowcount > 0

    def wiki(self, account_id: str) -> str:
        """A Markdown view generated from the active rows, grouped by subject."""
        groups: dict[str, list[dict]] = {}
        for entry in sorted(self.active(account_id), key=lambda item: (item["subject"], item["updated_at"])):
            groups.setdefault(entry["subject"], []).append(entry)
        labels = {"preference": "讲解偏好", "learning": "学习情况"}
        lines = ["# 学习记忆", "", f"共 {sum(len(items) for items in groups.values())} 条有效记录，均可在对话页查看、修改或删除。", ""]
        for subject, items in groups.items():
            lines += [f"## {subject}", ""] + [
                f"- [{item['id']}] {item['content']}（{labels.get(item['kind'], item['kind'])}，{item['updated_at'][:10]}）"
                for item in items
            ] + [""]
        return "\n".join(lines)
