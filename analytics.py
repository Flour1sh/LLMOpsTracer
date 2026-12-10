"""Filtered SQLite aggregates with explicit metric denominators."""

import math


class Analytics:
    def __init__(self, db, auth):
        self.db, self.auth = db, auth

    @staticmethod
    def where(filters):
        parts = ["provider = 'mock'" if filters.get("mock") else "provider <> 'mock'"]
        params = []
        for field, comparison, key in [
            ("substr(started_at,1,10)", ">=", "from"),
            ("substr(started_at,1,10)", "<=", "to"),
            ("model_id", "=", "model"),
            ("dataset_id", "=", "dataset"),
        ]:
            if filters.get(key):
                parts.append(f"{field}{comparison}?")
                params.append(filters[key])
        return " AND ".join(parts), params

    def compare_models(self, session, filters):
        self.auth.require(session, True)
        where, params = self.where(filters)
        rows = self.db.rows(
            f"""SELECT model_id, COUNT(*) calls,
            AVG(call_status='success') request_success, AVG(schema_valid) compliance,
            COUNT(schema_valid) evaluated, COUNT(*)-COUNT(schema_valid) unevaluated,
            AVG(content_match) accuracy, COUNT(content_match) answers,
            AVG(latency_ms) mean_ms, COUNT(latency_ms) latency_n,
            SUM(input_tokens) input_tokens, COUNT(input_tokens) input_n,
            SUM(output_tokens) output_tokens, COUNT(output_tokens) output_n
            FROM traces WHERE {where} GROUP BY model_id ORDER BY model_id""",
            params,
        )
        for row in rows:
            times = self.db.rows(
                f"SELECT latency_ms FROM traces WHERE {where} AND model_id=? "
                "AND latency_ms IS NOT NULL ORDER BY latency_ms",
                [*params, row["model_id"]],
            )
            row["p95_ms"] = (
                times[math.ceil(len(times) * 0.95) - 1]["latency_ms"] if times else None
            )
        return rows

    def parameters(self, session, filters):
        self.auth.require(session, True)
        where, params = self.where(filters)
        return self.db.rows(
            f"""SELECT model_id,dataset_id,params_json,model_snapshot,
                            COUNT(*) samples FROM traces WHERE {where}
                            GROUP BY model_id,dataset_id,params_json,model_snapshot""",
            params,
        )

    def charts(self, session, filters):
        self.auth.require(session, True)
        where, params = self.where(filters)

        def series(select, tail):
            return self.db.rows(
                f"SELECT {select} FROM traces WHERE {where} {tail}", params
            )

        return {
            "trend": series(
                "substr(started_at,1,10) label,COUNT(*) n,"
                "AVG(call_status='success' AND COALESCE(schema_valid,1)) rate",
                "GROUP BY label ORDER BY label",
            ),
            "latency": series(
                "model_id label,AVG(latency_ms) n", "GROUP BY label ORDER BY label"
            ),
            "errors": series(
                "error_type label,COUNT(*) n",
                "AND error_type IS NOT NULL GROUP BY label",
            ),
            "quota": series(
                "(SELECT username FROM users WHERE users.id=traces.user_id) label,"
                "SUM(charged_tokens) n",
                "GROUP BY user_id ORDER BY n DESC LIMIT 10",
            ),
        }
