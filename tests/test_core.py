import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from models import AppError, RunRequest
from prompt_hub import PERSON_SCHEMA
from services import Services
from validator import Validator


class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.s = Services(Path(cls.temp.name))
        cls.s.auth.initialize_admin("主管", "admin-demo-123")
        cls.s.auth.register("同学", "user-demo-123")
        cls.a = cls.s.auth.login("主管", "admin-demo-123")
        cls.u = cls.s.auth.login("同学", "user-demo-123")
        cls.r = RunRequest(
            "mock-demo",
            "小林21岁，是程序员。",
            "小林21岁，是程序员。",
            "extraction",
            0,
            32,
            PERSON_SCHEMA,
        )

    @classmethod
    def tearDownClass(cls):
        cls.s.logs.close()
        cls.temp.cleanup()

    def test_call_and_validation_failure_charged_once(self):
        for text, status, error in [
            ("小林", "success", None),
            ("[缺字段]", "success", "MISSING_FIELD"),
            ("[超时]", "failed", "TIMEOUT"),
        ]:
            before = len(self.s.history.history(self.u))
            rec = self.s.runner.run(self.u, replace(self.r, rendered_prompt=text))
            self.assertEqual(len(self.s.history.history(self.u)), before + 1)
            self.assertEqual((rec.call_status, rec.error_type), (status, error))
            self.assertGreater(rec.latency_ms, 0)
            self.assertIsNone(rec.result.input_tokens)
            self.assertEqual(rec.charged_tokens > 0, status == "success")

    def test_cross_user_and_replay(self):
        parent = self.s.runner.run(self.u, replace(self.r, rendered_prompt="[缺字段]"))
        child = self.s.history.replay(
            self.a, parent.id, {"rendered_prompt": "按规则抽取"}
        )
        self.assertEqual(child.request.parent_trace_id, parent.id)
        self.assertNotEqual(child.user_id, parent.user_id)
        self.assertTrue(child.validation.schema_valid)
        with self.assertRaises(AppError):
            self.s.history.detail(self.u, child.id)
        with self.assertRaises(AppError):
            self.s.history.replay(self.u, parent.id, {})
        with self.assertRaises(ValueError):
            self.s.history.delete(self.a, parent.id)
        self.assertEqual(self.s.history.detail(self.a, parent.id)["schema_valid"], 0)

    def test_single_reservation_under_contention(self):
        self.s.auth.register("限额", "quota-demo-123")
        session = self.s.auth.login("限额", "quota-demo-123")
        user = self.s.auth.require(session)
        amount = len(self.r.rendered_prompt.encode()) + 32 + self.r.max_new_tokens
        self.s.auth.update_user(self.a, user["id"], "user", amount, True)

        def run(_):
            try:
                return self.s.runner.run(session, self.r).call_status
            except AppError as exc:
                return exc.code

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(
                pool.map(run, range(2)), ["success", "QUOTA_EXCEEDED"]
            )
        self.assertEqual(len(self.s.history.history(session)), 1)

    def test_date_boundary_and_password(self):
        auth = self.s.auth
        self.assertEqual(
            auth.day(datetime(2026, 1, 1, 16, tzinfo=timezone.utc)), "2026-01-02"
        )
        auth.register("改密", "old-pass-123")
        account = auth.login("改密", "old-pass-123")
        auth.change_password(account, "old-pass-123", "new-pass-123")
        with self.assertRaises(AppError):
            auth.require(account)
        self.assertEqual(
            auth.require(auth.login("改密", "new-pass-123"))["role"], "user"
        )

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "dummy"})
    @patch("llm_engine.requests.post")
    def test_cloud_responses(self, post):
        req = replace(self.r, model_id="deepseek")
        response = post.return_value.__enter__.return_value
        for status, code in [
            (401, "AUTH_ERROR"),
            (403, "AUTH_ERROR"),
            (429, "RATE_LIMIT"),
            (500, "HTTP_ERROR"),
        ]:
            response.status_code = status
            with self.assertRaises(AppError) as caught:
                self.s.engine.invoke(req)
            self.assertEqual(caught.exception.code, code)
        response.status_code = 200
        response.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        self.assertIsNone(self.s.engine.invoke(req).input_tokens)
        response.json.return_value = {"choices": []}
        with self.assertRaises(AppError) as caught:
            self.s.engine.invoke(req)
        self.assertEqual(caught.exception.code, "INVALID_RESPONSE")
        post.side_effect = requests.Timeout()
        rec = self.s.runner.run(self.u, req)
        self.assertEqual((rec.error_type, rec.charge_source), ("TIMEOUT", "uncertain"))
        self.assertGreater(rec.charged_tokens, 0)

    def test_schema_cases(self):
        valid = '{"name":"林","age":21,"job":null}'
        cases = [
            (valid, None),
            ("```json\n" + valid + "\n```", None),
            ("答：" + valid, None),
            ("没有数据", "NO_JSON"),
            ("{", "INVALID_JSON"),
            ("{}", "MISSING_FIELD"),
            (valid.replace("21", "true"), "TYPE_MISMATCH"),
            (valid.replace("21", '21,"extra":1'), "EXTRA_FIELD"),
            (valid + valid, "INVALID_JSON"),
        ]
        for text, code in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    Validator.validate(text, PERSON_SCHEMA).error_type, code
                )
        self.assertFalse(
            Validator.validate(valid, PERSON_SCHEMA, {"name": "张"}).content_match
        )
        self.assertIsNone(Validator.validate("hello", None).schema_valid)
