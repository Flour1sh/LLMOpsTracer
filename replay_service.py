"""History visibility, immutable replay snapshots and deletion controls."""

import json
from dataclasses import replace

from models import AppError, RunRequest


class ReplayService:
    def __init__(self, db, auth, runner):
        self.db, self.auth, self.runner = db, auth, runner

    def history(self, session, search="", date="", status="", global_view=False):
        user = self.auth.require(session, admin=global_view)
        return self.db.rows(
            """SELECT * FROM traces WHERE (? OR user_id=?) AND started_at LIKE ?
                            AND (prompt LIKE ? OR id=?) AND (?='' OR call_status=? OR validation_status=?)
                            ORDER BY started_at DESC, rowid DESC""",
            (
                global_view,
                user["id"],
                date + "%",
                "%" + search + "%",
                search,
                status,
                status,
                status,
            ),
        )

    def detail(self, session, trace_id):
        user = self.auth.require(session)
        rows = self.db.rows(
            "SELECT * FROM traces WHERE id=? AND (user_id=? OR ?='admin')",
            (trace_id, user["id"], user["role"]),
        )
        if not rows:
            raise AppError("AUTH_ERROR", "记录不存在或无权访问")
        return rows[0]

    def prepare(self, session, trace_id, overrides):
        self.auth.require(session, True)
        row = self.detail(session, trace_id)
        if set(overrides) - {
            "model_id",
            "rendered_prompt",
            "temperature",
            "max_new_tokens",
            "prompt",
        }:
            raise ValueError("重放沿用原始 schema，仅可调整模型、提示词和生成参数")
        request = RunRequest(**json.loads(row["request_json"]))
        if "prompt" in overrides and "rendered_prompt" not in overrides:
            overrides = {**overrides, "rendered_prompt": overrides["prompt"]}
        return replace(request, **overrides, parent_trace_id=trace_id, batch_id=None)

    def replay(self, session, trace_id, overrides):
        return self.runner.run(session, self.prepare(session, trace_id, overrides))

    def delete(self, session, trace_id):
        self.auth.require(session, True)
        with self.db.connect(True) as db:
            if db.execute(
                "SELECT 1 FROM traces WHERE parent_trace_id=?", (trace_id,)
            ).fetchone():
                raise ValueError("该记录有关联重放，请保留父记录")
            db.execute("DELETE FROM traces WHERE id=?", (trace_id,))
