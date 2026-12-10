"""Database-backed templates with literal placeholders."""

import json
import re

from models import RunRequest, dump, utc_now
from validator import check_schema

PERSON_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": ["string", "null"]},
        "age": {"type": ["integer", "null"]},
        "job": {"type": ["string", "null"]},
    },
    "required": ["name", "age", "job"],
    "additionalProperties": False,
}
DEFAULTS = [
    ("通用问答", "qa", "请用中文回答以下问题。\n{input}", None),
    ("要点摘要", "summary", "请概括以下文字的要点。\n{input}", None),
    (
        "人物信息抽取",
        "extraction",
        "按此 JSON Schema 抽取信息，仅返回 JSON。缺失值用 null。\n{schema}\n原文：{input}",
        PERSON_SCHEMA,
    ),
]


class PromptHub:
    def __init__(self, db, auth):
        self.db, self.auth = db, auth
        # Seed once, so intentionally deleted templates stay deleted after restart.
        with db.connect(True) as conn:
            if not conn.execute(
                "SELECT 1 FROM system_logs WHERE module='templates.init'"
            ).fetchone():
                for name, task, body, schema in DEFAULTS:
                    conn.execute(
                        "INSERT OR IGNORE INTO prompt_templates(name,task_type,template_text,schema_json,updated_at) "
                        "VALUES(?,?,?,?,?)",
                        (name, task, body, dump(schema), utc_now()),
                    )
                conn.execute(
                    "INSERT INTO system_logs(timestamp,level,module,message) VALUES(?,'INFO','templates.init','已初始化模板')",
                    (utc_now(),),
                )

    def list(self, session):
        self.auth.require(session)
        return self.db.rows("SELECT * FROM prompt_templates ORDER BY id")

    def save(self, session, template_id, name, task, body, schema):
        self.auth.require(session, True)
        if (
            not name.strip()
            or task not in ("qa", "summary", "extraction")
            or "{input}" not in body
        ):
            raise ValueError("模板需有名称、有效任务类型及 {input} 占位符")
        if task == "extraction":
            check_schema(schema)
        elif schema is not None:
            raise ValueError("问答与摘要无需 schema")
        args = (name.strip(), task, body, dump(schema), utc_now())
        with self.db.connect(True) as conn:
            if template_id is None:
                conn.execute(
                    "INSERT INTO prompt_templates(name,task_type,template_text,schema_json,updated_at) VALUES(?,?,?,?,?)",
                    args,
                )
            else:
                conn.execute(
                    "UPDATE prompt_templates SET name=?,task_type=?,template_text=?,schema_json=?,updated_at=? WHERE id=?",
                    (*args, template_id),
                )

    def delete(self, session, template_id):
        self.auth.require(session, True)
        with self.db.connect(True) as conn:
            conn.execute("DELETE FROM prompt_templates WHERE id=?", (template_id,))

    def request(
        self,
        session,
        template_id,
        text,
        model,
        temperature,
        limit,
        schema=None,
        **context,
    ):
        templates = self.list(session)
        template = next((t for t in templates if t["id"] == template_id), None)
        if template is None:
            raise ValueError("请选择已有模板")
        return self.render(template, text, model, temperature, limit, schema, **context)

    @staticmethod
    def render(template, text, model, temperature, limit, schema=None, **context):
        if schema is None:
            schema = json.loads(template["schema_json"])
        values = {"input": text, "schema": dump(schema)}
        rendered = re.sub(
            r"\{(input|schema)\}", lambda m: values[m[1]], template["template_text"]
        )
        return RunRequest(
            model,
            text,
            rendered,
            template["task_type"],
            temperature,
            limit,
            schema,
            **context,
        )
