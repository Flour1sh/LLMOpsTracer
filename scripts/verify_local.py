"""Run CPU inference on synthetic data and print measured telemetry as JSON."""

import argparse
import json
import secrets
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_mgr import RESOURCES
from dataset_io import load_dataset
from services import Services


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--summary-only", action="store_true", help="单独验证本地摘要")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        services = Services(Path(temp))
        try:
            model = next(
                m for m in services.config.data["models"] if m["provider"] == "local"
            )
            model["path"] = str(args.model_dir.resolve())
            password = secrets.token_urlsafe(20)
            services.auth.initialize_admin("验收", password)
            session = services.auth.login("验收", password)
            templates = {
                r["task_type"]: r["id"] for r in services.prompts.list(session)
            }
            dataset = load_dataset(RESOURCES / "datasets/sample_extraction.json")
            items = [
                services.prompts.request(
                    session, templates["qa"], "请用一句话介绍月球。", model["id"], 0, 48
                )
            ]
            items += dataset.requests(
                services, session, templates["extraction"], [model["id"]], 0, 80
            )
            if args.summary_only:
                items = [
                    services.prompts.request(
                        session,
                        templates["summary"],
                        "虚构课程小组周一整理测试集，周三完成模型对比，周五演示失败重放。",
                        model["id"],
                        0,
                        80,
                    )
                ]
            records = []
            for req in items:
                trace = services.runner.run(session, req)
                records.append(asdict(trace))
                args.output.write_text(
                    json.dumps(records, ensure_ascii=False, indent=2), "utf-8"
                )
                print(
                    req.case_id or req.task_type,
                    trace.call_status,
                    trace.error_type,
                    round(trace.latency_ms),
                    flush=True,
                )
                if trace.call_status == "failed":
                    raise RuntimeError(services.logs.query(session)[1]["message"])
        finally:
            services.logs.close()


if __name__ == "__main__":
    main()
