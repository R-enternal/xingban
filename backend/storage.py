from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import date
import json
from pathlib import Path
import sqlite3
from typing import Callable, Iterator, Literal, Mapping, Optional
from uuid import uuid4

from backend.accounts import Account, local_date
from backend.config import Mode


@dataclass(frozen=True)
class Turn:
    message: str
    reply: str
    task_type: str
    risk_level: str
    category: str
    outcome: str
    run_id: Optional[str] = None
    id: Optional[int] = None
    created_at: Optional[str] = None
    sources: Optional[str] = None
    """`sources` is the JSON list of web pages a search actually returned for this reply."""
    details: Optional[str] = None
    feedback: Optional[str] = None


@dataclass(frozen=True)
class Session:
    session_id: str
    age_mode: str
    revision: int
    turns: list[Turn]
    owner_id: Optional[str] = None
    policy_version: int = 0

    def can_write(self, account: Account, today: date) -> bool:
        return (
            self.owner_id == account.key
            and self.policy_version == account.policy_version
            and self.age_mode == account.age_mode(today)
        )

    def messages(self, *, for_agent: bool = False) -> list[dict[str, str]]:
        messages = []
        for turn in self.turns:
            messages.append({"role": "user", "content": turn.message})
            answer = {"role": "assistant", "content": turn.reply}
            if turn.sources:
                answer["sources"] = json.loads(turn.sources)
            if not for_agent and self.owner_id and turn.run_id:
                answer.update(run_id=turn.run_id, feedback=turn.feedback)
            if not for_agent and turn.details:
                answer["details"] = json.loads(turn.details)
            if for_agent:
                answer.update(
                    task_type=turn.task_type,
                    risk_level=turn.risk_level,
                    category=turn.category,
                    outcome=turn.outcome,
                )
            messages.append(answer)
        return messages


@dataclass(frozen=True)
class ChatContext:
    """What one local turn works with: the turns the agent may still see, the turns that have left that window and
    wait to be summarized, and the summary of everything before them."""

    session: Session
    prior: Optional[Turn]
    pending: list[Turn]
    summary: Optional[str]

    def pending_messages(self) -> list[dict[str, str]]:
        return [
            message for turn in self.pending
            for message in ({"role": "user", "content": turn.message}, {"role": "assistant", "content": turn.reply})
        ]


@dataclass(frozen=True)
class Run:
    age_mode: str
    outcome: str
    stage: str
    attempts: dict[str, int]
    task_type: Optional[str] = None
    risk_level: Optional[str] = None
    audit: Optional[str] = None
    trace: Optional[Mapping[str, object]] = None


class ConversationConflict(Exception):
    """A browsing account or session cannot be used for this operation."""


