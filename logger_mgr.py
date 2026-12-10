"""Rotating diagnostic log, searchable database events and protected exports."""

import csv
import logging
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from models import dump, utc_now


class LogManager:
    def __init__(self, db, config, auth):
        self.db, self.auth = db, auth
        folder = config.home / config.data["log_dir"]
        folder.mkdir(parents=True, exist_ok=True)
        self.logger = logging.Logger("lingshu")
        handler = RotatingFileHandler(
            folder / "tracer.log", maxBytes=1_000_000, backupCount=4, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        self.logger.addHandler(handler)

    def close(self):
        for handler in self.logger.handlers[:]:
            handler.close()
            self.logger.removeHandler(handler)

    def event(self, level, module, message, trace_id=None, exc=None):
        # Stack frames and exception class preserve diagnostics without interpolating
        # response bodies, prompts or request headers into logs.
        safe = message
        if exc is not None:
            chain = []
            current = exc
            while current is not None:
                stack = traceback.extract_tb(current.__traceback__)
                frames = " > ".join(
                    f"{Path(f.filename).name}:{f.lineno}/{f.name}" for f in stack
                )
                chain.append(f"{type(current).__name__} [{frames}]")
                current = current.__cause__
            safe += " | " + " <- ".join(chain)
        self.logger.log(
            getattr(logging, level), "%s %s %s", module, trace_id or "-", safe
        )
        with self.db.connect(True) as db:
            db.execute(
                "INSERT INTO system_logs(timestamp,level,module,message,trace_id) VALUES(?,?,?,?,?)",
                (utc_now(), level, module, safe, trace_id),
            )

    def query(self, session, level="", date=""):
        self.auth.require(session, True)
        return self.db.rows(
            "SELECT * FROM system_logs WHERE (?='' OR level=?) "
            "AND timestamp LIKE ? ORDER BY id DESC",
            (level, level, date + "%"),
        )

    def export_logs(self, session, path, level="", date=""):
        rows = self.query(session, level, date)
        self.csv(path, rows, ["timestamp", "level", "module", "message", "trace_id"])

    def export_report(self, session, path, analytics, filters):
        self.auth.require(session, True)
        rows = analytics.compare_models(session, filters)
        lines = [
            "# 灵枢监控诊断报告",
            "",
            f"生成时间 {utc_now()}",
            f"筛选条件 {dump(filters)}",
            "请求成功率分母为全部调用，结构合规率分母为已校验调用。空值表示无有效样本。",
            "",
            "```json",
            dump(rows),
            "```",
            "",
            "## 运行参数与样本数",
            "```json",
            dump(analytics.parameters(session, filters)),
            "```",
        ]
        Path(path).write_text("\n".join(lines), "utf-8")

    @staticmethod
    def csv(path, rows, columns):
        with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(columns)
            for row in rows:
                cells = []
                for key in columns:
                    value = row.get(key)
                    if isinstance(value, str) and (
                        value.lstrip().startswith(("=", "+", "-", "@"))
                        or value.startswith(("\t", "\r", "\n"))
                    ):
                        value = "'" + value
                    cells.append(value)
                writer.writerow(cells)
