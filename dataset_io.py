"""Parse and fingerprint a dataset before scheduling any model calls."""

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from models import uid
from validator import check_schema


@dataclass
class Dataset:
    id: str
    cases: list[dict]

    def requests(self, services, session, template_id, models, temperature, limit):
        requests = []
        template = next(
            (t for t in services.prompts.list(session) if t["id"] == template_id), None
        )
        if not template or template["task_type"] != "extraction":
            raise ValueError("请选择 JSON 抽取模板")
        for model in models:
            batch = uid()
            for case in self.cases:
                requests.append(
                    services.prompts.render(
                        template,
                        case["input"],
                        model,
                        temperature,
                        limit,
                        case["schema"],
                        case_id=case["case_id"],
                        expected_output=case.get("expected_output"),
                        batch_id=batch,
                        dataset_id=self.id,
                    )
                )
        return requests


def load_dataset(path: Path) -> Dataset:
    with path.open(encoding="utf-8-sig", newline="") as file:
        if path.suffix.lower() == ".csv":
            cases = list(csv.DictReader(file))
            for case in cases:
                for key in ("schema", "expected_output"):
                    case[key] = json.loads(case[key]) if case.get(key) else None
        else:
            cases = json.load(file)
    if not isinstance(cases, list) or not cases:
        raise ValueError("测试集应为非空 JSON 数组或带表头的 CSV")
    seen = set()
    for i, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            raise ValueError(f"第 {i} 条应为对象")
        key, text = case.get("case_id"), case.get("input")
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError(f"第 {i} 条 case_id 为空或重复")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"第 {i} 条缺少输入")
        check_schema(case.get("schema"))
        if case.get("expected_output") is not None and not isinstance(
            case["expected_output"], dict
        ):
            raise ValueError(f"第 {i} 条标准答案应为对象")
        seen.add(key)
    canonical = json.dumps(
        cases, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return Dataset(hashlib.sha256(canonical.encode()).hexdigest()[:20], cases)
