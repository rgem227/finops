from __future__ import annotations

import datetime as dt

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..money import ValidationError
from .widgets import (
    DataTable,
    FormDialog,
    PageHeader,
    button,
    confirm,
    connect_debounced_search,
    show_error,
)


STATUS_TEXT = {1: "启用", 0: "停用"}


class CustomerPage(QWidget):
    title = "客户管理"

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("客户管理", "客户是合同和开票的归属对象；有历史引用时只停用不删除")
        add = header.add_action(button("新增客户", True))
        edit = header.add_action(button("编辑"))
        toggle = header.add_action(button("启用/停用"))
        add.clicked.connect(self._add)
        edit.clicked.connect(self._edit)
        toggle.clicked.connect(self._toggle)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索客户名称、税号、联系人、开票或银行信息")
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("name", "客户名称", "text", 230),
                ("tax_no", "税号", "text", 180),
                ("contact", "联系人", "text", 100),
                ("phone", "电话", "text", 130),
                ("invoice_title", "开票抬头", "text", 200),
                ("invoice_address", "开票地址", "text", 190),
                ("invoice_phone", "开票电话", "text", 120),
                ("bank_name", "开户银行", "text", 170),
                ("bank_account", "银行账号", "text", 180),
                ("region", "地区", "text", 130),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        q = self.search.text().strip()
        rows = self.ctx.master.list_entity("customer", search=q)
        for r in rows:
            r["status_name"] = STATUS_TEXT[r["is_active"]]
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        dlg = FormDialog("编辑客户" if row else "新增客户", 560, self)
        dlg.add_line("name", "客户名称 *", row["name"] if row else "")
        dlg.add_line("tax_no", "纳税人识别号", row["tax_no"] if row else "")
        dlg.add_line("contact", "联系人", row["contact"] if row else "")
        dlg.add_line("phone", "电话", row["phone"] if row else "")
        dlg.add_line(
            "invoice_title",
            "开票抬头",
            row.get("invoice_title") if row else "",
        )
        dlg.add_line(
            "invoice_address",
            "开票地址",
            row.get("invoice_address") if row else "",
        )
        dlg.add_line(
            "invoice_phone",
            "开票电话",
            row.get("invoice_phone") if row else "",
        )
        dlg.add_line(
            "bank_name", "开户银行", row.get("bank_name") if row else ""
        )
        dlg.add_line(
            "bank_account",
            "银行账号",
            row.get("bank_account") if row else "",
        )
        dlg.add_line("region", "地区", row["region"] if row else "")
        dlg.add_text("remark", "备注", row["remark"] if row else "", 70)

        def validate():
            if not dlg.value("name"):
                raise ValidationError("客户名称不能为空")

        dlg.validate = validate
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity("customer", d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择客户")
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "customer", d.values(), row["id"]
            )
        ):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择客户")
            return
        try:
            self.ctx.master.set_active("customer", row["id"], not bool(row["is_active"]))
            self.refresh()
        except Exception as exc:
            show_error(self, exc)


class PartnerPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("代理公司", "默认提成仅做新合同预填，真实规则始终以合同为准")
        for text, primary, slot in (
            ("新增代理公司", True, self._add),
            ("编辑", False, self._edit),
            ("启用/停用", False, self._toggle),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索代理公司名称、联系人、税号、开票或银行信息")
        self.search.setMaximumWidth(420)
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("name", "代理公司", "text", 260),
                ("contact", "联系人", "text", 110),
                ("phone", "电话", "text", 130),
                ("tax_no", "税号", "text", 180),
                ("invoice_title", "开票抬头", "text", 220),
                ("invoice_address", "开票地址", "text", 190),
                ("invoice_phone", "开票电话", "text", 120),
                ("bank_name", "开户银行", "text", 170),
                ("bank_account", "银行账号", "text", 180),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.master.list_entity("partner")
        q = self.search.text().strip().lower()
        if q:
            rows = [
                r
                for r in rows
                if q
                in " ".join(
                    str(r.get(k) or "")
                    for k in (
                        "name",
                        "contact",
                        "phone",
                        "tax_no",
                        "invoice_title",
                        "invoice_address",
                        "invoice_phone",
                        "bank_name",
                        "bank_account",
                    )
                ).lower()
            ]
        for r in rows:
            r["status_name"] = STATUS_TEXT[r["is_active"]]
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑代理公司" if row else "新增代理公司", 560, self)
        dlg.add_line("name", "代理公司 *", row.get("name", ""))
        dlg.add_line("tax_no", "纳税人识别号", row.get("tax_no", ""))
        dlg.add_line("contact", "联系人", row.get("contact", ""))
        dlg.add_line("phone", "电话", row.get("phone", ""))
        dlg.add_line(
            "invoice_title", "开票抬头", row.get("invoice_title", "")
        )
        dlg.add_line(
            "invoice_address",
            "开票地址",
            row.get("invoice_address", ""),
        )
        dlg.add_line(
            "invoice_phone", "开票电话", row.get("invoice_phone", "")
        )
        dlg.add_line(
            "bank_name", "开户银行", row.get("bank_name", "")
        )
        dlg.add_line(
            "bank_account", "银行账号", row.get("bank_account", "")
        )
        dlg.add_combo(
            "default_commission_type",
            "默认提成方式",
            [("无提成", "none"), ("按比例", "rate"), ("固定金额", "amount")],
            row.get("default_commission_type", "none"),
        )
        rate = row.get("default_commission_rate_bp", 0)
        dlg.add_line(
            "default_commission_rate",
            "默认比例（%）",
            ("%s" % (rate / 100.0)) if rate else "",
        )
        if row.get("default_commission_amount_cents"):
            amount = "%.2f" % (row["default_commission_amount_cents"] / 100.0)
        else:
            amount = ""
        dlg.add_line("default_commission_amount", "默认固定金额", amount)
        dlg.add_text("remark", "备注", row.get("remark", ""), 65)
        return dlg

    def _data(self, dlg):
        data = dlg.values()
        try:
            data["default_commission_rate_bp"] = int(
                float(data.get("default_commission_rate") or 0) * 100
            )
        except ValueError:
            raise ValidationError("默认提成比例格式无效")
        return data

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity("partner", self._data(d))
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择代理公司")
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "partner", self._data(d), row["id"]
            )
        ):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if not row:
            return
        try:
            self.ctx.master.set_active("partner", row["id"], not bool(row["is_active"]))
            self.refresh()
        except Exception as exc:
            show_error(self, exc)


class EmployeePage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("员工管理", "员工是项目挂接和月度人员成本的核算对象")
        for text, primary, slot in (
            ("新增员工", True, self._add),
            ("编辑", False, self._edit),
            ("启用/停用", False, self._toggle),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索姓名、工号、部门")
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("employee_no", "工号", "text", 90),
                ("name", "姓名", "text", 110),
                ("department", "部门", "text", 150),
                ("position", "岗位", "text", 130),
                ("hire_date", "入职日期", "text", 110),
                ("leave_date", "离职日期", "text", 110),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.master.list_entity("employee", search=self.search.text().strip())
        for r in rows:
            r["status_name"] = STATUS_TEXT[r["is_active"]]
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑员工" if row else "新增员工", 560, self)
        dlg.add_line("employee_no", "工号", row.get("employee_no", ""))
        dlg.add_line("name", "姓名 *", row.get("name", ""))
        dlg.add_line("department", "部门", row.get("department", ""))
        dlg.add_line("position", "岗位", row.get("position", ""))
        dlg.add_date("hire_date", "入职日期", row.get("hire_date", ""))
        dlg.add_date("leave_date", "离职日期", row.get("leave_date", ""))
        dlg.add_line("phone", "电话", row.get("phone", ""))
        dlg.add_text("remark", "备注", row.get("remark", ""), 65)
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity("employee", d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择员工")
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "employee", d.values(), row["id"]
            )
        ):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if not row:
            return
        try:
            self.ctx.master.set_active("employee", row["id"], not bool(row["is_active"]))
            self.refresh()
        except Exception as exc:
            show_error(self, exc)


class BankAccountPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("银行账户", "维护资金账户及期初余额")
        for text, primary, slot in (
            ("新增账户", True, self._add),
            ("编辑", False, self._edit),
            ("启用/停用", False, self._toggle),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("name", "账户名称", "text", 160),
                ("account_type", "类型", "text", 90),
                ("owner", "户名", "text", 180),
                ("account_no", "账号", "text", 200),
                ("opening_balance_cents", "期初余额", "money", 130),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.master.list_entity("bank_account")
        for r in rows:
            r["status_name"] = STATUS_TEXT[r["is_active"]]
            r["opening_balance"] = "%.2f" % (r["opening_balance_cents"] / 100.0)
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑银行账户" if row else "新增银行账户", 520, self)
        dlg.add_line("name", "账户名称 *", row.get("name", ""))
        dlg.add_combo(
            "account_type",
            "账户类型",
            [("银行", "银行"), ("现金", "现金"), ("支付宝", "支付宝"), ("微信", "微信"), ("其他", "其他")],
            row.get("account_type", "银行"),
        )
        dlg.add_line("owner", "户名", row.get("owner", ""))
        dlg.add_line("account_no", "账号", row.get("account_no", ""))
        dlg.add_line("opening_balance", "期初余额", row.get("opening_balance", "0.00"))
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "bank_account", d.values()
            )
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "bank_account", d.values(), row["id"]
            )
        ):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if not row:
            return
        try:
            self.ctx.master.set_active("bank_account", row["id"], not bool(row["is_active"]))
            self.refresh()
        except Exception as exc:
            show_error(self, exc)


class InvoiceIssuerPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "开票主体",
            "维护我方开票主体及开票信息；新增发票时从这里下拉选择",
        )
        for text, primary, slot in (
            ("新增开票主体", True, self._add),
            ("编辑", False, self._edit),
            ("启用/停用", False, self._toggle),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("name", "开票主体", "text", 220),
                ("tax_no", "税号", "text", 190),
                ("address", "地址", "text", 190),
                ("phone", "电话", "text", 120),
                ("bank_name", "开户行", "text", 170),
                ("bank_account", "银行账号", "text", 190),
                ("status_name", "状态", "text", 75),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.master.list_entity("invoice_issuer")
        for r in rows:
            r["status_name"] = STATUS_TEXT[r["is_active"]]
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog(
            "编辑开票主体" if row else "新增开票主体", 620, self
        )
        dlg.add_line("name", "开票主体名称 *", row.get("name", ""))
        dlg.add_line("tax_no", "纳税人识别号 *", row.get("tax_no", ""))
        dlg.add_line("address", "注册地址", row.get("address", ""))
        dlg.add_line("phone", "开票电话", row.get("phone", ""))
        dlg.add_line("bank_name", "开户银行", row.get("bank_name", ""))
        dlg.add_line("bank_account", "银行账号", row.get("bank_account", ""))
        dlg.add_text("remark", "备注", row.get("remark", ""), 60)
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "invoice_issuer", d.values()
            )
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                "invoice_issuer", d.values(), row["id"]
            )
        ):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if not row:
            return
        try:
            self.ctx.master.set_active(
                "invoice_issuer", row["id"], not bool(row["is_active"])
            )
            self.refresh()
        except Exception as exc:
            show_error(self, exc)


