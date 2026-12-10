import json
import tempfile
import unittest
from pathlib import Path

from config_mgr import ConfigManager
from db_manager import DBManager
from llm_engine import LLMEngine
from models import RunRequest


class FoundationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.cfg = ConfigManager(self.home)

    def test_schema_reopens(self):
        path = self.home / "test.sqlite3"
        DBManager(path)
        names = {
            r["name"] for r in DBManager(path).rows("SELECT name FROM sqlite_master")
        }
        self.assertTrue({"users", "traces", "prompt_templates", "system_logs"} <= names)

    def test_corrupt_configuration_preserved(self):
        self.cfg.file.write_text("{", "utf-8")
        reopened = ConfigManager(self.home)
        self.assertTrue(reopened.warning)
        self.assertEqual(reopened.file.read_text(), "{")

    def test_mock_contract(self):
        req = RunRequest(
            "mock-demo", "小林21岁，是程序员。", "示例", "extraction", 0, 32
        )
        result = LLMEngine(self.cfg).invoke(req)
        self.assertEqual(json.loads(result.text)["age"], 21)
        self.assertIsNone(result.input_tokens)
