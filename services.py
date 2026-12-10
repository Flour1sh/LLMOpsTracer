"""Application service wiring and guarded administrative operations."""

from pathlib import Path

from analytics import Analytics
from auth_service import AuthService
from config_mgr import ConfigManager
from db_manager import DBManager
from llm_engine import LLMEngine
from logger_mgr import LogManager
from prompt_hub import PromptHub
from replay_service import ReplayService
from tracer_core import TaskRunner


class Services:
    def __init__(self, home: Path):
        self.config = ConfigManager(home)
        self.db = DBManager(self.config.home / "tracer.sqlite3")
        self.startup_checks = self.config.inspect()
        self.auth = AuthService(self.db, self.config)
        self.logs = LogManager(self.db, self.config, self.auth)
        self.engine = LLMEngine(self.config)
        self.runner = TaskRunner(self.db, self.auth, self.engine, self.logs)
        self.prompts = PromptHub(self.db, self.auth)
        self.history = ReplayService(self.db, self.auth, self.runner)
        self.analytics = Analytics(self.db, self.auth)

    def backup(self, session, path):
        self.auth.require(session, True)
        self.db.backup(path)
        self.logs.event("INFO", "backup", "已生成数据库快照")

    def restore(self, session, path):
        self.auth.require(session, True)
        with self.runner.maintenance():
            safety = self.db.restore(path)
            self.auth.invalidate()
            self.logs.event("INFO", "restore", "数据库已恢复，原会话已注销")
            return safety

    def settings(self, session):
        self.auth.require(session, True)
        return self.config.data

    def save_config(self, session, data):
        self.auth.require(session, True)
        with self.runner.maintenance():
            previous_log = self.config.data["log_dir"]
            self.config.save(data)
            if previous_log != data["log_dir"]:
                replacement = LogManager(self.db, self.config, self.auth)
                self.logs.close()
                self.logs = self.runner.logs = replacement
            from threading import BoundedSemaphore

            self.runner.cloud = BoundedSemaphore(data["cloud_concurrency"])
        self.logs.event("INFO", "config", "已保存配置")

    def export_traces(self, session, path, filters):
        self.auth.require(session, True)
        where, params = self.analytics.where(filters)
        rows = self.db.rows(
            "SELECT * FROM traces WHERE " + where + " ORDER BY started_at", params
        )
        self.logs.csv(
            path,
            rows,
            [
                "id",
                "provider",
                "model_id",
                "dataset_id",
                "case_id",
                "batch_id",
                "parent_trace_id",
                "prompt",
                "output",
                "params_json",
                "latency_ms",
                "input_tokens",
                "output_tokens",
                "usage_source",
                "schema_valid",
                "content_match",
                "call_status",
                "error_type",
            ],
        )