class _DictionaryTab(QWidget):
    def __init__(self, ctx, entity, title, with_category=False):
        super().__init__()
        self.ctx, self.entity, self.title = ctx, entity, title
        self.with_category = with_category
        layout = QVBoxLayout(self)
        self.table = DataTable(
            [
                ("name", "名称", "text", 240),
                ("category_name", "上级分类", "text", 180),
                ("sort_order", "排序", "int", 80),
                ("status_name", "状态", "text", 80),
            ]
        )
        layout.addWidget(self.table)
        bar = QHBoxLayout()
        for text, primary, slot in (
            ("新增", True, self._add),
            ("编辑", False, self._edit),
            ("启用/停用", False, self._toggle),
        ):
            b = button(text, primary)
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addStretch(1)
        layout.addLayout(bar)
        self.table.doubleClicked.connect(lambda _: self._edit())

    def refresh(self, *args):
        rows = self.ctx.master.list_entity(self.entity)
        for r in rows:
            r["status_name"] = STATUS_TEXT[r["is_active"]]
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑" + self.title if row else "新增" + self.title, 480, self)
        if self.with_category:
            cats = self.ctx.master.list_entity("expense_category", active_only=True)
            dlg.add_combo(
                "category_id",
                "业务类别 *",
                [(c["name"], c["id"]) for c in cats],
                row.get("category_id"),
            )
        dlg.add_line("name", "名称 *", row.get("name", ""))
        dlg.add_line("sort_order", "排序", row.get("sort_order", "0"))
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                self.entity, d.values()
            )
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_entity(
                self.entity, d.values(), row["id"]
            )
        ):
            self.refresh()

    def _toggle(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.master.set_active(self.entity, row["id"], not bool(row["is_active"]))
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class DictionaryPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("业务字典", "产品线、费用分类、费用类型和差旅项目的统一维护"))
        tabs = QTabWidget()
        self.tabs = []
        for entity, title, cat in (
            ("product_line", "产品线", False),
            ("expense_category", "费用业务类别", False),
            ("expense_type", "费用类型", True),
            ("travel_expense_item", "差旅费用项目", False),
        ):
            tab = _DictionaryTab(ctx, entity, title, cat)
            tabs.addTab(tab, title)
            self.tabs.append(tab)
        root.addWidget(tabs, 1)

    def refresh(self, *args):
        for tab in self.tabs:
            tab.refresh()


class WorkCalendarPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("工作日历", "未设置的日期按周一至周五为工作日；节假日和调休需在这里维护")
        self.year = QLineEdit(str(dt.date.today().year))
        self.year.setFixedWidth(80)
        self.year.returnPressed.connect(self.refresh)
        header.actions.addWidget(QLabel("年度"))
        header.actions.addWidget(self.year)
        add = header.add_action(button("新增特殊日期", True))
        edit = header.add_action(button("编辑"))
        delete = header.add_action(button("删除", danger=True))
        add.clicked.connect(self._add)
        edit.clicked.connect(self._edit)
        delete.clicked.connect(self._delete)
        root.addWidget(header)
        self.table = DataTable(
            [
                ("cal_date", "日期", "text", 140),
                ("kind", "类型", "text", 110),
                ("description", "说明", "text", 0),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        try:
            year = int(self.year.text())
        except ValueError:
            return
        rows = self.ctx.master.calendar_year(year)
        for r in rows:
            r["kind"] = "工作日/调休" if r["is_workday"] else "休息日"
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑特殊日期" if row else "新增特殊日期", 460, self)
        dlg.add_date(
            "cal_date",
            "日期 *",
            row.get("cal_date") or dt.date.today().isoformat(),
        )
        dlg.add_check("is_workday", "该日期是工作日（周末调休上班）", row.get("is_workday", False))
        dlg.add_line("description", "说明", row.get("description", ""))
        return dlg

    def _add(self):
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.master.save_calendar_day(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.master.save_calendar_day(
                d.values(), row["id"]
            )
        ):
            self.refresh()

    def _delete(self):
        row = self.table.selected_row()
        if row and confirm(self, "删除日期", "确定删除该特殊日期设置？"):
            try:
                self.ctx.master.delete_calendar_day(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

