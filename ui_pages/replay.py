"""Failure selection and paired before/after inspection."""

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QMessageBox
from qfluentwidgets import BodyLabel

from ui_pages.common import JobPage, button, fill, memo, protect, row, table
from ui_pages.workbench import summary


class ReplayPage(JobPage):
    def __init__(self, s, session):
        super().__init__(s, session, "失败重放")
        row(
            self.layout,
            button("查询失败记录", self.refresh),
            button("删除选中历史", self.delete),
        )
        self.grid, self.rows = table(), []
        self.layout.addWidget(self.grid)
        self.input = memo(False, 55)
        self.layout.addWidget(BodyLabel("最终提示词（沿用原 schema 和标准答案）"))
        self.layout.addWidget(self.input)
        self.model = self.model_combo()
        self.parameters()
        row(
            self.layout,
            self.model,
            BodyLabel("温度"),
            self.temp,
            BodyLabel("生成上限"),
            self.limit,
        )
        self.job_controls("重放")
        self.original, self.output = memo(True, 70), memo(True, 70)
        self.output.setPlaceholderText("重放结果")
        row(self.layout, self.original, self.output)
        self.grid.itemSelectionChanged.connect(self.pick)
        self.refresh()

    @protect
    def refresh(self):
        self.rows = [
            r
            for r in self.s.history.history(self.session, global_view=True)
            if r["error_type"]
        ]
        fill(
            self.grid,
            self.rows,
            {
                "started_at": "UTC 时间",
                "model_id": "原模型",
                "case_id": "样本",
                "error_type": "主原因",
                "id": "Trace ID",
            },
        )
        self.pick()

    def pick(self):
        i = self.grid.currentRow()
        if 0 <= i < len(self.rows):
            import json

            r = self.rows[i]
            params = json.loads(r["params_json"])
            self.input.setPlainText(r["rendered_prompt"])
            self.model.setCurrentText(r["model_id"])
            self.temp.setValue(params["temperature"])
            self.limit.setValue(params["max_new_tokens"])
            incoming = r["input_tokens"] if r["input_tokens"] is not None else "N/A"
            outgoing = r["output_tokens"] if r["output_tokens"] is not None else "N/A"
            self.original.setPlainText(
                f"原始 · {r['model_id']} · {r['validation_status']}\n"
                f"{r['latency_ms']:.1f} ms · Token {incoming} / {outgoing}\n"
                f"{r['error_type']} {r['error_detail']}\n{r['output']}"
            )
        else:
            self.input.clear()
            self.original.setPlainText("暂无失败记录")

    @protect
    def start_job(self):
        req = self.s.history.prepare(
            self.session,
            self.selected()["id"],
            {
                "rendered_prompt": self.input.toPlainText(),
                "model_id": self.model.currentText(),
                "temperature": self.temp.value(),
                "max_new_tokens": self.limit.value(),
            },
        )
        self.output.clear()
        self.launch([req])
        self.grid.setEnabled(False)

    @Slot(object)
    def on_result(self, record):
        self.output.setPlainText(summary(record))

    @Slot()
    def on_finished(self):
        super().on_finished()
        self.grid.setEnabled(True)

    @protect
    def delete(self):
        trace_id = self.selected()["id"]
        if (
            QMessageBox.question(
                self, "删除历史", f"确认删除 {trace_id}？额度流水将保留。"
            )
            == QMessageBox.Yes
        ):
            self.s.history.delete(self.session, trace_id)
            self.refresh()
