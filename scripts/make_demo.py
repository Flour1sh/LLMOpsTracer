"""Build a shareable SQLite snapshot using only synthetic cases and recorded evidence."""

import argparse
import json
import secrets
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from models import ModelResult, RunRequest, TraceRecord, ValidationResult
from services import Services


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--local-results", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        s = Services(Path(tmp))
        try:
            password = secrets.token_urlsafe(32)
            s.auth.initialize_admin("课程演示记录", password)
            session = s.auth.login("课程演示记录", password)
            actor = s.auth.require(session)["id"]
            template = next(
                t for t in s.prompts.list(session) if t["task_type"] == "extraction"
            )
            req = s.prompts.request(
                session,
                template["id"],
                "小林今年21岁，是程序员。[缺字段]",
                "mock-demo",
                0,
                64,
            )
            s.runner.run(session, req)
            if args.local_results:
                for values in json.loads(args.local_results.read_text("utf-8")):
                    values["user_id"] = actor
                    values["request"] = RunRequest(**values["request"])
                    values["result"] = ModelResult(**values["result"])
                    values["validation"] = ValidationResult(**values["validation"])
                    rec = TraceRecord(**values)
                    day = s.auth.day(datetime.fromisoformat(rec.started_at))
                    with s.db.connect(True) as db:
                        db.execute(
                            "INSERT INTO quota_reservations VALUES(?,?,?,?,'pending')",
                            (rec.id, actor, day, rec.charged_tokens),
                        )
                    s.db.insert_trace(rec)
            with s.db.connect(True) as db:
                db.execute(
                    "UPDATE users SET role='user',enabled=0 WHERE id=?", (actor,)
                )
            s.db.backup(args.dest.resolve())
        finally:
            s.logs.close()


if __name__ == "__main__":
    main()
