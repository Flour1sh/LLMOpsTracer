"""Short-lived per-thread SQLite connections and online backup."""

import shutil
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from models import AppError, TraceRecord, dump, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
 salt TEXT NOT NULL, iterations INTEGER NOT NULL, algorithm TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','user')), daily_quota INTEGER NOT NULL,
 enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS traces(
 id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users, provider TEXT NOT NULL,
 model_id TEXT NOT NULL, task_type TEXT NOT NULL, prompt TEXT, rendered_prompt TEXT,
 params_json TEXT, schema_json TEXT, expected_json TEXT, request_json TEXT NOT NULL,
 output TEXT, normalized_json TEXT, started_at TEXT NOT NULL, finished_at TEXT,
 latency_ms REAL, ttft_ms REAL, input_tokens INTEGER, output_tokens INTEGER,
 usage_source TEXT, input_chars INTEGER, output_chars INTEGER,
 rss_before_mb REAL, rss_after_mb REAL, rss_peak_mb REAL, cpu_percent REAL,
 call_status TEXT, validation_status TEXT, raw_json_valid INTEGER, extracted_json_valid INTEGER,
 schema_valid INTEGER, content_match INTEGER, error_type TEXT, error_detail TEXT,
 finish_reason TEXT, dataset_id TEXT, case_id TEXT, batch_id TEXT,
 parent_trace_id TEXT REFERENCES traces(id) ON DELETE RESTRICT, cold_start INTEGER,
 charged_tokens INTEGER, charge_source TEXT, model_snapshot TEXT);
CREATE INDEX IF NOT EXISTS trace_user ON traces(user_id,started_at);
CREATE INDEX IF NOT EXISTS trace_model ON traces(model_id,started_at);
CREATE INDEX IF NOT EXISTS trace_batch ON traces(batch_id);
CREATE INDEX IF NOT EXISTS trace_parent ON traces(parent_trace_id);
CREATE INDEX IF NOT EXISTS trace_status ON traces(call_status,validation_status);
CREATE TABLE IF NOT EXISTS prompt_templates(
 id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,task_type TEXT NOT NULL,
 template_text TEXT NOT NULL,schema_json TEXT,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS system_logs(
 id INTEGER PRIMARY KEY,timestamp TEXT,level TEXT,module TEXT,message TEXT,trace_id TEXT);
CREATE TABLE IF NOT EXISTS quota_reservations(
 id TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users,day TEXT NOT NULL,
 amount INTEGER NOT NULL,status TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS quota_day ON quota_reservations(user_id,day);
PRAGMA user_version=1;
"""


class DBManager:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise AppError("DB_VERSION", "数据库版本不兼容")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write: bool = False):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    def rows(self, sql, params=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def insert_trace(self, record: TraceRecord):
        r, v, out = record.request, record.validation, record.result
        row = asdict(record)
        for key in ("request", "result", "validation"):
            del row[key]
        row.update(asdict(r))
        row.update(asdict(out))
        row["output"] = row.pop("text")
        row["request_json"] = dump(asdict(r))
        row["params_json"] = dump(
            {k: row.pop(k) for k in ("temperature", "max_new_tokens")}
        )
        row["schema_json"] = dump(row.pop("schema"))
        row["expected_json"] = dump(row.pop("expected_output"))
        row["input_chars"] = len(r.rendered_prompt)
        row["output_chars"] = len(out.text)
        row["model_snapshot"] = dump(row["model_snapshot"])
        row.update(
            raw_json_valid=v.raw_json_valid,
            extracted_json_valid=v.extracted_json_valid,
            schema_valid=v.schema_valid,
            normalized_json=dump(v.normalized_json),
            content_match=v.content_match,
            validation_status={None: "N/A", True: "PASS", False: "FAIL"}[
                v.schema_valid
            ],
        )
        with self.connect(True) as db:
            db.execute(
                f"INSERT INTO traces({','.join(row)}) VALUES({','.join('?' for _ in row)})",
                tuple(row.values()),
            )
            updated = db.execute(
                "UPDATE quota_reservations SET amount=?,status=? WHERE id=? AND status='pending'",
                (record.charged_tokens, record.charge_source, record.id),
            )
            if updated.rowcount != 1:
                raise AppError("QUOTA_ERROR", "预留额度记录缺失")

    def backup(self, target: Path):
        if target.resolve() == self.path.resolve():
            raise ValueError("请选择独立的备份文件")
        snapshot = self.path.with_suffix(f".{uid()}.snapshot")
        temp = target.with_suffix(f".{uid()}.tmp")
        try:
            with self.connect() as src, closing(sqlite3.connect(snapshot)) as dest:
                src.backup(dest)
            shutil.copy2(snapshot, temp)
            temp.replace(target)
        finally:
            snapshot.unlink(missing_ok=True)
            temp.unlink(missing_ok=True)

    def restore(self, source: Path) -> Path:
        if not source.is_file() or source.resolve() == self.path.resolve():
            raise ValueError("请选择已有的独立备份文件")
        # Stage a complete SQLite snapshot before touching the active database.
        temp = self.path.with_suffix(f".{uid()}.restore")
        safety = self.path.with_name(f"before-restore-{uid()}.sqlite3")
        try:
            with closing(
                sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
            ) as src:
                with closing(sqlite3.connect(temp)) as staged:
                    src.backup(staged)
                    if (
                        staged.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                        or staged.execute("PRAGMA foreign_key_check").fetchone()
                        or staged.execute("PRAGMA user_version").fetchone()[0] != 1
                    ):
                        raise ValueError("备份完整性或版本检查失败")
                    with self.connect() as live:
                        for table in (
                            "users",
                            "traces",
                            "quota_reservations",
                            "prompt_templates",
                            "system_logs",
                        ):
                            expected = list(live.execute(f"PRAGMA table_info({table})"))
                            actual = list(staged.execute(f"PRAGMA table_info({table})"))
                            if [tuple(r) for r in expected] != actual:
                                raise ValueError("备份表结构不兼容")
                    staged.execute("PRAGMA journal_mode=DELETE")
            self.backup(safety)
            with self.connect() as live:
                live.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            temp.replace(self.path)
            return safety
        finally:
            temp.unlink(missing_ok=True)
