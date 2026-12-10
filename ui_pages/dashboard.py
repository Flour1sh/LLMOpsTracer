"""Administrator model comparison, charts and filtered CSV export."""

from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import CaptionLabel, CheckBox

from charts_widget import ChartsWidget
from ui_pages.common import Page, button, field, fill, protect, row, table


class Dashboard(Page):
    def __init__(self, s, session):
        super().__init__(s, session, "管理员仪表盘")
        self.start = field("起始 UTC 日期")
        self.end = field("结束 UTC 日期")
        self.model = field("模型 ID")
        self.dataset = field("测试集 ID")
        self.mock = CheckBox("仅看 Mock")
        row(
            self.layout,
            self.start,
            self.end,
            self.model,
            self.dataset,
            self.mock,
            button("查询", self.refresh),
        )
        self.totals = CaptionLabel()
        self.layout.addWidget(self.totals)
        self.graph = ChartsWidget()
        self.layout.addWidget(self.graph, 3)
        self.grid = table()
        self.layout.addWidget(self.grid, 1)
        row(
            self.layout,
            button("导出所选 Trace CSV", self.export),
            button("导出诊断 Markdown", self.report),
        )
        self.refresh()

    def filters(self):
        return {
            "from": self.start.text(),
            "to": self.end.text(),
            "model": self.model.text(),
            "dataset": self.dataset.text(),
            "mock": self.mock.isChecked(),
        }

    @protect
    def refresh(self):
        filters = self.filters()
        rows = self.s.analytics.compare_models(self.session, filters)
        for rec in rows:
            for k in ("accuracy", "request_success", "compliance"):
                if rec[k] is not None:
                    rec[k] = f"{100 * rec[k]:.1f}%"
        self.totals.setText(
            f"模型 {len(rows)}    请求 {sum(r['calls'] for r in rows)}    "
            f"已校验 {sum(r['evaluated'] for r in rows)}    "
            f"未校验 {sum(r['unevaluated'] for r in rows)}"
        )
        fill(
            self.grid,
            rows,
            {
                "model_id": "模型",
                "calls": "请求数",
                "request_success": "请求成功率",
                "compliance": "结构合规率",
                "evaluated": "已校验",
                "unevaluated": "未校验",
                "mean_ms": "均值 ms",
                "p95_ms": "P95 ms",
                "input_tokens": "输入 Token",
                "input_n": "输入有效数",
                "output_tokens": "输出 Token",
                "output_n": "输出有效数",
                "accuracy": "答案匹配率",
                "answers": "答案有效数",
            },
        )
        self.graph.update_charts(self.s.analytics.charts(self.session, filters))

    @protect
    def export(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "导出 Trace", "traces.csv", "CSV (*.csv)"
        )
        if name:
            self.s.export_traces(self.session, name, self.filters())
            self.totals.setText("已导出 " + name)

    @protect
    def report(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "导出诊断", "report.md", "Markdown (*.md)"
        )
        if name:
            self.s.logs.export_report(
                self.session, name, self.s.analytics, self.filters()
            )
            self.totals.setText("已导出 " + name)
