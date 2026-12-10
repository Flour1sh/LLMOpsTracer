import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from services import Services
from ui_main import Login, MainWindow


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_login_worker_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            services = Services(Path(tmp))
            self.addCleanup(services.logs.close)
            dialog = Login(services)
            dialog.name.setText("桌面验收")
            dialog.password.setText("desktop-test-123")
            dialog.login()
            self.assertIsNotNone(dialog.session)
            win = MainWindow(services, dialog.session)
            win.show()
            self.app.processEvents()
            work, history = win.pages[:2]
            work.input.setPlainText("你好")
            work.start_btn.click()
            self.assertIsNotNone(work.worker)
            loop = QEventLoop()
            work.worker.finished.connect(loop.quit)
            QTimer.singleShot(8000, loop.quit)
            loop.exec()
            self.app.processEvents()
            self.assertIn("【Mock 问答】", work.output.toPlainText())
            history.refresh()
            self.assertEqual(history.grid.rowCount(), 1)
            self.assertIn("mock-demo", history.details.toPlainText())
            win.close()
            services.logs.close()

    def test_quota_popup_does_not_invoke_model(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            services = Services(Path(tmp))
            try:
                s = services
                s.auth.initialize_admin("管理员", "admin-demo123")
                session = s.auth.login("管理员", "admin-demo123")
                s.auth.update_user(
                    session, s.auth.require(session)["id"], "admin", 0, True
                )
                win = MainWindow(s, session)
                work = win.pages[0]
                work.input.setPlainText("测试拦截")
                with (
                    patch("ui_pages.workbench.QMessageBox.warning") as warning,
                    patch.object(s.engine, "invoke") as invoke,
                ):
                    work.start_job()
                    loop = QEventLoop()
                    work.worker.finished.connect(loop.quit)
                    QTimer.singleShot(3000, loop.quit)
                    loop.exec()
                    self.app.processEvents()
                    warning.assert_called_once()
                    self.assertIn("额度不足", warning.call_args.args[-1])
                    invoke.assert_not_called()
                win.close()
            finally:
                services.logs.close()
