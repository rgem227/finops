from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..services.master import ROLE_NAMES
from ..services.permissions import ROLE_ORDER
from ..services.update import DEFAULT_MANIFEST_URL
from ..config import APP_VERSION
from .widgets import (
    DataTable,
    FormDialog,
    MessagePage,
    PageHeader,
    button,
    confirm,
    connect_debounced_search,
    show_error,
)


class UsersPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("用户管理", "账号用于身份、权限和审计；停用用户保留历史记录")
        for text, primary, slot in (
            ("新增用户", True, self._add),
            ("启用/停用", False, self._toggle),
            ("重置密码", False, self._reset),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("username", "用户名", "text", 130),
                ("display_name", "姓名", "text", 130),
                ("role_name", "角色", "text", 120),
                ("status_name", "状态", "text", 80),
                ("last_login_at", "最后登录", "text", 160),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.system.list_users()
        for r in rows:
            r["role_name"] = ROLE_NAMES.get(r["role"], r["role"])
            r["status_name"] = "启用" if r["is_active"] else "停用"
        self.table.set_rows(rows)

    def _add(self):
        dlg = FormDialog("新增用户", 500, self)
        dlg.add_line("username", "用户名 *", "")
        dlg.add_line("display_name", "显示名称 *", "")
        dlg.add_combo("role", "角色", [(v, k) for k, v in ROLE_NAMES.items()], "finance")
        dlg.add_line("password", "初始密码（至少8位）*", "")
        def save(d):
            values = d.values()
            self.ctx.system.create_user(
                values["username"],
                values["display_name"],
                values["password"],
                values["role"],
                actor_id=self.ctx.user["id"],
            )
        if dlg.save_with(save):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.system.set_user_active(row["id"], not bool(row["is_active"]))
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _reset(self):
        row = self.table.selected_row()
        if not row:
            return
        text, ok = QInputDialog.getText(self, "重置密码", "输入新密码（至少8位）：", QLineEdit.Password)
        if ok:
            try:
                self.ctx.system.reset_password(row["id"], text)
                QMessageBox.information(self, "完成", "密码已重置")
            except Exception as exc:
                show_error(self, exc)


class RolesPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "角色权限",
            "配置不同角色可查看和执行的操作；服务层会再次校验，不以隐藏按钮代替权限控制",
        )
        self.save_button = header.add_action(button("保存权限", True))
        self.save_button.clicked.connect(self._save)
        root.addWidget(header)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        root.addWidget(self.info)
        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        matrix = self.ctx.permissions.matrix()
        roles = list(ROLE_ORDER)
        self.table.setColumnCount(len(roles) + 2)
        self.table.setHorizontalHeaderLabels(
            ["权限", "说明"] + [name for code, name in roles]
        )
        self.table.setRowCount(len(matrix))
        can_edit = self.ctx.permissions.can("system.admin")
        for r_idx, permission in enumerate(matrix):
            label = "%s\n%s" % (
                permission["label"],
                permission["code"],
            )
            self.table.setItem(r_idx, 0, QTableWidgetItem(label))
            self.table.setItem(
                r_idx, 1, QTableWidgetItem(permission["description"])
            )
            for c_idx, (role, role_name) in enumerate(roles, start=2):
                holder = QWidget()
                layout = QHBoxLayout(holder)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setAlignment(Qt.AlignCenter)
                checkbox = QCheckBox()
                checkbox.setChecked(bool(permission[role]))
                checkbox.setProperty("role_code", role)
                checkbox.setProperty("permission_code", permission["code"])
                if (
                    not can_edit
                    or (
                        role == "admin"
                        and permission["code"] == "system.admin"
                    )
                ):
                    checkbox.setEnabled(False)
                layout.addWidget(checkbox)
                self.table.setCellWidget(r_idx, c_idx, holder)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(1, 310)
        self.save_button.setEnabled(can_edit)
        self.info.setText(
            "当前账号：%s。修改后立即影响新打开页面及服务层校验。"
            % ROLE_NAMES.get(self.ctx.user.get("role"), "未知")
        )

    def _save(self):
        changes = []
        for r in range(self.table.rowCount()):
            for c in range(2, self.table.columnCount()):
                holder = self.table.cellWidget(r, c)
                checkbox = holder.findChild(QCheckBox)
                if checkbox and checkbox.isEnabled():
                    changes.append(
                        (
                            checkbox.property("role_code"),
                            checkbox.property("permission_code"),
                            checkbox.isChecked(),
                        )
                    )
        try:
            for role, permission, allowed in changes:
                self.ctx.permissions.set_permission(
                    role, permission, allowed
                )
            self.refresh()
            QMessageBox.information(
                self, "已保存", "角色权限矩阵已保存"
            )
        except Exception as exc:
            show_error(self, exc)


