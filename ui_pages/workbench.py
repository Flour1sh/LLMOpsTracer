"""Single request and personal history pages."""

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QMessageBox
from qfluentwidgets import BodyLabel, CaptionLabel

from ui_pages.common import (
    JobPage,
    Page,
    button,
    choices,
    field,
    fill,
    memo,
    protect,
    row,
    table,
    view_json,
)


def summary(record):
    out = record.result

    def number(value, unit=""):
        return "N/A" if value is None else f"{value:.1f}{unit}"

    speed = None
    if (
        out.usage_source == "tokenizer"
        and out.ttft_ms is not None
        and out.output_tokens
        and out.output_tokens > 1
        and record.latency_ms > out.ttft_ms
    ):
        speed = (out.output_tokens - 1) * 1000 / (record.latency_ms - out.ttft_ms)
    return (
        f"{record.provider} / {out.model_id}    请求 {record.call_status}    "
        f"结构 { {True: '通过', False: '失败', None: '未评估'}[record.validation.schema_valid] }\n"
        f"耗时 {number(record.latency_ms, ' ms')}    TTFT {number(out.ttft_ms, ' ms')}    "
        f"Token 入/出 {out.input_tokens if out.input_tokens is not None else 'N/A'} / "
        f"{out.output_tokens if out.output_tokens is not None else 'N/A'} ({out.usage_source})\n"
        f"本地生成速度 {number(speed, ' Token/s')}    "
        f"额度 {record.charged_tokens} ({record.charge_source})    "
        f"进程采样峰值 {record.rss_peak_mb:.1f} MiB\n"
        f"{record.error_type or ''} {record.error_detail}\n{out.text}"
    )


class Workbench(JobPage):
    def __init__(self, s, session):
        super().__init__(s, session, "工作台")
        self.model = self.model_combo()
        self.template = choices([])
        self.parameters()
        row(
            self.layout,
            BodyLabel("模型"),
            self.model,
            BodyLabel("任务模板"),
            self.template,
        )
        row(
            self.layout,
            BodyLabel("温度"),
            self.temp,
            BodyLabel("最大生成 Token"),
            self.limit,
        )
        self.input = memo()
        self.input.setPlaceholderText("输入问题、待摘要文字，或需要抽取信息的原文…")
        self.layout.addWidget(self.input)
        self.job_controls("运行")
        self.output = memo(True)
        self.layout.addWidget(self.output)
        self.balance = CaptionLabel()
        row(self.layout, self.balance, button("刷新额度", self.refresh))
        self.refresh()

    @protect
    def refresh(self):
        current = self.template.currentText()
        self.templates = self.s.prompts.list(self.session)
        self.template.clear()
        self.template.addItems([t["name"] for t in self.templates])
        if current in [t["name"] for t in self.templates]:
            self.template.setCurrentText(current)
        used, limit = self.s.auth.quota(self.session)
        self.balance.setText(
            f"今日额度（Token）  已用及预留 {used:,}  /  上限 {limit:,}"
        )

    @protect
    def start_job(self):
        self.refresh()
        if self.template.currentIndex() < 0:
            raise ValueError("暂无可用模板")
        request = self.s.prompts.request(
            self.session,
            self.templates[self.template.currentIndex()]["id"],
            self.input.toPlainText(),
            self.model.currentText(),
            self.temp.value(),
            self.limit.value(),
        )
        self.output.clear()
        self.launch([request])

    @Slot(object)
    def on_result(self, record):
        self.output.setPlainText(summary(record))
        self.refresh()

    @Slot(str)
    def on_error(self, message):
        super().on_error(message)
        QMessageBox.warning(self, "请求未完成", message)


class History(Page):
    def __init__(self, s, session):
        super().__init__(s, session, "个人历史")
        from qfluentwidgets import CheckBox

        self.global_view = CheckBox("查询所有用户")
        if s.auth.require(session)["role"] == "admin":
            row(self.layout, self.global_view, button("删除选中记录", self.delete))
        self.search = field("搜索原文或 Trace ID")
        self.date = field("UTC 日期，如 2026-12-10")
        self.status = choices(["全部", "success", "failed", "PASS", "FAIL", "N/A"])
        row(
            self.layout,
            self.search,
            self.date,
            self.status,
            button("查询", self.refresh),
        )
        self.grid = table()
        self.rows = []
        self.layout.addWidget(self.grid)
        self.details = memo(True)
        self.layout.addWidget(self.details)
        self.grid.itemSelectionChanged.connect(self.detail)
        self.refresh()

    @protect
    def refresh(self):
        status = self.status.currentText()
        self.rows = self.s.history.history(
            self.session,
            self.search.text(),
            self.date.text(),
            "" if status == "全部" else status,
            self.global_view.isChecked(),
        )
        fill(
            self.grid,
            self.rows,
            {
                "started_at": "UTC 时间",
                "model_id": "模型",
                "task_type": "任务",
                "call_status": "请求",
                "validation_status": "校验",
                "latency_ms": "毫秒",
            },
        )
        self.detail()

    @protect
    def delete(self):
        key = self.selected()["id"]
        if (
            QMessageBox.question(
                self, "删除历史", f"确认删除 {key}？已结算的额度将保留。"
            )
            == QMessageBox.Yes
        ):
            self.s.history.delete(self.session, key)
            self.refresh()

    def detail(self):
        i = self.grid.currentRow()
        self.details.setPlainText(
            view_json(self.rows[i]) if 0 <= i < len(self.rows) else "暂无记录"
        )
