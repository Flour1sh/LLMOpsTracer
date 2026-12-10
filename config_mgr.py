"""Project resources and user-writable, validated configuration."""

import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from models import AppError, uid

RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def default_home() -> Path:
    return Path(
        os.getenv("LLMOPS_HOME")
        or Path(os.getenv("LOCALAPPDATA", Path.home())) / "LingShuTracer"
    )


def check_config(data: dict) -> dict:
    try:
        if not isinstance(data, dict) or set(data) != {
            "models",
            "timezone",
            "daily_quota",
            "temperature",
            "max_new_tokens",
            "cloud_concurrency",
            "log_dir",
        }:
            raise ValueError("配置字段缺失或包含未知字段")
        ZoneInfo(data["timezone"])
        for key, low, high in [
            ("daily_quota", 1, 10**9),
            ("max_new_tokens", 1, 2048),
            ("cloud_concurrency", 1, 8),
        ]:
            assert_int(data[key], low, high)
        if not 0 <= data["temperature"] <= 2:
            raise ValueError("temperature 必须在 0–2 内")
        if not isinstance(data["log_dir"], str) or not data["log_dir"].strip():
            raise ValueError("日志目录为空")
        seen = set()
        for model in data["models"]:
            name = model["id"]
            if not name or name in seen or not model["model_name"]:
                raise ValueError("模型 ID 重复或名称为空")
            seen.add(name)
            kind = model["provider"]
            for flag in ("stream", "stream_usage"):
                if flag in model and not isinstance(model[flag], bool):
                    raise ValueError(f"{flag} 需填写 true 或 false")
            if kind == "cloud":
                url = urlsplit(model["endpoint"])
                if (
                    url.scheme != "https"
                    or not url.hostname
                    or url.username
                    or url.password
                    or url.query
                ):
                    raise ValueError("云端地址须为无凭据的 HTTPS 地址")
                if not re.fullmatch(r"[A-Z][A-Z0-9_]*", model["key_env"]):
                    raise ValueError("请填写密钥环境变量名")
                assert_int(model["timeout"], 1, 300)
            elif kind == "local":
                if not model["path"]:
                    raise ValueError("本地模型路径为空")
            elif kind != "mock":
                raise ValueError("未知 provider")
            allowed = {
                "id",
                "provider",
                "model_name",
                "path",
                "endpoint",
                "key_env",
                "timeout",
                "stream",
                "stream_usage",
            }
            if set(model) - allowed:
                raise ValueError("存在未知模型配置项，仅允许填写密钥环境变量名")
        if not seen:
            raise ValueError("至少配置一个模型")
    except (KeyError, ValueError, TypeError, ZoneInfoNotFoundError) as exc:
        raise AppError("CONFIG_ERROR", f"配置无效：{exc}") from exc
    return data


def assert_int(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"整数应在 {low}–{high} 内")


def missing_model(path: Path) -> list[str]:
    missing = [
        f for f in ("config.json", "tokenizer_config.json") if not (path / f).is_file()
    ]
    if not (path / "tokenizer.json").is_file() and not all(
        (path / f).is_file() for f in ("vocab.json", "merges.txt")
    ):
        missing.append("tokenizer.json")
    if not any(path.glob("*.safetensors")):
        missing.append("*.safetensors")
    return missing


class ConfigManager:
    def __init__(self, home: Path):
        self.home = home.resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.file = self.home / "config.json"
        default = json.loads((RESOURCES / "config.example.json").read_text("utf-8"))
        self.warning = ""
        if self.file.exists():
            try:
                self.data = check_config(json.loads(self.file.read_text("utf-8-sig")))
            except (ValueError, OSError, AppError) as exc:
                self.warning = f"配置读取失败，已暂用示例配置；请在设置页修复。{exc}"
                self.data = check_config(default)
        else:
            self.save(default)

    def save(self, data: dict):
        checked = check_config(data)
        temp = self.file.with_suffix(f".{uid()}.tmp")
        try:
            temp.write_text(json.dumps(checked, ensure_ascii=False, indent=2), "utf-8")
            temp.replace(self.file)
        finally:
            temp.unlink(missing_ok=True)
        self.data = checked
        self.warning = ""

    def model(self, model_id: str) -> dict:
        for model in self.data["models"]:
            if model["id"] == model_id:
                return model.copy()
        raise AppError("CONFIG_ERROR", "未配置所选模型")

    def model_path(self, model):
        configured = self.home / model["path"]
        external = Path(sys.executable).parent / model["path"]
        if (
            getattr(sys, "frozen", False)
            and not configured.exists()
            and external.exists()
        ):
            return external
        return configured

    def inspect(self) -> list[str]:
        lines = [f"数据目录：{self.home}", f"SQLite {sqlite3.sqlite_version}"]
        import tempfile

        try:
            with tempfile.TemporaryFile(dir=self.home):
                pass
            lines.append("数据目录可写")
            path = self.home / "tracer.sqlite3"
            if path.exists():
                from contextlib import closing

                with closing(
                    sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
                ) as conn:
                    lines.append(
                        "SQLite 快速检查："
                        + conn.execute("PRAGMA quick_check").fetchone()[0]
                    )
        except (OSError, sqlite3.Error) as exc:
            lines.append(f"数据目录或 SQLite 检查失败：{exc}")
        if self.warning:
            lines.append(self.warning)
        for m in self.data["models"]:
            state = "Mock 离线演示"
            if m["provider"] == "local":
                missing = missing_model(self.model_path(m))
                state = "缺少 " + ", ".join(missing) if missing else "模型文件已找到"
            if m["provider"] == "cloud":
                state = (
                    "环境变量已配置 ••••"
                    if os.getenv(m["key_env"])
                    else f"缺少 {m['key_env']}"
                )
            lines.append(f"{m['id']}  ·  {state}")
        return lines