class PeriodClosePage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("期间关账", "关账以当前会计期间为对象；先确认成本快照再关账"))
        self.table = DataTable(
            [
                ("period", "期间", "text", 90),
                ("status_name", "状态", "text", 100),
                ("calculation_version", "成本版本", "int", 85),
                ("closed_by_name", "关账人", "text", 110),
                ("closed_at", "关账时间", "text", 160),
                ("remark", "重开说明", "text", 260),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        names = {"open": "未生成快照", "trial": "已确认快照", "closed": "已关账"}
        rows = self.ctx.costing.list_periods()
        for r in rows:
            r["status_name"] = names.get(r["status"], r["status"])
        self.table.set_rows(rows)


class AuditPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("审计日志", "记录登录、维护、确认、核销、关账等操作，界面只读"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索摘要或对象类型")
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("created_at", "时间", "text", 155),
                ("user_name", "操作人", "text", 110),
                ("action", "动作", "text", 110),
                ("entity_type", "对象类型", "text", 130),
                ("entity_id", "对象ID", "int", 70),
                ("summary", "摘要", "text", 0),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(self.ctx.system.list_audit(search=self.search.text().strip()))


class BackupPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "备份与恢复",
            "整包备份数据库和全部附件；恢复前校验文件清单，并自动保留当前整包备份",
        )
        backup = header.add_action(button("立即备份", True))
        restore = header.add_action(button("从备份恢复", danger=True))
        backup.clicked.connect(self._backup)
        restore.clicked.connect(self._restore)
        backup.setEnabled(self.ctx.permissions.can("system.backup"))
        restore.setEnabled(self.ctx.permissions.can("system.restore"))
        root.addWidget(header)
        self.info = QLabel(
            "数据库：%s　附件目录：%s"
            % (self.ctx.db.path, self.ctx.system.files_root)
        )
        self.info.setObjectName("muted")
        root.addWidget(self.info)
        self.result = QLabel("尚未在本页面执行备份")
        self.result.setWordWrap(True)
        root.addWidget(self.result)
        root.addStretch(1)

    def _backup(self):
        try:
            path = self.ctx.system.backup_now()
            self.result.setText("备份完成：%s" % path)
        except Exception as exc:
            show_error(self, exc)

    def _restore(self):
        self.ctx.system.backup_root.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择正式系统备份",
            str(self.ctx.system.backup_root),
            "完整备份 (*.finops.zip);;旧版数据库备份 (*.db)",
        )
        if not path:
            return
        if not confirm(
            self,
            "恢复正式数据库",
            "恢复会替换当前数据库；完整备份还会替换全部附件。"
            "系统会先自动创建当前整包备份。\n\n确定继续？",
        ):
            return
        try:
            result = self.ctx.system.restore_backup(path)
            self.result.setText(
                "恢复完成：%s\n恢复前自动备份：%s\n请关闭并重新启动程序。"
                % (
                    result["restored_from"],
                    result["safety_backup"],
                )
            )
            QMessageBox.information(
                self,
                "恢复完成",
                "数据库已恢复。请重新启动程序以刷新全部页面。",
            )
        except Exception as exc:
            show_error(self, exc)


class SettingsPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "系统参数",
            "配置成本口径标识、覆盖率预警和毛利率预警；阈值范围为 0~1",
        )
        save = header.add_action(button("保存参数", True))
        save.clicked.connect(self._save)
        root.addWidget(header)
        self.version = QLineEdit(self.ctx.system.get_setting("costing.version", "v1"))
        self.version.setPlaceholderText("如 v1 或 2026 管理口径")
        root.addWidget(QLabel("成本口径标识（写入确认审计；期间版本自动递增）"))
        root.addWidget(self.version)
        self.low_cov = QLineEdit(self.ctx.system.get_setting("warning.coverage", "0.6"))
        root.addWidget(QLabel("低覆盖率预警阈值（0~1）"))
        root.addWidget(self.low_cov)
        self.margin = QLineEdit(self.ctx.system.get_setting("warning.margin", "0.15"))
        root.addWidget(QLabel("低毛利率预警阈值（0~1）"))
        root.addWidget(self.margin)
        self.warranty_days = QLineEdit(
            self.ctx.system.get_setting(
                "warning.warranty_days", "30"
            )
        )
        root.addWidget(QLabel("质保到期提前预警天数（1~365）"))
        root.addWidget(self.warranty_days)
        root.addWidget(
            QLabel("数据存储目录（数据库、附件和备份）")
        )
        data_row = QHBoxLayout()
        self.data_dir = QLineEdit(str(self.ctx.db.path.parent))
        self.choose_data_dir_button = button("选择目录")
        self.choose_data_dir_button.clicked.connect(
            self._choose_data_dir
        )
        self.migrate_data_dir_button = button(
            "迁移并切换", danger=True
        )
        self.migrate_data_dir_button.clicked.connect(
            self._migrate_data_dir
        )
        can_admin = self.ctx.permissions.can("system.admin")
        self.choose_data_dir_button.setEnabled(can_admin)
        self.migrate_data_dir_button.setEnabled(can_admin)
        data_row.addWidget(self.data_dir, 1)
        data_row.addWidget(self.choose_data_dir_button)
        data_row.addWidget(self.migrate_data_dir_button)
        root.addLayout(data_row)
        self.data_dir_hint = QLabel(
            "迁移会复制当前数据库、附件和备份到空目录，不删除原目录；切换后需重新启动程序。"
        )
        self.data_dir_hint.setObjectName("muted")
        self.data_dir_hint.setWordWrap(True)
        root.addWidget(self.data_dir_hint)
        root.addStretch(1)

    def refresh(self, *args):
        self.data_dir.setText(str(self.ctx.db.path.parent))

    def _save(self):
        try:
            self.ctx.system.save_parameters(
                self.version.text(),
                self.low_cov.text(),
                self.margin.text(),
                self.warranty_days.text(),
            )
            QMessageBox.information(self, "已保存", "系统参数已更新")
        except Exception as exc:
            show_error(self, exc)

    def _choose_data_dir(self):
        path = QFileDialog.getExistingDirectory(
            self,
            "选择新的数据存储目录",
            self.data_dir.text().strip(),
        )
        if path:
            self.data_dir.setText(path)

    def _migrate_data_dir(self):
        target = self.data_dir.text().strip()
        if not target:
            QMessageBox.information(self, "提示", "请选择数据存储目录")
            return
        if not confirm(
            self,
            "迁移数据目录",
            "将把当前数据库、全部附件和备份复制到：\n%s\n\n原目录不会被删除，完成复制后程序会退出，请重新启动切换到新目录。\n\n确定继续？"
            % target,
        ):
            return
        try:
            saved = self.ctx.system.change_data_directory(target)
            QMessageBox.information(
                self,
                "迁移完成",
                "数据已复制到：\n%s\n\n程序即将退出，请重新启动。"
                % saved,
            )
            QApplication.quit()
        except Exception as exc:
            show_error(self, exc)


