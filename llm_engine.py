"""Model adapters share one invocation contract."""

import json
import os
import re
from threading import Lock
from time import perf_counter

import requests

from config_mgr import missing_model
from models import AppError, ModelResult, RunRequest, dump


def mock_result(request: RunRequest) -> ModelResult:
    """Deterministic synthetic output, independent of reference answers."""
    prompt = request.rendered_prompt
    if "[超时]" in prompt:
        raise AppError("TIMEOUT", "Mock 模拟超时")
    if request.task_type == "extraction":
        name = re.search(r"(小[\u4e00-\u9fff])", request.prompt)
        age = re.search(r"(\d+)\s*岁", request.prompt)
        job = re.search(r"(?:职业[是为：:]|是)([^。；，,！\n]+)", request.prompt)
        data = {
            "name": name[1] if name else None,
            "age": int(age[1]) if age else None,
            "job": job[1] if job else None,
        }
        if "[缺字段]" in prompt:
            data.pop("age")
        if "[类型错]" in prompt:
            data["age"] = "未知"
        text = dump(data)
    elif request.task_type == "summary":
        text = "【Mock 摘要】" + request.prompt[:60]
    else:
        text = "【Mock 问答】已收到：" + request.prompt[:120]
    return ModelResult(
        text, request.model_id, finish_reason="mock", usage_source="unknown"
    )


class FirstToken:
    """Transformers streamer receives the prompt first and generated IDs afterwards."""

    def __init__(self, start):
        self.start = start
        self.prompt_seen = False
        self.ms = None

    def put(self, value):
        if self.prompt_seen and self.ms is None and value.numel():
            self.ms = (perf_counter() - self.start) * 1000
        self.prompt_seen = True

    def end(self):
        pass


class LLMEngine:
    def __init__(self, config):
        self.config = config
        self.local_lock = Lock()
        self.loaded = None

    def preflight(self, request):
        m = self.config.model(request.model_id)
        if m["provider"] == "local":
            path = self.config.model_path(m)
            missing = missing_model(path)
            if missing:
                raise AppError(
                    "MODEL_MISSING", f"模型目录 {path} 缺少 {', '.join(missing)}"
                )
        if m["provider"] == "cloud" and not os.getenv(m["key_env"]):
            raise AppError("AUTH_ERROR", f"缺少密钥环境变量 {m['key_env']}")
        return m

    def invoke(self, request: RunRequest) -> ModelResult:
        m = self.preflight(request)
        if m["provider"] == "mock":
            return mock_result(request)
        if m["provider"] == "cloud":
            return self.cloud(request, m)
        with self.local_lock:
            return self.local(request, m)

    def local(self, r, m):
        start = perf_counter()
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        path = self.config.model_path(m).resolve()
        cold = self.loaded is None or self.loaded[0] != path
        if cold:
            torch.set_num_threads(min(4, torch.get_num_threads()))
            self.loaded = None
            tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
            model = (
                AutoModelForCausalLM.from_pretrained(
                    path, local_files_only=True, dtype=torch.float32
                )
                .to("cpu")
                .eval()
            )
            self.loaded = path, tokenizer, model
        _, tokenizer, model = self.loaded
        chat = [{"role": "user", "content": r.rendered_prompt}]
        prompt = tokenizer.apply_chat_template(
            chat, tokenize=False, add_generation_prompt=True
        )
        inputs = tokenizer(prompt, return_tensors="pt", add_special_tokens=False)
        n = inputs.input_ids.shape[-1]
        if n > 8192 or n + r.max_new_tokens > model.config.max_position_embeddings:
            raise AppError("INPUT_LIMIT", "本地输入超出上下文限制")
        clock = FirstToken(start)
        generation = {
            "max_new_tokens": r.max_new_tokens,
            "do_sample": r.temperature > 0,
            "streamer": clock,
        }
        if r.temperature > 0:
            generation["temperature"] = r.temperature
        with torch.inference_mode():
            tokens = model.generate(**inputs, **generation)[0, n:]
        text = tokenizer.decode(tokens, skip_special_tokens=True)
        return ModelResult(
            text,
            r.model_id,
            n,
            len(tokens),
            "length" if len(tokens) == r.max_new_tokens else "stop",
            clock.ms,
            "tokenizer",
            cold,
        )

    @staticmethod
    def cloud(r, m):
        start = perf_counter()
        stream = m.get("stream", False)
        payload = {
            "model": m["model_name"],
            "messages": [{"role": "user", "content": r.rendered_prompt}],
            "temperature": r.temperature,
            "max_tokens": r.max_new_tokens,
            "stream": stream,
        }
        if stream and m.get("stream_usage"):
            payload["stream_options"] = {"include_usage": True}
        headers = {"Authorization": "Bearer " + os.environ[m["key_env"]]}
        try:
            with requests.post(
                m["endpoint"],
                json=payload,
                headers=headers,
                timeout=m["timeout"],
                stream=stream,
                allow_redirects=False,
            ) as response:
                status = response.status_code
                if not 200 <= status < 300:
                    code = {
                        401: "AUTH_ERROR",
                        403: "AUTH_ERROR",
                        429: "RATE_LIMIT",
                    }.get(status, "HTTP_ERROR")
                    raise AppError(
                        code, f"云端返回 HTTP {status}", uncertain=status >= 500
                    )
                first = None
                if stream:
                    parts, usage, reason = [], {}, None
                    ended = False
                    for line in response.iter_lines(decode_unicode=False):
                        if not line.startswith(b"data:"):
                            continue
                        data = line[5:].strip()
                        if data == b"[DONE]":
                            ended = True
                            break
                        event = json.loads(data)
                        if "error" in event:
                            raise ValueError("stream error")
                        usage = event.get("usage") or usage
                        for choice in event["choices"][:1]:
                            chunk = choice["delta"].get("content")
                            reason = choice.get("finish_reason") or reason
                            if chunk:
                                if first is None:
                                    first = (perf_counter() - start) * 1000
                                parts.append(chunk)
                    if not parts or not (ended or reason):
                        raise ValueError("incomplete stream")
                    text = "".join(parts)
                else:
                    data = response.json()
                    choice = data["choices"][0]
                    text = choice["message"]["content"]
                    if not isinstance(text, str):
                        raise ValueError("content")
                    usage, reason = data.get("usage") or {}, choice.get("finish_reason")
                counts = [usage.get(k) for k in ("prompt_tokens", "completion_tokens")]
                if any(n is not None and (type(n) is not int or n < 0) for n in counts):
                    raise ValueError("usage")
                return ModelResult(
                    text,
                    r.model_id,
                    *counts,
                    reason,
                    first,
                    "provider" if any(n is not None for n in counts) else "unknown",
                )
        except requests.exceptions.JSONDecodeError as exc:
            raise AppError(
                "INVALID_RESPONSE", "云端响应不是 JSON", uncertain=True
            ) from exc
        except requests.ConnectTimeout as exc:
            raise AppError("TIMEOUT", "连接云端超时，请求未送达") from exc
        except requests.Timeout as exc:
            raise AppError(
                "TIMEOUT", "云端请求超时，服务端用量未知", uncertain=True
            ) from exc
        except requests.RequestException as exc:
            raise AppError(
                "NETWORK_ERROR", "网络连接失败或中断", uncertain=True
            ) from exc
        except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            raise AppError(
                "INVALID_RESPONSE", "云端响应缺失必要字段或格式错误", uncertain=True
            ) from exc
