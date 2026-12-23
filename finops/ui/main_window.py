from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QIcon
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QButtonGroup,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME
from ..services.master import ROLE_NAMES
from .context import AppContext
from .dashboard import DashboardPage
from .pages_analysis import (
    ContractContributionPage,
    CostAnalysisPage,
    FundsAnalysisPage,
    InvoiceReceiptAnalysisPage,
    LaborUtilizationPage,
    PeriodAnalysisPage,
    ReportCenterPage,
)
from .pages_contract import (
    ContractChangesPage,
    ContractsPage,
    CostResultsPage,
    CostTrialPage,
    DeliveryPage,
    EmployeeCostPage,
    IdleLaborPage,
    ProjectPersonnelPage,
    RenewalManagementPage,
)
from .pages_funds import (
    BankFlowPage,
    FundsOverviewPage,
    LedgerPage,
    ReconciliationPage,
)
from .pages_help import UserGuidePage
from .pages_leads import (
    LeadAnalysisPage,
    LeadBoardPage,
    LeadTasksPage,
    LeadsPage,
)
from .pages_maintenance import (
    MaintenanceCostPage,
    MaintenanceTasksPage,
)
from .pages_master import (
    BankAccountPage,
    CustomerPage,
    DictionaryPage,
    EmployeePage,
    InvoiceIssuerPage,
    PartnerPage,
    WorkCalendarPage,
)
from .pages_revenue import (
    AllocationPage,
    CostExpensePage,
    InvoicePage,
    PaymentPlanPage,
    ReceiptPage,
    RefundPage,
    RevenueRecognitionPage,
    TravelPage,
)
from .pages_system import (
    AuditPage,
    BackupPage,
    PeriodClosePage,
    RolesPage,
    SettingsPage,
    SoftwareUpdatePage,
    UsersPage,
)
from .widgets import CalendarPeriodEdit


LOGO_PATH = (
    Path(__file__).resolve().parent
    / "icons"
    / "app_logo.svg"
)


NAVIGATION = [
    ("dashboard", "驾驶舱", None),
    (
        "lead_group",
        "线索跟进",
        [
            ("leads", "线索台账"),
            ("lead_tasks", "跟进待办"),
            ("lead_board", "商机看板"),
            ("lead_analysis", "转化分析"),
        ],
    ),
    (
        "contracts_group",
        "合同与项目",
        [
            ("contracts", "合同台账"),
            ("changes", "合同变更"),
            ("delivery", "项目交付"),
            ("renewals", "续保管理"),
            ("maintenance_tasks", "运维任务"),
            ("personnel", "项目人员"),
        ],
    ),
    (
        "revenue_group",
        "收入与回款",
        [
            ("invoices", "发票管理"),
            ("plans", "付款计划"),
            ("receipts", "回款登记"),
            ("allocations", "回款核销"),
            ("refunds", "退款管理"),
            ("recognitions", "收入确认"),
        ],
    ),
    (
        "cost_group",
        "成本与人员",
        [
            ("employee_cost", "月度人员成本"),
            ("cost_trial", "成本试算"),
            ("cost_results", "月度成本结果"),
            ("maintenance_cost", "运维成本"),
            ("idle_labor", "闲置人力"),
            ("travel", "出差与差旅费用"),
            ("cost_expenses", "成本费用"),
        ],
    ),
    (
        "funds_group",
        "资金与流水",
        [
            ("funds_overview", "资金总览"),
            ("bank_flows", "银行流水"),
            ("ledger", "收支明细"),
            ("reconciliation", "匹配核对"),
        ],
    ),
    (
        "analysis_group",
        "经营分析",
        [
            ("contract_contribution", "合同贡献分析"),
            ("period_analysis", "期间经营分析"),
            ("labor_utilization", "人力利用率分析"),
            ("invoice_receipt", "开票回款分析"),
            ("cost_analysis", "成本费用分析"),
            ("funds_analysis", "资金收支分析"),
            ("reports", "报表中心"),
        ],
    ),
    (
        "master_group",
        "基础资料",
        [
            ("customers", "客户管理"),
            ("partners", "代理公司"),
            ("employees", "员工管理"),
            ("accounts", "银行账户"),
            ("dictionaries", "业务字典"),
            ("invoice_issuers", "开票主体"),
            ("calendar", "工作日历"),
        ],
    ),
    (
        "system_group",
        "系统管理",
        [
            ("users", "用户管理"),
            ("roles", "角色权限"),
            ("period_close", "期间关账"),
            ("audit", "审计日志"),
            ("backup", "备份与恢复"),
            ("software_update", "软件升级"),
            ("settings", "系统参数"),
            ("user_guide", "使用说明"),
        ],
    ),
]


