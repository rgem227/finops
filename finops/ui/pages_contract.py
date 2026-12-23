from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..money import ValidationError, cents_text
from .attachment_dialog import AttachmentDialog
from .payroll_import_dialog import PayrollImportDialog
from .warranty_renewal_dialog import WarrantyRenewalDialog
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


CONTRACT_STATUS = {
    "draft": "草稿",
    "confirmed": "已确认",
    "active": "履行中",
    "completed": "已完成",
    "terminated": "已终止",
}


def _money_value(cents):
    return "%.2f" % ((cents or 0) / 100.0)


class ContractsPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("合同台账", "合同先形成草稿，由财务确认；确认后金额调整必须走合同变更")
        for text, primary, slot in (
            ("新增合同", True, self._add),
            ("编辑草稿", False, self._edit),
            ("附件", False, self._attachments),
            ("财务确认", False, self._confirm),
            ("标记履行中", False, lambda: self._set_status("active")),
            ("标记完成", False, lambda: self._set_status("completed")),
            ("终止", False, lambda: self._set_status("terminated")),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("合同编号、合同名称、合同类型、客户或代理公司")
        connect_debounced_search(self.search, self.refresh)
        self.status = QComboBox()
        self.status.setFixedWidth(135)
        self.status.addItem("全部状态", "")
        for k, label in CONTRACT_STATUS.items():
            self.status.addItem(label, k)
        self.status.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.status)
        root.addLayout(bar)
        self.table = DataTable(
            [
                ("contract_no", "合同编号", "text", 140),
                ("contract_name", "合同名称", "text", 165),
                ("contract_type", "合同类型", "text", 75),
                ("sign_date", "签订日期", "text", 100),
                ("payment_ratio", "付款比例", "text", 120),
                ("net_amount_cents", "合同净额", "money", 110),
                ("received_cents", "已回款", "money", 105),
                ("receipt_ratio", "回款比例", "percent", 85),
                ("receipt_status", "回款状态", "tag", 105),
                ("attachment_count", "附件", "attachment", 62),
                ("status_name", "合同状态", "text", 80),
                ("customer_name", "客户", "text", 150),
                ("partner_name", "代理公司", "text", 120),
                ("invoiced_cents", "已开票", "money", 105),
                ("recognized_cents", "确认收入", "money", 105),
                ("travel_cents", "差旅", "money", 80),
                ("delivery_start_date", "交付开始", "text", 95),
                ("delivery_end_date", "交付结束", "text", 95),
            ]
        )
        self.table.set_tag_style(
            "receipt_status",
            {
                "已全部回款": ("#18794e", "#e7f4ef"),
                "未全部回款": ("#b26a00", "#fff2d9"),
                "无需回款": ("#697586", "#eef1f4"),
            },
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.contract.list_contracts(
            self.search.text().strip(), self.status.currentData() or ""
        )
        self.table.set_rows(rows)

    def _dialog(self, row=None):
        row = row or {}
        dlg = FormDialog("编辑合同草稿" if row else "新增合同", 680, self)
        dlg.add_line("contract_no", "合同编号 *", row.get("contract_no", ""))
        dlg.add_line("contract_name", "合同名称 *", row.get("contract_name", ""))
        dlg.add_date("sign_date", "签订日期", row.get("sign_date", ""))
        customers = self.ctx.master.list_entity("customer", active_only=True)
        dlg.add_combo(
            "customer_id",
            "客户 *",
            [(c["name"], c["id"]) for c in customers],
            row.get("customer_id"),
        )
        partners = self.ctx.master.list_entity("partner", active_only=True)
        dlg.add_combo(
            "partner_id",
            "代理公司",
            [("无代理公司", None)] + [(p["name"], p["id"]) for p in partners],
            row.get("partner_id"),
        )
        dlg.add_combo(
            "contract_type",
            "合同类型 *",
            [("销售", "销售"), ("运维", "运维"), ("外包", "外包"), ("其他", "其他")],
            row.get("contract_type", "销售"),
        )
        dlg.add_date(
            "service_start_date",
            "运维服务开始日",
            row.get("service_start_date", ""),
        )
        dlg.add_date(
            "service_end_date",
            "运维服务结束日",
            row.get("service_end_date", ""),
        )
        dlg.add_line("contract_content", "合同内容", row.get("contract_content", ""))
        dlg.add_line("total_amount", "合同总额（元）*", _money_value(row.get("total_amount_cents")))
        dlg.add_combo(
            "commission_type",
            "提成方式",
            [("无提成", "none"), ("按比例", "rate"), ("固定金额", "amount")],
            row.get("commission_type", "none"),
        )
        rate = row.get("commission_rate_bp", 0) / 100.0 if row else 0
        dlg.add_line("commission_rate", "提成比例（%）", str(rate) if rate else "")
        dlg.add_line(
            "commission_amount",
            "固定提成金额",
            _money_value(row.get("commission_amount_cents")) if row else "",
        )
        dlg.add_text("remark", "备注", row.get("remark", ""), 70)
        return dlg

    def _add(self):
        if not self.ctx.master.list_entity("customer", active_only=True):
            QMessageBox.information(self, "提示", "请先在基础资料中维护客户")
            return
        dlg = self._dialog()
        if dlg.save_with(
            lambda d: self.ctx.contract.save_contract(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择合同")
            return
        if row["status"] != "draft":
            QMessageBox.information(self, "提示", "已确认合同不能直接编辑，请到合同变更登记")
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.contract.save_contract(
                d.values(), row["id"]
            )
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if row and confirm(self, "确认合同", "确认后合同金额将被锁定，确定继续？"):
            try:
                self.ctx.contract.confirm_contract(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _attachments(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择合同")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "contract",
            row["id"],
            "合同 " + row["contract_no"],
            self,
        )
        dlg.exec()
        self.refresh()

    def _set_status(self, status):
        row = self.table.selected_row()
        if row and confirm(self, "变更合同状态", "确定将合同标记为“%s”？" % CONTRACT_STATUS[status]):
            try:
                self.ctx.contract.set_contract_status(row["id"], status)
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class ContractChangesPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("合同变更", "金额、范围或期限变化必须通过变更单并保留历史")
        for text, primary, slot in (
            ("新增变更", True, self._add),
            ("确认变更", False, self._confirm),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("合同编号、合同名称、变更编号或变更原因")
        connect_debounced_search(self.search, self.refresh)
        self.status_filter = QComboBox()
        self.status_filter.setFixedWidth(145)
        self.status_filter.addItem("全部变更状态", "")
        self.status_filter.addItem("草稿", "draft")
        self.status_filter.addItem("已确认", "confirmed")
        self.status_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.status_filter)
        root.addLayout(filters)
        self.table = DataTable(
            [
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 160),
                ("contract_type", "合同类型", "text", 85),
                ("change_no", "变更编号", "text", 130),
                ("change_type", "类型", "text", 120),
                ("effective_date", "生效日期", "text", 110),
                ("amount_delta_cents", "金额增减", "money", 120),
                ("reason", "原因", "text", 260),
                ("status_name", "状态", "text", 90),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        names = {"draft": "草稿", "confirmed": "已确认"}
        rows = self.ctx.contract.list_changes(
            search=self.search.text(),
            status=self.status_filter.currentData() or "",
        )
        for r in rows:
            r["status_name"] = names.get(r["status"], r["status"])
        self.table.set_rows(rows)

    def _add(self):
        contracts = [r for r in self.ctx.contract.list_contracts() if r["status"] != "draft"]
        if not contracts:
            QMessageBox.information(self, "提示", "请先确认合同")
            return
        dlg = FormDialog("新增合同变更", 580, self)
        dlg.add_combo(
            "contract_id",
            "合同 *",
            [
                (
                    r["contract_no"]
                    + " · "
                    + (r.get("contract_name") or "未命名合同")
                    + " · "
                    + r["customer_name"],
                    r["id"],
                )
                for r in contracts
            ],
        )
        dlg.add_line("change_no", "变更编号 *", "")
        dlg.add_combo(
            "change_type",
            "变更类型",
            [("金额变更", "金额变更"), ("范围变更", "范围变更"), ("期限变更", "期限变更")],
        )
        dlg.add_date("effective_date", "生效日期", "")
        dlg.add_line("amount_delta", "合同金额增减额", "0", "正数增加，负数减少")
        dlg.add_text("reason", "变更原因 *", "", 70)
        if dlg.save_with(
            lambda d: self.ctx.contract.save_change(d.values())
        ):
            self.refresh()

    def _confirm(self):
        row = self.table.selected_row()
        if not row:
            return
        if confirm(self, "确认合同变更", "变更确认后将更新合同额和净收入，确定继续？"):
            try:
                self.ctx.contract.confirm_change(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class DeliveryPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("项目交付", "交付开始日和结束日是人员成本的计算期间；未结束项目按报表截止日试算")
        self.buttons = {}
        for text, primary, slot in (
            ("编辑交付信息", True, self._edit),
            ("关联续保合同", False, self._renew),
            ("标记不续保", False, self._not_renew),
        ):
            item = header.add_action(button(text, primary))
            item.clicked.connect(slot)
            self.buttons[text] = item
        can_edit = ctx.permissions.can("business.edit")
        for item in self.buttons.values():
            item.setEnabled(can_edit)
        root.addWidget(header)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("合同编号、合同名称或客户名称")
        connect_debounced_search(self.search, self.refresh)
        self.contract_type_filter = QComboBox()
        self.contract_type_filter.setFixedWidth(150)
        self.contract_type_filter.addItem("全部合同类型", "")
        for value in ("销售", "外包", "其他"):
            self.contract_type_filter.addItem(value, value)
        self.status_filter = QComboBox()
        self.status_filter.setFixedWidth(145)
        self.status_filter.addItem("全部项目状态", "")
        for value in ("未开始", "对接中", "实施中", "已验收", "质保中", "已完结", "已终止"):
            self.status_filter.addItem(value, value)
        reset = button("重置")
        reset.clicked.connect(self._reset_filters)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.contract_type_filter)
        filters.addWidget(self.status_filter)
        filters.addWidget(reset)
        root.addLayout(filters)
        self.contract_type_filter.currentIndexChanged.connect(self.refresh)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.table = DataTable(
            [
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("contract_type", "合同类型", "text", 85),
                ("customer_name", "客户", "text", 180),
                ("delivery_start_date", "交付开始", "text", 110),
                ("delivery_end_date", "交付结束", "text", 110),
                ("acceptance_date", "验收日期", "text", 110),
                ("warranty_end_date", "质保到期", "text", 110),
                ("renewal_progress", "续保进度", "tag", 125),
                ("renewal_decision_text", "本期续保决策", "text", 105),
                ("current_maintenance_contract_no", "当前运维合同", "text", 150),
                ("pending_maintenance_contract_no", "待续保合同", "text", 150),
                ("renewal_remark", "续保说明", "text", 180),
                ("personnel_count", "项目人员", "int", 80),
                ("status", "项目状态", "text", 90),
            ]
        )
        self.table.set_tag_style(
            "renewal_progress",
            {
                "已续保": ("#18794e", "#e7f4ef"),
                "续保合同待确认": ("#b26a00", "#fff2d9"),
                "续保合同待生效": ("#1769e0", "#eaf2ff"),
                "待续保": ("#b26a00", "#fff7e6"),
                "已到期未续保": ("#c43c4a", "#fdebed"),
                "明确不续保": ("#697586", "#eef1f4"),
                "无需续保": ("#697586", "#eef1f4"),
            },
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.contract.list_deliveries(
            search=self.search.text(),
            contract_type=self.contract_type_filter.currentData() or "",
            status=self.status_filter.currentData() or "",
        )
        self.table.set_rows(rows)

    def _reset_filters(self):
        self.search.clear()
        self.contract_type_filter.setCurrentIndex(0)
        self.status_filter.setCurrentIndex(0)

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择项目")
            return
        dlg = FormDialog("编辑项目交付 · " + row["contract_no"], 620, self)
        for key, label in (
            ("delivery_start_date", "交付开始日期"),
            ("delivery_end_date", "交付结束日期"),
            ("entry_date", "入场日期"),
            ("exit_date", "退场日期"),
            ("acceptance_date", "验收日期"),
        ):
            dlg.add_date(key, label, row.get(key, ""))
        dlg.add_line("warranty_years", "质保年限", row.get("warranty_years", ""))
        dlg.add_date(
            "warranty_end_date",
            "质保到期日",
            row.get("warranty_end_date", ""),
        )
        dlg.add_combo(
            "status",
            "项目状态",
            [(x, x) for x in ("未开始", "对接中", "实施中", "已验收", "质保中", "已完结", "已终止")],
            row.get("status"),
        )
        dlg.add_combo(
            "renewal_status",
            "本期续保决策",
            [
                ("未决定", "待确认"),
                ("明确不续保", "不续保"),
                ("无需续保", "无需续保"),
            ],
            row.get("renewal_status") or "待确认",
        )
        dlg.add_text(
            "renewal_remark",
            "续保决策说明",
            row.get("renewal_remark", ""),
            60,
        )
        dlg.add_text("remark", "备注", row.get("remark", ""), 65)
        if dlg.save_with(
            lambda d: self.ctx.contract.save_delivery(
                row["contract_id"], d.values()
            )
        ):
            self.refresh()

    def _renew(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(
                self, "提示", "请先选择项目合同"
            )
            return
        candidates = self.ctx.contract.renewal_candidates(
            row["contract_id"]
        )
        if not candidates:
            QMessageBox.information(
                self,
                "提示",
                "请先在合同台账建立新签运维合同，再关联续保",
            )
            return
        dlg = WarrantyRenewalDialog(
            self.ctx,
            row["contract_id"],
            "%s · %s"
            % (
                row["contract_no"],
                row.get("contract_name") or "未命名合同",
            ),
            row.get("current_maintenance_period_end")
            or row.get("pending_maintenance_period_end")
            or row.get("warranty_end_date")
            or "",
            self,
        )
        if dlg.save_with(
            lambda d: d.save()
        ):
            self.refresh()

    def _not_renew(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择项目")
            return
        dlg = FormDialog(
            "标记不续保 · " + row["contract_no"], 500, self
        )
        dlg.add_text("reason", "不续保原因 *", "", 80)
        if dlg.save_with(
            lambda d: self.ctx.contract.mark_warranty_not_renewed(
                row["contract_id"], d.value("reason")
            )
        ):
            self.refresh()


class ProjectPersonnelPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("项目人员", "只维护项目与员工归属；不填报工时，成本期间取项目交付起止期")
        add = header.add_action(button("挂接人员", True))
        remove = header.add_action(button("移除", danger=True))
        add.clicked.connect(self._add)
        remove.clicked.connect(self._remove)
        root.addWidget(header)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("合同编号或合同名称")
        connect_debounced_search(self.search, self.refresh)
        self.contract_type_filter = QComboBox()
        self.contract_type_filter.setFixedWidth(150)
        self.contract_type_filter.addItem("全部合同类型", "")
        for value in ("销售", "运维", "外包", "其他"):
            self.contract_type_filter.addItem(value, value)
        self.contract_type_filter.currentIndexChanged.connect(self.refresh)
        reset = button("重置")
        reset.clicked.connect(self._reset_filters)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.contract_type_filter)
        filters.addWidget(reset)
        root.addLayout(filters)
        self.table = DataTable(
            [
                ("contract_no", "项目合同", "text", 160),
                ("contract_name", "合同名称", "text", 170),
                ("contract_type", "合同类型", "text", 80),
                ("employee_name", "员工", "text", 110),
                ("department", "部门", "text", 150),
                ("role", "项目角色", "text", 140),
                ("remark", "备注", "text", 260),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(
            self.ctx.contract.list_personnel(
                search=self.search.text(),
                contract_type=self.contract_type_filter.currentData() or "",
            )
        )

    def _reset_filters(self):
        self.search.clear()
        self.contract_type_filter.setCurrentIndex(0)

    def _add(self):
        contracts = [r for r in self.ctx.contract.list_contracts() if r["status"] != "draft"]
        employees = self.ctx.master.list_entity("employee", active_only=True)
        if not contracts or not employees:
            QMessageBox.information(self, "提示", "请先准备已确认合同和在职员工")
            return
        dlg = FormDialog("挂接项目人员", 540, self)
        dlg.add_combo(
            "contract_id",
            "项目 *",
            [
                (
                    r["contract_no"]
                    + " · "
                    + (r.get("contract_name") or "未命名合同")
                    + " · "
                    + (r.get("contract_type") or "无类型")
                    + " · "
                    + r["customer_name"],
                    r["id"],
                )
                for r in contracts
            ],
        )
        dlg.add_combo("employee_id", "员工 *", [(r["name"] + " · " + (r["department"] or ""), r["id"]) for r in employees])
        dlg.add_combo("role", "项目角色", [(r, r) for r in ("实施", "开发", "售前", "项目经理", "运维", "其他")])
        dlg.add_line("remark", "备注", "")
        def save(d):
                data = d.values()
                self.ctx.contract.add_personnel(
                    data["contract_id"], data["employee_id"], data["role"], data["remark"]
                )
        if dlg.save_with(save):
            self.refresh()

    def _remove(self):
        row = self.table.selected_row()
        if not row:
            return
        if confirm(self, "移除项目人员", "仅影响未确认月份；历史成本快照不会改变。确定移除？"):
            try:
                self.ctx.contract.remove_personnel(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class EmployeeCostPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("月度人员成本", "口径：应发工资 + 单位社保 + 单位公积金 + 其他单位承担费用")
        for text, primary, slot in (
            ("新增", True, self._add_single),
            ("导入工资表", False, self._import_payroll),
            ("下载模板", False, self._download_template),
            ("生成全员草稿", False, self._generate),
            ("复制上月", False, lambda: self._generate(True)),
            ("编辑", False, self._edit),
            ("确认所选", False, self._confirm_one),
            ("确认本月", False, self._confirm_month),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        root.addWidget(self.summary)
        self.table = DataTable(
            [
                ("employee_no", "工号", "text", 80),
                ("employee_name", "员工", "text", 100),
                ("department", "部门", "text", 140),
                ("gross_salary_cents", "应发工资", "money", 120),
                ("personal_deduction_cents", "个人扣缴", "money", 105),
                ("net_pay_cents", "实发工资", "money", 110),
                ("employer_social_insurance_cents", "单位社保", "money", 110),
                ("employer_housing_fund_cents", "单位公积金", "money", 110),
                ("employer_other_cents", "其他单位承担", "money", 120),
                ("total_cost_cents", "月度人员成本", "money", 130),
                ("status_name", "状态", "text", 80),
            ]
        )
        self.table.doubleClicked.connect(lambda _: self._edit())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        period = self.ctx.period()
        try:
            rows = self.ctx.payroll.list_month(period)
            missing = self.ctx.payroll.missing_employees(period)
        except Exception:
            rows, missing = [], []
        for r in rows:
            r["status_name"] = "已确认" if r["status"] == "confirmed" else "草稿"
        self.table.set_rows(rows)
        total = sum(r["total_cost_cents"] for r in rows)
        self.summary.setText(
            "已生成 %d 人，合计 %s 元；尚未生成 %d 人"
            % (len(rows), cents_text(total), len(missing))
        )

    def _generate(self, copy_prev=False):
        try:
            n = self.ctx.payroll.generate_month(self.ctx.period(), copy_prev)
            self.refresh()
            QMessageBox.information(self, "已生成", "新增 %d 条人员成本草稿" % n)
        except Exception as exc:
            show_error(self, exc)

    def _add_single(self):
        employees = self.ctx.master.list_entity(
            "employee", active_only=True
        )
        if not employees:
            QMessageBox.information(
                self, "提示", "请先在基础资料中维护在职员工"
            )
            return
        dlg = FormDialog("新增月度人员成本", 600, self)
        dlg.add_combo(
            "employee_id",
            "员工 *",
            [
                (
                    "%s · %s" % (e["name"], e.get("department") or ""),
                    e["id"],
                )
                for e in employees
            ],
        )
        dlg.add_period("period", "会计月份 *", self.ctx.period())
        dlg.add_line("gross_salary", "应发工资 *", "0.00")
        dlg.add_line("personal_deduction", "个人扣缴", "0.00")
        net = dlg.add_line("net_pay", "实发工资（自动）", "0.00")
        net.setReadOnly(True)
        dlg.add_line("employer_social_insurance", "单位社保", "0.00")
        dlg.add_line("employer_housing_fund", "单位公积金", "0.00")
        dlg.add_line("employer_other", "其他单位承担费用", "0.00")
        dlg.add_text("remark", "备注", "", 55)
        def save(d):
                data = d.values()
                self.ctx.payroll.create_cost(
                    data["employee_id"], data["period"], data
                )
        if dlg.save_with(save):
            self.refresh()

    def _import_payroll(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择工资表",
            "",
            "Excel 工资表 (*.xlsx)",
        )
        if not path:
            return
        try:
            parsed = self.ctx.payroll_import.parse_file(path)
            if not parsed["rows"]:
                QMessageBox.information(
                    self,
                    "没有可导入工资记录",
                    "未识别到有效员工工资行%s"
                    % (
                        "；" + parsed["errors"][0]["error"]
                        if parsed["errors"]
                        else ""
                    ),
                )
                return
            dlg = PayrollImportDialog(self.ctx, parsed, self)
            if dlg.exec():
                self.refresh()
        except Exception as exc:
            show_error(self, exc)

    def _download_template(self):
        period = self.ctx.period()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存工资表导入模板",
            "工资表导入模板_%s.xlsx" % period,
            "Excel 工作簿 (*.xlsx)",
        )
        if not path:
            return
        try:
            saved = self.ctx.payroll_import.write_template(path, period)
            QMessageBox.information(
                self,
                "模板已保存",
                "工资表导入模板已保存到：\n%s" % saved,
            )
        except Exception as exc:
            show_error(self, exc)

    def _dialog(self, row):
        dlg = FormDialog("编辑月度人员成本 · " + row["employee_name"], 580, self)
        dlg.add_line("gross_salary", "应发工资", _money_value(row["gross_salary_cents"]))
        dlg.add_line(
            "personal_deduction",
            "个人扣缴",
            _money_value(row.get("personal_deduction_cents", 0)),
        )
        net_widget = dlg.add_line(
            "net_pay",
            "实发工资（自动）",
            _money_value(row.get("net_pay_cents", 0)),
        )
        net_widget.setReadOnly(True)
        dlg.add_line("employer_social_insurance", "单位社保", _money_value(row["employer_social_insurance_cents"]))
        dlg.add_line("employer_housing_fund", "单位公积金", _money_value(row["employer_housing_fund_cents"]))
        dlg.add_line("employer_other", "其他单位承担费用", _money_value(row["employer_other_cents"]))
        dlg.add_text("remark", "备注", row.get("remark", ""), 65)
        return dlg

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        if row["status"] == "confirmed":
            QMessageBox.information(self, "提示", "已确认人员成本已锁定")
            return
        dlg = self._dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.payroll.save_cost(row["id"], d.values())
        ):
            self.refresh()

    def _confirm_one(self):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.payroll.confirm_cost(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _confirm_month(self):
        if confirm(self, "确认本月人员成本", "确认后本月人员成本将锁定，确定继续？"):
            try:
                n = self.ctx.payroll.confirm_month(self.ctx.period())
                self.refresh()
                QMessageBox.information(self, "已确认", "确认 %d 条人员成本" % n)
            except Exception as exc:
                show_error(self, exc)


class CostTrialPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("成本试算", "实时视图只做试算；确认后才形成不可变期间快照")
        run = header.add_action(button("运行试算", True))
        run.clicked.connect(self._run)
        root.addWidget(header)
        self.summary = QLabel("尚未运行")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        tabs = QTabWidget()
        self.labor = DataTable(
            [
                ("employee_name", "员工", "text", 100),
                ("department", "部门", "text", 130),
                ("allocation_mode_name", "分摊口径", "text", 100),
                ("monthly_cost_cents", "月度成本", "money", 110),
                ("total_project_days", "有效工作量", "text", 90),
                ("workdays", "当月工作日", "int", 90),
                ("coverage", "覆盖率", "percent", 80),
                ("allocated_cents", "已分摊", "money", 110),
                ("idle_cost_cents", "闲置成本", "money", 110),
            ]
        )
        self.alloc = DataTable(
            [
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("employee_name", "员工", "text", 100),
                ("role", "角色", "text", 100),
                ("allocation_mode_name", "分摊口径", "text", 100),
                ("engaged_days", "工作量/人日", "text", 95),
                ("total_engaged_days", "总工作量", "text", 90),
                ("coverage", "覆盖率", "percent", 80),
                ("allocated_cost_cents", "分摊成本", "money", 110),
            ]
        )
        self.issues = DataTable(
            [
                ("level_name", "级别", "text", 85),
                ("message", "提示", "text", 0),
            ]
        )
        tabs.addTab(self.labor, "员工成本")
        tabs.addTab(self.alloc, "项目分摊")
        tabs.addTab(self.issues, "检查结果")
        root.addWidget(tabs, 1)

    def _run(self):
        try:
            t = self.ctx.costing.trial(self.ctx.period(), self.ctx.as_of())
            mode_names = {
                "delivery": "交付期",
                "maintenance": "运维人日",
            }
            for item in t["labor_rows"]:
                item["allocation_mode_name"] = mode_names.get(
                    item.get("allocation_mode"), "交付期"
                )
            for item in t["allocations"]:
                item["allocation_mode_name"] = mode_names.get(
                    item.get("allocation_mode"), "交付期"
                )
            self.labor.set_rows(t["labor_rows"])
            self.alloc.set_rows(t["allocations"])
            level = {"error": "阻断", "warning": "警告", "info": "说明"}
            self.issues.set_rows(
                [dict(i, level_name=level.get(i["level"], i["level"])) for i in t["issues"]]
            )
            self.summary.setText(
                "期间 %s　截止日 %s　当月工作日 %d　人员总成本 %s　已分摊 %s　闲置 %s　状态：%s"
                % (
                    t["period"],
                    t["as_of"],
                    t["month_workdays"],
                    cents_text(sum(r["monthly_cost_cents"] for r in t["labor_rows"])),
                    cents_text(sum(r["allocated_cents"] for r in t["labor_rows"])),
                    cents_text(t["idle_cents"]),
                    "可确认" if t["can_confirm"] else "存在阻断项",
                )
            )
        except Exception as exc:
            show_error(self, exc)

    def refresh(self, *args):
        self._run()


class CostResultsPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("月度成本结果", "查看已确认的月度成本快照；关账版本只读")
        for text, primary, slot in (
            ("确认本期快照", True, self._confirm),
            ("关账", False, self._close),
            ("重开期间", False, self._reopen),
        ):
            b = header.add_action(button(text, primary))
            b.clicked.connect(slot)
        root.addWidget(header)
        self.state = QLabel("")
        self.state.setObjectName("muted")
        root.addWidget(self.state)
        tabs = QTabWidget()
        self.results = DataTable(
            [
                ("calculation_version", "版本", "int", 60),
                ("employee_name", "员工", "text", 100),
                ("department", "部门", "text", 130),
                ("monthly_cost_cents", "月度成本", "money", 110),
                ("total_project_days", "投入工作日", "int", 90),
                ("workdays", "月度工作日", "int", 90),
                ("coverage", "覆盖率", "percent", 80),
                ("idle_cost_cents", "闲置成本", "money", 110),
            ]
        )
        self.allocs = DataTable(
            [
                ("calculation_version", "版本", "int", 60),
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("employee_name", "员工", "text", 100),
                ("engaged_days", "项目工作日", "int", 90),
                ("total_engaged_days", "总工作日", "int", 90),
                ("coverage", "覆盖率", "percent", 80),
                ("allocated_cost_cents", "分摊成本", "money", 110),
            ]
        )
        tabs.addTab(self.results, "人员成本结果")
        tabs.addTab(self.allocs, "合同分摊结果")
        root.addWidget(tabs, 1)

    def refresh(self, *args):
        period = self.ctx.period()
        try:
            st = self.ctx.costing.period_status(period)
            status = {"open": "未生成快照", "trial": "已确认快照", "closed": "已关账"}.get(st["status"], st["status"])
            self.state.setText("期间 %s　当前版本 v%s　状态：%s" % (period, st.get("calculation_version") or "—", status))
            self.results.set_rows(self.ctx.costing.list_results(period))
            self.allocs.set_rows(self.ctx.costing.list_allocations(period))
        except Exception as exc:
            show_error(self, exc)

    def _confirm(self):
        if confirm(self, "确认成本快照", "系统将按当前确认数据生成新版本，确定继续？"):
            try:
                v = self.ctx.costing.confirm(self.ctx.period(), self.ctx.as_of())
                self.refresh()
                QMessageBox.information(self, "已确认", "已生成成本快照 v%d" % v)
            except Exception as exc:
                show_error(self, exc)

    def _close(self):
        if confirm(self, "期间关账", "关账后已确认结果将不可改写，确定关账？"):
            try:
                self.ctx.costing.close_period(self.ctx.period())
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _reopen(self):
        dlg = FormDialog("重开期间", 440, self)
        dlg.add_line("reason", "重开原因 *", "")
        if dlg.save_with(
            lambda d: self.ctx.costing.reopen_period(
                self.ctx.period(), d.value("reason")
            )
        ):
            self.refresh()


class IdleLaborPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("闲置人力", "已确认快照中覆盖率不足产生的人员成本"))
        self.table = DataTable(
            [
                ("period", "期间", "text", 90),
                ("employee_name", "员工", "text", 100),
                ("department", "部门", "text", 130),
                ("monthly_cost_cents", "月度成本", "money", 110),
                ("total_project_days", "项目工作日", "int", 90),
                ("workdays", "月度工作日", "int", 90),
                ("coverage", "覆盖率", "percent", 80),
                ("idle_cost_cents", "闲置成本", "money", 110),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.costing.list_results(self.ctx.period())
        rows = [r for r in rows if r["idle_cost_cents"] > 0]
        self.table.set_rows(rows)


class RenewalManagementPage(QWidget):
    contractRequested = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "续保管理",
            "年度运维合同统一挂在主合同下；服务期按年度顺序衔接，运维合同不进入项目交付",
        )
        self.buttons = {}
        for text, primary, permission, slot in (
            ("调整服务期", True, "business.edit", self._edit_period),
            ("查看主合同", False, "business.view", self._view_main),
            ("取消关联", False, "business.edit", self._cancel),
        ):
            item = header.add_action(button(text, primary))
            item.clicked.connect(slot)
            item.setEnabled(ctx.permissions.can(permission))
            self.buttons[text] = item
        root.addWidget(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "主合同编号/名称、运维合同编号/名称或客户"
        )
        self.search.setMaximumWidth(520)
        connect_debounced_search(self.search, self.refresh)
        root.addWidget(self.search)
        self.table = DataTable(
            [
                ("main_contract_no", "主合同编号", "text", 145),
                ("main_contract_name", "主合同名称", "text", 180),
                ("customer_name", "客户", "text", 160),
                ("maintenance_contract_no", "年度运维合同", "text", 145),
                ("maintenance_contract_name", "运维合同名称", "text", 180),
                ("period_start", "服务开始", "text", 105),
                ("period_end", "服务结束", "text", 105),
                ("maintenance_status_name", "合同状态", "text", 85),
                ("service_state", "服务状态", "tag", 105),
                ("remark", "续保说明", "text", 180),
            ]
        )
        self.table.set_tag_style(
            "service_state",
            {
                "当前服务中": ("#18794e", "#e7f4ef"),
                "待生效": ("#1769e0", "#eaf2ff"),
                "续签待确认": ("#b26a00", "#fff2d9"),
                "已到期": ("#c43c4a", "#fdebed"),
                "已终止": ("#697586", "#eef1f4"),
            },
        )
        self.table.doubleClicked.connect(lambda _: self._view_main())
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(
            self.ctx.contract.list_renewal_contracts(
                self.search.text().strip()
            )
        )

    def _selected(self):
        row = self.table.selected_row()
        if not row:
            QMessageBox.information(
                self, "提示", "请先选择年度运维合同"
            )
        return row

    def _view_main(self):
        row = self._selected()
        if row:
            self.contractRequested.emit(int(row["main_contract_id"]))

    def _edit_period(self):
        row = self._selected()
        if not row:
            return
        dlg = FormDialog(
            "调整运维服务期 · " + row["maintenance_contract_no"],
            520,
            self,
        )
        dlg.add_date(
            "period_start",
            "服务开始日 *",
            row.get("period_start", ""),
        )
        dlg.add_date(
            "period_end",
            "服务结束日 *",
            row.get("period_end", ""),
        )
        dlg.add_text(
            "remark", "续保说明", row.get("remark", ""), 65
        )
        if dlg.save_with(
            lambda d: self.ctx.contract.update_renewal_period(
                row["link_id"],
                d.value("period_start"),
                d.value("period_end"),
                d.value("remark"),
            )
        ):
            self.refresh()

    def _cancel(self):
        row = self._selected()
        if not row:
            return
        if not confirm(
            self,
            "取消运维合同关联",
            "确定取消主合同“%s”与运维合同“%s”的关联？"
            % (
                row["main_contract_no"],
                row["maintenance_contract_no"],
            ),
        ):
            return
        try:
            self.ctx.contract.revoke_warranty_renewal(
                row["main_contract_id"],
                row["maintenance_contract_id"],
            )
            self.refresh()
        except Exception as exc:
            show_error(self, exc)

