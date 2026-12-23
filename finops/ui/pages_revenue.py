from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..money import ValidationError, cents_text
from .attachment_dialog import AttachmentDialog
from .widgets import (
    DataTable,
    FormDialog,
    PageHeader,
    button,
    confirm,
    connect_debounced_search,
    show_error,
)


def _money(cents):
    return "%.2f" % ((cents or 0) / 100.0)


def _contract_options(ctx, include_draft=False):
    return [
        (
            r["contract_no"]
            + " · "
            + (r.get("contract_name") or "未命名合同")
            + " · "
            + r["customer_name"],
            r["id"],
        )
        for r in ctx.contract.list_contracts()
        if include_draft or r["status"] != "draft"
    ]


class TripDialog(FormDialog):
    def __init__(self, ctx, trip=None, parent=None):
        self.ctx = ctx
        self.trip = trip or {}
        super().__init__("编辑出差单" if trip else "新增出差单", 840, parent)
        employees = ctx.master.list_entity("employee", active_only=True)
        self.add_combo(
            "employee_id",
            "出差员工 *",
            [(e["name"] + " · " + (e["department"] or ""), e["id"]) for e in employees],
            self.trip.get("employee_id"),
        )
        self.add_combo(
            "contract_id",
            "归属合同",
            [("暂不归属（仅草稿）", None)] + _contract_options(ctx),
            self.trip.get("contract_id"),
        )
        self.add_date("start_date", "出发日期 *", self.trip.get("start_date", ""))
        self.add_date("end_date", "返回日期 *", self.trip.get("end_date", ""))
        self.add_line("destination", "目的地", self.trip.get("destination", ""))
        self.add_line(
            "subsidy_per_day",
            "每日补助标准（元）",
            _money(self.trip.get("subsidy_per_day_cents", 0)),
        )
        self.add_text("remark", "备注", self.trip.get("remark", ""), 55)
        self.items = ctx.revenue.travel_items()
        self.expenses = QTableWidget(0, 4)
        self.expenses.setHorizontalHeaderLabels(["费用项目", "发生日期", "金额", "备注"])
        self.expenses.setMinimumHeight(150)
        self.expenses.verticalHeader().setVisible(False)
        self.root.addWidget(QLabel("费用明细（补助由系统自动生成）"))
        self.root.addWidget(self.expenses)
        row = QHBoxLayout()
        add = button("添加费用行")
        remove = button("删除所选行", danger=True)
        add.clicked.connect(self._add_row)
        remove.clicked.connect(self._remove_row)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        self.root.addLayout(row)
        if trip:
            for e in ctx.revenue.trip_expenses(trip["id"]):
                if e["item_name"] != "补助":
                    self._add_row(e)

    def _add_row(self, data=None):
        r = self.expenses.rowCount()
        self.expenses.insertRow(r)
        cb = QComboBox()
        for item in self.items:
            if item["name"] != "补助":
                cb.addItem(item["name"], item["id"])
        if data:
            idx = cb.findData(data["item_id"])
            if idx >= 0:
                cb.setCurrentIndex(idx)
        self.expenses.setCellWidget(r, 0, cb)
        self.expenses.setItem(r, 1, QTableWidgetItem((data or {}).get("expense_date", "")))
        self.expenses.setItem(r, 2, QTableWidgetItem(_money((data or {}).get("amount_cents", 0))))
        self.expenses.setItem(r, 3, QTableWidgetItem((data or {}).get("remark") or ""))

    def _remove_row(self):
        row = self.expenses.currentRow()
        if row >= 0:
            self.expenses.removeRow(row)

    def expense_values(self):
        result = []
        for r in range(self.expenses.rowCount()):
            cb = self.expenses.cellWidget(r, 0)
            result.append(
                {
                    "item_id": cb.currentData(),
                    "expense_date": (
                        self.expenses.item(r, 1).text() if self.expenses.item(r, 1) else ""
                    ),
                    "amount": (
                        self.expenses.item(r, 2).text() if self.expenses.item(r, 2) else ""
                    ),
                    "remark": (
                        self.expenses.item(r, 3).text() if self.expenses.item(r, 3) else ""
                    ),
                }
            )
        return result


class TravelPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "出差与差旅费用",
            "出差事实在系统内维护；草稿可暂不归属，财务确认前必须关联合同",
        )
        self.buttons = {}
        for text, primary, slot in (
            ("新增出差单", True, self._add),
            ("编辑草稿", False, self._edit),
            ("确认", False, self._confirm),
            ("删除草稿", False, self._delete),
            ("附件", False, self._attachments),
        ):
            b = header.add_action(button(text, primary, danger=text == "删除草稿"))
            b.clicked.connect(slot)
            self.buttons[text] = b
        can_edit = ctx.permissions.can("business.edit")
        can_confirm = ctx.permissions.can("financial.confirm")
        self.buttons["新增出差单"].setEnabled(can_edit)
        self.buttons["编辑草稿"].setEnabled(can_edit)
        self.buttons["删除草稿"].setEnabled(can_edit)
        self.buttons["确认"].setEnabled(can_confirm)
        self.buttons["附件"].setEnabled(can_edit)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("start_date", "开始", "text", 100),
                ("end_date", "结束", "text", 100),
                ("employee_name", "员工", "text", 100),
                ("destination", "目的地", "text", 130),
                ("contract_no", "归属合同", "text", 160),
                ("days", "天数", "int", 60),
                ("total_cents", "合计", "money", 110),
                ("attachment_count", "附件", "attachment", 60),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_trips(period=self.ctx.period())
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _add(self):
        if not self.ctx.master.list_entity("employee", active_only=True):
            QMessageBox.information(self, "提示", "请先维护员工")
            return
        dlg = TripDialog(self.ctx, parent=self)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_trip(
                d.values(), d.expense_values()
            )
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        if row["status"] != "draft":
            QMessageBox.information(self, "提示", "已确认出差单不能直接修改")
            return
        dlg = TripDialog(self.ctx, row, self)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_trip(
                d.values(), d.expense_values(), trip_id=row["id"]
            )
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.revenue.confirm_trip(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _attachments(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择出差单")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "travel",
            row["id"],
            "出差单 #%s · %s" % (row["id"], row["start_date"]),
            self,
        )
        dlg.exec()
        self.refresh()

    def _delete(self):
        row = self.table.selected_row()
        if row and confirm(self, "删除草稿", "确定删除该草稿出差单？"):
            try:
                self.ctx.revenue.delete_trip_draft(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class CostExpensePage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "成本费用",
            "维护公司和合同专属参考费用；这些费用不进入合同标准核算成本",
        )
        for text, primary, slot in (
            ("新增费用", True, self._add),
            ("编辑草稿", False, self._edit),
            ("确认", False, self._confirm),
            ("附件", False, self._attachments),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索摘要、费用类型、合同或供应商")
        self.search.setMaximumWidth(420)
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("expense_date", "日期", "text", 100),
                ("category_name", "业务类别", "text", 140),
                ("type_name", "费用类型", "text", 140),
                ("detail", "摘要", "text", 220),
                ("amount_cents", "金额", "money", 110),
                ("contract_no", "参考合同", "text", 140),
                ("attachment_count", "附件", "attachment", 60),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_cost_expenses()
        q = self.search.text().strip().lower()
        if q:
            rows = [
                r
                for r in rows
                if q
                in " ".join(
                    str(r.get(k) or "")
                    for k in ("detail", "type_name", "category_name", "contract_no", "supplier")
                ).lower()
            ]
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑成本费用" if row else "新增成本费用", 620, self)
        dlg.add_date("expense_date", "费用日期 *", row.get("expense_date", ""))
        cats = self.ctx.master.list_entity("expense_category", active_only=True)
        dlg.add_combo("category_id", "业务类别 *", [(c["name"], c["id"]) for c in cats], row.get("category_id"))
        types = self.ctx.master.list_entity("expense_type", active_only=True)
        dlg.add_combo("type_id", "费用类型 *", [(t["category_name"] + " / " + t["name"], t["id"]) for t in types], row.get("type_id"))
        dlg.add_line("detail", "摘要 *", row.get("detail", ""))
        dlg.add_line("amount", "金额 *", _money(row.get("amount_cents")))
        dlg.add_combo("contract_id", "参考合同（可不选）", [("公司级费用", None)] + _contract_options(self.ctx), row.get("contract_id"))
        dlg.add_line("supplier", "供应商/收款方", row.get("supplier", ""))
        dlg.add_line("department", "部门", row.get("department", ""))
        dlg.add_text("remark", "备注", row.get("remark", ""), 55)
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_cost_expense(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row or row["status"] != "draft":
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_cost_expense(
                d.values(), row["id"]
            )
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.revenue.confirm_cost_expense(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _attachments(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择成本费用")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "cost_expense",
            row["id"],
            "成本费用 · %s" % row["detail"],
            self,
        )
        dlg.exec()
        self.refresh()


class InvoicePage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("发票管理", "正常票必须关联合同；确认后通过红字或作废更正")
        for text, primary, slot in (
            ("新增发票", True, self._add),
            ("编辑草稿", False, self._edit),
            ("附件", False, self._attachments),
            ("确认", False, self._confirm),
            ("作废", False, self._void),
        ):
            b = header.add_action(button(text, primary, danger=text == "作废"))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("发票号、开票对象、合同号")
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("invoice_date", "开票日期", "text", 100),
                ("invoice_kind_name", "票据性质", "text", 85),
                ("invoice_type", "发票种类", "text", 80),
                ("invoice_code", "发票号", "text", 115),
                ("payment_status", "回款状态", "tag", 95),
                ("contract_no", "合同", "text", 140),
                ("contract_name", "合同名称", "text", 160),
                ("contract_type", "合同类型", "text", 80),
                ("issuer", "开票主体", "text", 170),
                ("counterparty", "开票对象", "text", 180),
                ("amount_incl_tax_cents", "含税", "money", 110),
                ("tax_amount_cents", "税额", "money", 90),
                ("amount_excl_tax_cents", "不含税", "money", 110),
                ("allocated_cents", "已核销", "money", 110),
                ("attachment_count", "附件", "attachment", 68),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.set_tag_style(
            "payment_status",
            {
                "已回款": ("#18794e", "#e7f4ef"),
                "部分回款": ("#b26a00", "#fff2d9"),
                "未回款": ("#c43c4a", "#fdebed"),
                "不适用": ("#697586", "#eef1f4"),
            },
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_invoices(self.search.text().strip())
        for r in rows:
            r["invoice_kind_name"] = "红字票" if r["invoice_kind"] == "red" else "正常票"
            r["status_name"] = {"draft": "草稿", "confirmed": "已确认", "void": "已作废"}.get(r["status"], r["status"])
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑发票" if row else "新增发票", 680, self)
        dlg.add_combo(
            "invoice_kind",
            "票据性质",
            [("正常票（蓝字）", "normal"), ("红字票", "red")],
            row.get("invoice_kind", "normal"),
        )
        dlg.add_combo(
            "invoice_type",
            "发票种类",
            [("普票", "普票"), ("专票", "专票")],
            row.get("invoice_type", "普票"),
        )
        dlg.add_combo("contract_id", "关联合同 *", _contract_options(self.ctx), row.get("contract_id"))
        dlg.add_line("original_invoice_id", "原发票 ID（红字时）", row.get("original_invoice_id", ""))
        dlg.add_date("invoice_date", "开票日期 *", row.get("invoice_date", ""))
        dlg.add_line("invoice_code", "发票号", row.get("invoice_code", ""))
        issuers = self.ctx.master.list_entity(
            "invoice_issuer", active_only=True
        )
        dlg.add_combo(
            "issuer_id",
            "开票主体 *",
            [(item["name"], item["id"]) for item in issuers],
            row.get("issuer_id"),
        )
        counterparties = []
        for item in self.ctx.master.list_entity(
            "customer", active_only=True
        ):
            counterparties.append(
                (
                    "客户｜"
                    + (item.get("invoice_title") or item["name"]),
                    "customer:%s" % item["id"],
                )
            )
        for item in self.ctx.master.list_entity(
            "partner", active_only=True
        ):
            counterparties.append(
                (
                    "代理公司｜"
                    + (item.get("invoice_title") or item["name"]),
                    "partner:%s" % item["id"],
                )
            )
        current_ref = None
        if row.get("counterparty_type") and row.get("counterparty_id"):
            current_ref = "%s:%s" % (
                row["counterparty_type"],
                row["counterparty_id"],
            )
        dlg.add_combo(
            "counterparty_ref",
            "开票对象 *",
            counterparties,
            current_ref,
        )
        dlg.add_line("item_name", "项目名称", row.get("item_name", ""))
        dlg.add_line("amount_incl_tax", "含税金额 *", _money(row.get("amount_incl_tax_cents")))
        rate = row.get("tax_rate_bp", 0) / 100.0 if row else 6
        dlg.add_line("tax_rate", "税率（%）", str(rate))
        dlg.add_line("tax_amount", "税额（留空自动计算）", _money(row.get("tax_amount_cents")) if row else "")
        dlg.add_combo("delivery_status", "交付状态", [("未送达", "未送达"), ("已送达", "已送达")], row.get("delivery_status", "未送达"))
        dlg.add_line("handler", "经办人", row.get("handler", ""))
        dlg.add_text("remark", "备注", row.get("remark", ""), 50)
        return dlg

    def _payload(self, dlg):
        data = dlg.values()
        ref = data.pop("counterparty_ref", None)
        if ref and ":" in str(ref):
            source_type, source_id = str(ref).split(":", 1)
            data["counterparty_type"] = source_type
            data["counterparty_id"] = int(source_id)
        return data

    def _add(self):
        if not self.ctx.master.list_entity("invoice_issuer", active_only=True):
            QMessageBox.information(
                self,
                "提示",
                "请先到“基础资料 → 开票主体”维护我方开票信息",
            )
            return
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_invoice(self._payload(d))
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row or row["status"] != "draft":
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_invoice(
                self._payload(d), row["id"]
            )
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.revenue.confirm_invoice(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _attachments(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择发票")
            return
        title = "发票 " + (row.get("invoice_code") or ("#%s" % row["id"]))
        dlg = AttachmentDialog(
            self.ctx, "invoice", row["id"], title, self
        )
        dlg.exec()
        self.refresh()

    def _void(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = FormDialog("作废发票", 440, self)
        dlg.add_line("reason", "作废原因 *", "")
        if dlg.save_with(
            lambda d: self.ctx.revenue.void_invoice(
                row["id"], d.value("reason")
            )
        ):
            self.refresh()


class PaymentPlanPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("付款计划", "按合同维护计划节点；逾期为派生结果，不手工填写")
        for text, primary, slot in (
            ("新增计划", True, self._add),
            ("编辑", False, self._edit),
            ("删除", False, self._delete),
        ):
            b = header.add_action(button(text, primary, danger=text == "删除"))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("seq", "期次", "int", 55),
                ("name", "节点", "text", 140),
                ("ratio_text", "付款比例", "text", 90),
                ("planned_amount_cents", "计划金额", "money", 120),
                ("planned_date", "计划日期", "text", 110),
                ("allocated_cents", "已核销", "money", 120),
                ("status", "状态", "text", 100),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_plans()
        for r in rows:
            r["ratio_text"] = (
                ("%g%%" % (int(r["ratio_bp"]) / 100.0))
                if r.get("ratio_bp") is not None
                else "自定义"
            )
            r["status"] = "已收" if r["allocated_cents"] >= r["planned_amount_cents"] and r["planned_amount_cents"] else ("部分收" if r["allocated_cents"] else "未收")
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑付款计划" if row else "新增付款计划", 560, self)
        dlg.add_combo("contract_id", "合同 *", _contract_options(self.ctx), row.get("contract_id"))
        dlg.add_line("seq", "期次 *", row.get("seq", "1"))
        dlg.add_line("name", "节点名称 *", row.get("name", ""))
        ratio = row.get("ratio_bp")
        dlg.add_line(
            "ratio",
            "付款比例（%）",
            ("%g" % (int(ratio) / 100.0)) if ratio is not None else "",
            "例如 30 表示 30%",
        )
        dlg.add_line(
            "planned_amount",
            "计划金额",
            _money(row.get("planned_amount_cents")),
            "填写比例后可留空，系统自动算",
        )
        dlg.add_date("planned_date", "计划日期", row.get("planned_date", ""))
        dlg.add_line("remark", "备注", row.get("remark", ""))
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_plan(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_plan(d.values(), row["id"])
        ):
            self.refresh()

    def _delete(self):
        row = self.table.selected_row()
        if row and confirm(self, "删除付款计划", "确定删除该付款计划？"):
            try:
                self.ctx.revenue.delete_plan(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class ReceiptPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("回款登记", "登记实际到账；核销在回款核销页面分配")
        for text, primary, slot in (
            ("新增回款", True, self._add),
            ("编辑草稿", False, self._edit),
            ("确认", False, self._confirm),
            ("附件", False, self._attachments),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索回款单号、合同、付款方或银行参考号")
        self.search.setMaximumWidth(420)
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("receipt_no", "回款单号", "text", 120),
                ("receipt_date", "到账日期", "text", 100),
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("account_name", "账户", "text", 120),
                ("counterparty", "付款方", "text", 180),
                ("amount_cents", "回款金额", "money", 120),
                ("allocated_cents", "已核销", "money", 120),
                ("refunded_cents", "已退款", "money", 110),
                ("attachment_count", "附件", "attachment", 60),
                ("status_name", "状态", "text", 80),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_receipts(self.search.text().strip())
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑回款" if row else "新增回款", 560, self)
        dlg.add_line("receipt_no", "回款单号 *", row.get("receipt_no", ""))
        dlg.add_date("receipt_date", "到账日期 *", row.get("receipt_date", ""))
        dlg.add_combo("contract_id", "合同", [("未指定合同/预收款", None)] + _contract_options(self.ctx), row.get("contract_id"))
        accounts = self.ctx.master.list_entity("bank_account", active_only=True)
        dlg.add_combo("account_id", "到账账户", [("未指定", None)] + [(a["name"], a["id"]) for a in accounts], row.get("account_id"))
        dlg.add_line("amount", "回款金额 *", _money(row.get("amount_cents")))
        dlg.add_line("counterparty", "付款方", row.get("counterparty", ""))
        dlg.add_line("bank_ref", "银行参考号", row.get("bank_ref", ""))
        dlg.add_text("remark", "备注", row.get("remark", ""), 55)
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_receipt(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row or row["status"] != "draft":
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_receipt(
                d.values(), row["id"]
            )
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.revenue.confirm_receipt(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _attachments(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择回款")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "receipt",
            row["id"],
            "回款 " + row["receipt_no"],
            self,
        )
        dlg.exec()
        self.refresh()


class AllocationDialog(QDialog):
    def __init__(self, ctx, receipts, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.receipts = {r["id"]: r for r in receipts}
        self.targets = None
        self.setWindowTitle("新增回款核销")
        self.setMinimumWidth(650)
        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        self.receipt_combo = QComboBox()
        for receipt in receipts:
            available = self._receipt_available(receipt)
            self.receipt_combo.addItem(
                "%s · 到账 %s 元 · 待分配 %s 元"
                % (
                    receipt["receipt_no"],
                    cents_text(receipt["amount_cents"]),
                    cents_text(available),
                ),
                receipt["id"],
            )
        form.addRow("回款 *", self.receipt_combo)
        self.contract_combo = QComboBox()
        contracts = [
            c
            for c in ctx.contract.list_contracts()
            if c["status"] != "draft"
        ]
        for contract in contracts:
            self.contract_combo.addItem(
                "%s · %s · %s"
                % (
                    contract["contract_no"],
                    contract.get("contract_name") or "未命名合同",
                    contract.get("contract_type") or "无类型",
                ),
                contract["id"],
            )
        form.addRow("所属合同 *", self.contract_combo)
        self.type_combo = QComboBox()
        form.addRow("分配到 *", self.type_combo)
        self.target_combo = QComboBox()
        form.addRow("目标记录 *", self.target_combo)
        self.amount = QLineEdit()
        self.amount.setPlaceholderText("核销金额")
        form.addRow("核销金额 *", self.amount)
        root.addLayout(form)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Save).setText("确认核销")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.receipt_combo.currentIndexChanged.connect(self._receipt_changed)
        self.contract_combo.currentIndexChanged.connect(self._contract_changed)
        self.type_combo.currentIndexChanged.connect(self._type_changed)
        self.target_combo.currentIndexChanged.connect(self._target_changed)
        self._receipt_changed()

    @staticmethod
    def _receipt_available(receipt):
        return max(
            0,
            int(receipt["amount_cents"] or 0)
            - int(receipt.get("allocated_cents") or 0)
            - int(receipt.get("refunded_cents") or 0),
        )

    def _receipt_changed(self, *args):
        receipt = self.receipts.get(self.receipt_combo.currentData())
        if not receipt:
            return
        fixed_contract = receipt.get("contract_id")
        idx = self.contract_combo.findData(fixed_contract) if fixed_contract else -1
        if idx >= 0:
            self.contract_combo.blockSignals(True)
            self.contract_combo.setCurrentIndex(idx)
            self.contract_combo.blockSignals(False)
        self.contract_combo.setEnabled(not bool(fixed_contract))
        self._contract_changed()

    def _contract_changed(self, *args):
        contract_id = self.contract_combo.currentData()
        if not contract_id:
            self.type_combo.clear()
            self.target_combo.clear()
            return
        try:
            self.targets = self.ctx.revenue.allocation_targets(contract_id)
        except Exception as exc:
            self.targets = None
            self.hint.setText(str(exc))
            return
        self.type_combo.blockSignals(True)
        self.type_combo.clear()
        if self.targets["contract_remaining_cents"] > 0:
            self.type_combo.addItem("合同整体", "contract")
        if self.targets["plans"]:
            self.type_combo.addItem("回款计划", "plan")
        if self.targets["invoices"]:
            self.type_combo.addItem("发票", "invoice")
        self.type_combo.blockSignals(False)
        self._type_changed()

    def _type_changed(self, *args):
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        target_type = self.type_combo.currentData()
        if target_type == "contract" and self.targets:
            self.target_combo.addItem(
                "合同整体 · 待分配 %s 元"
                % cents_text(self.targets["contract_remaining_cents"]),
                self.contract_combo.currentData(),
            )
        elif target_type == "plan" and self.targets:
            for plan in self.targets["plans"]:
                self.target_combo.addItem(
                    "第%d期 · %s · 待分配 %s 元"
                    % (
                        plan["seq"],
                        plan["name"],
                        cents_text(plan["remaining_cents"]),
                    ),
                    plan["id"],
                )
        elif target_type == "invoice" and self.targets:
            for invoice in self.targets["invoices"]:
                self.target_combo.addItem(
                    "%s · %s · 待分配 %s 元"
                    % (
                        invoice.get("invoice_code") or "无票号",
                        invoice.get("invoice_date") or "",
                        cents_text(invoice["remaining_cents"]),
                    ),
                    invoice["id"],
                )
        self.target_combo.blockSignals(False)
        self._target_changed()

    def _current_remaining(self):
        receipt = self.receipts.get(self.receipt_combo.currentData())
        if not receipt:
            return 0
        available = self._receipt_available(receipt)
        if not self.targets:
            return 0
        target_type = self.type_combo.currentData()
        target_id = self.target_combo.currentData()
        if not target_type or target_id is None:
            return 0
        if target_type == "contract":
            return min(available, self.targets["contract_remaining_cents"])
        if target_type == "plan":
            target = next(
                (p for p in self.targets["plans"] if p["id"] == target_id),
                None,
            )
        else:
            target = next(
                (
                    i
                    for i in self.targets["invoices"]
                    if i["id"] == target_id
                ),
                None,
            )
        return min(available, target["remaining_cents"]) if target else available

    def _target_changed(self, *args):
        remaining = self._current_remaining()
        if remaining > 0:
            self.amount.setText(_money(remaining))
            self.hint.setText("系统已按回款待分配余额和目标未收余额自动填入可核销上限，可改小。")
        else:
            self.amount.clear()
            self.hint.setText("当前没有可核销余额或可分配目标。")

    def _save(self):
        receipt_id = self.receipt_combo.currentData()
        contract_id = self.contract_combo.currentData()
        target_type = self.type_combo.currentData()
        target_id = self.target_combo.currentData()
        if not receipt_id or not contract_id or not target_type or not target_id:
            QMessageBox.information(self, "提示", "请完整选择回款、合同和核销目标")
            return
        try:
            self.ctx.revenue.allocate_receipt(
                receipt_id,
                contract_id,
                target_type,
                target_id,
                self.amount.text(),
            )
            self.accept()
        except Exception as exc:
            show_error(self, exc)


class AllocationPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("回款核销", "一笔回款可分多次核销到合同、付款计划或发票，不能超过可核销余额")
        add = header.add_action(button("新增核销", True))
        reverse = header.add_action(button("撤销所选", danger=True))
        add.clicked.connect(self._add)
        reverse.clicked.connect(self._reverse)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("receipt_no", "回款单", "text", 130),
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("target_type_name", "核销类型", "text", 100),
                ("target_name", "核销目标", "text", 190),
                ("amount_cents", "核销金额", "money", 120),
                ("status_name", "状态", "text", 90),
                ("created_at", "创建时间", "text", 150),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_allocations()
        for r in rows:
            r["target_type_name"] = {"invoice": "发票", "plan": "付款计划", "contract": "合同"}.get(r["target_type"], r["target_type"])
            r["status_name"] = "有效" if r["status"] == "active" else "已撤销"
        self.table.set_rows(rows)

    def _add(self):
        receipts = [
            r
            for r in self.ctx.revenue.list_receipts()
            if r["status"] == "confirmed"
            and r["amount_cents"]
            - r["allocated_cents"]
            - r["refunded_cents"]
            > 0
        ]
        if not receipts:
            QMessageBox.information(self, "提示", "没有尚有余额的已确认回款")
            return
        dlg = AllocationDialog(self.ctx, receipts, self)
        if dlg.exec():
            self.refresh()

    def _reverse(self):
        row = self.table.selected_row()
        if row and row["status"] == "active" and confirm(self, "撤销核销", "撤销后原回款恢复可核销余额，确定继续？"):
            try:
                self.ctx.revenue.reverse_allocation(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class RevenueRecognitionPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("收入确认", "开票不等于收入；这里按期间确认不含税经营收入")
        for text, primary, slot in (
            ("新增确认", True, self._add),
            ("编辑草稿", False, self._edit),
            ("确认", False, self._confirm),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("period", "期间", "text", 90),
                ("contract_no", "合同", "text", 150),
                ("amount_excl_tax_cents", "确认收入", "money", 120),
                ("basis", "确认依据", "text", 260),
                ("status_name", "状态", "text", 80),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_revenue(self.ctx.period())
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑收入确认" if row else "新增收入确认", 560, self)
        dlg.add_combo("contract_id", "合同 *", _contract_options(self.ctx), row.get("contract_id"))
        dlg.add_period("period", "期间 *", row.get("period", self.ctx.period()))
        dlg.add_line("amount_excl_tax", "不含税收入 *", _money(row.get("amount_excl_tax_cents")))
        dlg.add_text("basis", "确认依据 *", row.get("basis", ""), 65)
        dlg.add_text("remark", "备注", row.get("remark", ""), 50)
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_revenue(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row or row["status"] != "draft":
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_revenue(d.values(), row["id"])
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.revenue.confirm_revenue(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class RefundPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("退款管理", "退款必须关联原回款；确认后减少回款可核销余额")
        for text, primary, slot in (
            ("新增退款", True, self._add),
            ("确认", False, self._confirm),
            ("附件", False, self._attachments),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("refund_no", "退款单号", "text", 120),
                ("refund_date", "退款日期", "text", 100),
                ("receipt_no", "原回款单", "text", 120),
                ("account_name", "退款账户", "text", 130),
                ("amount_cents", "退款金额", "money", 120),
                ("reason", "原因", "text", 260),
                ("attachment_count", "附件", "attachment", 60),
                ("status_name", "状态", "text", 80),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.revenue.list_refunds()
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)

    def _add(self):
        receipts = [r for r in self.ctx.revenue.list_receipts() if r["status"] == "confirmed"]
        if not receipts:
            QMessageBox.information(self, "提示", "没有已确认回款")
            return
        dlg = FormDialog("新增退款", 580, self)
        dlg.add_line("refund_no", "退款单号 *", "")
        dlg.add_combo("receipt_id", "原回款 *", [(r["receipt_no"] + " · 可退约 " + cents_text(max(0, r["amount_cents"] - r["allocated_cents"] - r["refunded_cents"])), r["id"]) for r in receipts])
        dlg.add_date("refund_date", "退款日期 *", "")
        dlg.add_line("amount", "退款金额 *", "")
        accounts = self.ctx.master.list_entity("bank_account", active_only=True)
        dlg.add_combo("account_id", "退款账户", [("未指定", None)] + [(a["name"], a["id"]) for a in accounts])
        dlg.add_text("reason", "退款原因 *", "", 65)
        if dlg.save_with(
            lambda d: self.ctx.revenue.save_refund(d.values())
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.revenue.confirm_refund(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _attachments(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择退款")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "refund",
            row["id"],
            "退款 " + row["refund_no"],
            self,
        )
        dlg.exec()
        self.refresh()

