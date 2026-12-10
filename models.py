"""Shared contracts for the UI, adapters, telemetry and persistence."""

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def uid() -> str:
    return uuid4().hex


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class AppError(Exception):
    def __init__(self, code: str, message: str, *, uncertain: bool = False):
        super().__init__(message)
        self.code = code
        self.uncertain = uncertain


@dataclass(frozen=True)
class Session:
    token: str


@dataclass(frozen=True)
class RunRequest:
    model_id: str
    prompt: str
    rendered_prompt: str
    task_type: str
    temperature: float
    max_new_tokens: int
    schema: dict | None = None
    expected_output: dict | None = None
    dataset_id: str | None = None
    case_id: str | None = None
    batch_id: str | None = None
    parent_trace_id: str | None = None


@dataclass
class ModelResult:
    text: str
    model_id: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None
    ttft_ms: float | None = None
    usage_source: str = "unknown"
    cold_start: bool | None = None


@dataclass
class ValidationResult:
    raw_json_valid: bool | None = None
    extracted_json_valid: bool | None = None
    schema_valid: bool | None = None
    normalized_json: Any = None
    content_match: bool | None = None
    error_type: str | None = None
    errors: list[str] = field(default_factory=list)


@dataclass
class TraceRecord:
    id: str
    user_id: int
    provider: str
    request: RunRequest
    started_at: str
    finished_at: str
    latency_ms: float
    rss_before_mb: float
    rss_after_mb: float
    rss_peak_mb: float
    cpu_percent: float | None
    call_status: str
    result: ModelResult
    validation: ValidationResult
    error_type: str | None
    error_detail: str
    charged_tokens: int
    charge_source: str
    model_snapshot: dict = field(default_factory=dict)