PAGE_CLASSES = {
    "dashboard": DashboardPage,
    "leads": LeadsPage,
    "lead_tasks": LeadTasksPage,
    "lead_board": LeadBoardPage,
    "lead_analysis": LeadAnalysisPage,
    "contracts": ContractsPage,
    "changes": ContractChangesPage,
    "delivery": DeliveryPage,
    "renewals": RenewalManagementPage,
    "maintenance_tasks": MaintenanceTasksPage,
    "personnel": ProjectPersonnelPage,
    "invoices": InvoicePage,
    "plans": PaymentPlanPage,
    "receipts": ReceiptPage,
    "allocations": AllocationPage,
    "refunds": RefundPage,
    "recognitions": RevenueRecognitionPage,
    "employee_cost": EmployeeCostPage,
    "cost_trial": CostTrialPage,
    "cost_results": CostResultsPage,
    "maintenance_cost": MaintenanceCostPage,
    "idle_labor": IdleLaborPage,
    "travel": TravelPage,
    "cost_expenses": CostExpensePage,
    "funds_overview": FundsOverviewPage,
    "bank_flows": BankFlowPage,
    "ledger": LedgerPage,
    "reconciliation": ReconciliationPage,
    "contract_contribution": ContractContributionPage,
    "period_analysis": PeriodAnalysisPage,
    "labor_utilization": LaborUtilizationPage,
    "invoice_receipt": InvoiceReceiptAnalysisPage,
    "cost_analysis": CostAnalysisPage,
    "funds_analysis": FundsAnalysisPage,
    "reports": ReportCenterPage,
    "customers": CustomerPage,
    "partners": PartnerPage,
    "employees": EmployeePage,
    "accounts": BankAccountPage,
    "invoice_issuers": InvoiceIssuerPage,
    "dictionaries": DictionaryPage,
    "calendar": WorkCalendarPage,
    "users": UsersPage,
    "roles": RolesPage,
    "period_close": PeriodClosePage,
    "audit": AuditPage,
    "backup": BackupPage,
    "software_update": SoftwareUpdatePage,
    "settings": SettingsPage,
    "user_guide": UserGuidePage,
}

PRIMARY_BY_KEY = {
    key: label for key, label, children in NAVIGATION
}

PAGE_GROUP = {}
PAGE_TABS = {}
for _group_key, _group_label, _children in NAVIGATION:
    if _children is None:
        PAGE_GROUP[_group_key] = _group_key
        PAGE_TABS[_group_key] = []
    else:
        PAGE_TABS[_group_key] = _children
        for _child_key, _child_label in _children:
            PAGE_GROUP[_child_key] = _group_key

PAGE_PERMISSION_ANY = {
    "users": ("system.users", "system.admin"),
    "roles": ("system.admin",),
    "period_close": ("period.close", "system.admin"),
    "audit": ("audit.view", "system.admin"),
    "backup": ("system.backup", "system.admin"),
    "software_update": ("system.settings", "system.restore", "system.admin"),
    "settings": ("system.settings", "system.admin"),
}

GROUP_PERMISSION = {
    "lead_group": "lead.view",
    "contracts_group": "business.view",
    "revenue_group": "business.view",
    "cost_group": "business.view",
    "funds_group": "business.view",
    "analysis_group": "report.view",
    "master_group": "basic.view",
}