class Storage:
    def __init__(self, path: Path, mode: Mode, today: Callable[[], date] = local_date):
        self.path = path
        self.mode = mode
        self.today = today
        self._run_table = {"mock": "mock_runs", "cloud": "cloud_runs"}[mode]

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The database stores chat text. Newly created database files are private by default.
        self.path.touch(mode=0o600, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    account_id TEXT PRIMARY KEY,
                    birthday TEXT,
                    policy_version INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS practice (
                    account_id TEXT NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
                    policy INTEGER NOT NULL,
                    age_mode TEXT NOT NULL,
                    state TEXT NOT NULL,
                    PRIMARY KEY(account_id, policy, age_mode)
                );
                CREATE TABLE IF NOT EXISTS practice_events (
                    account_id TEXT NOT NULL,
                    policy INTEGER NOT NULL,
                    age_mode TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    numbers TEXT NOT NULL,
                    result TEXT NOT NULL,
                    hints INTEGER NOT NULL,
                    attempts INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(account_id, policy, age_mode, request_id),
                    FOREIGN KEY(account_id, policy, age_mode)
                        REFERENCES practice(account_id, policy, age_mode) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    age_mode TEXT NOT NULL CHECK (age_mode IN ('child', 'teen')),
                    mode TEXT NOT NULL CHECK (mode IN ('cloud', 'mock')),
                    revision INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(session_id),
                    request_id TEXT,
                    message TEXT NOT NULL,
                    reply TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    category TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    UNIQUE (session_id, request_id)
                );
                CREATE INDEX IF NOT EXISTS turns_session_order ON turns (session_id, id);
                CREATE TABLE IF NOT EXISTS summaries (
                    session_id TEXT PRIMARY KEY REFERENCES sessions(session_id) ON DELETE CASCADE,
                    last_turn_id INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL REFERENCES accounts(account_id),
                    kind TEXT NOT NULL CHECK (kind IN ('preference', 'learning')),
                    subject TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('user', 'observed')),
                    fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('active', 'superseded', 'deleted')),
                    session_id TEXT,
                    request_id TEXT,
                    supersedes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS memories_request
                    ON memories (account_id, request_id) WHERE request_id IS NOT NULL;
                CREATE UNIQUE INDEX IF NOT EXISTS memories_active
                    ON memories (account_id, fingerprint) WHERE status = 'active';
                CREATE INDEX IF NOT EXISTS memories_account_status ON memories (account_id, status);
                """
            )
            self._add_columns(db, "turns", None, {"run_id": "TEXT", "created_at": "TEXT", "sources": "TEXT",
                                                  "details": "TEXT", "feedback": "TEXT"})
            self._add_columns(db, "practice", None, {"paused": "INTEGER NOT NULL DEFAULT 0"})
            self._add_columns(db, "practice_events", None, {"course": "TEXT NOT NULL DEFAULT 'fractions'"})
            self._add_columns(db, "accounts", None, {"memory_enabled": "INTEGER NOT NULL DEFAULT 1", "level": "TEXT NOT NULL DEFAULT ''"})
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(sessions)")}
            columns_to_add = {
                "owner_id": "TEXT REFERENCES accounts(account_id)",
                "policy_version": "INTEGER NOT NULL DEFAULT 0",
                "first_request_id": "TEXT",
                "updated_at": "TEXT",
                "legacy_claimable": "INTEGER NOT NULL DEFAULT 0",
            }
            self._add_columns(db, "sessions", columns, columns_to_add)
            if "legacy_claimable" not in columns:
                db.execute("UPDATE sessions SET legacy_claimable = 1 WHERE owner_id IS NULL")
            db.execute("CREATE INDEX IF NOT EXISTS sessions_owner_mode ON sessions (owner_id, mode)")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS sessions_first_request
                          ON sessions (owner_id, mode, first_request_id) WHERE first_request_id IS NOT NULL""")
            for table in ("mock_runs", "cloud_runs"):
                db.execute(
                    f"""CREATE TABLE IF NOT EXISTS {table} (
                        id INTEGER PRIMARY KEY,
                        recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        age_mode TEXT NOT NULL,
                        task_type TEXT,
                        risk_level TEXT,
                        outcome TEXT NOT NULL,
                        stage TEXT NOT NULL,
                        audit TEXT,
                        attempts TEXT NOT NULL
                    )"""
                )
                # One row per turn: the run id joins it to the trace, whose stage records never hold conversation text.
                self._add_columns(
                    db, table, None,
                    {"run_id": "TEXT", "total_ms": "INTEGER", "rule": "TEXT", "review": "TEXT", "skill": "TEXT",
                     "tool_calls": "INTEGER", "tools": "TEXT", "stages": "TEXT", "context": "TEXT", "web": "TEXT"},
                )

    @staticmethod
    def _add_columns(db: sqlite3.Connection, table: str, columns, wanted: dict) -> None:
        present = columns if columns is not None else {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
        for column, definition in wanted.items():
            if column not in present:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def create(self, age_mode: str) -> Session:
        with self.connection() as db:
            return self._insert_session(db, age_mode)

    def _insert_session(
        self, db: sqlite3.Connection, age_mode: str, account: Optional[Account] = None,
        request_id: Optional[str] = None,
    ) -> Session:
        session_id = str(uuid4())
        owner = account.key if account is not None else None
        policy = account.policy_version if account is not None else 0
        db.execute(
            """INSERT INTO sessions (session_id, age_mode, mode, owner_id, policy_version, first_request_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (session_id, age_mode, self.mode, owner, policy, request_id),
        )
        return Session(session_id, age_mode, 0, [], owner, policy)

    @staticmethod
    def _read_account(db: sqlite3.Connection, key: str) -> Optional[Account]:
        row = db.execute("SELECT birthday, policy_version, level FROM accounts WHERE account_id = ?", (key,)).fetchone()
        if row is None:
            return None
        return Account(key, date.fromisoformat(row["birthday"]) if row["birthday"] else None, row["policy_version"], row["level"])

    def get_account(self, key: str) -> Optional[Account]:
        with self.connection() as db:
            return self._read_account(db, key)

    def create_account(self, key: str) -> Account:
        with self.connection() as db:
            db.execute("INSERT INTO accounts (account_id) VALUES (?)", (key,))
        return Account(key, None, 0)

    def export_account(self, key: str) -> dict:
        """Read a consistent snapshot across modes without exporting the login cookie or its hash."""
        with self.connection() as db:
            db.execute("BEGIN")
            profile = db.execute("SELECT birthday, memory_enabled, level FROM accounts WHERE account_id = ?", (key,)).fetchone()
            if profile is None:
                raise ConversationConflict("account_changed")
            sessions = [dict(row) for row in db.execute(
                "SELECT session_id, age_mode, mode, created_at FROM sessions WHERE owner_id = ? ORDER BY created_at, session_id",
                (key,),
            )]
            for session in sessions:
                session["turns"] = [dict(row) for row in db.execute(
                    "SELECT message, reply, created_at, sources, feedback FROM turns WHERE session_id = ? ORDER BY id",
                    (session["session_id"],),
                )]
            memories = [dict(row) for row in db.execute(
                """SELECT kind, subject, content, source, updated_at FROM memories
                   WHERE account_id = ? AND status = 'active' ORDER BY updated_at DESC""", (key,),
            )]
            return {"birthday": profile["birthday"], "memory_enabled": bool(profile["memory_enabled"]),
                    "sessions": sessions, "memories": memories,"level": profile["level"],
                    "practice_events": [dict(row) for row in db.execute(
                        """SELECT policy, age_mode, course, action, numbers, result, hints, attempts, created_at
                           FROM practice_events WHERE account_id=? ORDER BY rowid""", (key,))],
                    "practice": [dict(json.loads(row[0]), paused=bool(row[1])) for row in db.execute(
                        "SELECT state, paused FROM practice WHERE account_id=?", (key,))]}

    def delete_account(self, key: str) -> None:
        """Remove both local modes and derived summaries in one transaction."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            owned = "SELECT session_id FROM sessions WHERE owner_id = ?"
            for table in ("cloud_runs", "mock_runs"):
                db.execute(f"DELETE FROM {table} WHERE run_id IN (SELECT run_id FROM turns WHERE session_id IN ({owned}))", (key,))
            db.execute("DELETE FROM memories WHERE account_id = ?", (key,))
            db.execute(f"DELETE FROM turns WHERE session_id IN ({owned})", (key,))
            db.execute("DELETE FROM sessions WHERE owner_id = ?", (key,))
            if not db.execute("DELETE FROM accounts WHERE account_id = ?", (key,)).rowcount:
                raise ConversationConflict("account_changed")

    def save_birthday(self, key: str, birthday: date) -> Account:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_account(db, key)
            if current is None:
                raise ConversationConflict("account_changed")
            next_account = Account(key, birthday, current.policy_version + (current.birthday not in (None, birthday)), current.level)
            if next_account.age_mode(self.today()) is None:
                raise ConversationConflict("birthday_out_of_range")
            db.execute(
                "UPDATE accounts SET birthday = ?, policy_version = ? WHERE account_id = ?",
                (birthday.isoformat(), next_account.policy_version, key),
            )
            return next_account

    def list_sessions(self, account: Account) -> list[dict]:
        with self.connection() as db:
            rows = db.execute(
                """SELECT s.session_id, s.age_mode, s.policy_version, COALESCE(s.updated_at, s.created_at) AS updated_at,
                          (SELECT message FROM turns WHERE session_id = s.session_id ORDER BY id LIMIT 1) AS title
                   FROM sessions s JOIN turns t USING (session_id)
                   WHERE s.owner_id = ? AND s.mode = ?
                   GROUP BY s.session_id ORDER BY MAX(t.id) DESC""",
                (account.key, self.mode),
            ).fetchall()
        mode = account.age_mode(self.today())
        return [
            {
                "session_id": row["session_id"],
                "title": " ".join(row["title"].split())[:42],
                "read_only": row["age_mode"] != mode or row["policy_version"] != account.policy_version,
                "updated_at": row["updated_at"].replace(" ", "T") + "Z",
            }
            for row in rows
        ]

    def claim_legacy(self, account: Account, session_id: str) -> Optional[Session]:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_account(db, account.key)
            if current is None:
                raise ConversationConflict("account_changed")
            db.execute(
                """UPDATE sessions SET owner_id = ?, policy_version = ?, revision = revision + 1,
                       legacy_claimable = 0
                   WHERE session_id = ? AND mode = ? AND owner_id IS NULL AND legacy_claimable = 1""",
                (current.key, current.policy_version, session_id, self.mode),
            )
            return self._read_session(db, session_id, owner_id=current.key)

    def get(self, session_id: str, owner_id: Optional[str] = None) -> Optional[Session]:
        with self.connection() as db:
            db.execute("BEGIN")
            return self._read_session(db, session_id, owner_id=owner_id)

    def chat_snapshot(
        self, session_id: str, request_id: Optional[str]
    ) -> tuple[Optional[Session], Optional[Turn]]:
        with self.connection() as db:
            db.execute("BEGIN")
            session = self._read_session(db, session_id, turn_limit=10)
            prior = self._read_turn(db, session_id, request_id) if session else None
            return session, prior

    def summary(self, session_id: str) -> tuple[Optional[str], Optional[int]]:
        """The rolling summary of a session and the id of the last turn it covers."""
        with self.connection() as db:
            row = db.execute("SELECT summary, last_turn_id FROM summaries WHERE session_id = ?", (session_id,)).fetchone()
            return (row["summary"], row["last_turn_id"]) if row else (None, None)

    def save_summary(self, session_id: str, last_turn_id: int, summary: str) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM turns WHERE session_id = ? AND id = ?", (session_id, last_turn_id)).fetchone():
                return
            db.execute(
                """INSERT INTO summaries (session_id, last_turn_id, summary) VALUES (?, ?, ?)
                   ON CONFLICT(session_id) DO UPDATE SET
                       last_turn_id = excluded.last_turn_id, summary = excluded.summary, updated_at = CURRENT_TIMESTAMP
                   WHERE excluded.last_turn_id > summaries.last_turn_id""",
                (session_id, last_turn_id, summary),
            )

    def local_chat_snapshot(
        self, account: Account, session_id: Optional[str], request_id: Optional[str],
    ) -> tuple[Session, Optional[Turn]]:
        with self.connection() as db:
            db.execute("BEGIN" if session_id else "BEGIN IMMEDIATE")
            current = self._read_account(db, account.key)
            if current is None:
                raise ConversationConflict("account_changed")
            current_date = self.today()
            age_mode = current.age_mode(current_date)
            if session_id is not None:
                session = self._read_session(db, session_id, turn_limit=10, owner_id=current.key)
                if session is None:
                    raise ConversationConflict("session_not_found")
            else:
                if age_mode is None:
                    raise ConversationConflict("birthday_required")
                previous = db.execute(
                    "SELECT session_id FROM sessions WHERE owner_id = ? AND mode = ? AND first_request_id = ?",
                    (current.key, self.mode, request_id),
                ).fetchone()
                if previous is None:
                    return self._insert_session(db, age_mode, current, request_id), None
                session = self._read_session(db, previous["session_id"], turn_limit=10, owner_id=current.key)
            if session is None or not session.can_write(current, current_date):
                raise ConversationConflict("age_policy_changed")
            return session, self._read_turn(db, session.session_id, request_id)

    def chat_context(
        self, account: Account, session_id: Optional[str], request_id: Optional[str], *,
        turn_limit: int = 20, slack: int = 6, replay_only: bool = False,
    ) -> ChatContext:
        """The session for one local turn. The agent sees the newest `turn_limit` turns; older ones are either covered by
        the stored summary or returned as `pending`, to be folded into it by the caller."""
        with self.connection() as db:
            db.execute("BEGIN" if session_id else "BEGIN IMMEDIATE")
            current = self._read_account(db, account.key)
            if current is None:
                raise ConversationConflict("account_changed")
            current_date = self.today()
            age_mode = current.age_mode(current_date)
            summary: Optional[str] = None
            covered = 0
            if session_id is not None:
                row = db.execute(
                    """SELECT age_mode, revision, policy_version, owner_id FROM sessions
                       WHERE session_id = ? AND mode = ? AND owner_id IS ?""",
                    (session_id, self.mode, current.key),
                ).fetchone()
                if row is None:
                    raise ConversationConflict("session_not_found")
                stored = db.execute("SELECT summary, last_turn_id FROM summaries WHERE session_id = ?", (session_id,)).fetchone()
                summary, covered = (stored["summary"], stored["last_turn_id"]) if stored else (None, 0)
                session = Session(session_id, row["age_mode"], row["revision"], [], row["owner_id"], row["policy_version"])
            else:
                if age_mode is None:
                    raise ConversationConflict("birthday_required")
                previous = db.execute(
                    "SELECT session_id FROM sessions WHERE owner_id = ? AND mode = ? AND first_request_id = ?",
                    (current.key, self.mode, request_id),
                ).fetchone()
                if previous is None:
                    if replay_only:
                        raise ConversationConflict("chat_rate_limit")
                    return ChatContext(self._insert_session(db, age_mode, current, request_id), None, [], None)
                session = self._read_session(db, previous["session_id"], turn_limit=0, owner_id=current.key)
                if session is None:
                    raise ConversationConflict("session_not_found")
            if not session.can_write(current, current_date):
                raise ConversationConflict("age_policy_changed")
            prior = self._read_turn(db, session.session_id, request_id)
            if replay_only and prior is None:
                raise ConversationConflict("chat_rate_limit")
            # Everything after the summary's range, newest first, then back into order: what is not summarized is never lost.
            # Without a summary the whole session is read once, so the first fold covers every turn before the live window.
            rows = db.execute(
                """SELECT id, message, reply, task_type, risk_level, category, outcome, run_id, created_at, sources, details
                   FROM turns WHERE session_id = ? AND id > ? ORDER BY id DESC LIMIT ?""",
                (session.session_id, covered, -1 if covered == 0 else turn_limit + slack),
            ).fetchall()
            turns = [Turn(**row) for row in reversed(rows)]
            left = max(0, len(turns) - turn_limit)
            return ChatContext(
                replace(session, turns=turns[left:]), prior, turns[:left], summary
            )

    def _read_session(
        self, db: sqlite3.Connection, session_id: str, turn_limit: Optional[int] = None,
        owner_id: Optional[str] = None,
    ) -> Optional[Session]:
        row = db.execute(
            """SELECT age_mode, revision, policy_version FROM sessions
               WHERE session_id = ? AND mode = ? AND owner_id IS ?""",
            (session_id, self.mode, owner_id),
        ).fetchone()
        if row is None:
            return None
        rows = db.execute(
            """SELECT id, message, reply, task_type, risk_level, category, outcome, run_id, created_at, sources, details, feedback
               FROM turns WHERE session_id = ? ORDER BY id DESC LIMIT ?""",
            (session_id, turn_limit if turn_limit is not None else -1),
        ).fetchall()
        return Session(session_id, row["age_mode"], row["revision"], [Turn(**r) for r in reversed(rows)],
                       owner_id, row["policy_version"])

    @staticmethod
    def _read_turn(
        db: sqlite3.Connection, session_id: str, request_id: Optional[str]
    ) -> Optional[Turn]:
        if request_id is None:
            return None
        row = db.execute(
            """SELECT id, message, reply, task_type, risk_level, category, outcome, run_id, created_at, sources, details
               FROM turns WHERE session_id = ? AND request_id = ?""",
            (session_id, request_id),
        ).fetchone()
        return Turn(**row) if row else None

    def rate_reply(self, account: Account, session_id: str, run_id: str, value: Optional[str]) -> None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_account(db, account.key)
            session = self._read_session(db, session_id, turn_limit=0, owner_id=account.key)
            if not session or not current:
                raise ConversationConflict("session_not_found")
            if not session.can_write(current, self.today()):
                raise ConversationConflict("age_policy_changed")
            changed = db.execute("UPDATE turns SET feedback=? WHERE session_id=? AND run_id=?",
                                 (value, session_id, run_id))
            if changed.rowcount != 1:
                raise ConversationConflict("session_not_found")

    def clear(self, session_id: str, owner_id: Optional[str] = None) -> Optional[Session]:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            session = self._read_session(db, session_id, turn_limit=0, owner_id=owner_id)
            if session is None:
                return None
            if owner_id is not None:
                account = self._read_account(db, owner_id)
                if account is None or not session.can_write(account, self.today()):
                    raise ConversationConflict("age_policy_changed")
            db.execute("UPDATE sessions SET revision = revision + 1, first_request_id = NULL WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM turns WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM summaries WHERE session_id = ?", (session_id,))
            return self._read_session(db, session_id, owner_id=owner_id)

    def finish(
        self, session: Session, request_id: Optional[str], turn: Turn, run: Run, after_save: Optional[Callable[[sqlite3.Connection], None]] = None
    ) -> tuple[Literal["saved", "replayed", "stale", "policy_changed"], Optional[Turn]]:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._read_session(db, session.session_id, turn_limit=0, owner_id=session.owner_id)
            if current is None:
                self._write_run(db, run, outcome="session_changed")
                return "stale", None
            if current.owner_id is not None:
                account = self._read_account(db, current.owner_id)
                if account is None or not current.can_write(account, self.today()):
                    self._write_run(db, run, outcome="session_changed")
                    return "policy_changed", None
            prior = self._read_turn(db, session.session_id, request_id)
            if prior is not None:
                self._write_run(db, run, outcome="superseded")
                return "replayed", prior
            updated = db.execute(
                """UPDATE sessions SET revision = revision + 1, updated_at = CURRENT_TIMESTAMP
                   WHERE session_id = ? AND mode = ? AND revision = ?""",
                (session.session_id, self.mode, session.revision),
            )
            if not updated.rowcount:
                self._write_run(db, run, outcome="session_changed")
                return "stale", None
            turn = replace(turn, run_id=(run.trace or {}).get("run_id"))
            db.execute(
                """INSERT INTO turns
                   (session_id, request_id, message, reply, task_type, risk_level, category, outcome, run_id, sources, details, created_at)
                   VALUES (:session_id, :request_id, :message, :reply, :task_type, :risk_level,
                           :category, :outcome, :run_id, :sources, :details, CURRENT_TIMESTAMP)""",
                {"session_id": session.session_id, "request_id": request_id,
                 **{name: getattr(turn, name) for name in ("message", "reply", "task_type", "risk_level", "category", "outcome", "run_id", "sources", "details")}},
            )
            self._write_run(db, run)
            if after_save is not None:
                # Runs in the same transaction as the turn: work tied to this turn exists only if the turn does.
                after_save(db)
            return "saved", turn

    def record(self, run: Run) -> None:
        with self.connection() as db:
            self._write_run(db, run)

    def _write_run(self, db: sqlite3.Connection, run: Run, outcome: Optional[str] = None) -> None:
        trace = run.trace or {}
        db.execute(
            f"""INSERT INTO {self._run_table} (age_mode, task_type, risk_level, outcome, stage, audit, attempts,
                                               run_id, total_ms, rule, review, skill, tool_calls, tools, stages, context, web)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (run.age_mode, run.task_type, run.risk_level, outcome or run.outcome, run.stage,
             run.audit, json.dumps(run.attempts, sort_keys=True), trace.get("run_id"), trace.get("total_ms"),
             trace.get("rule"), trace.get("review"), trace.get("skill"), trace.get("tool_calls"),
             json.dumps(trace.get("tools") or [], ensure_ascii=False), json.dumps(trace.get("stages") or [], ensure_ascii=False),
             json.dumps(trace.get("context") or {}, ensure_ascii=False), json.dumps(trace.get("web") or {}, ensure_ascii=False)),
        )
