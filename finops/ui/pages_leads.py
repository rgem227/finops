from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..money import cents_text
from ..services.leads import LOST_REASONS, STAGES, STAGE_NAME
from .attachment_dialog import AttachmentDialog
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


def _owner_options(ctx):
    return [
        (item["display_name"], item["id"])
        for item in ctx.system.list_users()
        if item["is_active"]
    ]


class LeadDialog(FormDialog):
    def __init__(self, ctx, data=None, parent=None):
        self.ctx = ctx
        self.data = data or {}
        super().__init__("编辑线索" if data else "新增线索", 680, parent)
        row = self.data
        self.add_line("title", "线索名称 *", row.get("title", ""))
        customers = ctx.master.list_entity("customer", active_only=True)
        self.add_combo(
            "customer_id",
            "客户档案",
            [("未建档客户", None)]
            + [(item["name"], item["id"]) for item in customers],
            row.get("customer_id"),
        )
        self.add_line(
            "customer_name_draft",
            "客户名称（未建档时）",
            row.get("customer_name_draft", ""),
        )
        partners = ctx.master.list_entity("partner", active_only=True)
        self.add_combo(
            "partner_id",
            "代理公司",
            [("无代理公司", None)]
            + [(item["name"], item["id"]) for item in partners],
            row.get("partner_id"),
        )
        lines = ctx.master.list_entity("product_line", active_only=True)
        self.add_combo(
            "business_line_id",
            "业务线",
            [("未选择", None)]
            + [(item["name"], item["id"]) for item in lines],
            row.get("business_line_id"),
        )
        self.add_combo(
            "source",
            "线索来源",
            [
                ("未填写", ""),
                ("客户介绍", "客户介绍"),
                ("代理推荐", "代理推荐"),
                ("老客户", "老客户"),
                ("展会", "展会"),
                ("电话", "电话"),
                ("官网", "官网"),
                ("主动开发", "主动开发"),
                ("其他", "其他"),
            ],
            row.get("source") or "",
        )
        self.add_combo(
            "owner_user_id",
            "负责人 *",
            _owner_options(ctx),
            row.get("owner_user_id") or ctx.user["id"],
        )
        self.add_line("region", "地区", row.get("region", ""))
        self.add_line("department", "科室/部门", row.get("department", ""))
        self.add_text(
            "need_description",
            "需求描述",
            row.get("need_description", ""),
            65,
        )
        self.add_line(
            "estimated_amount",
            "预计合同金额",
            _money(row.get("estimated_amount_cents")) if data else "0.00",
        )
        self.add_date(
            "expected_sign_date",
            "预计签约日期",
            row.get("expected_sign_date", ""),
        )
        self.add_date(
            "next_followup_date",
            "下次跟进日期",
            row.get("next_followup_date", ""),
        )
        self.add_combo(
            "priority",
            "优先级",
            [("高", "高"), ("中", "中"), ("低", "低")],
            row.get("priority", "中"),
        )
        self.add_text("remark", "备注", row.get("remark", ""), 50)


class StageDialog(FormDialog):
    def __init__(self, ctx, lead, parent=None):
        super().__init__("推进线索阶段 · " + lead["title"], 540, parent)
        self.add_combo(
            "stage",
            "目标阶段 *",
            [
                (name, code)
                for code, name, probability in STAGES
                if code != "converted" and code != lead["stage"]
            ],
        )
        self.add_combo(
            "lost_reason_category",
            "输单原因分类",
            [("", "")] + [(item, item) for item in LOST_REASONS],
        )
        self.add_text("lost_reason", "输单原因", "", 50)
        self.add_text("reason", "阶段变更说明", "", 50)


class FollowupDialog(FormDialog):
    def __init__(self, ctx, lead_id, parent=None):
        super().__init__("新增跟进记录", 600, parent)
        self.add_datetime(
            "occurred_at",
            "跟进时间 *",
            dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        )
        self.add_combo(
            "method",
            "跟进方式 *",
            [
                (item, item)
                for item in (
                    "电话",
                    "微信",
                    "现场拜访",
                    "线上会议",
                    "产品演示",
                    "邮件",
                    "其他",
                )
            ],
        )
        self.add_text("content", "沟通内容 *", "", 85)
        self.add_text("result", "本次结果", "", 55)
        self.add_text("next_action", "下一步计划", "", 55)
        self.add_date(
            "next_followup_date",
            "下次跟进日期",
            "",
        )


