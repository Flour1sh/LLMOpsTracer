"""Portable end-to-end diagnostic for the frozen app; uses a disposable data store."""

import json
import secrets
import tempfile
import traceback
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from services import Services
from ui_main import Login, MainWindow


def smoke(report: Path, local: bool) -> int:
    evidence = {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            app = QApplication.instance() or QApplication([])
            s = Services(Path(tmp))
            try:
                login = Login(s)
                login.name.setText("测试管理员")
                login.password.setText(secrets.token_urlsafe(16))
                login.login()
                win = MainWindow(s, login.session)
                win.show()
                app.processEvents()
                evidence["pages"] = [w.objectName() for w in win.pages]
                page = win.pages[0]
                page.input.setPlainText("请用一句话介绍月球。")
                if local:
                    page.model.setCurrentText("qwen-local")
                page.limit.setValue(32)
                page.temp.setValue(0)
                page.start_job()
                if not page.worker:
                    raise RuntimeError("后台任务未启动")
                loop = QEventLoop()
                page.worker.finished.connect(loop.quit)
                QTimer.singleShot(180000, loop.quit)
                loop.exec()
                app.processEvents()
                records = s.history.history(login.session)
                evidence["trace"] = records[0] if records else None
                if not records or records[0]["call_status"] != "success":
                    evidence["logs"] = s.logs.query(login.session)
                    raise RuntimeError("后台请求未成功")
                win.close()
                evidence["ok"] = True
            finally:
                s.logs.close()
    except Exception:
        evidence["error"] = traceback.format_exc()
    report.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), "utf-8")
    return 0 if evidence.get("ok") else 1
