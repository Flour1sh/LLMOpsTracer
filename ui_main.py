"""Authenticated desktop shell and account lifecycle."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QFormLayout, QInputDialog, QLineEdit, QVBoxLayout
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    FluentWindow,
    LineEdit,
    NavigationItemPosition,
    SubtitleLabel,
)

from ui_pages.common import JobPage, button, protect, row
from ui_pages.workbench import History, Workbench


class Login(QDialog):
    def __init__(self, services):
        super().__init__()
        self.s = services
        self.session = None
        self.setWindowTitle("灵枢监控 · 账号")
        self.setMinimumWidth(470)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        self.first = services.auth.needs_admin()
        layout.addWidget(
            SubtitleLabel("创建首位管理员" if self.first else "登录灵枢监控")
        )
        self.name, self.password = LineEdit(), LineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("8–256 个字符")
        form = QFormLayout()
        form.addRow("用户名", self.name)
        form.addRow("密码", self.password)
        layout.addLayout(form)
        issues = [
            line for line in services.startup_checks if "缺少" in line or "失败" in line
        ]
        note = services.config.warning
        if issues and not note:
            note = f"启动自检发现 {len(issues)} 项资源待配置，详情见配置自检页。"
        self.note = CaptionLabel(note)
        self.note.setToolTip("\n".join(services.startup_checks))
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        row(layout, button("创建并登录" if self.first else "登录", self.login, True))
        if not self.first:
            layout.addWidget(button("注册普通用户", self.register))
        self.password.returnPressed.connect(self.login)

    @protect
    def login(self):
        if self.first:
            self.s.auth.initialize_admin(self.name.text(), self.password.text())
            self.first = False
        self.session = self.s.auth.login(self.name.text(), self.password.text())
        self.accept()

    @protect
    def register(self):
        self.s.auth.register(self.name.text(), self.password.text())
        self.note.setText("注册成功，可以登录。")


class MainWindow(FluentWindow):
    signed_out = Signal()
    closed = Signal()

    def __init__(self, services, session):
        super().__init__()
        self.s, self.session = services, session
        self.relogin = False
        self.pages = []
        self.setWindowTitle("灵枢监控 · LLMOps Tracer")
        self.resize(1100, 720)
        self.setMinimumSize(900, 620)
        user = services.auth.require(session)
        self.add_page(Workbench(services, session), FluentIcon.HOME, "工作台")
        self.add_page(History(services, session), FluentIcon.HISTORY, "个人历史")
        self.add_extra_pages(user)
        self.stackedWidget.currentChanged.connect(self.refresh_page)
        self.navigationInterface.addItem(
            "password",
            FluentIcon.EDIT,
            "修改密码",
            self.change_password,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )
        self.navigationInterface.addItem(
            "logout",
            FluentIcon.POWER_BUTTON,
            "退出登录",
            self.logout,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )

    @protect
    def refresh_page(self, index):
        page = self.stackedWidget.currentWidget()
        if getattr(page, "worker", None) is None and hasattr(page, "refresh"):
            page.refresh()

    def add_page(self, page, icon, name):
        self.pages.append(page)
        self.addSubInterface(page, icon, name)

    def add_extra_pages(self, user):
        from ui_pages.batch import BatchPage

        self.add_page(BatchPage(self.s, self.session), FluentIcon.FOLDER, "批量测试")
        if user["role"] == "admin":
            from ui_pages.admin import Diagnostics, Settings, Templates, Users
            from ui_pages.dashboard import Dashboard
            from ui_pages.replay import ReplayPage

            for cls, icon, name in [
                (Dashboard, FluentIcon.PIE_SINGLE, "仪表盘"),
                (ReplayPage, FluentIcon.SYNC, "失败重放"),
                (Users, FluentIcon.PEOPLE, "用户管理"),
                (Templates, FluentIcon.DOCUMENT, "模板管理"),
                (Settings, FluentIcon.SETTING, "配置自检"),
                (Diagnostics, FluentIcon.SAVE, "日志与备份"),
            ]:
                self.add_page(cls(self.s, self.session), icon, name)

    @protect
    def change_password(self):
        old, ok = QInputDialog.getText(self, "修改密码", "当前密码", QLineEdit.Password)
        if ok:
            new, ok = QInputDialog.getText(
                self, "修改密码", "新密码（至少 8 个字符）", QLineEdit.Password
            )
            if ok:
                self.s.auth.change_password(self.session, old, new)
                self.logout()

    def logout(self):
        self.relogin = True
        self.close()

    def closeEvent(self, event):
        workers = [
            p.worker
            for p in self.pages
            if isinstance(p, JobPage) and p.worker and p.worker.isRunning()
        ]
        if workers:
            for worker in workers:
                worker.cancel()
            event.ignore()
            from PySide6.QtCore import QTimer

            QTimer.singleShot(250, self.close)
            self.setEnabled(False)
            return
        self.s.auth.logout(self.session)
        super().closeEvent(event)
        if self.relogin:
            self.signed_out.emit()
        self.closed.emit()
