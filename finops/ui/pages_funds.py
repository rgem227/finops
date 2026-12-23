from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..money import cents_text
from .bank_import_dialog import BankImportDialog
from .widgets import (
    DataTable,
    FormDialog,
    KpiCard,
    PageHeader,
    button,
    confirm,
    connect_debounced_search,
    show_error,
)


def _money(cents):
    return "%.2f" % ((cents or 0) / 100.0)


class FundsOverviewPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("资金总览", "账户余额、当期收支和未匹配银行流水"))
        grid = QGridLayout()
        self.income = KpiCard("本期确认收入")
        self.expense = KpiCard("本期确认支出")
        self.net = KpiCard("本期收支净额")
        self.unmatched = KpiCard("未匹配流水")
        for i, c in enumerate((self.income, self.expense, self.net, self.unmatched)):
            grid.addWidget(c, 0, i)
        root.addLayout(grid)
        self.accounts = DataTable(
            [
                ("name", "账户", "text", 180),
                ("opening_balance_cents", "期初余额", "money", 130),
                ("movement_cents", "累计流水变动", "money", 140),
                ("balance_cents", "当前余额", "money", 130),
            ]
        )
        root.addWidget(self.accounts, 1)

    def refresh(self, *args):
        d = self.ctx.funds.overview(self.ctx.period())
        income = d["ledger"]["income_cents"]
        expense = d["ledger"]["expense_cents"]
        self.income.set_value(cents_text(income) + " 元")
        self.expense.set_value(cents_text(expense) + " 元")
        self.net.set_value(
            cents_text(income - expense) + " 元",
            level="good" if income >= expense else "danger",
        )
        self.unmatched.set_value(
            str(d["unmatched"]["n"]) + " 笔",
            "涉及金额 " + cents_text(d["unmatched"]["amount_cents"]) + " 元",
            "warning" if d["unmatched"]["n"] else "default",
        )
        self.accounts.set_rows(d["accounts"])


class BankFlowPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "银行流水",
            "支持银行对账单 .xls / .xlsx 导入，也可在系统内手工维护",
        )
        for text, primary, slot in (
            ("导入流水", True, self._import_file),
            ("下载模板", False, self._download_template),
            ("新增流水", False, self._add),
            ("编辑草稿", False, self._edit),
            ("确认", False, self._confirm),
            ("一键确认", False, self._confirm_all),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索摘要、对方户名或银行流水号")
        self.search.setMaximumWidth(420)
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("txn_date", "交易日期", "text", 100),
                ("txn_time", "时间", "text", 75),
                ("account_name", "账户", "text", 120),
                ("record_status", "记录状态", "text", 85),
                ("summary", "摘要", "text", 240),
                ("remark", "备注", "text", 220),
                ("counterparty_name", "对方户名", "text", 160),
                ("debit_amount_cents", "支出", "money", 110),
                ("credit_amount_cents", "收入", "money", 110),
                ("matched_cents", "已匹配", "money", 110),
                ("status_name", "状态", "text", 80),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.funds.list_bank_flows()
        q = self.search.text().strip().lower()
        if q:
            rows = [
                r
                for r in rows
                if q
                in " ".join(
                    str(r.get(k) or "")
                    for k in (
                        "summary",
                        "remark",
                        "record_status",
                        "counterparty_name",
                        "txn_serial",
                        "account_name",
                    )
                ).lower()
            ]
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _download_template(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存银行流水导入模板",
            "银行流水导入模板.xlsx",
            "Excel 工作簿 (*.xlsx)",
        )
        if not path:
            return
        try:
            saved = self.ctx.bank_import.write_template(path)
            QMessageBox.information(
                self, "模板已保存", "银行流水导入模板已保存到：\n%s" % saved
            )
        except Exception as exc:
            show_error(self, exc)

    def _import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择银行流水文件",
            "",
            "银行流水 (*.xls *.xlsx)",
        )
        if not path:
            return
        try:
            parsed = self.ctx.bank_import.parse_file(path)
            if not parsed["records"]:
                QMessageBox.information(
                    self, "没有可导入记录", "文件中未找到有效银行流水"
                )
                return
            dlg = BankImportDialog(self.ctx, parsed, self)
            if dlg.exec():
                self.refresh()
        except Exception as exc:
            show_error(self, exc)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑银行流水" if row else "新增银行流水", 620, self)
        accounts = self.ctx.master.list_entity("bank_account", active_only=True)
        dlg.add_combo("account_id", "银行账户 *", [(a["name"], a["id"]) for a in accounts], row.get("account_id"))
        dlg.add_date("txn_date", "交易日期 *", row.get("txn_date", ""))
        dlg.add_line("txn_time", "交易时间", row.get("txn_time", ""), "HH:MM:SS")
        dlg.add_line("debit_amount", "支出金额", _money(row.get("debit_amount_cents")))
        dlg.add_line("credit_amount", "收入金额", _money(row.get("credit_amount_cents")))
        dlg.add_line("balance", "账户余额", _money(row.get("balance_cents")) if row.get("balance_cents") is not None else "")
        dlg.add_line("counterparty_name", "对方户名", row.get("counterparty_name", ""))
        dlg.add_line("counterparty_account", "对方账号", row.get("counterparty_account", ""))
        dlg.add_line("counterparty_bank", "对方开户行", row.get("counterparty_bank", ""))
        dlg.add_combo(
            "record_status",
            "记录状态",
            [("正常", "正常"), ("异常", "异常"), ("其他", "其他")],
            row.get("record_status") or "正常",
        )
        dlg.add_line("txn_serial", "银行流水号", row.get("txn_serial", ""))
        dlg.add_line("voucher_no", "传票序号", row.get("voucher_no", ""))
        dlg.add_line("summary", "摘要", row.get("summary", ""))
        dlg.add_line("remark", "备注", row.get("remark", ""))
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.funds.save_bank_flow(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row or row["status"] != "draft":
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.funds.save_bank_flow(
                d.values(), row["id"]
            )
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.funds.confirm_bank_flow(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _confirm_all(self):
        ids = [
            row["id"]
            for row in self.table._rows
            if row["status"] == "draft"
        ]
        if not ids:
            QMessageBox.information(
                self, "提示", "当前筛选结果中没有草稿银行流水"
            )
            return
        if not confirm(
            self,
            "一键确认银行流水",
            "确认当前筛选结果中的 %d 条草稿流水？确认后将自动生成草稿收支明细。"
            % len(ids),
        ):
            return
        try:
            count = self.ctx.funds.confirm_bank_flows(ids)
            self.refresh()
            QMessageBox.information(
                self, "确认完成", "已确认 %d 条银行流水" % count
            )
        except Exception as exc:
            show_error(self, exc)


class LedgerPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("收支明细", "收支使用方向和单列金额；已确认记录不可直接删除")
        for text, primary, slot in (
            ("新增收支", True, self._add),
            ("编辑草稿", False, self._edit),
            ("确认", False, self._confirm),
            ("一键确认", False, self._confirm_all),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索摘要、往来方、合同号或凭证号")
        connect_debounced_search(self.search, self.refresh)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.direction_filter = QComboBox()
        self.direction_filter.setFixedWidth(150)
        self.direction_filter.addItem("全部收支", "")
        self.direction_filter.addItem("收入", "收入")
        self.direction_filter.addItem("支出", "支出")
        self.direction_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.direction_filter)
        root.addLayout(filters)
        self.table = DataTable(
            [
                ("entry_date", "日期", "text", 100),
                ("direction", "方向", "text", 70),
                ("summary", "摘要", "text", 300),
                ("account_name", "账户", "text", 250),
                ("contract_no", "合同", "text", 180),
                ("amount_cents", "金额", "money", 130),
                ("status_name", "状态", "text", 80),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.funds.list_ledger(
            direction=self.direction_filter.currentData() or ""
        )
        q = self.search.text().strip().lower()
        if q:
            rows = [
                r
                for r in rows
                if q
                in " ".join(
                    str(r.get(k) or "")
                    for k in ("summary", "counterparty", "contract_no", "voucher_no")
                ).lower()
            ]
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑收支明细" if row else "新增收支明细", 580, self)
        dlg.add_date("entry_date", "发生日期 *", row.get("entry_date", ""))
        dlg.add_combo("direction", "方向", [("收入", "收入"), ("支出", "支出")], row.get("direction"))
        dlg.add_line("summary", "摘要 *", row.get("summary", ""))
        dlg.add_line("amount", "金额 *", _money(row.get("amount_cents")))
        accounts = self.ctx.master.list_entity("bank_account", active_only=True)
        dlg.add_combo("account_id", "账户", [("未指定", None)] + [(a["name"], a["id"]) for a in accounts], row.get("account_id"))
        contracts = self.ctx.contract.list_contracts()
        dlg.add_combo("contract_id", "关联合同", [("不关联", None)] + [(c["contract_no"] + " · " + c["customer_name"], c["id"]) for c in contracts], row.get("contract_id"))
        dlg.add_line("voucher_no", "凭证号", row.get("voucher_no", ""))
        dlg.add_line("counterparty", "往来方", row.get("counterparty", ""))
        dlg.add_text("remark", "备注", row.get("remark", ""), 55)
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.funds.save_ledger(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row or row["status"] != "draft":
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.funds.save_ledger(d.values(), row["id"])
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.funds.confirm_ledger(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _confirm_all(self):
        ids = [
            row["id"]
            for row in self.table._rows
            if row["status"] == "draft"
        ]
        if not ids:
            QMessageBox.information(
                self, "提示", "当前筛选结果中没有草稿收支明细"
            )
            return
        if not confirm(
            self,
            "一键确认收支明细",
            "确认当前筛选结果中的 %d 条草稿收支明细？"
            % len(ids),
        ):
            return
        try:
            count = self.ctx.funds.confirm_ledgers(ids)
            self.refresh()
            QMessageBox.information(
                self, "确认完成", "已确认 %d 条收支明细" % count
            )
        except Exception as exc:
            show_error(self, exc)


class ReconciliationPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "匹配核对",
            "系统自动列出候选，财务人工确认银行流水与收支明细、回款或退款的匹配关系",
        )
        auto_button = header.add_action(button("一键确认高可信", True))
        confirm_button = header.add_action(button("确认所选匹配", False))
        remove = header.add_action(button("撤销所选匹配", danger=True))
        auto_button.clicked.connect(self._confirm_auto)
        confirm_button.clicked.connect(self._confirm)
        remove.clicked.connect(self._remove)
        root.addWidget(header)
        self.tabs = QTabWidget()
        self.candidate_table = DataTable(
            [
                ("txn_date", "交易日", "text", 100),
                ("account_name", "银行账户", "text", 160),
                ("counterparty_name", "对方户名", "text", 160),
                ("bank_summary", "流水摘要", "text", 220),
                ("direction", "方向", "text", 70),
                ("flow_amount_cents", "流水余额", "money", 110),
                ("target_type_name", "候选类型", "text", 110),
                ("target_name", "候选记录", "text", 240),
                ("suggested_amount_cents", "建议金额", "money", 110),
                ("confidence", "可信度", "tag", 75),
                ("reason", "匹配理由", "text", 260),
            ],
            summary_keys=[],
        )
        self.candidate_table.set_tag_style(
            "confidence",
            {"高": ("#18794e", "#e7f4ef"), "中": ("#b26a00", "#fff2d9")},
        )
        self.matched_table = DataTable(
            [
                ("txn_date", "交易日", "text", 100),
                ("account_name", "银行账户", "text", 160),
                ("bank_summary", "流水摘要", "text", 220),
                ("target_type_name", "业务类型", "text", 110),
                ("target_name", "业务记录", "text", 260),
                ("amount_cents", "匹配金额", "money", 120),
                ("status_name", "状态", "text", 80),
                ("remark", "匹配说明", "text", 240),
            ]
        )
        self.tabs.addTab(self.candidate_table, "待匹配候选")
        self.tabs.addTab(self.matched_table, "已匹配记录")
        root.addWidget(self.tabs, 1)

    def refresh(self, *args):
        candidates = self.ctx.funds.match_candidates()
        matched_rows = self.ctx.funds.list_links()
        for r in matched_rows:
            r["target_type_name"] = {"receipt": "回款", "refund": "退款", "ledger": "收支"}.get(r["target_type"], r["target_type"])
            r["status_name"] = "有效" if r["status"] == "active" else "已撤销"
        self.candidate_table.set_rows(candidates)
        self.matched_table.set_rows(matched_rows)
        self.tabs.setTabText(0, "待匹配候选 (%d)" % len(candidates))
        self.tabs.setTabText(1, "已匹配记录 (%d)" % len(matched_rows))

    def _confirm(self):
        if self.tabs.currentWidget() is not self.candidate_table:
            QMessageBox.information(
                self, "提示", "请先在“待匹配候选”中选择一条候选"
            )
            return
        row = self.candidate_table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择一条待匹配候选")
            return
        if not confirm(
            self,
            "确认匹配",
            "将银行流水与“%s”匹配 %s 元？"
            % (row["target_name"], cents_text(row["suggested_amount_cents"])),
        ):
            return
        try:
            self.ctx.funds.link_bank(
                row["bank_flow_id"],
                row["target_type"],
                row["target_id"],
                cents_text(row["suggested_amount_cents"]),
                row["reason"],
            )
            self.refresh()
        except Exception as exc:
            show_error(self, exc)

    def _confirm_auto(self):
        high = [
            row
            for row in self.candidate_table._rows
            if row.get("confidence") == "高"
        ]
        if not high:
            QMessageBox.information(
                self, "提示", "当前没有高可信待匹配候选"
            )
            return
        if not confirm(
            self,
            "一键确认高可信候选",
            "将确认当前列表中的 %d 条高可信候选；中可信候选仍需逐条人工确认。"
            % len(high),
        ):
            return
        try:
            result = self.ctx.funds.confirm_high_confidence_candidates()
            self.refresh()
            QMessageBox.information(
                self,
                "批量确认完成",
                "已确认 %d 条，跳过 %d 条"
                % (result["confirmed"], result["skipped"]),
            )
        except Exception as exc:
            show_error(self, exc)

    def _remove(self):
        if self.tabs.currentWidget() is not self.matched_table:
            QMessageBox.information(
                self, "提示", "请先切换到“已匹配记录”并选择记录"
            )
            return
        row = self.matched_table.selected_row()
        if row and row["status"] == "active" and confirm(self, "撤销匹配", "确定撤销该匹配关系？"):
            try:
                self.ctx.funds.unlink(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

