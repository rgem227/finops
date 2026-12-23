from __future__ import annotations

import sys
import ctypes

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QMessageBox,
)
from PySide6.QtGui import QIcon

from ..config import APP_NAME
from ..db import Database
from ..services import SystemService
from .main_window import LOGO_PATH, MainWindow
from .theme import QSS
from .widgets import FormDialog


WINDOWS_APP_ID = "FinOps.FinancialOperations.Desktop"


def _set_windows_app_id():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            WINDOWS_APP_ID
        )
    except Exception:
        pass


class FirstRunDialog(FormDialog):
    def __init__(self, parent=None):
        super().__init__("首次使用 · 创建系统管理员", 520, parent)
        self.add_line("username", "管理员账号 *", "admin")
        self.add_line("display_name", "显示名称 *", "系统管理员")
        self.add_line("password", "密码（至少8位）*", "")
        self.add_line("confirm", "确认密码 *", "")
        self._widgets["password"].setEchoMode(QLineEdit.Password)
        self._widgets["confirm"].setEchoMode(QLineEdit.Password)
        self.buttons.button(QDialogButtonBox.Save).setText("创建管理员")

    def validate(self):
        from ..money import ValidationError

        if self.value("password") != self.value("confirm"):
            raise ValidationError("两次输入的密码不一致")


class LoginDialog(FormDialog):
    def __init__(self, parent=None, username=""):
        super().__init__("登录 · " + APP_NAME, 460, parent)
        self.add_line("username", "用户名", username)
        self.add_line("password", "密码", "")
        self._widgets["password"].setEchoMode(QLineEdit.Password)
        self.buttons.button(QDialogButtonBox.Save).setText("登录")


def run():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("FinOps")
    app.setWindowIcon(QIcon(str(LOGO_PATH)))
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    db = Database()
    sys_service = SystemService(db)
    if not sys_service.has_users():
        dlg = FirstRunDialog()
        if dlg.exec() != QDialog.Accepted:
            return 0
        d = dlg.values()
        try:
            sys_service.create_user(
                d["username"], d["display_name"], d["password"], "admin"
            )
        except Exception as exc:
            QMessageBox.warning(None, "初始化失败", str(exc))
            return 1
        user = sys_service.authenticate(d["username"], d["password"])
    else:
        user = None
        last_username = ""
        while user is None:
            dlg = LoginDialog(username=last_username)
            if dlg.exec() != QDialog.Accepted:
                return 0
            last_username = dlg.value("username")
            user = sys_service.authenticate(
                last_username, dlg.value("password")
            )
            if user is None:
                QMessageBox.warning(None, "登录失败", "用户名、密码错误或账号已停用")
    win = MainWindow(db, user)
    win.showMaximized()
    return app.exec()


def run_with_user(db, user):
    """供自动化测试创建主窗口。"""
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(QSS)
    return MainWindow(db, user)

