from __future__ import annotations

from ..services import (
    AttachmentService,
    BankImportService,
    PayrollImportService,
    PermissionService,
    ReportService,
    LeadService,
    MaintenanceService,
    UpdateService,
    ContractService,
    CostingService,
    FundsService,
    MasterService,
    PayrollService,
    ReportingService,
    RevenueService,
    SystemService,
)


class AppContext:
    def __init__(
        self,
        db,
        user,
        period_provider=None,
        as_of_provider=None,
        attachment_root=None,
    ):
        self.db = db
        self.user = user
        self.attachment_root = attachment_root
        self._period_provider = period_provider or (lambda: "")
        self._as_of_provider = as_of_provider or (lambda: "")
        self.master = MasterService(db, user)
        self.contract = ContractService(db, user)
        self.payroll = PayrollService(db, user)
        self.costing = CostingService(db, user)
        self.revenue = RevenueService(db, user)
        self.funds = FundsService(db, user)
        self.report = ReportingService(db, user)
        self.system = SystemService(db, user, files_root=attachment_root)
        self.attachments = AttachmentService(db, user, root_dir=attachment_root)
        self.bank_import = BankImportService(db, user)
        self.payroll_import = PayrollImportService(db, user)
        self.permissions = PermissionService(db, user)
        self.reports = ReportService(db, user)
        self.leads = LeadService(db, user)
        self.maintenance = MaintenanceService(db, user)
        self.updates = UpdateService(
            db, user, files_root=attachment_root
        )

    def period(self):
        return self._period_provider()

    def set_period_provider(self, provider):
        self._period_provider = provider

    def as_of(self):
        return self._as_of_provider()

    def set_as_of_provider(self, provider):
        self._as_of_provider = provider

