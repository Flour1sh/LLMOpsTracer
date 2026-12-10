"""Account, template, model settings and diagnostics pages."""

import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox
from qfluentwidgets import BodyLabel, CaptionLabel, CheckBox, SpinBox

from ui_pages.common import (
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


class Users(Page):
    def __init__(self, s, session):
        super().__init__(s, session, "用户管理")
        self.grid, self.rows = table(), []
        self.layout.addWidget(self.grid)
        self.role = choices(["user", "admin"])
        self.quota = SpinBox()
        self.quota.setRange(0, 10**9)
        self.enabled = CheckBox("允许登录")
        row(
            self.layout,
            BodyLabel("角色"),
            self.role,
            BodyLabel("每日 Token"),
            self.quota,
            self.enabled,
        )
        row(
            self.layout,
            button("保存选中用户", self.save, True),
            button("刷新", self.refresh),
        )
        self.grid.itemSelectionChanged.connect(self.pick)
        self.refresh()

    @protect
    def refresh(self):
        self.rows = self.s.auth.users(self.session)
        fill(
            self.grid,
            self.rows,
            {
                "username": "用户名",
                "role": "角色",
                "daily_quota": "每日 Token",
                "enabled": "启用",
                "created_at": "创建时间 UTC",
            },
        )
        self.pick()

    def pick(self):
        i = self.grid.currentRow()
        if 0 <= i < len(self.rows):
            user = self.rows[i]
            self.role.setCurrentText(user["role"])
            self.quota.setValue(user["daily_quota"])
            self.enabled.setChecked(bool(user["enabled"]))

    @protect
    def save(self):
        self.s.auth.update_user(
            self.session,
            self.selected()["id"],
            self.role.currentText(),
            self.quota.value(),
            self.enabled.isChecked(),
        )
        self.refresh()


class Templates(Page):
    def __init__(self, s, session):
        super().__init__(s, session, "模板管理")
        self.grid, self.rows = table(), []
        self.layout.addWidget(self.grid)
        self.name, self.task = (
            field("模板名称"),
            choices(["qa", "summary", "extraction"]),
        )
        row(self.layout, self.name, self.task)
        self.body, self.schema = memo(False, 70), memo(False, 70)
        self.body.setPlaceholderText("使用 {input} 和 {schema} 占位符")
        self.schema.setPlaceholderText("抽取任务的 JSON Schema")
        row(self.layout, self.body, self.schema)
        row(
            self.layout,
            button("新增", self.create),
            button("保存选中", self.save, True),
            button("删除选中", self.delete),
        )
        self.grid.itemSelectionChanged.connect(self.pick)
        self.refresh()

    def refresh(self):
        self.rows = self.s.prompts.list(self.session)
        fill(
            self.grid,
            self.rows,
            {"name": "模板", "task_type": "任务", "updated_at": "更新时间 UTC"},
        )
        self.pick()

    def pick(self):
        i = self.grid.currentRow()
        if 0 <= i < len(self.rows):
            t = self.rows[i]
            self.name.setText(t["name"])
            self.task.setCurrentText(t["task_type"])
            self.body.setPlainText(t["template_text"])
            self.schema.setPlainText(view_json(json.loads(t["schema_json"])))

    def store(self, key):
        schema = json.loads(self.schema.toPlainText() or "null")
        self.s.prompts.save(
            self.session,
            key,
            self.name.text(),
            self.task.currentText(),
            self.body.toPlainText(),
            schema,
        )
        self.refresh()

    @protect
    def create(self):
        self.store(None)

    @protect
    def save(self):
        self.store(self.selected()["id"])

    @protect
    def delete(self):
        key = self.selected()["id"]
        if (
            QMessageBox.question(self, "删除模板", "确认删除选中的模板？")
            == QMessageBox.Yes
        ):
            self.s.prompts.delete(self.session, key)
            self.refresh()


class Settings(Page):
    def __init__(self, s, session):
        super().__init__(s, session, "模型与配置")
        self.edit, self.report = memo(), memo(True, 75)
        self.layout.addWidget(
            CaptionLabel("配置 JSON · 密钥由环境变量提供；相对路径基于数据目录")
        )
        self.layout.addWidget(self.edit, 3)
        row(
            self.layout,
            button("保存并重新登录", self.save, True),
            button("配置自检", self.inspect),
        )
        self.layout.addWidget(self.report, 1)
        self.edit.setPlainText(view_json(s.settings(session)))
        self.inspect()

    @protect
    def inspect(self):
        self.s.auth.require(self.session, True)
        self.report.setPlainText("\n".join(self.s.config.inspect()))

    @protect
    def save(self):
        self.s.save_config(self.session, json.loads(self.edit.toPlainText()))
        self.window().logout()


class Diagnostics(Page):
    def __init__(self, s, session):
        super().__init__(s, session, "日志与备份")
        self.level = choices(["全部", "INFO", "WARNING", "ERROR"])
        self.date = field("UTC 日期前缀")
        row(
            self.layout,
            self.level,
            self.date,
            button("查询日志", self.refresh),
            button("导出日志 CSV", self.export),
        )
        self.grid = table()
        self.layout.addWidget(self.grid)
        self.detail = memo(True, 65)
        self.layout.addWidget(self.detail)
        self.grid.itemSelectionChanged.connect(self.pick)
        row(
            self.layout,
            button("备份数据库", self.backup),
            button("恢复备份…", self.restore),
        )
        self.note = CaptionLabel()
        self.layout.addWidget(self.note)
        self.refresh()

    def filters(self):
        level = self.level.currentText()
        return "" if level == "全部" else level, self.date.text()

    @protect
    def refresh(self):
        self.rows = self.s.logs.query(self.session, *self.filters())
        fill(
            self.grid,
            self.rows,
            {
                "timestamp": "UTC 时间",
                "level": "等级",
                "module": "模块",
                "message": "事件",
            },
        )
        self.pick()

    def pick(self):
        i = self.grid.currentRow()
        self.detail.setPlainText(
            view_json(self.rows[i]) if 0 <= i < len(self.rows) else "暂无日志"
        )

    @protect
    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出日志", "logs.csv", "CSV (*.csv)"
        )
        if path:
            self.s.logs.export_logs(self.session, path, *self.filters())
            self.note.setText("已导出 " + path)

    @protect
    def backup(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "备份数据库", "tracer-backup.sqlite3", "SQLite (*.sqlite3)"
        )
        if path:
            self.s.backup(self.session, Path(path))
            self.note.setText("已备份 " + path)

    @protect
    def restore(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择备份库", "", "SQLite (*.sqlite3 *.db)"
        )
        if (
            path
            and QMessageBox.question(
                self, "恢复数据库", "确认恢复？系统会保存当前库，并退出登录。"
            )
            == QMessageBox.Yes
        ):
            # A worker may be between requests even when the runner is momentarily idle.
            for page in self.window().pages:
                worker = getattr(page, "worker", None)
                if worker and worker.isRunning():
                    worker.cancel()
                    raise ValueError("已请求取消任务，请在当前请求结束后再次恢复")
            safety = self.s.restore(self.session, Path(path))
            QMessageBox.information(self, "恢复成功", f"恢复前快照：{safety}")
            self.window().logout()
