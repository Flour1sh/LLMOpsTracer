"""Strict JSON parsing and deterministic Draft 2020-12 validation."""

import json
import re

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from models import ValidationResult

CODES = {
    "required": "MISSING_FIELD",
    "type": "TYPE_MISMATCH",
    "additionalProperties": "EXTRA_FIELD",
}
PRIORITY = ["MISSING_FIELD", "TYPE_MISMATCH", "EXTRA_FIELD", "SCHEMA_VIOLATION"]


def reject_constant(value):
    raise ValueError(f"非法 JSON 数字 {value}")


def check_schema(schema):
    """Use self-contained schemas; disallow reference resolution in imported datasets."""

    def visit(node):
        if isinstance(node, dict):
            if {"$ref", "$dynamicRef", "$recursiveRef"} & node.keys():
                raise ValueError("请使用内联 schema，暂不支持引用")
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    if not isinstance(schema, dict):
        raise ValueError("schema 应为 JSON 对象")
    visit(schema)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"schema 定义无效：{exc.message}") from exc


class Validator:
    @staticmethod
    def validate(text, schema, expected_output=None):
        if schema is None:
            return ValidationResult()
        check_schema(schema)
        result = ValidationResult(raw_json_valid=True, extracted_json_valid=True)
        try:
            obj = json.loads(text, parse_constant=reject_constant)
        except ValueError:
            result.raw_json_valid = False
            fenced = re.fullmatch(
                r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.S | re.I
            )
            body = fenced[1] if fenced else text
            start = body.find("{")
            try:
                if fenced:
                    obj = json.loads(body, parse_constant=reject_constant)
                else:
                    if start < 0 or any(c in body[:start] for c in "[]}`"):
                        raise ValueError("未找到独立 JSON 对象")
                    obj, end = json.JSONDecoder(
                        parse_constant=reject_constant
                    ).raw_decode(body[start:])
                    if any(c in body[start + end :] for c in "{}[]`"):
                        raise ValueError("多个对象或结构不完整")
            except ValueError as exc:
                result.extracted_json_valid = result.schema_valid = False
                result.error_type = (
                    "INVALID_JSON"
                    if fenced or re.search(r"[\[\]{}]", text)
                    else "NO_JSON"
                )
                result.errors = [str(exc)]
                return result
        result.normalized_json = obj
        problems = list(Draft202012Validator(schema).iter_errors(obj))
        result.schema_valid = not problems
        if problems:
            codes = {CODES.get(e.validator, "SCHEMA_VIOLATION") for e in problems}
            result.error_type = next(code for code in PRIORITY if code in codes)
            result.errors = [f"{e.json_path}：{e.message}" for e in problems]
        if expected_output is not None:
            # JSON comparison keeps true and 1 distinct, including nested values.
            result.content_match = json.dumps(obj, sort_keys=True) == json.dumps(
                expected_output, sort_keys=True
            )
        return result
