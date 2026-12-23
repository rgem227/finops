from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..money import cents_text
from .widgets import (
    DataTable,
    FormDialog,
    GroupedBarChart,
    KpiCard,
    PageHeader,
    button,
    confirm,
)
from .warranty_renewal_dialog import WarrantyRenewalDialog


STATUS_NAMES = {"draft": "草稿/试算", "trial": "已确认快照", "closed": "已关账"}


class DashboardPage(QWidget):
    navigateRequested = Signal(str)
    contractRequested = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("dashboardScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded
        )
        self.scroll.verticalScrollBar().setSingleStep(36)
        content = QWidget()
        content.setObjectName("pageRoot")
        content.setMinimumHeight(1080)
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll)
        root = QVBoxLayout(content)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)
        self.header = PageHeader("驾驶舱", "只展示当期经营结果、数据完整性和待处理事项")
        root.addWidget(self.header)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        keys = [
            ("revenue", "本期确认收入"),
            ("receipts", "本期回款"),
            ("labor", "月度人员成本"),
            ("travel", "期间差旅费用"),
            ("idle", "闲置人力"),
            ("company", "公司成本费用"),
            ("profit", "期间经营毛利"),
            ("unallocated", "待核销开票"),
        ]
        self.cards = {}
        for idx, (key, title) in enumerate(keys):
            card = KpiCard(title)
            self.cards[key] = card
            grid.addWidget(card, idx // 4, idx % 4)
        root.addLayout(grid)

        self.state = QLabel("")
        self.state.setObjectName("muted")
        root.addWidget(self.state)

        self.warning = QLabel("")
        self.warning.setObjectName("warningBanner")
        self.warning.setWordWrap(True)
        root.addWidget(self.warning)

        risk_grid = QGridLayout()
        risk_grid.setHorizontalSpacing(12)
        risk_grid.setVerticalSpacing(12)
        risk_cards = [
            ("outstanding", "累计未回款金额", 0),
            ("warranty_due", "30天内质保到期", 1),
            ("warranty_expired", "到期未续保合同", 2),
            ("warranty_incomplete", "质保信息待完善", 3),
        ]
        self.risk_cards = {}
        for index, (key, title, tab_index) in enumerate(risk_cards):
            card = KpiCard(title)
            card.set_clickable(
                True, "点击查看对应的风险合同明细"
            )
            card.clicked.connect(
                lambda checked=False, idx=tab_index: self._show_risk_tab(
                    idx
                )
            )
            self.risk_cards[key] = card
            risk_grid.addWidget(card, 0, index)
        root.addLayout(risk_grid)

        charts = QHBoxLayout()
        charts.setSpacing(12)
        self.trend_chart = GroupedBarChart(
            "近 6 个月收入 / 回款 / 总成本趋势"
        )
        self.cost_chart = GroupedBarChart("本期成本结构")
        charts.addWidget(self.trend_chart, 3)
        charts.addWidget(self.cost_chart, 2)

        workspace = QHBoxLayout()
        workspace.setSpacing(12)
        risk_panel = QFrame()
        risk_panel.setObjectName("card")
        risk_layout = QVBoxLayout(risk_panel)
        risk_layout.setContentsMargins(14, 12, 14, 12)
        risk_layout.setSpacing(8)
        risk_header = QHBoxLayout()
        risk_title = QLabel("重点风险合同")
        risk_title.setObjectName("sectionTitle")
        risk_header.addWidget(risk_title)
        risk_header.addStretch(1)
        self.risk_buttons = {}
        for text, primary, slot in (
            ("查看合同", False, self._open_selected_contract),
            ("关联续保合同", False, self._renew_selected),
            ("取消关联", False, self._revoke_selected),
            ("标记不续保", False, self._not_renew_selected),
        ):
            item = button(text, primary)
            item.clicked.connect(slot)
            risk_header.addWidget(item)
            self.risk_buttons[text] = item
        risk_layout.addLayout(risk_header)
        self.risk_tabs = QTabWidget()
        self.risk_tabs.setDocumentMode(True)
        self.risk_tabs.setMinimumHeight(310)
        self.outstanding_table = DataTable(
            [
                ("contract_no", "合同编号", "text", 130),
                ("contract_name", "合同名称", "text", 170),
                ("customer_name", "客户", "text", 150),
                ("total_amount_cents", "合同金额", "money", 110),
                ("net_received_cents", "净回款", "money", 110),
                ("outstanding_cents", "未回款", "money", 120),
                ("receipt_ratio", "回款比例", "percent", 85),
                ("collection_state", "回款状态", "tag", 90),
                ("status_name", "合同状态", "text", 80),
            ]
        )
        self.outstanding_table.set_tag_style(
            "collection_state",
            {
                "未回款": ("#c43c4a", "#fdebed"),
                "部分回款": ("#b26a00", "#fff2d9"),
            },
        )
        self.expiring_table = DataTable(
            [
                ("contract_no", "合同编号", "text", 130),
                ("contract_name", "合同名称", "text", 180),
                ("customer_name", "客户", "text", 150),
                ("warranty_end_date", "质保到期日", "text", 105),
                ("days_left", "剩余天数", "int", 80),
                ("renewal_status", "续保状态", "tag", 90),
                ("current_service_contract_no", "当前运维合同", "text", 150),
                ("renewal_contract_name", "下一运维合同", "text", 190),
                ("owner_name", "负责人", "text", 90),
            ]
        )
        self.expiring_table.set_tag_style(
            "renewal_status",
            {
                "待续保": ("#b26a00", "#fff2d9"),
                "续保合同待确认": ("#b26a00", "#fff2d9"),
                "续保合同待生效": ("#1769e0", "#eaf2ff"),
                "不续保": ("#697586", "#eef1f4"),
            },
        )
        self.expired_table = DataTable(
            [
                ("contract_no", "合同编号", "text", 130),
                ("contract_name", "合同名称", "text", 180),
                ("customer_name", "客户", "text", 150),
                ("warranty_end_date", "质保到期日", "text", 105),
                ("days_overdue", "已过期天数", "int", 90),
                ("renewal_status", "续保状态", "tag", 110),
                ("current_service_contract_no", "当前运维合同", "text", 150),
                ("renewal_contract_name", "下一运维合同", "text", 190),
                ("owner_name", "负责人", "text", 90),
                ("renewal_remark", "续保说明", "text", 170),
            ]
        )
        self.expired_table.set_tag_style(
            "renewal_status",
            {
                "已到期未续保": ("#c43c4a", "#fdebed"),
                "续保合同待确认": ("#b26a00", "#fff2d9"),
                "续保合同待生效": ("#1769e0", "#eaf2ff"),
                "不续保": ("#697586", "#eef1f4"),
                "明确不续保": ("#697586", "#eef1f4"),
            },
        )
        self.incomplete_table = DataTable(
            [
                ("contract_no", "合同编号", "text", 130),
                ("contract_name", "合同名称", "text", 180),
                ("customer_name", "客户", "text", 150),
                ("status", "项目状态", "text", 90),
                ("owner_name", "负责人", "text", 90),
                ("renewal_status", "续保状态", "tag", 90),
            ]
        )
        self.incomplete_table.set_tag_style(
            "renewal_status",
            {"待确认": ("#697586", "#eef1f4")},
        )
        self.risk_tabs.addTab(
            self.outstanding_table, "未回款合同 (0)"
        )
        self.risk_tabs.addTab(
            self.expiring_table, "30天内到期 (0)"
        )
        self.risk_tabs.addTab(
            self.expired_table, "到期未续保 (0)"
        )
        self.risk_tabs.addTab(
            self.incomplete_table, "信息待完善 (0)"
        )
        for table in (
            self.outstanding_table,
            self.expiring_table,
            self.expired_table,
            self.incomplete_table,
        ):
            table.rowActivated.connect(self._contract_activated)
            table.itemSelectionChanged.connect(
                self._update_risk_actions
            )
        self.risk_tabs.currentChanged.connect(
            self._update_risk_actions
        )
        risk_layout.addWidget(self.risk_tabs, 1)
        workspace.addWidget(risk_panel, 3)

        todo_panel = QFrame()
        todo_panel.setObjectName("card")
        todo_layout = QVBoxLayout(todo_panel)
        todo_layout.setContentsMargins(14, 12, 14, 12)
        todo_layout.setSpacing(8)
        todo_title = QLabel("待办事项")
        todo_title.setObjectName("sectionTitle")
        todo_layout.addWidget(todo_title)
        self.todo = DataTable(
            [
                ("kind", "待办类型", "text", 180),
                ("count", "数量", "int", 80),
                ("action", "建议处理", "text", 0),
            ]
        )
        self.todo.setMinimumHeight(240)
        self.todo.cellClicked.connect(self._todo_clicked)
        todo_layout.addWidget(self.todo, 1)
        workspace.addWidget(todo_panel, 2)
        root.addLayout(workspace, 1)
        root.addLayout(charts)
        self._update_risk_actions()

    def refresh(self, *args):
        period = self.ctx.period()
        d = self.ctx.report.dashboard(period)
        self.cards["revenue"].set_value(cents_text(d["revenue_cents"]) + " 元")
        self.cards["receipts"].set_value(cents_text(d["receipts_cents"]) + " 元")
        self.cards["labor"].set_value(cents_text(d["labor_total_cents"]) + " 元")
        self.cards["travel"].set_value(cents_text(d["travel_cents"]) + " 元")
        self.cards["idle"].set_value(
            cents_text(d["idle_cents"]) + " 元",
            "未分摊到项目的月度人员成本",
            "warning" if d["idle_cents"] else "default",
        )
        self.cards["company"].set_value(cents_text(d["company_cost_cents"]) + " 元")
        self.cards["profit"].set_value(
            cents_text(d["profit_cents"]) + " 元",
            "确认收入 − 全部人员成本 − 差旅 − 公司成本",
            "good" if d["profit_cents"] >= 0 else "danger",
        )
        self.cards["unallocated"].set_value(
            cents_text(d["invoice_unallocated_cents"]) + " 元",
            "已开票累计 − 已核销回款",
            "warning" if d["invoice_unallocated_cents"] else "default",
        )
        risks = d["risks"]
        outstanding = risks["outstanding"]
        warranty_due = risks["warranty_expiring"]
        warranty_expired = risks["warranty_expired"]
        warranty_incomplete = risks["warranty_incomplete"]
        self.risk_cards["outstanding"].set_value(
            cents_text(outstanding["amount_cents"]) + " 元",
            "%d 份合同尚未结清" % outstanding["count"],
            "warning" if outstanding["count"] else "good",
        )
        self.risk_cards["warranty_due"].set_value(
            "%d 份" % warranty_due["count"],
            "未来 %d 天内质保到期" % risks["warranty_days"],
            "warning" if warranty_due["count"] else "good",
        )
        self.risk_cards["warranty_expired"].set_value(
            "%d 份" % warranty_expired["count"],
            "其中 %d 份仍未处理"
            % warranty_expired["untreated_count"],
            "danger" if warranty_expired["untreated_count"] else "default",
        )
        self.risk_cards["warranty_incomplete"].set_value(
            "%d 份" % warranty_incomplete["count"],
            "尚未维护质保到期日",
            "warning" if warranty_incomplete["count"] else "good",
        )
        margin_text = (
            "%.1f%%" % (d["profit_margin"] * 100)
            if d.get("profit_margin") is not None
            else "暂无收入"
        )
        self.state.setText(
            "期间 %s　截止状态：%s　成本版本：%s　经营毛利率：%s"
            % (
                d["period"],
                STATUS_NAMES.get(d["status"], d["status"]),
                d["version"] or "未确认",
                margin_text,
            )
        )
        warnings = list(d.get("warnings") or [])
        if warranty_expired["count"]:
            warnings.append(
                "%d 份合同质保到期未续保"
                % warranty_expired["count"]
            )
        if warranty_due["count"]:
            warnings.append(
                "%d 份合同将在 %d 天内质保到期"
                % (warranty_due["count"], risks["warranty_days"])
            )
        if warranty_incomplete["count"]:
            warnings.append(
                "%d 份合同质保信息待完善"
                % warranty_incomplete["count"]
            )
        self.warning.setText(
            "经营预警：" + "；".join(warnings)
            if warnings
            else "经营预警：当前未触发阈值"
        )
        self.warning.setProperty("level", "warning" if warnings else "normal")
        self.warning.style().unpolish(self.warning)
        self.warning.style().polish(self.warning)
        trend = self.ctx.report.dashboard_trends(period, 6)
        self.trend_chart.set_data(
            [
                "%d月" % int(item["period"][5:7])
                for item in trend
            ],
            [
                {
                    "name": "确认收入",
                    "color": "#1769e0",
                    "values": [
                        item["revenue_cents"] for item in trend
                    ],
                },
                {
                    "name": "回款",
                    "color": "#18794e",
                    "values": [
                        item["receipts_cents"] for item in trend
                    ],
                },
                {
                    "name": "总成本",
                    "color": "#d97706",
                    "values": [
                        item["labor_total_cents"]
                        + item["travel_cents"]
                        + item["company_cost_cents"]
                        for item in trend
                    ],
                },
            ],
        )
        self.cost_chart.set_data(
            ["人员成本", "差旅费用", "公司成本"],
            [
                {
                    "name": "本期成本",
                    "color": "#7c3aed",
                    "values": [
                        d["labor_total_cents"],
                        d["travel_cents"],
                        d["company_cost_cents"],
                    ],
                }
            ],
        )
        self.outstanding_table.set_rows(outstanding["rows"])
        self.expiring_table.set_rows(warranty_due["rows"])
        self.expired_table.set_rows(warranty_expired["rows"])
        self.incomplete_table.set_rows(warranty_incomplete["rows"])
        self.risk_tabs.setTabText(
            0, "未回款合同 (%d)" % outstanding["count"]
        )
        self.risk_tabs.setTabText(
            1, "%d天内到期 (%d)"
            % (risks["warranty_days"], warranty_due["count"])
        )
        self.risk_tabs.setTabText(
            2, "到期未续保 (%d)" % warranty_expired["count"]
        )
        self.risk_tabs.setTabText(
            3, "信息待完善 (%d)" % warranty_incomplete["count"]
        )
        t = dict(d["todos"])
        t["warranty_expired"] = warranty_expired["count"]
        t["warranty_due"] = warranty_due["count"]
        labels = [
            ("warranty_expired", "到期未续保合同", "在风险合同页签标记续保或不续保"),
            ("warranty_due", "质保即将到期", "提前联系客户确认续保"),
            ("overdue_lead_task", "逾期线索跟进", "到线索待办处理"),
            ("draft_contract", "草稿合同", "补齐合同信息并提交确认"),
            ("draft_invoice", "草稿发票", "到发票管理确认或作废"),
            ("draft_receipt", "草稿回款", "核对到账信息并确认"),
            ("draft_trip", "草稿出差单", "补齐费用和归属合同"),
            ("draft_employee_cost", "草稿人员成本", "到月度人员成本核对并确认"),
            ("draft_flow", "草稿银行流水", "确认流水事实"),
            ("draft_ledger", "草稿收支明细", "补充合同和分类后确认"),
            ("unmatched_flow", "未匹配流水", "到匹配核对完成人工归集"),
        ]
        self.todo.set_rows(
            [
                {
                    "key": key,
                    "kind": label,
                    "count": t[key],
                    "action": action,
                }
                for key, label, action in labels
            ]
        )
        self._update_risk_actions()

    def _show_risk_tab(self, index):
        if 0 <= index < self.risk_tabs.count():
            self.risk_tabs.setCurrentIndex(index)
            self.scroll.ensureWidgetVisible(self.risk_tabs, 0, 0)
            self._update_risk_actions()

    def _active_risk_table(self):
        tables = (
            self.outstanding_table,
            self.expiring_table,
            self.expired_table,
            self.incomplete_table,
        )
        index = self.risk_tabs.currentIndex()
        return tables[index] if 0 <= index < len(tables) else None

    def _update_risk_actions(self, *args):
        table = self._active_risk_table()
        selected = bool(table and table.selected_row())
        self.risk_buttons["查看合同"].setEnabled(selected)
        can_edit = self.ctx.permissions.can("business.edit")
        warranty_tab = self.risk_tabs.currentIndex() in (1, 2, 3)
        self.risk_buttons["关联续保合同"].setEnabled(
            selected and warranty_tab and can_edit
        )
        self.risk_buttons["取消关联"].setEnabled(
            selected
            and warranty_tab
            and can_edit
            and bool(
                (table.selected_row() or {}).get(
                    "renewal_contract_name"
                )
            )
        )
        self.risk_buttons["标记不续保"].setEnabled(
            selected and warranty_tab and can_edit
        )

    @staticmethod
    def _contract_id(row):
        return int(row.get("contract_id") or row.get("id"))

    def _contract_activated(self, row):
        self.contractRequested.emit(self._contract_id(row))

    def _open_selected_contract(self):
        table = self._active_risk_table()
        row = table.selected_row() if table else None
        if not row:
            QMessageBox.information(self, "提示", "请先选择风险合同")
            return
        self.contractRequested.emit(self._contract_id(row))

    def _renew_selected(self):
        table = self._active_risk_table()
        row = table.selected_row() if table else None
        if not row:
            QMessageBox.information(self, "提示", "请先选择质保合同")
            return
        contract_id = self._contract_id(row)
        candidates = self.ctx.contract.renewal_candidates(contract_id)
        if not candidates:
            QMessageBox.information(
                self,
                "提示",
                "请先在合同台账建立新签运维合同，再关联续保",
            )
            return
        dlg = WarrantyRenewalDialog(
            self.ctx,
            contract_id,
            "%s · %s"
            % (
                row["contract_no"],
                row.get("contract_name") or "未命名合同",
            ),
            row.get("service_end_date")
            or row.get("warranty_end_date")
            or "",
            self,
        )
        if dlg.save_with(
            lambda d: d.save()
        ):
            self.refresh()

    def _revoke_selected(self):
        table = self._active_risk_table()
        row = table.selected_row() if table else None
        if not row:
            QMessageBox.information(self, "提示", "请先选择质保合同")
            return
        if not confirm(
            self,
            "取消续保关联",
            "确定取消“%s”当前关联的续保合同？取消后上一合同会重新进入到期风险。"
            % row["contract_name"],
        ):
            return
        try:
            self.ctx.contract.revoke_warranty_renewal(
                self._contract_id(row),
                row.get("pending_renewal_contract_id"),
            )
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "操作未完成", str(exc))

    def _not_renew_selected(self):
        table = self._active_risk_table()
        row = table.selected_row() if table else None
        if not row:
            QMessageBox.information(self, "提示", "请先选择质保合同")
            return
        contract_id = self._contract_id(row)
        dlg = FormDialog(
            "标记不续保 · " + row["contract_no"], 500, self
        )
        dlg.add_text("reason", "不续保原因 *", "", 80)
        if dlg.save_with(
            lambda d: self.ctx.contract.mark_warranty_not_renewed(
                contract_id, d.value("reason")
            )
        ):
            self.refresh()

    def _todo_clicked(self, _row, _column):
        item = self.todo.selected_row()
        if not item:
            return
        key = item.get("key")
        risk_tabs = {
            "warranty_due": 1,
            "warranty_expired": 2,
        }
        if key in risk_tabs:
            self._show_risk_tab(risk_tabs[key])
            return
        pages = {
            "overdue_lead_task": "lead_tasks",
            "draft_contract": "contracts",
            "draft_invoice": "invoices",
            "draft_receipt": "receipts",
            "draft_trip": "travel",
            "draft_employee_cost": "employee_cost",
            "draft_flow": "bank_flows",
            "draft_ledger": "ledger",
            "unmatched_flow": "reconciliation",
        }
        target = pages.get(key)
        if target:
            self.navigateRequested.emit(target)

