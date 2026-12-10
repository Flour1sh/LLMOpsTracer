"""One measured model invocation per trace and one atomic quota settlement."""

from contextlib import contextmanager
from functools import wraps
from threading import BoundedSemaphore, Event, Lock, Thread
from time import perf_counter

import psutil

from models import AppError, ModelResult, TraceRecord, ValidationResult, uid, utc_now
from validator import Validator, check_schema


def trace_llm(function):
    @wraps(function)
    def wrapper(engine, request, metrics):
        process = psutil.Process()

        def rss():
            return process.memory_info().rss / 1048576

        before = rss()
        peak = [before]
        stop = Event()

        def sample():
            while not stop.wait(0.05):
                peak[0] = max(peak[0], rss())

        sampler = Thread(target=sample, daemon=True)
        sampler.start()
        process.cpu_percent(None)
        metrics.update(started_at=utc_now(), rss_before_mb=before)
        start = perf_counter()
        try:
            return function(engine, request, metrics)
        except Exception:
            raise
        finally:
            elapsed = (perf_counter() - start) * 1000
            metrics.update(
                latency_ms=elapsed,
                finished_at=utc_now(),
                rss_after_mb=rss(),
                cpu_percent=process.cpu_percent(None),
            )
            stop.set()
            sampler.join()
            metrics["rss_peak_mb"] = max(peak[0], metrics["rss_after_mb"])

    return wrapper


@trace_llm
def measured_invoke(engine, request, metrics):
    return engine.invoke(request)


class TaskRunner:
    def __init__(self, db, auth, engine, logs):
        self.db, self.auth, self.engine, self.logs = db, auth, engine, logs
        self.cloud = BoundedSemaphore(engine.config.data["cloud_concurrency"])
        self.local = BoundedSemaphore(1)
        self.state = Lock()
        self.active = 0
        self.paused = False

    @contextmanager
    def maintenance(self):
        with self.state:
            if self.active or self.paused:
                raise ValueError("有任务运行，请先取消并等待当前请求结束")
            self.paused = True
        try:
            yield
        finally:
            with self.state:
                self.paused = False

    def run(self, session, request):
        with self.state:
            if self.paused:
                raise ValueError("系统维护中，请稍后运行")
            self.active += 1
        try:
            return self._run(session, request)
        finally:
            with self.state:
                self.active -= 1

    def _run(self, session, r):
        self.auth.require(session, admin=r.parent_trace_id is not None)
        if (
            not r.prompt.strip()
            or not r.rendered_prompt.strip()
            or len(r.rendered_prompt) > 100_000
            or r.task_type not in ("qa", "summary", "extraction")
            or not 0 <= r.temperature <= 2
            or type(r.max_new_tokens) is not int
            or not 1 <= r.max_new_tokens <= 2048
        ):
            raise ValueError("请输入有效文字，并检查任务类型和生成参数")
        if r.task_type == "extraction":
            check_schema(r.schema)
        elif r.schema is not None:
            raise ValueError("仅抽取任务支持 schema")
        m = self.engine.preflight(r)
        with self.local if m["provider"] == "local" else self.cloud:
            user = self.auth.require(session, admin=r.parent_trace_id is not None)
            trace_id = uid()
            # Upper estimate based on UTF-8 bytes plus chat wrapping overhead.
            estimate = len(r.rendered_prompt.encode("utf-8")) + 32
            reserved = estimate + r.max_new_tokens
            with self.db.connect(True) as db:
                day = self.auth.day()
                quota = db.execute(
                    "SELECT daily_quota FROM users WHERE id=? AND enabled=1",
                    (user["id"],),
                ).fetchone()
                used = db.execute(
                    "SELECT COALESCE(SUM(amount),0) FROM quota_reservations "
                    "WHERE user_id=? AND day=?",
                    (user["id"], day),
                ).fetchone()[0]
                if quota is None or used + reserved > quota[0]:
                    raise AppError("QUOTA_EXCEEDED", "今日剩余额度不足，未调用模型")
                if (
                    r.parent_trace_id
                    and not db.execute(
                        "SELECT 1 FROM traces WHERE id=?", (r.parent_trace_id,)
                    ).fetchone()
                ):
                    raise ValueError("原记录不存在")
                db.execute(
                    "INSERT INTO quota_reservations VALUES(?,?,?,?,'pending')",
                    (trace_id, user["id"], day, reserved),
                )
            metrics = {}
            validation = ValidationResult()
            code, detail, status = None, "", "success"
            result = ModelResult("", r.model_id)
            try:
                result = measured_invoke(self.engine, r, metrics)
            except Exception as exc:
                status = "failed"
                error = (
                    exc
                    if isinstance(exc, AppError)
                    else AppError("INFERENCE_ERROR", "模型推理失败，请查看异常日志")
                )
                code, detail = error.code, str(error)
                charged, source = (
                    (reserved, "uncertain") if error.uncertain else (0, "released")
                )
                self.logs.event("ERROR", "invoke", f"{code} {detail}", trace_id, exc)
            else:
                if result.input_tokens is None or result.output_tokens is None:
                    charged = (
                        result.input_tokens
                        if result.input_tokens is not None
                        else estimate
                    )
                    charged += (
                        result.output_tokens
                        if result.output_tokens is not None
                        else min(r.max_new_tokens, len(result.text.encode("utf-8")))
                    )
                    source = "estimated"
                else:
                    charged = result.input_tokens + result.output_tokens
                    source = result.usage_source
                try:
                    validation = Validator.validate(
                        result.text, r.schema, r.expected_output
                    )
                except Exception as exc:
                    validation = ValidationResult(
                        schema_valid=False,
                        error_type="SCHEMA_VIOLATION",
                        errors=["校验器异常，详情见日志"],
                    )
                    self.logs.event("ERROR", "validator", "校验器异常", trace_id, exc)
                code, detail = validation.error_type, "\n".join(validation.errors)
            record = TraceRecord(
                trace_id,
                user["id"],
                m["provider"],
                r,
                **metrics,
                call_status=status,
                result=result,
                validation=validation,
                error_type=code,
                error_detail=detail,
                charged_tokens=charged,
                charge_source=source,
                model_snapshot={k: v for k, v in m.items() if k != "key_env"},
            )
            self.db.insert_trace(record)
            self.logs.event(
                "WARNING" if code else "INFO", "task", code or "请求完成", trace_id
            )
            return record
