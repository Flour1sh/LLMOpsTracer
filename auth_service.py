"""Authentication, fresh role checks and transactional account administration."""

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timezone
from threading import RLock
from zoneinfo import ZoneInfo

from models import AppError, Session, utc_now

ITERATIONS = 600_000
PUBLIC = "id,username,role,daily_quota,enabled,created_at"


def password_fields(password):
    if not 8 <= len(password) <= 256:
        raise ValueError("密码长度应为 8–256 个字符")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return digest.hex(), salt.hex(), ITERATIONS


def verify(password, row):
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(row["salt"]), row["iterations"]
    )
    return hmac.compare_digest(actual, bytes.fromhex(row["password_hash"]))


class AuthService:
    def __init__(self, db, config):
        self.db, self.config = db, config
        self.sessions = {}
        self.lock = RLock()

    def needs_admin(self):
        return not self.db.rows(
            "SELECT 1 FROM users WHERE role='admin' AND enabled=1 LIMIT 1"
        )

    def _create(self, username, password, role):
        name = username.strip()
        if not 1 <= len(name) <= 64:
            raise ValueError("用户名长度应为 1–64 个字符")
        fields = password_fields(password)
        try:
            with self.db.connect(True) as db:
                initialized = db.execute(
                    "SELECT 1 FROM users WHERE role='admin' AND enabled=1 LIMIT 1"
                ).fetchone()
                if (role == "admin") == bool(initialized):
                    raise AppError("AUTH_ERROR", "请先初始化管理员，初始化仅能执行一次")
                db.execute(
                    """INSERT INTO users(username,password_hash,salt,iterations,algorithm,
                           role,daily_quota,created_at) VALUES(?,?,?,?,'pbkdf2-sha256',?,?,?)""",
                    (name, *fields, role, self.config.data["daily_quota"], utc_now()),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("用户名已存在") from exc

    def initialize_admin(self, username, password):
        self._create(username, password, "admin")

    def register(self, username, password):
        self._create(username, password, "user")

    def login(self, username, password):
        with self.lock:
            rows = self.db.rows(
                "SELECT * FROM users WHERE username=?", (username.strip(),)
            )
            if not rows or not rows[0]["enabled"] or not verify(password, rows[0]):
                raise AppError("AUTH_ERROR", "用户名或密码错误，或账号已停用")
            session = Session(secrets.token_urlsafe(32))
            self.sessions[session.token] = rows[0]["id"]
            return session

    def require(self, session, admin=False):
        with self.lock:
            user_id = self.sessions.get(session.token)
            rows = self.db.rows(
                f"SELECT {PUBLIC} FROM users WHERE id=? AND enabled=1", (user_id,)
            )
            if not rows or (admin and rows[0]["role"] != "admin"):
                raise AppError("AUTH_ERROR", "会话失效或权限不足")
            return rows[0]

    def logout(self, session):
        with self.lock:
            self.sessions.pop(session.token, None)

    def invalidate(self, user_id=None):
        with self.lock:
            self.sessions = {
                k: v
                for k, v in self.sessions.items()
                if user_id is not None and v != user_id
            }

    def change_password(self, session, old, new):
        with self.lock:
            user = self.require(session)
            fields = password_fields(new)
            with self.db.connect(True) as db:
                row = db.execute(
                    "SELECT * FROM users WHERE id=?", (user["id"],)
                ).fetchone()
                if not verify(old, row):
                    raise AppError("AUTH_ERROR", "原密码错误")
                db.execute(
                    "UPDATE users SET password_hash=?,salt=?,iterations=? WHERE id=?",
                    (*fields, user["id"]),
                )
            self.invalidate(user["id"])

    def users(self, session):
        self.require(session, True)
        return self.db.rows(f"SELECT {PUBLIC} FROM users ORDER BY id")

    def update_user(self, session, user_id, role, quota, enabled):
        actor = self.require(session, True)
        if (
            role not in ("admin", "user")
            or type(quota) is not int
            or not 0 <= quota <= 10**9
        ):
            raise ValueError("角色或日额度无效")
        if user_id == actor["id"] and (role != "admin" or not enabled):
            raise ValueError("不能停用当前管理员或移除自己的管理员权限")
        with self.db.connect(True) as db:
            if not db.execute(
                "UPDATE users SET role=?,daily_quota=?,enabled=? WHERE id=?",
                (role, quota, bool(enabled), user_id),
            ).rowcount:
                raise ValueError("用户不存在")
        if not enabled:
            self.invalidate(user_id)

    def day(self, at=None):
        return (
            (at or datetime.now(timezone.utc))
            .astimezone(ZoneInfo(self.config.data["timezone"]))
            .date()
            .isoformat()
        )

    def quota(self, session):
        user = self.require(session)
        used = self.db.rows(
            "SELECT COALESCE(SUM(amount),0) AS n FROM quota_reservations "
            "WHERE user_id=? AND day=?",
            (user["id"], self.day()),
        )[0]["n"]
        return used, user["daily_quota"]
