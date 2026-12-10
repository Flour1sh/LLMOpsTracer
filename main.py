"""Compose services, guard the writable store and launch the desktop UI."""

import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from config_mgr import default_home
from services import Services
from ui_main import Login, MainWindow


def main():
    if getattr(sys, "frozen", False):
        inference = Path(sys._MEIPASS) / "inference"
        sys.path.extend(
            str(p) for p in (inference, inference / "stdlib", inference / "DLLs")
        )
    if "--smoke-report" in sys.argv:
        from desktop_smoke import smoke

        return smoke(
            Path(sys.argv[sys.argv.index("--smoke-report") + 1]), "--local" in sys.argv
        )
    app = QApplication(sys.argv)
    app.setApplicationName("灵枢监控")
    app.setQuitOnLastWindowClosed(False)
    home = default_home()
    try:
        home.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(home / "desktop.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise ValueError("此数据目录已有桌面实例在运行")
        services = Services(home)
    except Exception as exc:
        QMessageBox.critical(None, "启动失败", str(exc))
        return 1
    windows = []

    def sign_in():
        dialog = Login(services)
        if dialog.exec() != QDialog.Accepted:
            app.quit()
            return
        window = MainWindow(services, dialog.session)
        windows[:] = [window]
        window.signed_out.connect(lambda: QTimer.singleShot(0, sign_in))
        window.closed.connect(lambda: None if window.relogin else app.quit())
        window.show()

    QTimer.singleShot(0, sign_in)
    try:
        return app.exec()
    finally:
        services.logs.close()
        lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