class RequirementDialog(FormDialog):
    def __init__(self, ctx, data=None, parent=None):
        data = data or {}
        super().__init__(
            "编辑需求版本" if data else "新建需求版本", 650, parent
        )
        self.add_line("title", "需求标题 *", data.get("title", ""))
        self.add_date(
            "record_date",
            "记录日期 *",
            data.get("record_date") or dt.date.today().isoformat(),
        )
        self.add_line(
            "source_contact", "需求来源联系人", data.get("source_contact", "")
        )
        self.add_text("summary", "需求摘要", data.get("summary", ""), 65)
        self.add_text("scope", "功能/项目范围", data.get("scope", ""), 65)
        self.add_text(
            "constraints", "技术或实施约束", data.get("constraints", ""), 60
        )
        self.add_line(
            "budget",
            "预算金额",
            _money(data.get("budget_cents")) if data else "0.00",
        )
        self.add_date(
            "target_date",
            "期望上线日期",
            data.get("target_date", ""),
        )
        self.add_combo(
            "status",
            "状态",
            [
                ("草稿", "draft"),
                ("已确认", "confirmed"),
                ("已变更", "changed"),
                ("已作废", "void"),
            ],
            data.get("status", "draft"),
        )
        self.add_text("remark", "备注", data.get("remark", ""), 45)


class QuoteDialog(FormDialog):
    def __init__(self, ctx, data=None, parent=None):
        data = data or {}
        super().__init__(
            "编辑报价版本" if data else "新建报价版本", 680, parent
        )
        self.add_line("title", "报价标题 *", data.get("title", ""))
        self.add_date(
            "quote_date",
            "报价日期 *",
            data.get("quote_date") or dt.date.today().isoformat(),
        )
        self.add_date(
            "valid_until", "有效期至", data.get("valid_until", "")
        )
        self.add_check(
            "tax_included", "报价金额含税", bool(data.get("tax_included", 1))
        )
        self.add_line(
            "total_amount",
            "报价总金额 *",
            _money(data.get("total_amount_cents")) if data else "0.00",
        )
        rate = (data.get("tax_rate_bp", 0) or 0) / 100.0
        self.add_line("tax_rate", "税率（%）", str(rate) if data else "0")
        self.add_line("discount_note", "折扣/优惠说明", data.get("discount_note", ""))
        self.add_line(
            "implementation_period",
            "实施周期",
            data.get("implementation_period", ""),
        )
        self.add_text(
            "payment_terms", "付款条件", data.get("payment_terms", ""), 55
        )
        self.add_text("summary", "方案摘要", data.get("summary", ""), 70)
        self.add_text("remark", "备注", data.get("remark", ""), 45)


