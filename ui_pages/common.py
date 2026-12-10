"""Shared Qt view components and foreground error handling."""

import json
from functools import wraps

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    DoubleSpinBox,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    SpinBox,
    SubtitleLabel,
    TableWidget,
    TextEdit,
)

from batch_worker import BatchWorker


def protect(fn):
    @wraps(fn)
    def call(*args):
        try:
            return fn(*args)
        except Exception as exc:
            QMessageBox.warning(args[0], "操作未完成", str(exc))

    return call


def view_json(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def field(placeholder=""):
    widget = LineEdit()
    widget.setPlaceholderText(placeholder)
    widget.setClearButtonEnabled(True)
    return widget


def memo(read_only=False, height=100):
    widget = TextEdit()
    widget.setReadOnly(read_only)
    widget.setMinimumHeight(height)
    return widget


def choices(items):
    combo = ComboBox()
    combo.addItems(list(items))
    return combo


def form(layout, *pairs):
    area = QFormLayout()
    area.setHorizontalSpacing(16)
    for label, widget in pairs:
        area.addRow(label, widget)
    layout.addLayout(area)
    return area


def row(layout, *widgets):
    line = QHBoxLayout()
    for widget in widgets:
        line.addWidget(widget)
    layout.addLayout(line)
    return line


def button(label, fn, primary=False):
    widget = (PrimaryPushButton if primary else PushButton)(label)
    widget.clicked.connect(fn)
    return widget


def table():
    widget = TableWidget()
    widget.setEditTriggers(QAbstractItemView.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectRows)
    widget.setSelectionMode(QAbstractItemView.SingleSelection)
    widget.verticalHeader().hide()
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    widget.horizontalHeader().setStretchLastSection(True)
    return widget


def fill(widget, rows, columns):
    widget.clear()
    widget.setColumnCount(len(columns))
    widget.setHorizontalHeaderLabels(list(columns.values()))
    widget.setRowCount(len(rows))
    for i, record in enumerate(rows):
        for j, key in enumerate(columns):
            value = record.get(key)
            if isinstance(value, float):
                value = round(value, 2)
            item = QTableWidgetItem("N/A" if value is None else str(value))
            widget.setItem(i, j, item)
    widget.resizeColumnsToContents()
    if rows:
        widget.selectRow(0)


class Page(QWidget):
    def __init__(self, services, session, title):
        super().__init__()
        self.s, self.session = services, session
        self.setObjectName(type(self).__name__)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(28, 20, 28, 16)
        self.layout.setSpacing(10)
        self.layout.addWidget(SubtitleLabel(title))

    def model_combo(self):
        return choices(m["id"] for m in self.s.config.data["models"])

    def parameters(self):
        self.temp = DoubleSpinBox()
        self.temp.setRange(0, 2)
        self.temp.setSingleStep(0.1)
        self.temp.setValue(self.s.config.data["temperature"])
        self.limit = SpinBox()
        self.limit.setRange(1, 2048)
        self.limit.setValue(self.s.config.data["max_new_tokens"])

    def selected(self):
        index = self.grid.currentRow()
        if not 0 <= index < len(self.rows):
            raise ValueError("请先选择一条记录")
        return self.rows[index]


class JobPage(Page):
    def job_controls(self, label):
        self.worker = None
        self.start_btn = button(label, self.start_job, True)
        self.cancel_btn = button("取消", self.cancel_job)
        self.cancel_btn.setEnabled(False)
        self.status = CaptionLabel("就绪")
        row(self.layout, self.start_btn, self.cancel_btn, self.status)

    def launch(self, requests):
        if self.worker and self.worker.isRunning():
            raise ValueError("当前任务仍在运行")
        if not requests:
            raise ValueError("请选择模型并载入测试集")
        self.worker = BatchWorker(self.s.runner, self.session, requests, self)
        self.worker.result.connect(self.on_result)
        self.worker.error.connect(self.on_error)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_finished)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.status.setText(f"执行中 0 / {len(requests)}")
        self.worker.start()

    @Slot(str)
    def on_error(self, message):
        self.output.append("调用前拒绝或执行异常：" + message)

    @Slot(int, int)
    def on_progress(self, done, total):
        self.status.setText(f"已处理 {done} / {total}")

    @Slot()
    def on_finished(self):
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        suffix = " · 已取消" if self.worker.cancelled.is_set() else " · 结束"
        self.status.setText(self.status.text() + suffix)
        self.worker.deleteLater()
        self.worker = None

    def cancel_job(self):
        if self.worker:
            self.worker.cancel()
            self.status.setText("当前请求结束后停止")