class MainWindow(QMainWindow):
    def __init__(self, db, user, parent=None, attachment_root=None):
        super().__init__(parent)
        self.db = db
        self.user = user
        self.ctx = AppContext(db, user, attachment_root=attachment_root)
        self.ctx.set_period_provider(self.current_period)
        self.ctx.set_as_of_provider(self.current_cutoff)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(LOGO_PATH)))
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)
        self.pages = {}
        self.current_key = None
        self._build_ui()
        initial = "dashboard" if self._page_allowed("dashboard") else None
        if initial is None:
            for key, _label, children in NAVIGATION:
                candidates = (
                    [item[0] for item in children]
                    if children
                    else [key]
                )
                initial = next(
                    (
                        item
                        for item in candidates
                        if self._page_allowed(item)
                    ),
                    None,
                )
                if initial:
                    break
        if initial:
            self.navigate(initial)

    def _build_ui(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 第一层：品牌 + 8 个业务一级入口。
        primary_header = QFrame()
        primary_header.setObjectName("primaryHeader")
        primary_layout = QHBoxLayout(primary_header)
        primary_layout.setContentsMargins(20, 0, 16, 0)
        primary_layout.setSpacing(4)

        brand_box = QWidget()
        brand_layout = QHBoxLayout(brand_box)
        brand_layout.setContentsMargins(0, 6, 20, 6)
        brand_layout.setSpacing(8)
        logo = QSvgWidget(str(LOGO_PATH))
        logo.setObjectName("brandLogo")
        logo.setFixedSize(38, 38)
        logo.setToolTip("财务运营分析系统")
        logo.setAccessibleName("财务运营分析系统 Logo")
        brand_layout.addWidget(logo)
        brand_text_box = QWidget()
        brand_text = QVBoxLayout(brand_text_box)
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(0)
        brand_title = QLabel("财务运营")
        brand_title.setObjectName("brandTitle")
        brand_sub = QLabel("FIN OPS")
        brand_sub.setObjectName("brandSub")
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_sub)
        brand_layout.addWidget(brand_text_box)
        primary_layout.addWidget(brand_box)

        self.primary_group = QButtonGroup(self)
        self.primary_group.setExclusive(True)
        self.primary_buttons = {}
        for key, label, children in NAVIGATION:
            allowed_children = (
                [
                    item
                    for item in children
                    if self._page_allowed(item[0])
                ]
                if children
                else []
            )
            if children is None and not self._page_allowed(key):
                continue
            if children is not None and not allowed_children:
                continue
            btn = QPushButton(label)
            btn.setObjectName("primaryNav")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda checked=False, k=key, ch=children: self._primary_clicked(k, ch)
            )
            self.primary_group.addButton(btn)
            self.primary_buttons[key] = btn
            primary_layout.addWidget(btn)
        primary_layout.addStretch(1)
        user_button = QPushButton(
            "%s · %s"
            % (
                self.user["display_name"],
                ROLE_NAMES.get(self.user["role"], self.user["role"]),
            )
        )
        menu = QMenu(user_button)
        role_text = menu.addAction(
            "当前角色：" + ROLE_NAMES.get(self.user["role"], self.user["role"])
        )
        role_text.setEnabled(False)
        menu.addSeparator()
        menu.addAction("刷新当前页", self.refresh_current)
        settings_action = menu.addAction(
            "系统参数", lambda: self.navigate("settings")
        )
        settings_action.setEnabled(
            self.ctx.permissions.can("system.settings")
            or self.ctx.permissions.can("system.admin")
        )
        backup_action = menu.addAction(
            "备份数据库", lambda: self.navigate("backup")
        )
        backup_action.setEnabled(
            self.ctx.permissions.can("system.backup")
            or self.ctx.permissions.can("system.admin")
        )
        menu.addSeparator()
        menu.addAction("退出系统", self.close)
        user_button.setMenu(menu)
        primary_layout.addWidget(user_button)
        outer.addWidget(primary_header)

        # 第二层：二级页面与全局业务上下文放在同一条紧凑栏内。
        self.module_bar = QWidget()
        self.module_bar.setObjectName("moduleBar")
        module_layout = QHBoxLayout(self.module_bar)
        module_layout.setContentsMargins(20, 5, 16, 5)
        module_layout.setSpacing(8)
        self.module_title = QLabel("")
        self.module_title.setObjectName("moduleTitle")
        module_layout.addWidget(self.module_title)
        self.module_tabs = QTabBar()
        self.module_tabs.setObjectName("moduleTabs")
        self.module_tabs.setExpanding(False)
        self.module_tabs.setDrawBase(False)
        self.module_tabs.setMinimumHeight(38)
        self.module_tabs.currentChanged.connect(self._module_tab_changed)
        module_layout.addWidget(self.module_tabs)
        module_layout.addStretch(1)

        module_layout.addWidget(QLabel("会计月份"))
        default_period = dt.date.today().strftime("%Y-%m")
        self.period_edit = CalendarPeriodEdit(default_period)
        self.period_edit.setFixedWidth(105)
        self.period_edit.setObjectName("contextInput")
        self.period_edit.setToolTip(
            "选择会计月份；默认当前自然月，不是开始日期"
        )
        self.period_edit.dateChanged.connect(self.period_changed)
        module_layout.addWidget(self.period_edit)
        module_layout.addWidget(QLabel("数据截至"))
        self.cutoff = QDateEdit(QDate.currentDate())
        self.cutoff.setCalendarPopup(True)
        self.cutoff.setDisplayFormat("yyyy-MM-dd")
        self.cutoff.setFixedWidth(112)
        self.cutoff.setObjectName("contextInput")
        self.cutoff.setToolTip("未结束项目计算人员成本时使用的数据截止日期；不是期间结束日")
        module_layout.addWidget(self.cutoff)
        self.state_label = QLabel("成本状态：—")
        self.state_label.setObjectName("contextPill")
        module_layout.addWidget(self.state_label)
        self.todo_label = QLabel("待处理 0")
        self.todo_label.setObjectName("contextPill")
        module_layout.addWidget(self.todo_label)
        outer.addWidget(self.module_bar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack)
        outer.addWidget(content, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("正式版数据库：%s" % self.db.path, 10000)

    def current_period(self):
        return self.period_edit.period_text()

    def current_cutoff(self):
        return self.cutoff.date().toString("yyyy-MM-dd")

    def period_changed(self, *args):
        self.refresh_current()

    def _update_context_status(self):
        period = self.current_period()
        try:
            d = self.ctx.report.dashboard(period)
            names = {
                "open": "未确认成本",
                "draft": "未确认成本",
                "trial": "成本已确认",
                "closed": "已关账",
            }
            state = names.get(d["status"], d["status"])
            todo = sum(int(v or 0) for v in d["todos"].values())
            self.state_label.setText("%s · %s" % (period, state))
            self.todo_label.setText("待处理 %d" % todo)
        except Exception:
            self.state_label.setText("%s · 状态读取失败" % period)
            self.todo_label.setText("待处理 —")

    def _primary_clicked(self, group_key, children):
        if children:
            allowed = [
                item for item in children if self._page_allowed(item[0])
            ]
            if allowed:
                self.navigate(allowed[0][0])
        else:
            self.navigate(group_key)

    def _page_allowed(self, key):
        if key == "user_guide":
            return True
        if key == "dashboard":
            return self.ctx.permissions.can("report.view")
        if key in PAGE_PERMISSION_ANY:
            return any(
                self.ctx.permissions.can(code)
                for code in PAGE_PERMISSION_ANY[key]
            )
        group = PAGE_GROUP.get(key)
        permission = GROUP_PERMISSION.get(group)
        return not permission or self.ctx.permissions.can(permission)

    def _module_tab_changed(self, index):
        key = self.module_tabs.tabData(index)
        if key and key != self.current_key:
            self.navigate(key)

    def _sync_navigation(self, key):
        group_key = PAGE_GROUP[key]
        self.primary_buttons[group_key].setChecked(True)
        tabs = PAGE_TABS[group_key]
        self.module_tabs.blockSignals(True)
        try:
            while self.module_tabs.count():
                self.module_tabs.removeTab(0)
            if not tabs:
                self.module_title.setText("本期经营总览")
                return
            self.module_title.setText(PRIMARY_BY_KEY[group_key])
            for child_key, child_label in tabs:
                if not self._page_allowed(child_key):
                    continue
                idx = self.module_tabs.addTab(child_label)
                self.module_tabs.setTabData(idx, child_key)
            current = -1
            for idx in range(self.module_tabs.count()):
                if self.module_tabs.tabData(idx) == key:
                    current = idx
                    break
            if current >= 0:
                self.module_tabs.setCurrentIndex(current)
        finally:
            self.module_tabs.blockSignals(False)

    def _page(self, key):
        if key in self.pages:
            return self.pages[key]
        cls = PAGE_CLASSES[key]
        page = cls(self.ctx)
        if hasattr(page, "navigateRequested"):
            page.navigateRequested.connect(self.navigate)
        if hasattr(page, "contractRequested"):
            page.contractRequested.connect(self._open_contract)
        self.pages[key] = page
        self.stack.addWidget(page)
        return page

    def navigate(self, key):
        if not self._page_allowed(key):
            QMessageBox.information(
                self, "无权限", "当前账号没有访问该页面的权限"
            )
            return
        page = self._page(key)
        self.stack.setCurrentWidget(page)
        self.current_key = key
        self._sync_navigation(key)
        if hasattr(page, "refresh"):
            try:
                page.refresh()
            except Exception as exc:
                QMessageBox.warning(self, "页面加载失败", str(exc))
        self._update_context_status()

    def _open_contract(self, contract_id):
        if not self._page_allowed("contracts"):
            QMessageBox.information(
                self, "无权限", "当前账号没有查看合同的权限"
            )
            return
        self.navigate("contracts")
        page = self.pages.get("contracts")
        if page and page.table.select_by_id(int(contract_id)):
            page.table.setFocus()

    def refresh_current(self):
        if self.current_key:
            self.navigate(self.current_key)

