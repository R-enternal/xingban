"""Local shared-browser profiles. Only aliases and aggregate practice counts cross profiles."""
from datetime import timedelta
from hashlib import pbkdf2_hmac
import secrets
from threading import RLock
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, Request, Response
from pydantic import BaseModel, Field

from backend.accounts import COOKIE_NAME, account_id

DEVICE = "xingban_household"


class Member(BaseModel):
    alias: str = Field(min_length=1, max_length=12)
    student: str = Field(pattern=r"^[0-9]{6,12}$")
    guardian: str = Field(pattern=r"^[0-9]{6,12}$")
    claim: bool = False


class Access(BaseModel):
    action: Literal["unlock", "lock", "report", "permissions", "remove", "expire"]
    member: str = ""
    pin: str = Field(default="", max_length=12)
    cloud: bool = False
    search: bool = False
    days: Literal[0, 7, 30, 90] = 0


class Level(BaseModel):
    level: Literal["", "primary1", "primary2", "primary3", "middle", "high"]


def digest(pin, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "." + pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 600000).hex()


class Family:
    def __init__(self, store, error):
        self.store, self.error = store, error
        # Server restart, switching profiles and relocking all revoke external permissions.
        self.sessions = {}
        self.failures = {}
        self.lock = RLock()

    def initialize(self):
        with self.store.connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS households(device TEXT PRIMARY KEY, guardian TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS members(
              account_id TEXT PRIMARY KEY REFERENCES accounts ON DELETE CASCADE,
              device TEXT NOT NULL REFERENCES households ON DELETE CASCADE,
              member TEXT UNIQUE, alias TEXT, student TEXT NOT NULL, expires TEXT,
              UNIQUE(device,alias));
            CREATE TABLE IF NOT EXISTS permissions(
              account_id TEXT NOT NULL REFERENCES accounts ON DELETE CASCADE,
              changed_at TEXT DEFAULT CURRENT_TIMESTAMP, cloud INTEGER, search INTEGER,
              provider TEXT, engine TEXT);
            """)
        self.purge()

    def purge(self):
        with self.lock, self.store.connection() as db:
            for key, device in db.execute("SELECT account_id,device FROM members WHERE expires<=?",
                                          (self.store.today().isoformat(),)).fetchall():
                self.store.delete_account(key)
                if self.sessions.get(device, {}).get("key") == key:
                    self.sessions.pop(device, None)

    def verify(self, device, pin, saved):
        now = monotonic()
        attempts = self.failures[device] = [t for t in self.failures.get(device, []) if now-t < 60]
        if len(attempts) >= 5:
            raise self.error(429, "slow_down", "请一分钟后再试。")
        if not secrets.compare_digest(saved, digest(pin, saved.split(".")[0])):
            attempts.append(now)
            raise self.error(403, "bad_pin", "口令不正确。")

    def current(self, request):
        device = account_id(request.cookies.get(DEVICE, ""))
        token = account_id(request.cookies.get(COOKIE_NAME, ""))
        session = self.sessions.get(device)
        if session and session["token"] == token and monotonic() < session["until"]:
            return session
        return {}

    def resolve(self, request):
        if DEVICE in request.cookies:
            self.purge()
            key = self.current(request).get("key")
            if not key:
                raise self.error(423, "locked", "请先解锁学习档案。")
            return self.store.get_account(key)
        key = account_id(request.cookies.get(COOKIE_NAME, ""))
        if key:
            with self.store.connection() as db:
                if db.execute("SELECT 1 FROM members WHERE account_id=?", (key,)).fetchone():
                    raise self.error(423, "locked", "此账户已绑定家庭档案。")
                return self.store._read_account(db, key)

    def guardian(self, request, pin):
        device = account_id(request.cookies.get(DEVICE, ""))
        with self.lock, self.store.connection() as db:
            row = db.execute("SELECT guardian FROM households WHERE device=?", (device,)).fetchone()
            if not row or not pin:
                raise self.error(403, "guardian", "需监护人输入口令确认生日。")
            self.verify(device, pin, row[0])

    def install(self, app, scoped, config):
        store, error = self.store, self.error

        @app.put("/api/local/level")
        def level(data: Level, account=Depends(scoped)):
            with store.connection() as db:
                db.execute("UPDATE accounts SET level=? WHERE account_id=?", (data.level, account.key))
            return {"code": 200, "level": data.level}

        @app.get("/api/local/family")
        def status(request: Request):
            device = account_id(request.cookies.get(DEVICE, ""))
            if device:
                self.purge()
            session = self.current(request)
            with store.connection() as db:
                members = [dict(row) for row in db.execute(
                    "SELECT member,alias,expires FROM members WHERE device=? ORDER BY rowid", (device,))]
            return dict(code=200, enrolled=DEVICE in request.cookies, members=members,
                        active=session.get("member"), cloud=session.get("cloud", False),
                        search=session.get("search", False), provider=urlsplit(config.base_url).hostname
                        if config.mode == "cloud" else "", engine=config.web_search,
                        search_host=urlsplit(config.web_search_url).hostname)

        @app.post("/api/local/family/member")
        def add(data: Member, request: Request, response: Response):
            device = account_id(request.cookies.get(DEVICE, ""))
            if not data.alias.strip() or data.student == data.guardian:
                raise error(400, "invalid", "请填写昵称，并设置不同的学生和监护人口令。")
            with self.lock, store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                if DEVICE not in request.cookies:
                    account = self.resolve(request) if data.claim else None
                    if account:
                        scoped(request, account)
                    if not account:
                        raise error(400, "claim", "请先确认原账户归属。")
                    key = account.key
                    raw = secrets.token_urlsafe(32)
                    device = account_id(raw)
                    db.execute("INSERT INTO households VALUES (?,?)", (device, digest(data.guardian)))
                    response.set_cookie(DEVICE, raw, max_age=34560000, httponly=True, samesite="strict",
                                        secure=request.url.scheme == "https")
                    response.delete_cookie(COOKIE_NAME)
                else:
                    row = db.execute("SELECT guardian FROM households WHERE device=?", (device,)).fetchone()
                    if not row:
                        raise error(403, "device", "找不到此设备的家庭档案。")
                    self.verify(device, data.guardian, row[0])
                    key = secrets.token_hex(32)
                    db.execute("INSERT INTO accounts(account_id) VALUES (?)", (key,))
                if db.execute("SELECT 1 FROM members WHERE device=? AND alias=?", (device,data.alias.strip())).fetchone():
                    raise error(409, "duplicate", "这个昵称已经用过了。")
                db.execute("INSERT INTO members VALUES (?,?,?,?,?,NULL)",
                           (key, device, secrets.token_hex(12), data.alias.strip(), digest(data.student)))
            return {"code": 200}

        @app.post("/api/local/family")
        def action(data: Access, request: Request, response: Response):
            device = account_id(request.cookies.get(DEVICE, ""))
            with self.lock, store.connection() as db:
                self.purge()
                if data.action == "lock":
                    self.sessions.pop(device, None)
                    response.delete_cookie(COOKIE_NAME)
                    return {"code": 200}
                row = db.execute("""SELECT * FROM members JOIN households USING(device)
                                    WHERE device=? AND member=?""", (device, data.member)).fetchone()
                if not row:
                    raise error(404, "unknown", "档案不存在。")
                unlocking = data.action == "unlock"
                self.verify(device, data.pin, row["student" if unlocking else "guardian"])
                key = row["account_id"]
                if unlocking:
                    raw = secrets.token_urlsafe(32)
                    self.sessions[device] = dict(key=key, member=data.member, token=account_id(raw),
                                                 until=monotonic()+3600, cloud=False, search=False)
                    response.set_cookie(COOKIE_NAME, raw, httponly=True, samesite="strict",
                                        secure=request.url.scheme == "https")
                elif data.action == "permissions":
                    active = self.current(request)
                    if active.get("key") != key:
                        raise error(403, "locked", "请先解锁该学生的档案。")
                    db.execute("INSERT INTO permissions(account_id,cloud,search,provider,engine) VALUES (?,?,?,?,?)",
                               (key, data.cloud, data.search, urlsplit(config.base_url).hostname, config.web_search))
                    db.commit()
                    self.sessions[device] = dict(active, cloud=data.cloud, search=data.search)
                elif data.action == "expire":
                    expiry = (store.today()+timedelta(days=data.days)).isoformat() if data.days else None
                    db.execute("UPDATE members SET expires=? WHERE account_id=?", (expiry, key))
                elif data.action == "remove":
                    store.delete_account(key)
                    if self.sessions.get(device, {}).get("key") == key:
                        self.sessions.pop(device, None)
                else:
                    rows = db.execute("""SELECT date(created_at,'+8 hours') day,course,
                        count(*) attempts, sum(result='independent') independent,
                        sum(result='assisted') assisted, sum(result='retry') retry, sum(result='wrong') wrong
                        FROM practice_events WHERE account_id=? AND action='answer'
                        GROUP BY day,course ORDER BY day DESC,course""", (key,))
                    return {"code": 200, "report": [dict(item) for item in rows]}
            return {"code": 200}
