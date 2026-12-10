import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from pathlib import Path
from threading import Event
from time import perf_counter
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from services import Services
from ui_main import MainWindow


class WorkerTests(unittest.TestCase):
    def test_batch_cancel_progress_and_responsiveness(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            s = Services(Path(tmp))
            s.auth.initialize_admin("管理员", "admin-12345")
            s.auth.register("普通用户", "user-12345")
            session = s.auth.login("普通用户", "user-12345")
            window = MainWindow(s, session)
            try:
                self.assertEqual(len(window.pages), 3)
                window.show()
                batch = window.pages[2]
                window.switchTo(batch)
                batch.sample()
                self.assertEqual(batch.preview.rowCount(), 12)
                original = s.engine.invoke
                release = Event()
                started = Event()

                def delayed(request):
                    started.set()
                    release.wait(4)
                    return original(request)

                with patch.object(s.engine, "invoke", side_effect=delayed):
                    tick = perf_counter()
                    batch.start_btn.click()
                    elapsed = (perf_counter() - tick) * 1000
                    self.assertIsNotNone(batch.worker)
                    self.assertTrue(started.wait(2))
                    loop = QEventLoop()
                    batch.worker.finished.connect(loop.quit)
                    QTimer.singleShot(0, batch.cancel_btn.click)
                    QTimer.singleShot(25, release.set)
                    QTimer.singleShot(6000, loop.quit)
                    loop.exec()
                    app.processEvents()
                    self.assertIn("1 / 12", batch.status.text())
                    self.assertIn("已取消", batch.status.text())
                    self.assertEqual(len(s.history.history(session)), 1)
                    print(f"Qt 批量启动按钮实测 {elapsed:.1f} ms（含 12 个请求快照）")
                    self.assertLess(elapsed, 200)
            finally:
                window.close()
                s.logs.close()

    def test_close_waits_for_running_request(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            s = Services(Path(tmp))
            s.auth.initialize_admin("主管", "admin-pass123")
            s.auth.register("普通示例", "user-pass123")
            session = s.auth.login("普通示例", "user-pass123")
            window = MainWindow(s, session)
            window.show()
            app.processEvents()
            batch = window.pages[2]
            batch.sample()
            entered, release = Event(), Event()
            original = s.engine.invoke

            def delayed(req):
                entered.set()
                release.wait(3)
                return original(req)

            try:
                with patch.object(s.engine, "invoke", side_effect=delayed):
                    batch.start_job()
                    self.assertTrue(entered.wait(2))
                    loop = QEventLoop()
                    window.closed.connect(loop.quit)
                    self.assertFalse(window.close())
                    self.assertTrue(batch.worker.cancelled.is_set())
                    self.assertTrue(window.isVisible())
                    QTimer.singleShot(10, release.set)
                    QTimer.singleShot(3000, loop.quit)
                    loop.exec()
                    self.assertFalse(window.isVisible())
                    self.assertEqual(len(s.db.rows("SELECT id FROM traces")), 1)
            finally:
                release.set()
                s.logs.close()
