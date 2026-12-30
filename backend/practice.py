"""Account-scoped drills. Temporary rounds never enter the user's database."""
import json
from collections import OrderedDict
from time import monotonic
from typing import Literal, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, UUID4

from agent.courses import Course, COURSES, sums
from agent.tutoring import POOL, apply_action, new_progress, present
from backend.storage import ConversationConflict


class PracticeAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["next", "answer", "hint", "retry", "remove", "convert"]
    request_id: UUID4
    version: Optional[UUID4] = None
    temporary: Optional[UUID4] = None
    answer: str = Field(default="", max_length=24)
    index: Optional[int] = Field(default=None, ge=0)
    source: Optional[str] = Field(default=None, pattern="^[a-f0-9]{16}$")


class SavePreference(BaseModel):
    paused: StrictBool


def install_practice(app, store, scoped_account):
    path = "/api/local/practice"
    temporary = OrderedDict()

    def scope(db, account):
        if store._read_account(db, account.key) != account:
            raise ConversationConflict("account_changed")
        mode = account.age_mode(store.today())
        if not mode:
            raise ConversationConflict("birthday_required")
        return account.key, account.policy_version, mode

    def saved(db, key):
        row = db.execute("SELECT state, paused FROM practice WHERE account_id=? AND policy=? AND age_mode=?", key).fetchone()
        if row and row["paused"]:
            return {"paused": True}
        return json.loads(row[0]) if row else None

    def payload(state, course):
        if state and state.get("paused"):
            return {"code": 200, "progress": None, "paused": True}
        return {"code": 200, "progress": present(state, store.today(), course) if state else None}

    def tracks(record):
        if not record or record.get("paused"):
            return {}
        # Stage 11 kept a single fraction track directly in the state column.
        return record["courses"] if "courses" in record else {"fractions": record}

    def view(record, course):
        return payload(record if record and record.get("paused") else tracks(record).get(course), course)

    @app.get(path + "/overview")
    def overview(account=Depends(scoped_account)):
        with store.connection() as db:
            db.execute("BEGIN")
            record = saved(db, scope(db, account))
            return {"code": 200, "paused": bool(record and record.get("paused")),
                    "courses": {name: present(state, store.today(), name) for name, state in tracks(record).items()
                                if name in COURSES}}

    @app.put(path)
    def pause(data: SavePreference, course: Course = "fractions", account=Depends(scoped_account)):
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            key = scope(db, account)
            if not db.execute("UPDATE practice SET paused=? WHERE account_id=? AND policy=? AND age_mode=?",
                              (data.paused, *key)).rowcount:
                raise HTTPException(409, "进度已清除，请重新打开练习。")
            return view(saved(db, key), course)

    @app.get(path)
    def load(course: Course = "fractions", account=Depends(scoped_account)):
        with store.connection() as db:
            db.execute("BEGIN")
            return view(saved(db, scope(db, account)), course)

    @app.delete(path)
    def clear(account=Depends(scoped_account)):
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if store._read_account(db, account.key) != account:
                raise ConversationConflict("account_changed")
            db.execute("DELETE FROM practice WHERE account_id=?", (account.key,))
            for item in list(temporary):
                if item[0] == account.key:
                    del temporary[item]
            return payload(None, "fractions")

    @app.post(path)
    def act(data: PracticeAction, course: Course = "fractions", account=Depends(scoped_account)):
        # Serialize even transient changes with account deletion and birthday updates.
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            key = scope(db, account)
            now = monotonic()
            while temporary and next(iter(temporary.values()))[0] <= now:
                temporary.popitem(last=False)
            if data.temporary:
                temp_key = (*key, data.temporary, course)
                entry = temporary.get(temp_key)
                state = json.loads(entry[1]) if entry else None
            else:
                record = saved(db, key)
                if record and record.get("paused"):
                    raise HTTPException(409, "保存已暂停，请重新载入后选择练习方式。")
                all_tracks = tracks(record)
                state = all_tracks.get(course)
            rid = str(data.request_id)
            fingerprint = [data.action, str(data.version), data.answer.strip(), data.index, data.source]
            if state and state.get("last_id") == rid:
                if state["last_input"] != fingerprint:
                    raise HTTPException(409, "请求编号已使用，请刷新。")
                return payload(state, course)
            if not data.temporary and db.execute(
                "SELECT 1 FROM practice_events WHERE account_id=? AND policy=? AND age_mode=? AND request_id=?",
                (*key, rid),
            ).fetchone():
                raise HTTPException(409, "这次操作已经处理过，请重新载入最新进度。")
            if (state and state["version"] != str(data.version)) or (
                not state and (data.version or data.action != "next")
            ):
                raise HTTPException(409, "练习已更新或过期，请重新打开。")
            if data.action not in ("answer", "convert") and data.answer:
                raise HTTPException(422, "只有提交答案时才需要填写分数。")
            blocked = []
            if course == "fractions" and data.action in ("next", "answer") and (not data.temporary or data.source):
                # Only numeric examples from approved learning turns, never personal text in the practice state.
                rows = db.execute("""SELECT t.message,t.reply,t.run_id FROM turns t JOIN sessions s USING(session_id)
                    WHERE s.owner_id=? AND s.policy_version=? AND s.age_mode=? AND s.mode=?
                    AND t.task_type='learning' AND t.risk_level='low' AND t.outcome='answered'
                    AND (? IS NULL OR t.run_id=?) ORDER BY t.id DESC LIMIT 80""",
                    (*key, store.mode, data.source if data.temporary else None, data.source))
                shown = {tuple(q) for row in rows for text in (row["message"], row["reply"]) for q in sums(text)}
                blocked = [list(q) for q in POOL if q in shown or q[2:] + q[:2] in shown]
                if state and state["task"] and state["task"]["numbers"] in blocked:
                    state["task"]["repeated"] = True
            state = state or new_progress()
            try:
                apply_action(state, data.action, data.answer, store.today(), data.index, course, blocked)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            state.update(last_id=rid, last_input=fingerprint)
            encoded = json.dumps(state, ensure_ascii=False)
            if data.temporary:
                temporary[temp_key] = (monotonic() + 1800, encoded)
                temporary.move_to_end(temp_key)
                if len(temporary) > 128:
                    temporary.popitem(last=False)
            else:
                all_tracks[course] = state
                encoded = json.dumps({"courses": all_tracks, "version": state["version"]}, ensure_ascii=False)
                db.execute("""INSERT INTO practice(account_id, policy, age_mode, state) VALUES(?,?,?,?)
                              ON CONFLICT(account_id, policy, age_mode) DO UPDATE SET state=excluded.state""",
                           (*key, encoded))
                task = state["task"]
                db.execute("""INSERT INTO practice_events
                              (account_id, policy, age_mode, course, request_id, action, numbers, result, hints, attempts)
                              VALUES(?,?,?,?,?,?,?,?,?,?)""",
                           (*key, course, rid, data.action, json.dumps(task["numbers"]),
                            task["result"] if data.action == "answer" else "", task["hints"], task["attempts"]))
            return payload(state, course)