class LeadDetailDialog(QDialog):
    def __init__(self, ctx, lead_id, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.lead_id = int(lead_id)
        self.setWindowTitle("线索详情")
        self.resize(1120, 740)
        root = QVBoxLayout(self)
        self.title_label = QLabel("")
        self.title_label.setObjectName("pageTitle")
        self.info_label = QLabel("")
        self.info_label.setObjectName("muted")
        self.info_label.setWordWrap(True)
        root.addWidget(self.title_label)
        root.addWidget(self.info_label)
        actions = QHBoxLayout()
        add_followup = button("新增跟进", True)
        add_followup.clicked.connect(self._add_followup)
        attachment = button("线索附件")
        attachment.clicked.connect(self._attachments)
        actions.addWidget(add_followup)
        actions.addWidget(attachment)
        actions.addStretch(1)
        root.addLayout(actions)
        self.tabs = QTabWidget()
        self.contacts = DataTable(
            [
                ("name", "姓名", "text", 110),
                ("position", "职位", "text", 130),
                ("phone", "手机", "text", 130),
                ("wechat", "微信", "text", 140),
                ("email", "邮箱", "text", 170),
                ("decision_role", "决策角色", "text", 100),
                ("primary_name", "主要联系人", "text", 95),
                ("remark", "备注", "text", 220),
            ]
        )
        self.followups = DataTable(
            [
                ("occurred_at", "跟进时间", "text", 145),
                ("method", "方式", "text", 90),
                ("content", "沟通内容", "text", 280),
                ("result", "结果", "text", 170),
                ("next_action", "下一步", "text", 180),
                ("next_followup_date", "下次跟进", "text", 100),
            ]
        )
        self.requirements = DataTable(
            [
                ("version_no", "版本", "int", 60),
                ("title", "需求标题", "text", 210),
                ("record_date", "记录日期", "text", 100),
                ("budget_cents", "预算金额", "money", 120),
                ("target_date", "期望上线", "text", 100),
                ("status_name", "状态", "text", 85),
                ("confirmed_by_name", "确认人", "text", 100),
            ]
        )
        self.quotes = DataTable(
            [
                ("version_no", "版本", "int", 55),
                ("quote_no", "报价编号", "text", 175),
                ("title", "报价标题", "text", 190),
                ("quote_date", "报价日期", "text", 100),
                ("valid_until", "有效期至", "text", 100),
                ("total_amount_cents", "报价金额", "money", 120),
                ("current_name", "当前版本", "text", 85),
                ("status_name", "状态", "text", 95),
            ]
        )
        self.quotes.set_tag_style(
            "status_name",
            {
                "客户接受": ("#18794e", "#e7f4ef"),
                "已提交": ("#1769e0", "#eaf2ff"),
                "客户拒绝": ("#c43c4a", "#fdebed"),
                "已过期": ("#697586", "#eef1f4"),
            },
        )
        self.tasks = DataTable(
            [
                ("due_date", "计划日期", "text", 100),
                ("title", "待办", "text", 260),
                ("priority", "优先级", "text", 75),
                ("due_state", "状态", "tag", 90),
            ]
        )
        self.tasks.set_tag_style(
            "due_state",
            {
                "已逾期": ("#c43c4a", "#fdebed"),
                "今日跟进": ("#b26a00", "#fff2d9"),
                "即将到期": ("#b26a00", "#fff7e6"),
                "已完成": ("#18794e", "#e7f4ef"),
            },
        )
        self.history = DataTable(
            [
                ("changed_at", "时间", "text", 150),
                ("from_name", "原阶段", "text", 130),
                ("to_name", "新阶段", "text", 130),
                ("reason", "说明", "text", 300),
                ("user_name", "操作人", "text", 110),
            ]
        )
        contact_actions = QWidget()
        cl = QHBoxLayout(contact_actions)
        cl.setContentsMargins(0, 0, 0, 0)
        add_contact = button("新增联系人", True)
        edit_contact = button("编辑")
        remove_contact = button("删除", danger=True)
        add_contact.clicked.connect(self._add_contact)
        edit_contact.clicked.connect(self._edit_contact)
        remove_contact.clicked.connect(self._remove_contact)
        cl.addWidget(add_contact)
        cl.addWidget(edit_contact)
        cl.addWidget(remove_contact)
        cl.addStretch(1)
        contact_page = QWidget()
        cpl = QVBoxLayout(contact_page)
        cpl.addWidget(contact_actions)
        cpl.addWidget(self.contacts)
        self.tabs.addTab(contact_page, "联系人")
        # 用户需求
        requirement_page = QWidget()
        rpl = QVBoxLayout(requirement_page)
        requirement_actions = QHBoxLayout()
        self.requirement_buttons = {}
        for text, primary, slot, permission in (
            ("新建需求", True, self._add_requirement, "lead.edit"),
            ("编辑草稿", False, self._edit_requirement, "lead.edit"),
            ("确认需求", False, self._confirm_requirement, "lead.edit"),
            ("标记变更", False, self._change_requirement, "lead.edit"),
            ("需求文档", False, self._requirement_attachments, "lead.view"),
        ):
            btn = button(text, primary)
            btn.clicked.connect(slot)
            btn.setEnabled(ctx.permissions.can(permission))
            requirement_actions.addWidget(btn)
            self.requirement_buttons[text] = btn
        requirement_actions.addStretch(1)
        rpl.addLayout(requirement_actions)
        rpl.addWidget(self.requirements)
        self.tabs.addTab(requirement_page, "用户需求")
        # 方案报价
        quote_page = QWidget()
        qpl = QVBoxLayout(quote_page)
        quote_actions = QHBoxLayout()
        self.quote_buttons = {}
        for text, primary, slot, permission in (
            ("新建报价", True, self._add_quote, "lead.edit"),
            ("编辑草稿", False, self._edit_quote, "lead.edit"),
            ("提交报价", False, self._submit_quote, "lead.edit"),
            ("客户接受", False, self._accept_quote, "lead.edit"),
            ("客户拒绝", False, self._reject_quote, "lead.edit"),
            ("标记过期", False, self._expire_quote, "lead.edit"),
            ("报价文档", False, self._quote_attachments, "lead.view"),
        ):
            btn = button(text, primary, danger=text == "客户拒绝")
            btn.clicked.connect(slot)
            btn.setEnabled(ctx.permissions.can(permission))
            quote_actions.addWidget(btn)
            self.quote_buttons[text] = btn
        quote_actions.addStretch(1)
        qpl.addLayout(quote_actions)
        qpl.addWidget(self.quotes)
        self.tabs.addTab(quote_page, "方案报价")
        self.tabs.addTab(self.followups, "跟进时间线")
        self.tabs.addTab(self.tasks, "跟进待办")
        self.tabs.addTab(self.history, "阶段历史")
        root.addWidget(self.tabs, 1)
        if not ctx.permissions.can("lead.edit"):
            add_contact.setEnabled(False)
            edit_contact.setEnabled(False)
            remove_contact.setEnabled(False)
        if not ctx.permissions.can("lead.followup"):
            add_followup.setEnabled(False)
        self.refresh()

    def refresh(self):
        lead = self.ctx.leads.get_lead(self.lead_id)
        self.title_label.setText(
            "%s · %s" % (lead["lead_no"], lead["title"])
        )
        self.info_label.setText(
            "客户：%s　代理公司：%s　业务线：%s　负责人：%s　"
            "阶段：%s　预计金额：%s 元　赢单概率：%.0f%%　"
            "预计签约：%s　下次跟进：%s（%s）"
            % (
                lead["customer_display"],
                lead["partner_name"] or "—",
                lead["business_line_name"] or "—",
                lead["owner_name"],
                lead["stage_name"],
                cents_text(lead["estimated_amount_cents"]),
                (lead["probability_bp"] or 0) / 100.0,
                lead["expected_sign_date"] or "—",
                lead["next_followup_date"] or "—",
                lead["followup_state"],
            )
        )
        contacts = self.ctx.leads.list_contacts(self.lead_id)
        for item in contacts:
            item["primary_name"] = "是" if item["is_primary"] else ""
        self.contacts.set_rows(contacts)
        self.requirements.set_rows(
            self.ctx.leads.list_requirements(self.lead_id)
        )
        quotes = self.ctx.leads.list_quotes(self.lead_id)
        for item in quotes:
            item["current_name"] = "是" if item["is_current"] else ""
        self.quotes.set_rows(quotes)
        self.followups.set_rows(self.ctx.leads.list_followups(self.lead_id))
        self.tasks.set_rows(self.ctx.leads.list_tasks(lead_id=self.lead_id))
        self.history.set_rows(
            self.ctx.leads.list_stage_history(self.lead_id)
        )

    def _add_requirement(self):
        dlg = RequirementDialog(self.ctx, parent=self)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_requirement(
                self.lead_id, d.values()
            )
        ):
            self.refresh()

    def _edit_requirement(self):
        row = self.requirements.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择需求版本")
            return
        if row["status"] != "draft":
            QMessageBox.information(
                self, "提示", "已确认或归档的需求只能新建版本"
            )
            return
        dlg = RequirementDialog(self.ctx, row, self)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_requirement(
                self.lead_id, d.values(), row["id"]
            )
        ):
            self.refresh()

    def _confirm_requirement(self):
        row = self.requirements.selected_row()
        if row:
            try:
                self.ctx.leads.set_requirement_status(
                    row["id"], "confirmed"
                )
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _change_requirement(self):
        row = self.requirements.selected_row()
        if row:
            try:
                self.ctx.leads.set_requirement_status(
                    row["id"], "changed"
                )
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _requirement_attachments(self):
        row = self.requirements.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择需求版本")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "lead_requirement",
            row["id"],
            "需求 V%s · %s" % (row["version_no"], row["title"]),
            self,
            documents=True,
            categories=[
                "需求说明书",
                "调研纪要",
                "客户参数/招标文件",
                "需求确认单",
                "需求变更",
                "其他",
            ],
        )
        dlg.exec()

    def _add_quote(self):
        dlg = QuoteDialog(self.ctx, parent=self)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_quote(self.lead_id, d.values())
        ):
            self.refresh()

    def _edit_quote(self):
        row = self.quotes.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择报价版本")
            return
        if row["status"] != "draft":
            QMessageBox.information(
                self, "提示", "已提交报价已锁定，请新建版本"
            )
            return
        dlg = QuoteDialog(self.ctx, row, self)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_quote(
                self.lead_id, d.values(), row["id"]
            )
        ):
            self.refresh()

    def _quote_status(self, status, reason=""):
        row = self.quotes.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择报价版本")
            return
        try:
            self.ctx.leads.set_quote_status(row["id"], status, reason)
            self.refresh()
        except Exception as exc:
            show_error(self, exc)

    def _submit_quote(self):
        if confirm(self, "提交报价", "提交后报价金额和附件将锁定，确定继续？"):
            self._quote_status("submitted")

    def _accept_quote(self):
        if confirm(self, "客户接受", "将该报价标记为客户接受版本？"):
            self._quote_status("accepted")

    def _reject_quote(self):
        reason, ok = QInputDialog.getText(
            self, "客户拒绝", "请输入客户拒绝或未采用原因："
        )
        if ok and reason.strip():
            self._quote_status("rejected", reason)

    def _expire_quote(self):
        if confirm(self, "标记报价过期", "确定将该报价版本标记为已过期？"):
            self._quote_status("expired")

    def _quote_attachments(self):
        row = self.quotes.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择报价版本")
            return
        dlg = AttachmentDialog(
            self.ctx,
            "lead_quote",
            row["id"],
            "报价 V%s · %s" % (row["version_no"], row["quote_no"]),
            self,
            documents=True,
            categories=[
                "方案书",
                "报价单",
                "演示材料",
                "客户确认文件",
                "其他",
            ],
        )
        dlg.exec()

    def _contact_dialog(self, data=None):
        data = data or {}
        dlg = FormDialog("编辑联系人" if data else "新增联系人", 520, self)
        dlg.add_line("name", "姓名 *", data.get("name", ""))
        dlg.add_line("position", "职位", data.get("position", ""))
        dlg.add_line("phone", "手机", data.get("phone", ""))
        dlg.add_line("wechat", "微信", data.get("wechat", ""))
        dlg.add_line("email", "邮箱", data.get("email", ""))
        dlg.add_combo(
            "decision_role",
            "决策角色",
            [
                ("未填写", ""),
                ("决策人", "决策人"),
                ("使用人", "使用人"),
                ("影响人", "影响人"),
                ("采购", "采购"),
                ("财务", "财务"),
                ("其他", "其他"),
            ],
            data.get("decision_role") or "",
        )
        dlg.add_check(
            "is_primary", "主要联系人", bool(data.get("is_primary"))
        )
        dlg.add_line("remark", "备注", data.get("remark", ""))
        return dlg

    def _add_contact(self):
        dlg = self._contact_dialog()
        if dlg.save_with(
            lambda d: self.ctx.leads.save_contact(
                self.lead_id, d.values()
            )
        ):
            self.refresh()

    def _edit_contact(self):
        row = self.contacts.selected_row()
        if not row:
            return
        dlg = self._contact_dialog(row)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_contact(
                self.lead_id, d.values(), row["id"]
            )
        ):
            self.refresh()

    def _remove_contact(self):
        row = self.contacts.selected_row()
        if row and confirm(self, "删除联系人", "确定删除该联系人？"):
            try:
                self.ctx.leads.delete_contact(row["id"])
                self.refresh()
            except Exception as exc:
                show_error(self, exc)

    def _add_followup(self):
        dlg = FollowupDialog(self.ctx, self.lead_id, self)
        if dlg.save_with(
            lambda d: self.ctx.leads.add_followup(
                self.lead_id, d.values()
            )
        ):
            self.refresh()

    def _attachments(self):
        lead = self.ctx.leads.get_lead(self.lead_id)
        dlg = AttachmentDialog(
            self.ctx,
            "lead",
            self.lead_id,
            "线索 " + lead["lead_no"],
            self,
        )
        dlg.exec()


class LeadsPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "线索台账",
            "线索、跟进、阶段变化和合同转化使用同一条业务记录",
        )
        self.buttons = {}
        for text, primary, permission, slot in (
            ("新增线索", True, "lead.edit", self._add),
            ("编辑", False, "lead.edit", self._edit),
            ("查看详情", False, "lead.view", self._detail),
            ("新增跟进", False, "lead.followup", self._followup),
            ("推进阶段", False, "lead.followup", self._stage),
            ("关闭线索", False, "lead.followup", self._close_lead),
            ("转为合同", False, "lead.convert", self._convert),
        ):
            btn = header.add_action(button(text, primary))
            btn.clicked.connect(slot)
            btn.setEnabled(ctx.permissions.can(permission))
            self.buttons[text] = btn
        root.addWidget(header)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("线索编号、名称、客户或联系人")
        connect_debounced_search(self.search, self.refresh)
        self.stage_filter = QComboBox()
        self.stage_filter.setFixedWidth(150)
        self.stage_filter.addItem("全部阶段", "")
        for code, name, probability in STAGES:
            self.stage_filter.addItem(name, code)
        self.stage_filter.currentIndexChanged.connect(self.refresh)
        self.priority_filter = QComboBox()
        self.priority_filter.setFixedWidth(110)
        self.priority_filter.addItem("全部优先级", "")
        for item in ("高", "中", "低"):
            self.priority_filter.addItem(item, item)
        self.priority_filter.currentIndexChanged.connect(self.refresh)
        self.follow_filter = QComboBox()
        self.follow_filter.setFixedWidth(140)
        self.follow_filter.addItem("全部跟进状态", "")
        for item in ("待跟进", "即将到期", "今日跟进", "已逾期", "无计划", "已结束"):
            self.follow_filter.addItem(item, item)
        self.follow_filter.currentIndexChanged.connect(self.refresh)
        reset = button("重置")
        reset.clicked.connect(self._reset_filters)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.stage_filter)
        filters.addWidget(self.priority_filter)
        filters.addWidget(self.follow_filter)
        filters.addWidget(reset)
        root.addLayout(filters)
        self.table = DataTable(
            [
                ("lead_no", "线索编号", "text", 145),
                ("created_at", "创建时间", "text", 150),
                ("title", "线索名称", "text", 190),
                ("customer_display", "客户", "text", 170),
                ("contact_name", "联系人", "text", 105),
                ("partner_name", "代理公司", "text", 140),
                ("business_line_name", "业务线", "text", 90),
                ("stage_name", "阶段", "text", 110),
                ("estimated_amount_cents", "预计金额", "money", 120),
                ("probability_bp", "概率", "int", 65),
                ("expected_sign_date", "预计签约", "text", 100),
                ("owner_name", "负责人", "text", 100),
                ("priority", "优先级", "text", 70),
                ("next_followup_date", "下次跟进", "text", 100),
                ("followup_state", "跟进状态", "tag", 95),
                ("contract_nos", "合同", "text", 150),
            ]
        )
        self.table.set_tag_style(
            "followup_state",
            {
                "已逾期": ("#c43c4a", "#fdebed"),
                "今日跟进": ("#b26a00", "#fff2d9"),
                "即将到期": ("#b26a00", "#fff7e6"),
                "待跟进": ("#1769e0", "#eaf2ff"),
                "无计划": ("#697586", "#eef1f4"),
                "已结束": ("#18794e", "#e7f4ef"),
            },
        )
        self.table.rowActivated.connect(
            lambda row: self._detail(row=row)
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(
            self.ctx.leads.list_leads(
                self.search.text().strip(),
                self.stage_filter.currentData() or "",
                self.priority_filter.currentData() or "",
                self.follow_filter.currentData() or "",
            )
        )

    def _reset_filters(self):
        self.search.clear()
        self.stage_filter.setCurrentIndex(0)
        self.priority_filter.setCurrentIndex(0)
        self.follow_filter.setCurrentIndex(0)

    def _selected_or_detail(self):
        return self.table.selected_row()

    def _add(self):
        dlg = LeadDialog(self.ctx)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_lead(d.values())
        ):
            self.refresh()

    def _edit(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = LeadDialog(self.ctx, row, self)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_lead(d.values(), row["id"])
        ):
            self.refresh()

    def _detail(self, row=None):
        row = row if isinstance(row, dict) else self.table.selected_row()
        if not row:
            QMessageBox.information(self, "提示", "请先选择线索")
            return
        dlg = LeadDetailDialog(self.ctx, row["id"], self)
        dlg.exec()
        self.refresh()

    def _followup(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = FollowupDialog(self.ctx, row["id"], self)
        if dlg.save_with(
            lambda d: self.ctx.leads.add_followup(row["id"], d.values())
        ):
            self.refresh()

    def _stage(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = StageDialog(self.ctx, row, self)
        if dlg.save_with(
            lambda d: self.ctx.leads.change_stage(
                row["id"],
                d.value("stage"),
                d.value("reason") or "",
                d.value("lost_reason_category") or "",
                d.value("lost_reason") or "",
            )
        ):
            self.refresh()

    def _close_lead(self):
        row = self.table.selected_row()
        if not row:
            return
        dlg = FormDialog("关闭线索 · " + row["title"], 500, self)
        dlg.add_combo(
            "outcome",
            "关闭类型 *",
            [("已失效/无效", "invalid"), ("已过期", "expired")],
        )
        dlg.add_text("reason", "失效/过期原因 *", "", 70)
        if dlg.save_with(
            lambda d: self.ctx.leads.change_stage(
                row["id"], d.value("outcome"), d.value("reason")
            )
        ):
            self.refresh()

    def _convert(self):
        row = self.table.selected_row()
        if not row:
            return
        if row["stage"] != "won":
            QMessageBox.information(
                self, "提示", "请先将线索推进到“赢单待转合同”阶段"
            )
            return
        dlg = FormDialog("转为合同草稿", 520, self)
        dlg.add_line("contract_no", "合同编号（可自动生成）", "")
        dlg.add_line(
            "total_amount", "合同总额", _money(row["estimated_amount_cents"])
        )
        result = {}

        def convert(d):
            result["id"] = self.ctx.leads.convert_to_contract(
                row["id"], d.value("contract_no"), d.value("total_amount")
            )

        if dlg.save_with(convert):
            self.refresh()
            QMessageBox.information(
                self, "已转合同", "已生成合同草稿 #%s" % result["id"]
            )


class LeadTasksPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader("跟进待办", "按计划日期管理今日、即将到期和逾期跟进")
        add = header.add_action(button("新建待办", True))
        done = header.add_action(button("标记完成"))
        cancel = header.add_action(button("取消待办", danger=True))
        add.clicked.connect(self._add)
        done.clicked.connect(lambda: self._set_status("completed"))
        cancel.clicked.connect(lambda: self._set_status("cancelled"))
        for btn in (add, done, cancel):
            btn.setEnabled(ctx.permissions.can("lead.followup"))
        root.addWidget(header)
        self.scope = QComboBox()
        self.scope.setFixedWidth(150)
        for label, value in (
            ("全部待办", "all"),
            ("仅待跟进", "pending"),
            ("今日跟进", "今日跟进"),
            ("即将到期", "即将到期"),
            ("已逾期", "已逾期"),
            ("已完成", "completed"),
        ):
            self.scope.addItem(label, value)
        self.scope.currentIndexChanged.connect(self.refresh)
        root.addWidget(self.scope)
        self.table = DataTable(
            [
                ("due_date", "计划日期", "text", 100),
                ("lead_no", "线索编号", "text", 140),
                ("lead_title", "线索名称", "text", 190),
                ("title", "待办内容", "text", 260),
                ("owner_name", "负责人", "text", 100),
                ("priority", "优先级", "text", 70),
                ("due_state", "跟进状态", "tag", 95),
                ("status_name", "待办状态", "text", 85),
            ]
        )
        self.table.set_tag_style(
            "due_state",
            {
                "已逾期": ("#c43c4a", "#fdebed"),
                "今日跟进": ("#b26a00", "#fff2d9"),
                "即将到期": ("#b26a00", "#fff7e6"),
                "已完成": ("#18794e", "#e7f4ef"),
            },
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(
            self.ctx.leads.list_tasks(
                scope=self.scope.currentData() or "all"
            )
        )

    def _add(self):
        leads = [
            lead
            for lead in self.ctx.leads.list_leads()
            if lead["stage"]
            not in ("converted", "lost", "invalid", "expired")
        ]
        if not leads:
            QMessageBox.information(self, "提示", "没有可添加待办的活跃线索")
            return
        dlg = FormDialog("新建跟进待办", 560, self)
        dlg.add_combo(
            "lead_id",
            "线索 *",
            [
                (lead["lead_no"] + " · " + lead["title"], lead["id"])
                for lead in leads
            ],
        )
        dlg.add_line("title", "待办内容 *", "")
        dlg.add_date(
            "due_date",
            "计划日期 *",
            dt.date.today().isoformat(),
        )
        dlg.add_combo(
            "priority",
            "优先级",
            [("高", "高"), ("中", "中"), ("低", "低")],
            "中",
        )
        dlg.add_text("remark", "备注", "", 50)
        if dlg.save_with(
            lambda d: self.ctx.leads.save_task(
                d.value("lead_id"), d.values()
            )
        ):
            self.refresh()

    def _set_status(self, status):
        row = self.table.selected_row()
        if row:
            try:
                self.ctx.leads.set_task_status(row["id"], status)
                self.refresh()
            except Exception as exc:
                show_error(self, exc)


class LeadBoardPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "商机看板",
            "按阶段查看预计金额、下次跟进和逾期风险；双击卡片查看详情",
        )
        refresh = header.add_action(button("刷新", True))
        refresh.clicked.connect(self.refresh)
        root.addWidget(header)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        root.addWidget(self.scroll, 1)

    def refresh(self, *args):
        leads = self.ctx.leads.list_leads()
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        active = [
            (code, name)
            for code, name, probability in STAGES
            if code
            in (
                "new",
                "contacted",
                "qualified",
                "proposal",
                "negotiation",
                "closing",
                "won",
            )
        ]
        for code, name in active:
            items = [lead for lead in leads if lead["stage"] == code]
            column = QFrame()
            column.setObjectName("card")
            column.setFixedWidth(255)
            col_layout = QVBoxLayout(column)
            amount = sum(int(lead["estimated_amount_cents"] or 0) for lead in items)
            title = QLabel(
                "%s  %d 条\n预计 %s 元" % (name, len(items), cents_text(amount))
            )
            title.setStyleSheet("font-weight: 700; color: #1769e0;")
            col_layout.addWidget(title)
            cards = QListWidget()
            cards.setStyleSheet("QListWidget { border: 0; background: transparent; }")
            for lead in items:
                item = QListWidgetItem(
                    "%s\n%s\n%s 元 · %s\n下次跟进：%s（%s）"
                    % (
                        lead["title"],
                        lead["customer_display"],
                        cents_text(lead["estimated_amount_cents"]),
                        lead["owner_name"],
                        lead["next_followup_date"] or "未计划",
                        lead["followup_state"],
                    )
                )
                item.setData(Qt.UserRole, lead["id"])
                cards.addItem(item)
            cards.itemDoubleClicked.connect(self._open_card)
            col_layout.addWidget(cards, 1)
            layout.addWidget(column)
        layout.addStretch(1)
        self.scroll.setWidget(holder)

    def _open_card(self, item):
        dlg = LeadDetailDialog(
            self.ctx, int(item.data(Qt.UserRole)), self
        )
        dlg.exec()
        self.refresh()


class LeadAnalysisPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(
            PageHeader(
                "转化分析",
                "线索漏斗、预计商机、加权预测、转化率和平均转化周期",
            )
        )
        grid = QGridLayout()
        keys = [
            ("total", "线索总数"),
            ("active", "活跃线索"),
            ("pipeline", "当前商机金额"),
            ("forecast", "加权预测金额"),
            ("overdue", "逾期待办"),
            ("convert", "线索转合同率"),
            ("cycle", "平均转化周期"),
        ]
        self.cards = {}
        for idx, (key, title) in enumerate(keys):
            card = KpiCard(title)
            self.cards[key] = card
            grid.addWidget(card, idx // 4, idx % 4)
        root.addLayout(grid)
        self.stage_table = DataTable(
            [
                ("stage", "阶段", "text", 160),
                ("count", "线索数", "int", 90),
                ("estimated_amount_cents", "预计金额", "money", 130),
                ("weighted_amount_cents", "加权金额", "money", 130),
            ]
        )
        self.source_table = DataTable(
            [
                ("source", "来源", "text", 160),
                ("count", "线索数", "int", 90),
                ("converted", "已转合同", "int", 90),
                ("estimated_amount_cents", "预计金额", "money", 130),
            ]
        )
        tabs = QTabWidget()
        tabs.addTab(self.stage_table, "按阶段")
        tabs.addTab(self.source_table, "按来源")
        root.addWidget(tabs, 1)

    def refresh(self, *args):
        data = self.ctx.leads.analysis()
        self.cards["total"].set_value(str(data["total_leads"]))
        self.cards["active"].set_value(str(data["active_count"]))
        self.cards["pipeline"].set_value(cents_text(data["pipeline_amount_cents"]))
        self.cards["forecast"].set_value(cents_text(data["weighted_forecast_cents"]))
        self.cards["overdue"].set_value(
            str(data["overdue_tasks"]),
            level="danger" if data["overdue_tasks"] else "default",
        )
        self.cards["convert"].set_value(
            "%.1f%%" % (data["conversion_rate"] * 100)
        )
        self.cards["cycle"].set_value(
            "%.1f 天" % data["average_cycle_days"]
        )
        self.stage_table.set_rows(data["stages"])
        self.source_table.set_rows(data["sources"])

