from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
)

from .widgets import DataTable, show_error


class BankImportDialog(QDialog):
    def __init__(self, ctx, parsed, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.parsed = parsed
        self.setWindowTitle("导入银行流水 · " + parsed["source_file"])
        self.resize(980, 560)
        root = QVBoxLayout(self)
        title = QLabel("银行流水导入")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        meta = parsed.get("meta") or {}
        summary = QLabel(
            "文件：%s　工作表：%s　有效记录：%d 条　异常行：%d 条"
            % (
                parsed["source_file"],
                parsed["sheet_name"],
                len(parsed["records"]),
                len(parsed["errors"]),
            )
        )
        summary.setObjectName("muted")
        root.addWidget(summary)
        form = QFormLayout()
        self.account_combo = QComboBox()
        accounts = ctx.master.list_entity("bank_account", active_only=True)
        match_index = -1
        account_no = str(meta.get("account_no") or "")
        for account in accounts:
            self.account_combo.addItem(
                "%s · %s" % (account["name"], account.get("account_no") or "无账号"),
                account["id"],
            )
            if account_no and account.get("account_no") == account_no:
                match_index = self.account_combo.count() - 1
        file_account_name = meta.get("account_name") or "导入银行账户"
        self.account_combo.addItem(
            "从文件创建银行账户 · %s · %s"
            % (file_account_name, account_no or "文件未提供账号"),
            "__create__",
        )
        if match_index >= 0:
            self.account_combo.setCurrentIndex(match_index)
        else:
            self.account_combo.setCurrentIndex(self.account_combo.count() - 1)
        form.addRow("入账银行账户 *", self.account_combo)
        root.addLayout(form)
        hint = QLabel(
            "交易流水号与账户相同视为已导入，重复记录会自动跳过；导入后的流水状态为已确认。"
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.table = DataTable(
            [
                ("txn_date", "交易日期", "text", 95),
                ("txn_time", "时间", "text", 75),
                ("debit_amount_cents", "借方支出", "money", 100),
                ("credit_amount_cents", "贷方收入", "money", 100),
                ("balance_cents", "余额", "money", 110),
                ("counterparty_name", "对方户名", "text", 180),
                ("record_status", "记录状态", "text", 85),
                ("summary", "摘要", "text", 150),
                ("remark", "备注", "text", 180),
                ("txn_serial", "交易流水号", "text", 130),
            ]
        )
        self.table.set_rows(parsed["records"][:50])
        root.addWidget(self.table, 1)
        if parsed["errors"]:
            error_text = QLabel(
                "异常行（不导入）："
                + "；".join(
                    "第%d行 %s" % (item["row"], item["error"])
                    for item in parsed["errors"][:5]
                )
            )
            error_text.setObjectName("muted")
            error_text.setWordWrap(True)
            root.addWidget(error_text)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Save).setText("开始导入")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._import)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _account_id(self):
        selected = self.account_combo.currentData()
        if selected != "__create__":
            return int(selected)
        meta = self.parsed.get("meta") or {}
        file_name = (meta.get("account_name") or "导入银行账户").strip()
        account_no = str(meta.get("account_no") or "").strip()
        name = file_name
        existing = self.ctx.master.list_entity("bank_account")
        if any(a["name"] == name for a in existing):
            suffix = account_no[-4:] if account_no else "文件"
            name = "%s · %s" % (file_name, suffix)
        return self.ctx.master.save_entity(
            "bank_account",
            {
                "name": name,
                "account_type": "银行",
                "owner": file_name,
                "account_no": account_no or None,
                "opening_balance": "0",
            },
        )

    def _import(self):
        try:
            account_id = self._account_id()
            result = self.ctx.bank_import.import_records(
                account_id, self.parsed
            )
            QMessageBox.information(
                self,
                "导入完成",
                "新增流水 %d 条，重复跳过 %d 条，生成草稿收支明细 %d 条%s"
                % (
                    result["inserted"],
                    result["skipped"],
                    result["entries_created"],
                    "；另有 %d 行异常未导入" % len(self.parsed["errors"])
                    if self.parsed["errors"]
                    else "",
                ),
            )
            self.accept()
        except Exception as exc:
            show_error(self, exc)

