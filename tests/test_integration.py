import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from config_mgr import RESOURCES
from dataset_io import load_dataset
from models import AppError
from services import Services


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.s = Services(self.home)
        self.addCleanup(self.s.logs.close)
        self.s.auth.initialize_admin("演示", "sample-pass-123")
        self.a = self.s.auth.login("演示", "sample-pass-123")
        self.tpl = {t["task_type"]: t["id"] for t in self.s.prompts.list(self.a)}

    def test_dataset_to_replay_report_and_backup(self):
        dataset = load_dataset(RESOURCES / "datasets/sample_extraction.json")
        requests = dataset.requests(
            self.s, self.a, self.tpl["extraction"], ["mock-demo"], 0, 64
        )
        self.assertEqual(len(requests), 12)
        self.assertEqual(len({r.batch_id for r in requests}), 1)
        req = replace(requests[0], rendered_prompt="[类型错]")
        original = self.s.runner.run(self.a, req)
        replay = self.s.history.replay(
            self.a, original.id, {"rendered_prompt": "重新抽取"}
        )
        self.assertTrue(replay.validation.content_match)
        filt = {"mock": True, "dataset": dataset.id}
        stats = self.s.analytics.compare_models(self.a, filt)[0]
        self.assertEqual(
            (stats["calls"], stats["request_success"], stats["compliance"]), (2, 1, 0.5)
        )
        self.assertEqual(stats["input_n"], 0)
        self.assertIsNone(stats["input_tokens"])
        self.assertEqual(self.s.analytics.compare_models(self.a, {}), [])
        plots = self.s.analytics.charts(self.a, filt)
        self.assertEqual(plots["errors"][0], {"label": "TYPE_MISMATCH", "n": 1})
        self.assertEqual(plots["trend"][0]["rate"], 0.5)
        report, csv = self.home / "report.md", self.home / "traces.csv"
        self.s.logs.export_report(self.a, report, self.s.analytics, filt)
        self.s.export_traces(self.a, csv, filt)
        self.assertIn(dataset.id, report.read_text("utf-8"))
        self.assertIn(original.id, csv.read_text("utf-8-sig"))
        self.s.logs.event("INFO", "test", "=2+2")
        self.s.logs.export_logs(self.a, csv)
        self.assertIn("'=2+2", csv.read_text("utf-8-sig"))
        backup = self.home / "backup.db"
        self.s.backup(self.a, backup)
        used = self.s.auth.quota(self.a)
        self.s.history.delete(self.a, replay.id)
        self.assertEqual(self.s.auth.quota(self.a), used)
        safety = self.s.restore(self.a, backup)
        self.assertTrue(safety.is_file())
        with self.assertRaises(AppError):
            self.s.auth.require(self.a)
        session = self.s.auth.login("演示", "sample-pass-123")
        self.assertEqual(len(self.s.history.history(session)), 2)

    def test_template_crud_and_literal_substitution(self):
        hub = self.s.prompts
        hub.save(self.a, None, "自定义", "qa", "输入={input}", None)
        tid = hub.list(self.a)[-1]["id"]
        req = hub.request(self.a, tid, "{schema}", "mock-demo", 0, 40)
        hub.save(self.a, tid, "自定义", "qa", "新的 {input}", None)
        self.assertEqual(req.rendered_prompt, "输入={schema}")
        hub.delete(self.a, tid)
        self.assertNotIn(tid, [t["id"] for t in hub.list(self.a)])

    def test_failed_restore_preserves_active_store(self):
        wrong = self.home / "wrong.db"
        from contextlib import closing

        with closing(sqlite3.connect(wrong)) as db:
            db.execute("PRAGMA user_version=1")
        with self.assertRaises(ValueError):
            self.s.restore(self.a, wrong)
        self.assertEqual(self.s.auth.require(self.a)["username"], "演示")

    def test_rejected_preflight_and_permissions(self):
        self.s.auth.register("学员", "user-pass-123")
        u = self.s.auth.login("学员", "user-pass-123")
        req = self.s.prompts.request(u, self.tpl["qa"], "问题", "qwen-local", 0, 32)
        with self.assertRaises(AppError) as caught:
            self.s.runner.run(u, req)
        self.assertEqual(caught.exception.code, "MODEL_MISSING")
        self.assertEqual(self.s.auth.quota(u)[0], 0)
        for operation in [
            lambda: self.s.settings(u),
            lambda: self.s.analytics.charts(u, {}),
            lambda: self.s.backup(u, self.home / "x"),
            lambda: self.s.auth.users(u),
            lambda: self.s.logs.query(u),
        ]:
            with self.assertRaises(AppError):
                operation()

    def test_sse_usage_and_missing_fields(self):
        req = self.s.prompts.request(self.a, self.tpl["qa"], "问题", "deepseek", 0, 32)
        model = self.s.config.model("deepseek")
        model.update(stream=True, stream_usage=True)
        with (
            patch.dict(os.environ, {model["key_env"]: "fake"}),
            patch("llm_engine.requests.post") as post,
        ):
            resp = post.return_value.__enter__.return_value
            resp.status_code = 200
            resp.iter_lines.return_value = [
                b'data: {"choices":[{"delta":{"role":"assistant"}}]}',
                b'data: {"choices":[{"delta":{"content":"hello"},"finish_reason":"stop"}]}',
                b'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}',
                b"data: [DONE]",
            ]
            out = self.s.engine.cloud(req, model)
            self.assertEqual(
                (out.text, out.input_tokens, out.output_tokens), ("hello", 3, 1)
            )
            self.assertGreater(out.ttft_ms, 0)

    def test_cross_day_usage_and_unassessed_denominator(self):
        req = self.s.prompts.request(self.a, self.tpl["qa"], "问题", "mock-demo", 0, 40)
        with patch.object(self.s.auth, "day", return_value="2026-12-09"):
            self.s.runner.run(self.a, req)
            self.assertGreater(self.s.auth.quota(self.a)[0], 0)
        with patch.object(self.s.auth, "day", return_value="2026-12-10"):
            self.assertEqual(self.s.auth.quota(self.a)[0], 0)
        row = self.s.analytics.compare_models(self.a, {"mock": True})[0]
        self.assertIsNone(row["compliance"])
        self.assertEqual(row["unevaluated"], 1)

    def test_csv_preview_and_two_model_batches(self):
        import csv
        import json

        source = load_dataset(RESOURCES / "datasets/sample_extraction.json")
        path = self.home / "cases.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(
                stream, ["case_id", "input", "schema", "expected_output"]
            )
            writer.writeheader()
            for case in source.cases:
                writer.writerow(
                    {
                        k: json.dumps(v, ensure_ascii=False)
                        if isinstance(v, dict)
                        else v
                        for k, v in case.items()
                    }
                )
        loaded = load_dataset(path)
        self.assertEqual(source.id, loaded.id)
        import copy

        config = copy.deepcopy(self.s.settings(self.a))
        config["models"].append(
            {"id": "mock-second", "provider": "mock", "model_name": "第二模拟器"}
        )
        self.s.save_config(self.a, config)
        requests = loaded.requests(
            self.s, self.a, self.tpl["extraction"], ["mock-demo", "mock-second"], 0, 64
        )
        self.assertEqual(len({r.batch_id for r in requests}), 2)
        for req in requests:
            self.s.runner.run(self.a, req)
        rows = self.s.analytics.compare_models(
            self.a, {"mock": True, "dataset": loaded.id}
        )
        self.assertEqual([r["calls"] for r in rows], [12, 12])
        self.assertTrue(all(r["compliance"] == 1 for r in rows))

    def test_restart_retains_state_and_account_disabling(self):
        from config_mgr import ConfigManager

        config = self.s.settings(self.a).copy()
        config["max_new_tokens"] = 96
        self.s.save_config(self.a, config)
        self.assertEqual(ConfigManager(self.home).data["max_new_tokens"], 96)
        self.s.auth.register("普通示例", "student-123")
        user = self.s.auth.login("普通示例", "student-123")
        req = self.s.prompts.request(
            user, self.tpl["summary"], "虚构摘要材料", "mock-demo", 0, 32
        )
        rec = self.s.runner.run(user, req)
        self.assertIn("Mock 摘要", rec.result.text)
        reopened = Services(self.home)
        try:
            same = reopened.auth.login("普通示例", "student-123")
            self.assertEqual(
                reopened.history.detail(same, rec.id)["task_type"], "summary"
            )
            self.assertTrue(reopened.prompts.list(same))
            admin = reopened.auth.login("演示", "sample-pass-123")
            self.assertTrue(reopened.logs.query(admin))
            reopened.auth.update_user(admin, rec.user_id, "user", 0, False)
            with self.assertRaises(AppError):
                self.s.auth.require(user)
        finally:
            reopened.logs.close()