class SoftwareUpdatePage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.update_info = None
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        root.addWidget(
            PageHeader(
                "软件升级",
                "支持公司共享目录或 HTTP 更新服务；升级前自动备份数据库和全部附件",
            )
        )
        self.version_label = QLabel("")
        self.version_label.setObjectName("muted")
        root.addWidget(self.version_label)
        self.url = QLineEdit(
            self.ctx.system.get_setting(
                "update.manifest_url", DEFAULT_MANIFEST_URL
            )
        )
        self.url.setPlaceholderText(
            "例如：\\\\server\\FinOps\\latest.json 或 https://更新服务/latest.json"
        )
        root.addWidget(QLabel("更新清单地址"))
        root.addWidget(self.url)
        actions = QHBoxLayout()
        self.save_button = button("保存地址")
        self.check_button = button("检查更新", True)
        self.install_button = button("下载并安装", danger=True)
        self.save_button.clicked.connect(self._save_url)
        self.check_button.clicked.connect(self._check)
        self.install_button.clicked.connect(self._install)
        self.save_button.setEnabled(
            self.ctx.permissions.can("system.settings")
            or self.ctx.permissions.can("system.admin")
        )
        can_update = (
            self.ctx.permissions.can("system.restore")
            or self.ctx.permissions.can("system.admin")
        )
        self.check_button.setEnabled(
            self.save_button.isEnabled() or can_update
        )
        self.install_button.setEnabled(False)
        actions.addWidget(self.save_button)
        actions.addWidget(self.check_button)
        actions.addWidget(self.install_button)
        actions.addStretch(1)
        root.addLayout(actions)
        self.status = QLabel("请先检查更新")
        self.status.setObjectName("warningBanner")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlaceholderText("新版本更新说明")
        self.notes.setMinimumHeight(180)
        root.addWidget(self.notes, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        root.addWidget(self.progress)
        root.addStretch(1)
        self.refresh()

    def refresh(self, *args):
        with self.ctx.db.read() as conn:
            schema = conn.execute(
                "SELECT MAX(version) FROM schema_migration"
            ).fetchone()[0]
        self.version_label.setText(
            "当前程序版本：%s　数据库版本：%s　运行方式：%s"
            % (
                APP_VERSION,
                schema or "—",
                "EXE" if getattr(sys, "frozen", False) else "源码",
            )
        )

    def _save_url(self):
        try:
            self.ctx.system.set_setting(
                "update.manifest_url", self.url.text().strip()
            )
            QMessageBox.information(self, "已保存", "更新地址已保存")
        except Exception as exc:
            show_error(self, exc)

    def _check(self):
        try:
            if (
                self.ctx.permissions.can("system.settings")
                or self.ctx.permissions.can("system.admin")
            ):
                self.ctx.system.set_setting(
                    "update.manifest_url", self.url.text().strip()
                )
            info = self.ctx.updates.check_update()
            self.update_info = info
            self.notes.setPlainText(info["release_notes"] or "暂无更新说明")
            if info["available"]:
                self.status.setText(
                    "发现新版本 %s（当前 %s）%s"
                    % (
                        info["version"],
                        info["current_version"],
                        "，此版本要求升级" if info["mandatory"] else "",
                    )
                )
                can_install = (
                    self.ctx.permissions.can("system.restore")
                    or self.ctx.permissions.can("system.admin")
                )
                self.install_button.setEnabled(can_install)
            else:
                self.status.setText(
                    "当前已是最新版本 %s" % APP_VERSION
                )
                self.install_button.setEnabled(False)
        except Exception as exc:
            self.update_info = None
            self.install_button.setEnabled(False)
            show_error(self, exc)

    def _install(self):
        info = self.update_info
        if not info or not info.get("available"):
            self._check()
            info = self.update_info
        if not info or not info.get("available"):
            return
        if not confirm(
            self,
            "安装软件升级",
            "将下载版本 %s，自动备份当前数据库和附件，保存工作后程序会关闭并重启。\n\n确定继续？"
            % info["version"],
        ):
            return
        try:
            self.progress.setVisible(True)
            self.progress.setValue(0)

            def progress(done, total):
                if total:
                    self.progress.setMaximum(int(total))
                    self.progress.setValue(int(done))
                QApplication.processEvents()

            package = self.ctx.updates.download_update(
                info, progress=progress
            )
            result = self.ctx.updates.apply_update(info, package)
            QMessageBox.information(
                self,
                "即将升级",
                "升级包已校验，升级前备份已创建：\n%s\n\n程序即将退出，更新器会自动完成升级并启动新版。"
                % result["backup"],
            )
            QApplication.quit()
        except Exception as exc:
            self.progress.setVisible(False)
            show_error(self, exc)

