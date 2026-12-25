from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from finops.db import Database
from finops.money import ValidationError
from finops.services import (
    AttachmentService,
    BankImportService,
    ContractService,
    CostingService,
    FundsService,
    LeadService,
    MaintenanceService,
    MasterService,
    PayrollService,
    PayrollImportService,
    PermissionService,
    ReportService,
    ReportingService,
    RevenueService,
    SystemService,
    UpdateService,
)


class CoreFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="finops_test_")
        self.db = Database(Path(self.tmp.name) / "finops.db")
        sys = SystemService(self.db)
        sys.create_user("admin", "管理员", "admin1234", "admin")
        self.admin = sys.authenticate("admin", "admin1234")
        sys.user = self.admin
        sys.create_user("finance", "财务", "finance123", "finance")
        self.user = sys.authenticate("finance", "finance123")
        self.M = MasterService(self.db, self.user)
        self.C = ContractService(self.db, self.user)
        self.P = PayrollService(self.db, self.user)
        self.K = CostingService(self.db, self.user)
        self.R = RevenueService(self.db, self.user)
        self.F = FundsService(self.db, self.user)
        self.MT = MaintenanceService(self.db, self.user)
        self.ATT = AttachmentService(
            self.db, self.user, root_dir=Path(self.tmp.name) / "files"
        )
        self.BANK = BankImportService(self.db, self.user)
        self.PAY_IMPORT = PayrollImportService(self.db, self.user)

        self.customer_id = self.M.save_entity(
            "customer", {"name": "测试医院", "tax_no": "TEST-TAX"}
        )
        self.account_id = self.M.save_entity(
            "bank_account",
            {"name": "基本户", "account_type": "银行", "opening_balance": "1000"},
        )
        self.emp1 = self.M.save_entity(
            "employee",
            {
                "employee_no": "E001",
                "name": "张三",
                "department": "实施部",
                "hire_date": "2025-01-01",
            },
        )
        self.emp2 = self.M.save_entity(
            "employee",
            {
                "employee_no": "E002",
                "name": "李四",
                "department": "实施部",
                "hire_date": "2025-01-01",
            },
        )
        self.contract_a = self.C.save_contract(
            {
                "contract_no": "HT-A",
                "contract_name": "合同A",
                "contract_type": "销售",
                "customer_id": self.customer_id,
                "sign_date": "2026-01-01",
                "total_amount": "100000",
                "commission_type": "rate",
                "commission_rate": "10",
            }
        )
        self.C.confirm_contract(self.contract_a)
        self.contract_b = self.C.save_contract(
            {
                "contract_no": "HT-B",
                "contract_name": "合同B",
                "contract_type": "销售",
                "customer_id": self.customer_id,
                "sign_date": "2026-01-01",
                "total_amount": "50000",
                "commission_type": "none",
            }
        )
        self.C.confirm_contract(self.contract_b)

    def tearDown(self):
        self.tmp.cleanup()

    def test_contract_confirmation_and_change(self):
        self.assertIsNone(SystemService(self.db).authenticate("finance", "x"))
        contract = self.C.get_contract(self.contract_a)
        self.assertEqual(contract["net_amount_cents"], 9_000_000)
        self.assertEqual(contract["status"], "confirmed")
        with self.assertRaises(ValidationError):
            self.C.save_contract(
                {
                    "contract_no": "HT-A",
                    "contract_name": "重复合同",
                    "customer_id": self.customer_id,
                    "total_amount": "1",
                }
            )
        change = self.C.save_change(
            {
                "contract_id": self.contract_a,
                "change_no": "CH-01",
                "change_type": "金额变更",
                "amount_delta": "20000",
                "reason": "补充范围",
            }
        )
        self.assertEqual(
            [
                r["id"]
                for r in self.C.list_changes(
                    search="合同A", status="draft"
                )
            ],
            [change],
        )
        self.C.confirm_change(change)
        self.assertIn(
            "补充范围",
            self.C.list_changes(search="补充范围", status="confirmed")[0][
                "reason"
            ],
        )
        contract = self.C.get_contract(self.contract_a)
        self.assertEqual(contract["total_amount_cents"], 12_000_000)
        self.assertEqual(contract["commission_amount_cents"], 1_200_000)
        self.R.save_plan(
            {
                "contract_id": self.contract_a,
                "seq": 1,
                "name": "首付款",
                "ratio": "30",
                "planned_amount": "",
            }
        )
        self.R.save_plan(
            {
                "contract_id": self.contract_a,
                "seq": 2,
                "name": "尾款",
                "ratio": "70",
                "planned_amount": "",
            }
        )
        ledger = next(
            r for r in self.C.list_contracts() if r["id"] == self.contract_a
        )
        self.assertEqual(ledger["payment_ratio"], "30% : 70%")
        plans = self.R.list_plans(self.contract_a)
        self.assertEqual(
            sum(p["planned_amount_cents"] for p in plans), 12_000_000
        )
        self.assertEqual(plans[0]["contract_name"], "合同A")

    def test_role_permission_matrix_controls_service(self):
        permissions = PermissionService(self.db, self.admin)
        self.assertTrue(
            permissions.can_role("finance", "financial.confirm")
        )
        with self.assertRaises(ValidationError):
            PermissionService(self.db, self.user).set_permission(
                "finance", "business.edit", False
            )
        permissions.set_permission(
            "finance", "financial.confirm", False
        )
        cid = self.C.save_contract(
            {
                "contract_no": "PERM-TEST",
                "contract_name": "权限测试合同",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
            }
        )
        with self.assertRaises(ValidationError):
            self.C.confirm_contract(cid)
        permissions.set_permission(
            "finance", "financial.confirm", True
        )
        self.C.confirm_contract(cid)

    def test_system_parameters_validate_and_drive_dashboard(self):
        system = SystemService(self.db, self.admin)
        with self.assertRaises(ValidationError):
            system.save_parameters("v2", "1.5", "0.2")
        system.save_parameters("2026管理口径", "0.9", "0.5")
        self.assertEqual(
            system.get_setting("costing.version"), "2026管理口径"
        )
        self.assertEqual(
            system.get_setting("warning.warranty_days"), "30"
        )
        period = "2026-01"
        self.P.generate_month(period)
        for item in self.P.list_month(period):
            self.P.save_cost(
                item["id"],
                {
                    "gross_salary": "5000",
                    "employer_social_insurance": "1000",
                },
            )
        self.P.confirm_month(period)
        self.K.confirm(period, "2026-01-31")
        revenue_id = self.R.save_revenue(
            {
                "contract_id": self.contract_a,
                "period": period,
                "amount_excl_tax": "1000",
                "basis": "测试收入",
            }
        )
        self.R.confirm_revenue(revenue_id)
        dashboard = ReportingService(self.db, self.admin).dashboard(period)
        self.assertGreaterEqual(dashboard["low_coverage_count"], 1)
        self.assertTrue(
            any("覆盖率" in item for item in dashboard["warnings"])
        )
        self.assertTrue(
            any("毛利率" in item for item in dashboard["warnings"])
        )
        self.assertEqual(
            len(
                ReportingService(self.db, self.admin).dashboard_trends(
                    period, 6
                )
            ),
            6,
        )

    def test_dashboard_outstanding_and_warranty_risks(self):
        receipt_a = self.R.save_receipt(
            {
                "receipt_no": "RISK-RCP-A",
                "contract_id": self.contract_a,
                "receipt_date": dt.date.today().isoformat(),
                "amount": "40000",
            }
        )
        self.R.confirm_receipt(receipt_a)
        receipt_refund = self.R.save_receipt(
            {
                "receipt_no": "RISK-RCP-R",
                "contract_id": self.contract_a,
                "receipt_date": dt.date.today().isoformat(),
                "amount": "10000",
            }
        )
        self.R.confirm_receipt(receipt_refund)
        refund = self.R.save_refund(
            {
                "refund_no": "RISK-RF-1",
                "receipt_id": receipt_refund,
                "refund_date": dt.date.today().isoformat(),
                "amount": "2000",
                "reason": "测试净回款",
            }
        )
        self.R.confirm_refund(refund)
        prepayment = self.R.save_receipt(
            {
                "receipt_no": "RISK-RCP-PRE",
                "receipt_date": dt.date.today().isoformat(),
                "amount": "5000",
            }
        )
        self.R.confirm_receipt(prepayment)
        self.R.allocate_receipt(
            prepayment,
            self.contract_b,
            "contract",
            self.contract_b,
            "5000",
        )

        today = dt.date.today()
        self.C.save_delivery(
            self.contract_a,
            {
                "delivery_start_date": today.isoformat(),
                "delivery_end_date": today.isoformat(),
                "warranty_end_date": (today + dt.timedelta(days=10)).isoformat(),
                "status": "已验收",
            },
        )
        expired_main = self.C.save_contract(
            {
                "contract_no": "MAIN-EXPIRED",
                "contract_name": "到期主合同",
                "contract_type": "销售",
                "customer_id": self.customer_id,
                "total_amount": "0",
                "commission_type": "none",
            }
        )
        self.C.confirm_contract(expired_main)
        self.C.save_delivery(
            expired_main,
            {
                "delivery_start_date": today.isoformat(),
                "delivery_end_date": today.isoformat(),
                "warranty_end_date": (
                    today - dt.timedelta(days=5)
                ).isoformat(),
                "status": "已验收",
            },
        )
        contract_c = self.C.save_contract(
            {
                "contract_no": "HT-C",
                "contract_name": "质保信息待完善合同",
                "contract_type": "外包",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
            }
        )
        self.C.confirm_contract(contract_c)
        self.C.save_delivery(
            contract_c,
            {
                "delivery_start_date": today.isoformat(),
                "delivery_end_date": today.isoformat(),
                "status": "已验收",
            },
        )
        report = ReportingService(self.db, self.admin)
        risks = report.dashboard("2026-01")["risks"]
        self.assertEqual(risks["outstanding"]["count"], 3)
        self.assertEqual(
            risks["outstanding"]["amount_cents"], 9_800_000
        )
        self.assertEqual(
            {
                item["contract_name"]
                for item in risks["outstanding"]["rows"]
            },
            {"合同A", "合同B", "质保信息待完善合同"},
        )
        self.assertEqual(risks["warranty_expiring"]["count"], 1)
        self.assertEqual(
            risks["warranty_expiring"]["rows"][0]["contract_name"],
            "合同A",
        )
        self.assertEqual(risks["warranty_expired"]["count"], 1)
        self.assertEqual(
            risks["warranty_expired"]["untreated_count"], 1
        )
        self.assertEqual(
            risks["warranty_expired"]["rows"][0]["contract_name"],
            "到期主合同",
        )
        self.assertEqual(risks["warranty_incomplete"]["count"], 1)
        self.assertEqual(
            risks["warranty_incomplete"]["rows"][0]["contract_name"],
            "质保信息待完善合同",
        )

        maintenance_1 = self.C.save_contract(
            {
                "contract_no": "WH-2027",
                "contract_name": "2027年度运维合同",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "10000",
                "commission_type": "none",
            }
        )
        first_start = (today - dt.timedelta(days=4)).isoformat()
        first_end = (today + dt.timedelta(days=5)).isoformat()
        self.C.link_warranty_renewal(
            expired_main,
            maintenance_1,
            first_start,
            first_end,
            "首年运维续保",
        )
        risks = report.dashboard("2026-01")["risks"]
        self.assertEqual(risks["warranty_expired"]["count"], 1)
        self.assertEqual(
            risks["warranty_expired"]["untreated_count"], 0
        )
        self.assertEqual(
            risks["warranty_expired"]["rows"][0]["renewal_status"],
            "续保合同待确认",
        )
        self.assertEqual(
            risks["warranty_expired"]["rows"][0]["contract_no"],
            "MAIN-EXPIRED",
        )
        self.assertEqual(risks["warranty_expiring"]["count"], 1)
        self.assertEqual(
            risks["warranty_expiring"]["rows"][0]["contract_name"],
            "合同A",
        )

        self.C.confirm_contract(maintenance_1)
        risks = report.dashboard("2026-01")["risks"]
        self.assertEqual(risks["warranty_expired"]["count"], 0)
        self.assertEqual(risks["warranty_expiring"]["count"], 2)
        main_b_risk = next(
            item
            for item in risks["warranty_expiring"]["rows"]
            if item["contract_no"] == "MAIN-EXPIRED"
        )
        self.assertEqual(
            main_b_risk["current_service_contract_no"], "WH-2027"
        )

        maintenance_2 = self.C.save_contract(
            {
                "contract_no": "WH-2028",
                "contract_name": "2028年度运维合同",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "10000",
                "commission_type": "none",
            }
        )
        second_start = (today + dt.timedelta(days=6)).isoformat()
        second_end = (today + dt.timedelta(days=370)).isoformat()
        self.C.link_warranty_renewal(
            expired_main,
            maintenance_2,
            second_start,
            second_end,
            "第二年运维续保",
        )
        risks = report.dashboard("2026-01")["risks"]
        current_maintenance = next(
            item
            for item in risks["warranty_expiring"]["rows"]
            if item["contract_no"] == "MAIN-EXPIRED"
        )
        self.assertEqual(
            current_maintenance["renewal_status"],
            "续保合同待确认",
        )
        self.assertIn(
            "WH-2028", current_maintenance["renewal_contract_name"]
        )
        self.assertEqual(
            current_maintenance["current_service_contract_no"],
            "WH-2027",
        )

        self.C.confirm_contract(maintenance_2)
        risks = report.dashboard("2026-01")["risks"]
        current_maintenance = next(
            item
            for item in risks["warranty_expiring"]["rows"]
            if item["contract_no"] == "MAIN-EXPIRED"
        )
        self.assertEqual(
            current_maintenance["renewal_status"],
            "续保合同待生效",
        )
        history = self.C.list_warranty_renewals(expired_main)
        self.assertEqual(
            {
                item["renewal_contract_id"]
                for item in history
                if item["decision"] == "续保"
            },
            {maintenance_1, maintenance_2},
        )

        class FutureDate(dt.date):
            @classmethod
            def today(cls):
                return today + dt.timedelta(days=6)

        with patch(
            "finops.services.reporting.dt.date", FutureDate
        ):
            future_risks = report.dashboard("2026-01")["risks"]
        self.assertNotIn(
            "MAIN-EXPIRED",
            {
                item["contract_no"]
                for item in future_risks["warranty_expiring"]["rows"]
            },
        )
        self.assertNotIn(
            "MAIN-EXPIRED",
            {
                item["contract_no"]
                for item in future_risks["warranty_expired"]["rows"]
            },
        )
        with self.assertRaises(ValidationError):
            self.C.link_warranty_renewal(
                maintenance_2,
                maintenance_1,
                (today + dt.timedelta(days=371)).isoformat(),
                (today + dt.timedelta(days=730)).isoformat(),
            )
        self.C.mark_warranty_not_renewed(
            self.contract_a, "客户自行维护"
        )
        risks = report.dashboard("2026-01")["risks"]
        self.assertNotIn(
            "HT-A",
            {
                item["contract_no"]
                for item in risks["warranty_expiring"]["rows"]
            },
        )
        history = self.C.list_warranty_renewals(self.contract_a)
        self.assertEqual(history[0]["decision"], "不续保")

    def test_maintenance_task_person_days_and_cost_allocation(self):
        ops_id = self.C.save_contract(
            {
                "contract_no": "OPS-COST-1",
                "contract_name": "运维成本测试合同",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "30000",
                "commission_type": "none",
                "service_start_date": "2026-01-01",
                "service_end_date": "2026-12-31",
            }
        )
        self.C.confirm_contract(ops_id)
        task_1 = self.MT.save_task(
            {
                "contract_id": ops_id,
                "title": "系统巡检",
                "task_type": "日常巡检",
                "status": "completed",
                "owner_employee_id": self.emp1,
                "planned_start_date": "2026-01-05",
                "planned_end_date": "2026-01-06",
                "completed_date": "2026-01-06",
                "estimated_person_days": "1",
            }
        )
        task_2 = self.MT.save_task(
            {
                "contract_id": ops_id,
                "title": "故障处理",
                "task_type": "故障处理",
                "status": "completed",
                "owner_employee_id": self.emp1,
                "planned_start_date": "2026-01-07",
                "planned_end_date": "2026-01-07",
                "completed_date": "2026-01-07",
                "estimated_person_days": "0.5",
            }
        )
        self.MT.save_workload(
            task_1,
            {
                "employee_id": self.emp1,
                "work_date": "2026-01-05",
                "person_days": "0.5",
            },
        )
        self.MT.save_workload(
            task_1,
            {
                "employee_id": self.emp1,
                "work_date": "2026-01-06",
                "person_days": "0.5",
            },
        )
        self.MT.save_workload(
            task_2,
            {
                "employee_id": self.emp1,
                "work_date": "2026-01-07",
                "person_days": "0.5",
            },
        )
        task_prefix = "YW-%s-" % dt.date.today().strftime("%Y%m%d")
        task_numbers = {
            item["id"]: item["task_no"]
            for item in self.MT.list_tasks(contract_id=ops_id)
        }
        self.assertEqual(
            set(task_numbers.values()),
            {task_prefix + "001", task_prefix + "002"},
        )
        self.MT.save_task(
            {
                "contract_id": ops_id,
                "title": "系统巡检（已修改）",
                "task_type": "日常巡检",
                "status": "completed",
                "owner_employee_id": self.emp1,
                "planned_end_date": "2026-01-06",
                "completed_date": "2026-01-06",
                "estimated_person_days": "1",
            },
            task_1,
        )
        self.assertEqual(
            next(
                item["task_no"]
                for item in self.MT.list_tasks(contract_id=ops_id)
                if item["id"] == task_1
            ),
            task_numbers[task_1],
        )
        self.assertEqual(
            float(
                self.MT.list_tasks(contract_id=ops_id)[0][
                    "actual_person_days"
                ]
            ),
            0.5,
        )
        with self.assertRaises(ValidationError):
            self.MT.save_workload(
                task_2,
                {
                    "employee_id": self.emp1,
                    "work_date": "2026-01-07",
                    "person_days": "1",
                },
            )
        period = "2026-01"
        self.P.generate_month(period)
        for item in self.P.list_month(period):
            if item["employee_id"] == self.emp1:
                self.P.save_cost(
                    item["id"],
                    {
                        "gross_salary": "10000",
                        "employer_social_insurance": "2000",
                    },
                )
            else:
                self.P.save_cost(
                    item["id"],
                    {
                        "gross_salary": "8000",
                        "employer_social_insurance": "1600",
                    },
                )
        self.P.confirm_month(period)
        trial = self.K.trial(period, "2026-01-31")
        emp_row = next(
            item
            for item in trial["labor_rows"]
            if item["employee_id"] == self.emp1
        )
        self.assertEqual(emp_row["allocation_mode"], "maintenance")
        self.assertEqual(float(emp_row["total_project_days"]), 1.5)
        alloc = next(
            item
            for item in trial["allocations"]
            if item["contract_id"] == ops_id
        )
        self.assertEqual(alloc["allocation_mode"], "maintenance")
        self.assertEqual(alloc["allocated_cost_cents"], 81818)

        self.C.save_delivery(
            self.contract_a,
            {
                "delivery_start_date": "2026-01-01",
                "delivery_end_date": "2026-01-31",
                "status": "已验收",
            },
        )
        self.C.add_personnel(self.contract_a, self.emp1, "实施")
        conflict = self.K.trial(period, "2026-01-31")
        self.assertTrue(
            any(
                item["code"] == "allocation_mode_conflict"
                for item in conflict["issues"]
            )
        )
        self.assertFalse(conflict["can_confirm"])
        self.MT.set_employee_mode(self.emp1, period, "maintenance")
        trial = self.K.trial(period, "2026-01-31")
        self.assertTrue(trial["can_confirm"])
        self.K.confirm(period, "2026-01-31")
        summary = next(
            item
            for item in self.MT.cost_summary(period)
            if item["contract_id"] == ops_id
        )
        self.assertEqual(summary["labor_cents"], 81818)
        self.assertEqual(summary["total_cost_cents"], 81818)

    def test_main_contract_holds_multiple_annual_operations_contracts(self):
        today = dt.date.today()
        original = self.C.save_contract(
            {
                "contract_no": "ORIGINAL-OPS",
                "contract_name": "原销售合同",
                "contract_type": "销售",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
            }
        )
        self.C.confirm_contract(original)
        self.C.save_delivery(
            original,
            {
                "warranty_end_date": (
                    today - dt.timedelta(days=365)
                ).isoformat(),
                "status": "已验收",
            },
        )
        ops_1 = self.C.save_contract(
            {
                "contract_no": "OPS-YEAR-1",
                "contract_name": "第一年运维",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
                "service_start_date": (
                    today - dt.timedelta(days=364)
                ).isoformat(),
                "service_end_date": today.isoformat(),
            }
        )
        self.C.confirm_contract(ops_1)
        self.C.link_warranty_renewal(
            original,
            ops_1,
            (today - dt.timedelta(days=364)).isoformat(),
            today.isoformat(),
            "第一年运维",
        )
        ops_2 = self.C.save_contract(
            {
                "contract_no": "OPS-YEAR-2",
                "contract_name": "第二年运维",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
                "service_start_date": (
                    today + dt.timedelta(days=1)
                ).isoformat(),
                "service_end_date": (
                    today + dt.timedelta(days=365)
                ).isoformat(),
            }
        )
        self.C.link_warranty_renewal(
            original,
            ops_2,
            (today + dt.timedelta(days=1)).isoformat(),
            (today + dt.timedelta(days=365)).isoformat(),
            "第二年运维",
        )
        risks = ReportingService(self.db, self.admin).dashboard(
            "2026-01"
        )["risks"]
        current = next(
            item
            for item in risks["warranty_expiring"]["rows"]
            if item["contract_no"] == "ORIGINAL-OPS"
        )
        self.assertEqual(
            current["service_end_date"], today.isoformat()
        )
        self.assertEqual(
            current["current_service_contract_no"], "OPS-YEAR-1"
        )
        self.assertIn("OPS-YEAR-2", current["renewal_contract_name"])
        self.assertEqual(
            current["renewal_status"], "续保合同待确认"
        )
        deliveries = self.C.list_deliveries()
        delivery_codes = {
            item["contract_no"] for item in deliveries
        }
        self.assertIn("ORIGINAL-OPS", delivery_codes)
        self.assertNotIn("OPS-YEAR-1", delivery_codes)
        self.assertNotIn("OPS-YEAR-2", delivery_codes)
        delivery = next(
            item
            for item in deliveries
            if item["contract_no"] == "ORIGINAL-OPS"
        )
        self.assertEqual(
            delivery["current_maintenance_contract_no"],
            "OPS-YEAR-1",
        )
        self.assertEqual(
            delivery["pending_maintenance_contract_no"],
            "OPS-YEAR-2",
        )
        self.assertEqual(
            delivery["renewal_progress"],
            "续保合同待确认",
        )
        renewals = self.C.list_renewal_contracts()
        self.assertEqual(
            {
                (
                    item["main_contract_no"],
                    item["maintenance_contract_no"],
                )
                for item in renewals
            },
            {
                ("ORIGINAL-OPS", "OPS-YEAR-1"),
                ("ORIGINAL-OPS", "OPS-YEAR-2"),
            },
        )
        self.assertEqual(
            next(
                item["service_state"]
                for item in renewals
                if item["maintenance_contract_no"] == "OPS-YEAR-1"
            ),
            "当前服务中",
        )

    def test_each_operations_contract_belongs_to_one_main_contract(self):
        today = dt.date.today()
        other_main = self.C.save_contract(
            {
                "contract_no": "OTHER-MAIN",
                "contract_name": "其他主合同",
                "contract_type": "销售",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
            }
        )
        self.C.confirm_contract(other_main)
        operations = self.C.save_contract(
            {
                "contract_no": "OPS-ONE",
                "contract_name": "唯一运维合同",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
            }
        )
        second_operations = self.C.save_contract(
            {
                "contract_no": "OPS-TWO",
                "contract_name": "另一份运维合同",
                "contract_type": "运维",
                "customer_id": self.customer_id,
                "total_amount": "1000",
                "commission_type": "none",
            }
        )
        self.C.link_warranty_renewal(
            self.contract_a,
            operations,
            today.isoformat(),
            (today + dt.timedelta(days=365)).isoformat(),
        )
        candidate_ids = {
            item["id"]
            for item in self.C.renewal_candidates(other_main)
        }
        self.assertNotIn(operations, candidate_ids)
        self.assertIn(second_operations, candidate_ids)
        with self.assertRaises(ValidationError):
            self.C.link_warranty_renewal(
                other_main,
                operations,
                today.isoformat(),
                (today + dt.timedelta(days=365)).isoformat(),
            )
        self.C.link_warranty_renewal(
            self.contract_a,
            second_operations,
            (today + dt.timedelta(days=366)).isoformat(),
            (today + dt.timedelta(days=730)).isoformat(),
        )
        self.assertEqual(
            {
                item["renewal_contract_id"]
                for item in self.C.list_warranty_renewals(
                    self.contract_a
                )
                if item["decision"] == "续保"
            },
            {operations, second_operations},
        )

    def test_report_export_and_database_restore(self):
        reports = ReportService(self.db, self.user)
        report = reports.build_report(
            "contract_contribution", "2026-01"
        )
        self.assertEqual(len(report["rows"]), 2)
        path = reports.export_excel(
            "contract_contribution",
            "2026-01",
            Path(self.tmp.name) / "contract_report.xlsx",
        )
        self.assertTrue(path.exists())
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True)
        self.assertEqual(book.active["A1"].value, "合同贡献分析")
        self.assertEqual(book.active["A4"].value, "合同编号")
        book.close()
        audit = SystemService(self.db, self.admin)
        self.assertTrue(
            any(item["action"] == "export" for item in audit.list_audit())
        )

        backup_system = SystemService(self.db, self.admin)
        backup = backup_system.backup_now(
            Path(self.tmp.name) / "before_restore.db"
        )
        self.M.save_entity("customer", {"name": "恢复后应消失客户"})
        result = backup_system.restore_backup(backup)
        self.assertTrue(result["safety_backup"].exists())
        self.assertNotIn(
            "恢复后应消失客户",
            [c["name"] for c in self.M.list_entity("customer")],
        )

    def test_update_manifest_download_and_package_validation(self):
        release = Path(self.tmp.name) / "release"
        release.mkdir()
        package = release / "FinOps_9.9.9_Update.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("FinOps.exe", b"demo exe")
            archive.writestr("_internal/version.txt", "9.9.9")
        broken_mirror = release / "FinOps_9.9.9_Gitee_Update.zip"
        broken_mirror.write_bytes(b"broken mirror package")
        digest = hashlib.sha256(package.read_bytes()).hexdigest()
        manifest = release / "latest.json"
        manifest.write_text(
            json.dumps(
                {
                    "version": "9.9.9",
                    "gitee_download_url": broken_mirror.name,
                    "download_url": broken_mirror.name,
                    "github_download_url": package.name,
                    "sha256": digest,
                    "schema_version": 99,
                    "release_notes": "自动化升级测试",
                    "mandatory": False,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        environment = patch.dict(
            os.environ, {"FINOPS_UPDATE_URL": str(manifest)}
        )
        environment.start()
        self.addCleanup(environment.stop)
        service = UpdateService(
            self.db,
            self.admin,
            updates_root=Path(self.tmp.name) / "updates",
        )
        info = service.check_update()
        self.assertTrue(info["available"])
        self.assertEqual(info["version"], "9.9.9")
        self.assertEqual(
            info["download_urls"],
            [str(broken_mirror), str(package)],
        )
        downloaded = service.download_update(info)
        self.assertTrue(downloaded.is_file())
        self.assertEqual(downloaded.parent.name, "updates")
        self.assertEqual(downloaded.read_bytes(), package.read_bytes())
        self.assertEqual(
            list(downloaded.parent.glob("*.part")),
            [],
        )
        manifest.write_text(
            json.dumps(
                {
                    "version": "9.9.9",
                    "download_url": package.name,
                    "sha256": "0" * 64,
                }
            ),
            encoding="utf-8",
        )
        bad_info = service.check_update()
        with self.assertRaises(ValidationError):
            service.download_update(bad_info)
        bad_zip = release / "bad.zip"
        with zipfile.ZipFile(bad_zip, "w") as archive:
            archive.writestr("../outside.txt", "bad")
        from finops.updater import safe_extract

        with self.assertRaises(RuntimeError):
            safe_extract(bad_zip, release / "extract")

    def test_default_update_manifest_address_is_stable(self):
        from finops.services.update import (
            DEFAULT_MANIFEST_URLS,
            GITEE_MANIFEST_URL,
            GITHUB_MANIFEST_URL,
        )

        SystemService(self.db, self.admin).set_setting(
            "update.manifest_url",
            "https://example.com/tag-specific.json",
        )
        with patch.dict(os.environ, {"FINOPS_UPDATE_URL": ""}):
            service = UpdateService(self.db, self.admin)
            self.assertEqual(
                service.manifest_locations(),
                DEFAULT_MANIFEST_URLS,
            )
            self.assertEqual(
                DEFAULT_MANIFEST_URLS,
                (GITEE_MANIFEST_URL, GITHUB_MANIFEST_URL),
            )
            self.assertEqual(
                GITEE_MANIFEST_URL,
                "https://gitee.com/rgem/finops/raw/master/update/latest.json",
            )
            self.assertEqual(
                GITHUB_MANIFEST_URL,
                "https://raw.githubusercontent.com/rgem227/finops/main/update/latest.json",
            )

    def test_update_manifest_falls_back_to_github(self):
        from finops.services.update import DEFAULT_MANIFEST_URLS

        payload = json.dumps(
            {
                "version": "0.0.0",
                "download_url": "FinOps_0.0.0_Update.zip",
                "sha256": "0" * 64,
            }
        ).encode("utf-8")
        service = UpdateService(self.db, self.admin)
        with patch.dict(
            os.environ, {"FINOPS_UPDATE_URL": ""}
        ), patch.object(
            service,
            "_read_bytes",
            side_effect=[ValidationError("Gitee 不可用"), payload],
        ) as read_manifest:
            info = service.check_update()
        self.assertEqual(
            [call.args[0] for call in read_manifest.call_args_list],
            list(DEFAULT_MANIFEST_URLS),
        )
        self.assertEqual(
            info["manifest_location"], DEFAULT_MANIFEST_URLS[1]
        )
        self.assertEqual(info["version"], "0.0.0")

    def test_single_file_update_manifest_downloads_separate_executable(self):
        release = Path(self.tmp.name) / "single_release"
        release.mkdir()
        single = release / "FinOps_9.9.9_Single.exe"
        single.write_bytes(b"MZ" + b"single-file-version-9.9.9")
        broken_mirror = release / "FinOps_9.9.9_Gitee_Single.exe"
        broken_mirror.write_bytes(b"MZ-broken-mirror")
        digest = hashlib.sha256(single.read_bytes()).hexdigest()
        manifest = release / "latest.json"
        manifest.write_text(
            json.dumps(
                {
                    "version": "9.9.9",
                    "download_url": "FinOps_9.9.9_Update.zip",
                    "sha256": "1" * 64,
                    "gitee_single_download_url": broken_mirror.name,
                    "single_download_url": single.name,
                    "single_sha256": digest,
                }
            ),
            encoding="utf-8",
        )
        with patch(
            "finops.services.update.is_single_file_build",
            return_value=True,
        ), patch.dict(
            os.environ, {"FINOPS_UPDATE_URL": str(manifest)}
        ):
            service = UpdateService(
                self.db,
                self.admin,
                updates_root=Path(self.tmp.name) / "single_updates",
            )
            info = service.check_update()
            self.assertEqual(info["package_kind"], "single")
            self.assertEqual(info["sha256"], digest)
            self.assertEqual(
                info["download_urls"],
                [str(broken_mirror), str(single)],
            )
            downloaded = service.download_update(info)
            self.assertEqual(
                downloaded.name, "FinOps_9.9.9_Single.exe"
            )
            self.assertEqual(downloaded.read_bytes(), single.read_bytes())
            bad_info = dict(info, sha256="0" * 64)
            with self.assertRaises(ValidationError):
                service.download_update(bad_info)

    def test_single_file_updater_replaces_executable(self):
        from finops.updater import apply_single_update

        root = Path(self.tmp.name) / "portable_single"
        root.mkdir()
        target = root / "FinOps.exe"
        target.write_bytes(b"MZ-old")
        package = root / "new.exe"
        package.write_bytes(b"MZ-new")
        process = SimpleNamespace(poll=lambda: None, returncode=0)
        args = SimpleNamespace(
            pid=0,
            target_exe=str(target),
            package=str(package),
            data_dir=str(root / "data"),
            backup="",
            version="9.9.9",
            log="",
            single_exe=True,
        )
        with patch(
            "finops.updater.launch_executable", return_value=process
        ) as launch, patch("finops.updater.time.sleep"):
            apply_single_update(args)
        self.assertEqual(target.read_bytes(), b"MZ-new")
        launch.assert_called_once()
        self.assertEqual(Path(launch.call_args[0][0]), target.resolve())
        self.assertEqual(list(root.glob(".*.old_*.exe")), [])

    def test_single_file_updater_rolls_back_failed_start(self):
        from finops.updater import apply_single_update

        root = Path(self.tmp.name) / "portable_single_rollback"
        root.mkdir()
        target = root / "FinOps.exe"
        target.write_bytes(b"MZ-old")
        package = root / "new.exe"
        package.write_bytes(b"MZ-new")
        failed_process = SimpleNamespace(poll=lambda: 1, returncode=1)
        restored_process = SimpleNamespace(poll=lambda: None, returncode=0)
        args = SimpleNamespace(
            pid=0,
            target_exe=str(target),
            package=str(package),
            data_dir=str(root / "data"),
            backup="",
            version="9.9.9",
            log="",
            single_exe=True,
        )
        with patch(
            "finops.updater.launch_executable",
            side_effect=[failed_process, restored_process],
        ) as launch, patch("finops.updater.time.sleep"):
            with self.assertRaises(RuntimeError):
                apply_single_update(args)
        self.assertEqual(target.read_bytes(), b"MZ-old")
        self.assertEqual(launch.call_count, 2)

    def test_configurable_data_directory_and_migration(self):
        from finops.config import data_dir, set_data_dir

        config_root = Path(self.tmp.name) / "config"
        selected = Path(self.tmp.name) / "selected_data"
        with patch.dict(
            os.environ,
            {
                "FINOPS_CONFIG_DIR": str(config_root),
                "FINOPS_DATA_DIR": "",
            },
        ):
            set_data_dir(selected)
            self.assertEqual(data_dir(), selected.resolve())
        files_root = Path(self.tmp.name) / "files"
        backup_root = Path(self.tmp.name) / "backups"
        (files_root / "contract").mkdir(parents=True)
        (files_root / "contract" / "demo.pdf").write_bytes(b"demo")
        backup_root.mkdir()
        (backup_root / "before.zip").write_bytes(b"backup")
        system = SystemService(
            self.db,
            self.admin,
            files_root=files_root,
            backup_root=backup_root,
        )
        with tempfile.TemporaryDirectory(
            prefix="finops_migrated_"
        ) as target_root:
            target = Path(target_root) / "migrated_data"
            with patch.dict(os.environ, {"FINOPS_DATA_DIR": ""}), patch(
                "finops.services.master.set_data_dir"
            ) as setter:
                saved = system.change_data_directory(target)
                setter.assert_called_once_with(target.resolve())
            self.assertEqual(saved, target.resolve())
            self.assertTrue((target / "finops.db").is_file())
            self.assertTrue(
                (target / "files" / "contract" / "demo.pdf").is_file()
            )
            self.assertTrue(
                (target / "backups" / "before.zip").is_file()
            )

    def test_full_backup_package_restores_database_and_attachments(self):
        files_root = Path(self.tmp.name) / "package_files"
        attachments = AttachmentService(
            self.db, self.admin, root_dir=files_root
        )
        source = Path(self.tmp.name) / "凭证.pdf"
        source.write_bytes(b"%PDF-1.4\nfull package test\n%%EOF")
        attachment_id = attachments.add_pdf(
            "contract", self.contract_a, source
        )
        stored = attachments.absolute_path(
            attachments.list_attachments("contract", self.contract_a)[0]
        )
        system = SystemService(
            self.db,
            self.admin,
            files_root=files_root,
            backup_root=Path(self.tmp.name) / "backups",
        )
        package = system.backup_now()
        self.assertEqual(package.suffixes[-2:], [".finops", ".zip"])
        stored.unlink()
        extra = files_root / "contract" / "99" / "extra.pdf"
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_bytes(b"extra")
        result = system.restore_backup(package)
        self.assertTrue(result["safety_backup"].is_file())
        self.assertTrue(stored.is_file())
        self.assertFalse(extra.exists())
        restored = attachments.list_attachments(
            "contract", self.contract_a
        )
        self.assertEqual(restored[0]["id"], attachment_id)

    def test_viewer_cannot_delete_draft_trip(self):
        system = SystemService(self.db, self.admin)
        system.create_user(
            "viewer_check",
            "只读校验",
            "viewer123",
            "viewer",
            actor_id=self.admin["id"],
        )
        viewer = system.authenticate("viewer_check", "viewer123")
        trip_id = RevenueService(self.db, self.admin).save_trip(
            {
                "employee_id": self.emp1,
                "start_date": "2026-01-01",
                "end_date": "2026-01-01",
                "subsidy_per_day": "0",
            },
            [],
        )
        with self.assertRaises(ValidationError):
            RevenueService(self.db, viewer).delete_trip_draft(trip_id)
        self.assertTrue(
            any(
                row["id"] == trip_id
                for row in RevenueService(self.db, self.admin).list_trips()
            )
        )

    def test_service_read_permissions_follow_role_matrix(self):
        system = SystemService(self.db, self.admin)
        system.create_user(
            "viewer_read",
            "只读查看",
            "viewer123",
            "viewer",
            actor_id=self.admin["id"],
        )
        viewer = system.authenticate("viewer_read", "viewer123")
        permissions = PermissionService(self.db, self.admin)
        for code in (
            "business.view",
            "basic.view",
            "report.view",
        ):
            permissions.set_permission("viewer", code, False)
        with self.assertRaises(ValidationError):
            ContractService(self.db, viewer).list_contracts()
        with self.assertRaises(ValidationError):
            MasterService(self.db, viewer).list_entity("customer")
        with self.assertRaises(ValidationError):
            ReportingService(self.db, viewer).dashboard("2026-01")
        with self.assertRaises(ValidationError):
            SystemService(self.db, viewer).list_users()

    def test_lead_followup_task_stage_and_contract_conversion(self):
        leads = LeadService(self.db, self.admin)
        lead_id = leads.save_lead(
            {
                "title": "测试医院 DRG 线索",
                "customer_id": self.customer_id,
                "owner_user_id": self.admin["id"],
                "source": "代理推荐",
                "estimated_amount": "120000",
                "expected_sign_date": "2027-03-31",
                "next_followup_date": "2026-12-25",
                "priority": "高",
                "need_description": "DRG 与合理用药建设",
            }
        )
        contact_id = leads.save_contact(
            lead_id,
            {
                "name": "王主任",
                "position": "信息科主任",
                "phone": "13800000000",
                "wechat": "wang_dr",
                "decision_role": "决策人",
                "is_primary": True,
            },
        )
        self.assertEqual(len(leads.list_contacts(lead_id)), 1)
        self.assertEqual(leads.list_contacts(lead_id)[0]["name"], "王主任")
        self.assertEqual(leads.list_contacts(lead_id)[0]["wechat"], "wang_dr")
        leads.save_contact(
            lead_id,
            {
                "name": "王主任",
                "position": "信息科主任",
                "phone": "13800000000",
                "wechat": "wang_director",
                "decision_role": "决策人",
                "is_primary": True,
            },
            contact_id,
        )
        self.assertEqual(
            leads.list_contacts(lead_id)[0]["wechat"], "wang_director"
        )
        listed_lead = next(
            row for row in leads.list_leads() if row["id"] == lead_id
        )
        self.assertEqual(listed_lead["contact_name"], "王主任")
        requirement_id = leads.save_requirement(
            lead_id,
            {
                "title": "用户需求第一版",
                "record_date": "2026-12-23",
                "source_contact": "王主任",
                "summary": "DRG 与合理用药需求",
                "budget": "100000",
                "target_date": "2027-03-01",
            },
        )
        leads.set_requirement_status(requirement_id, "confirmed")
        self.assertEqual(
            leads.list_requirements(lead_id)[0]["status"], "confirmed"
        )
        leads.add_followup(
            lead_id,
            {
                "occurred_at": "2026-12-23 10:00",
                "method": "现场拜访",
                "content": "确认需求和预算",
                "result": "进入方案阶段",
                "next_action": "提交方案",
                "next_followup_date": "2026-12-30",
            },
        )
        tasks = leads.list_tasks("pending", lead_id)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "提交方案")
        leads.set_task_status(tasks[0]["id"], "completed")
        self.assertEqual(leads.list_tasks("completed", lead_id)[0]["status"], "completed")
        leads.change_stage(lead_id, "qualified", "需求确认")
        quote_id = leads.save_quote(
            lead_id,
            {
                "title": "方案报价第一版",
                "quote_date": "2026-12-23",
                "valid_until": "2027-01-31",
                "tax_included": True,
                "total_amount": "130000",
                "tax_rate": "6",
                "implementation_period": "60天",
                "payment_terms": "预付30%，验收后70%",
                "summary": "DRG 与合理用药方案",
            },
        )
        from openpyxl import Workbook

        attachment_source = Path(self.tmp.name) / "报价单.xlsx"
        book = Workbook()
        book.active["A1"] = "报价"
        book.save(attachment_source)
        self.ATT.add_document(
            "lead_quote", quote_id, attachment_source, "报价单"
        )
        leads.set_quote_status(quote_id, "submitted")
        self.assertEqual(leads.get_lead(lead_id)["stage"], "proposal")
        leads.change_stage(lead_id, "negotiation", "商务谈判")
        leads.change_stage(lead_id, "won", "客户确认合作")
        leads.set_quote_status(quote_id, "accepted")
        self.assertGreaterEqual(leads.analysis()["pipeline_amount_cents"], 12000000)
        contract_id = leads.convert_to_contract(lead_id)
        lead = leads.get_lead(lead_id)
        self.assertEqual(lead["stage"], "converted")
        self.assertEqual(lead["contracts"][0]["id"], contract_id)
        self.assertEqual(lead["contracts"][0]["contract_no"], "HT-%s-%s" % (dt.date.today().strftime("%Y%m%d"), lead["lead_no"].rsplit("-", 1)[-1]))
        self.assertEqual(len(leads.list_stage_history(lead_id)), 6)
        self.assertEqual(
            lead["contracts"][0]["total_amount_cents"], 13000000
        )
        contract_attachments = self.ATT.list_attachments(
            "contract", contract_id
        )
        self.assertEqual(len(contract_attachments), 1)
        self.assertEqual(contract_attachments[0]["category"], "来源报价")
        invalid_id = leads.save_lead(
            {
                "title": "已失效测试线索",
                "customer_name_draft": "失效客户",
                "owner_user_id": self.admin["id"],
                "estimated_amount": "30000",
            }
        )
        with self.assertRaises(ValidationError):
            leads.change_stage(invalid_id, "invalid", "")
        leads.change_stage(invalid_id, "invalid", "客户明确无需求")
        invalid = leads.get_lead(invalid_id)
        self.assertEqual(invalid["stage"], "invalid")
        self.assertEqual(invalid["followup_state"], "已结束")

    def test_delivery_personnel_and_cost_allocation(self):
        # 一月：A 整个月，B 1/19~1/23 五个工作日。
        self.C.add_personnel(self.contract_a, self.emp1, "项目负责人")
        self.C.save_delivery(
            self.contract_a,
            {
                "delivery_start_date": "2026-01-01",
                "delivery_end_date": "2026-01-31",
                "status": "实施中",
            },
        )
        self.C.add_personnel(self.contract_b, self.emp1, "实施")
        self.C.save_delivery(
            self.contract_b,
            {
                "delivery_start_date": "2026-01-19",
                "delivery_end_date": "2026-01-23",
                "status": "实施中",
            },
        )
        self.assertEqual(
            [
                r["contract_id"]
                for r in self.C.list_personnel(
                    search="合同A", contract_type="销售"
                )
            ],
            [self.contract_a],
        )
        self.assertEqual(
            [
                r["contract_id"]
                for r in self.C.list_personnel(
                    search="HT-B", contract_type="销售"
                )
            ],
            [self.contract_b],
        )
        filtered = self.C.list_deliveries(
            contract_name="合同A",
            customer_name="测试医院",
            contract_type="销售",
            status="实施中",
        )
        self.assertEqual([r["contract_id"] for r in filtered], [self.contract_a])
        only_b = self.C.list_deliveries(contract_no="HT-B", contract_type="销售")
        self.assertEqual(
            [r["contract_id"] for r in only_b], [self.contract_b]
        )
        self.assertEqual(
            [r["contract_id"] for r in self.C.list_deliveries(contract_type="销售")],
            [self.contract_b, self.contract_a],
        )
        self.P.generate_month("2026-01")
        for r in self.P.list_month("2026-01"):
            if r["employee_id"] == self.emp1:
                self.P.save_cost(
                    r["id"],
                    {
                        "gross_salary": "10000",
                        "employer_social_insurance": "3000",
                        "employer_housing_fund": "1000",
                        "employer_other": "0",
                        "personal_deduction": "500",
                    },
                )
            else:
                self.P.save_cost(
                    r["id"],
                    {
                        "gross_salary": "8000",
                        "employer_social_insurance": "2000",
                        "employer_housing_fund": "800",
                    },
                )
        self.P.confirm_month("2026-01")
        saved_month = next(
            r
            for r in self.P.list_month("2026-01")
            if r["employee_id"] == self.emp1
        )
        self.assertEqual(saved_month["personal_deduction_cents"], 50000)
        self.assertEqual(saved_month["net_pay_cents"], 950000)
        trial = self.K.trial("2026-01", "2026-01-31")
        self.assertTrue(trial["can_confirm"], trial["issues"])
        self.assertEqual(trial["month_workdays"], 22)
        emp = next(r for r in trial["labor_rows"] if r["employee_id"] == self.emp1)
        self.assertEqual(emp["monthly_cost_cents"], 1_400_000)
        self.assertEqual(emp["total_project_days"], 27)
        self.assertEqual(emp["coverage"], 1)
        self.assertEqual(emp["allocated_cents"] + emp["idle_cost_cents"], 1_400_000)
        allocs = [r for r in trial["allocations"] if r["employee_id"] == self.emp1]
        self.assertTrue(all(r.get("contract_name") in ("合同A", "合同B") for r in allocs))
        self.assertEqual(sum(r["allocated_cost_cents"] for r in allocs), 1_400_000)
        # 22/27 给合同 A，5/27 给合同 B；最后一行吸收分位尾差。
        self.assertIn(1140741, [r["allocated_cost_cents"] for r in allocs])
        self.assertIn(259259, [r["allocated_cost_cents"] for r in allocs])

        version = self.K.confirm("2026-01", "2026-01-31")
        self.assertEqual(version, 1)
        self.assertEqual(len(self.K.list_results("2026-01")), 2)
        self.assertEqual(
            {
                r["contract_name"]
                for r in self.K.list_allocations("2026-01")
            },
            {"合同A", "合同B"},
        )
        self.K.close_period("2026-01")
        self.assertEqual(self.K.period_status("2026-01")["status"], "closed")
        with self.assertRaises(ValidationError):
            self.P.save_cost(self.P.list_month("2026-01")[0]["id"], {"gross_salary": "1"})

    def test_travel_invoice_receipt_and_matching(self):
        items = {r["name"]: r["id"] for r in self.R.travel_items()}
        trip = self.R.save_trip(
            {
                "employee_id": self.emp1,
                "contract_id": self.contract_a,
                "start_date": "2026-01-10",
                "end_date": "2026-01-12",
                "destination": "测试地点",
                "subsidy_per_day": "100",
            },
            [
                {
                    "item_id": items["交通费"],
                    "expense_date": "2026-01-10",
                    "amount": "500",
                }
            ],
        )
        self.R.confirm_trip(trip)
        self.assertEqual(
            sum(r["amount_cents"] for r in self.R.trip_expenses(trip)), 80000
        )

        self.M.save_entity(
            "customer",
            {
                "name": "测试医院",
                "tax_no": "BUYER-TAX",
                "invoice_title": "测试医院开票抬头",
                "invoice_address": "测试地址",
                "invoice_phone": "010-12345678",
                "bank_name": "测试开户行",
                "bank_account": "62220001",
            },
            self.customer_id,
        )
        issuer_id = self.M.save_entity(
            "invoice_issuer",
            {
                "name": "测试开票主体",
                "tax_no": "SELLER-TAX",
                "address": "主体地址",
                "phone": "020-12345678",
                "bank_name": "主体开户行",
                "bank_account": "62220002",
            },
        )
        invoice = self.R.save_invoice(
            {
                "contract_id": self.contract_a,
                "invoice_date": "2026-01-15",
                "invoice_code": "INV001",
                "issuer_id": issuer_id,
                "invoice_type": "专票",
                "counterparty_type": "customer",
                "counterparty_id": self.customer_id,
                "amount_incl_tax": "10600",
                "tax_rate": "6",
            }
        )
        saved_invoice = self.R.get_invoice(invoice)
        self.assertEqual(saved_invoice["tax_amount_cents"], 60000)
        self.assertEqual(saved_invoice["invoice_type"], "专票")
        self.assertEqual(saved_invoice["issuer"], "测试开票主体")
        self.assertEqual(saved_invoice["issuer_tax_no"], "SELLER-TAX")
        self.assertEqual(saved_invoice["counterparty"], "测试医院开票抬头")
        self.assertEqual(saved_invoice["counterparty_bank_account"], "62220001")
        self.R.confirm_invoice(invoice)

        receipt = self.R.save_receipt(
            {
                "receipt_no": "RCP001",
                "contract_id": self.contract_a,
                "receipt_date": "2026-01-20",
                "amount": "10000",
                "account_id": self.account_id,
            }
        )
        self.R.confirm_receipt(receipt)
        allocation = self.R.allocate_receipt(
            receipt, self.contract_a, "invoice", invoice, "5000"
        )
        self.assertGreater(allocation, 0)
        allocation_row = next(
            r
            for r in self.R.list_allocations()
            if r["id"] == allocation
        )
        self.assertEqual(allocation_row["contract_name"], "合同A")
        self.assertIn("INV001", allocation_row["target_name"])
        targets = self.R.allocation_targets(self.contract_a)
        target_invoice = next(
            i for i in targets["invoices"] if i["id"] == invoice
        )
        self.assertEqual(target_invoice["remaining_cents"], 560000)
        invoice_row = next(
            r for r in self.R.list_invoices() if r["id"] == invoice
        )
        self.assertEqual(invoice_row["payment_status"], "部分回款")
        receipt_row = next(
            r for r in self.R.list_receipts() if r["id"] == receipt
        )
        self.assertEqual(receipt_row["contract_name"], "合同A")
        ledger_row = next(
            r for r in self.C.list_contracts() if r["id"] == self.contract_a
        )
        self.assertEqual(ledger_row["receipt_ratio"], Decimal("0.1"))
        self.assertEqual(ledger_row["receipt_status"], "未全部回款")
        with self.assertRaises(ValidationError):
            self.R.allocate_receipt(
                receipt, self.contract_a, "invoice", invoice, "6000"
            )
        refund = self.R.save_refund(
            {
                "refund_no": "REF001",
                "receipt_id": receipt,
                "refund_date": "2026-01-22",
                "amount": "2000",
                "reason": "部分退回",
            }
        )
        self.R.confirm_refund(refund)
        with self.assertRaises(ValidationError):
            self.R.save_refund(
                {
                    "refund_no": "REF002",
                    "receipt_id": receipt,
                    "refund_date": "2026-01-23",
                    "amount": "4000",
                    "reason": "超额退款",
                }
            )

        flow = self.F.save_bank_flow(
            {
                "account_id": self.account_id,
                "txn_date": "2026-01-20",
                "credit_amount": "10000",
                "txn_serial": "BANK001",
                "counterparty_name": "测试医院",
                "summary": "回款",
            }
        )
        self.F.confirm_bank_flow(flow)
        link = self.F.link_bank(flow, "receipt", receipt, "10000")
        self.assertGreater(link, 0)
        self.assertEqual(self.F.overview("2026-01")["unmatched"]["n"], 0)

    def test_pdf_only_attachments(self):
        source = Path(self.tmp.name) / "合同扫描件.pdf"
        source.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n")
        attachment_id = self.ATT.add_pdf(
            "contract", self.contract_a, source
        )
        rows = self.ATT.list_attachments("contract", self.contract_a)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mime_type"], "application/pdf")
        self.assertTrue(self.ATT.absolute_path(rows[0]).is_file())
        with self.assertRaises(ValidationError):
            self.ATT.add_pdf("contract", self.contract_a, source)

        txt = Path(self.tmp.name) / "说明.txt"
        txt.write_text("not a pdf", encoding="utf-8")
        with self.assertRaises(ValidationError):
            self.ATT.add_pdf("contract", self.contract_a, txt)
        fake = Path(self.tmp.name) / "伪装.pdf"
        fake.write_bytes(b"not really a pdf")
        with self.assertRaises(ValidationError):
            self.ATT.add_pdf("contract", self.contract_a, fake)

        stored = self.ATT.absolute_path(rows[0])
        self.ATT.delete_attachment(attachment_id, "contract", self.contract_a)
        self.assertFalse(stored.exists())
        self.assertEqual(self.ATT.list_attachments("contract", self.contract_a), [])

    def test_voucher_attachments_cover_travel_receipts_refunds_and_costs(self):
        source = Path(self.tmp.name) / "凭证.pdf"
        source.write_bytes(b"%PDF-1.4\nvoucher\n%%EOF")
        trip_id = self.R.save_trip(
            {
                "employee_id": self.emp1,
                "start_date": "2026-01-01",
                "end_date": "2026-01-01",
                "subsidy_per_day": "0",
            },
            [],
        )
        receipt_id = self.R.save_receipt(
            {
                "receipt_no": "ATT-RCP-1",
                "contract_id": self.contract_a,
                "receipt_date": "2026-01-02",
                "amount": "500",
            }
        )
        self.R.confirm_receipt(receipt_id)
        refund_id = self.R.save_refund(
            {
                "refund_no": "ATT-RF-1",
                "receipt_id": receipt_id,
                "refund_date": "2026-01-03",
                "amount": "100",
                "reason": "测试退款",
            }
        )
        expense_type = self.M.list_entity(
            "expense_type", active_only=True
        )[0]
        expense_id = self.R.save_cost_expense(
            {
                "expense_date": "2026-01-04",
                "category_id": expense_type["category_id"],
                "type_id": expense_type["id"],
                "detail": "测试凭证费用",
                "amount": "100",
            }
        )
        targets = (
            ("travel", trip_id),
            ("receipt", receipt_id),
            ("refund", refund_id),
            ("cost_expense", expense_id),
        )
        for entity_type, entity_id in targets:
            self.ATT.add_document(
                entity_type,
                entity_id,
                source,
                "业务凭证",
            )
            rows = self.ATT.list_attachments(entity_type, entity_id)
            self.assertEqual(rows[0]["category"], "业务凭证")
        self.assertEqual(
            next(
                item
                for item in self.R.list_trips()
                if item["id"] == trip_id
            )["attachment_count"],
            1,
        )
        self.assertEqual(
            next(
                item
                for item in self.R.list_receipts()
                if item["id"] == receipt_id
            )["attachment_count"],
            1,
        )
        self.assertEqual(
            next(
                item
                for item in self.R.list_refunds()
                if item["id"] == refund_id
            )["attachment_count"],
            1,
        )
        self.assertEqual(
            next(
                item
                for item in self.R.list_cost_expenses()
                if item["id"] == expense_id
            )["attachment_count"],
            1,
        )
        with patch("finops.services.attachments.MAX_ATTACHMENT_BYTES", 10):
            with self.assertRaises(ValidationError):
                self.ATT.add_document(
                    "receipt", receipt_id, source, "业务凭证"
                )

    def test_bank_statement_parse_import_and_deduplicate(self):
        from openpyxl import Workbook

        path = Path(self.tmp.name) / "bank_statement.xlsx"
        book = Workbook()
        sheet = book.active
        sheet.title = "history"
        sheet.append(["账号", "88770011"])
        sheet.append(["账户名称", "测试账户"])
        sheet.append(["总笔数", 2])
        sheet.append([])
        sheet.append(
            [
                "交易日期",
                "交易时间",
                "申请日期",
                "凭证号",
                "借方金额",
                "贷方金额",
                "余额",
                "对方账号",
                "对方户名",
                "对方行名",
                "交易流水号",
                "传票序号",
                "记录状态",
                "摘要",
                "备注",
            ]
        )
        sheet.append(
            [
                "20260115",
                "85234",
                "20260115",
                "",
                "100.50",
                "",
                "9900.00",
                "62220001",
                "测试收款方",
                "测试银行",
                "SERIAL-001",
                "1",
                "正常",
                "转账",
                "测试支出",
            ]
        )
        sheet.append(
            [
                "20260116",
                "90001",
                "20260116",
                "",
                "",
                "200.00",
                "10100.00",
                "62220002",
                "测试付款方",
                "测试银行",
                "SERIAL-002",
                "1",
                "正常",
                "回款",
                "测试收入",
            ]
        )
        book.save(path)

        parsed = self.BANK.parse_file(path)
        self.assertEqual(len(parsed["records"]), 2)
        self.assertEqual(parsed["meta"]["account_no"], "88770011")
        self.assertEqual(parsed["records"][0]["txn_date"], "2026-01-15")
        self.assertEqual(parsed["records"][0]["txn_time"], "08:52:34")
        first = self.BANK.import_records(self.account_id, parsed)
        second = self.BANK.import_records(self.account_id, parsed)
        self.assertEqual(
            first, {"inserted": 2, "skipped": 0, "entries_created": 2}
        )
        self.assertEqual(
            second, {"inserted": 0, "skipped": 2, "entries_created": 0}
        )
        flows = self.F.list_bank_flows(period="2026-01")
        self.assertEqual(len(flows), 2)
        self.assertTrue(all(flow["status"] == "confirmed" for flow in flows))
        self.assertEqual(
            sum(flow["debit_amount_cents"] for flow in flows), 10050
        )
        self.assertEqual(
            sum(flow["credit_amount_cents"] for flow in flows), 20000
        )
        ledgers = self.F.list_ledger(period="2026-01")
        self.assertEqual(len(ledgers), 2)
        self.assertEqual(
            {entry["direction"] for entry in ledgers}, {"收入", "支出"}
        )
        self.assertTrue(all(entry["status"] == "draft" for entry in ledgers))
        self.assertTrue(
            all(entry["related_type"] == "bank_flow" for entry in ledgers)
        )
        self.assertEqual(
            sum(
                entry["amount_cents"]
                for entry in ledgers
                if entry["direction"] == "收入"
            ),
            20000,
        )
        income_entries = self.F.list_ledger(
            period="2026-01", direction="收入"
        )
        expense_entries = self.F.list_ledger(
            period="2026-01", direction="支出"
        )
        self.assertEqual(len(income_entries), 1)
        self.assertEqual(len(expense_entries), 1)
        self.assertEqual(income_entries[0]["amount_cents"], 20000)
        self.assertEqual(expense_entries[0]["amount_cents"], 10050)
        candidates = self.F.match_candidates()
        self.assertEqual(len(candidates), 2)
        self.assertTrue(
            all(candidate["score"] == 100 for candidate in candidates)
        )
        income_candidate = next(
            candidate
            for candidate in candidates
            if candidate["direction"] == "收入"
        )
        link_id = self.F.link_bank(
            income_candidate["bank_flow_id"],
            income_candidate["target_type"],
            income_candidate["target_id"],
            "%.2f" % (income_candidate["suggested_amount_cents"] / 100.0),
            income_candidate["reason"],
        )
        self.assertGreater(link_id, 0)
        self.assertEqual(
            self.F.list_ledger(period="2026-01", direction="收入")[0][
                "status"
            ],
            "confirmed",
        )
        self.assertEqual(len(self.F.match_candidates()), 1)
        batch_result = self.F.confirm_high_confidence_candidates()
        self.assertEqual(batch_result, {"confirmed": 1, "skipped": 0})
        self.assertEqual(self.F.match_candidates(), [])

        manual_flow = self.F.save_bank_flow(
            {
                "account_id": self.account_id,
                "txn_date": "2026-01-20",
                "debit_amount": "300.00",
                "txn_serial": "BATCH-FLOW-001",
                "summary": "批量确认测试",
            }
        )
        self.assertEqual(self.F.confirm_bank_flows([manual_flow]), 1)
        generated = next(
            row
            for row in self.F.list_ledger(period="2026-01")
            if row["related_type"] == "bank_flow"
            and row["related_id"] == manual_flow
        )
        self.assertEqual(generated["status"], "draft")
        self.assertEqual(self.F.confirm_ledgers([generated["id"]]), 1)
        confirmed_entry = next(
            row
            for row in self.F.list_ledger(period="2026-01")
            if row["id"] == generated["id"]
        )
        self.assertEqual(confirmed_entry["status"], "confirmed")

    def test_payroll_template_parse_import_and_manual_create(self):
        from openpyxl import load_workbook

        template = (
            Path(self.tmp.name) / "工资表导入模板_2026-10.xlsx"
        )
        self.PAY_IMPORT.write_template(template, "2026-10")
        book = load_workbook(template)
        sheet = book.active
        sheet["A6"] = 1
        sheet["B6"] = "张三"
        sheet["D6"] = 4800
        sheet["J6"] = 488.5
        book.save(template)
        book.close()

        parsed = self.PAY_IMPORT.parse_file(template)
        self.assertEqual(parsed["suggested_period"], "2026-10")
        self.assertEqual(parsed["warning"], "")
        self.assertEqual(len(parsed["rows"]), 1)
        record = parsed["rows"][0]
        self.assertEqual(record["gross_salary_cents"], 480000)
        self.assertEqual(record["personal_deduction_cents"], 48850)
        self.assertEqual(record["net_pay_cents"], 431150)
        first = self.PAY_IMPORT.import_rows(parsed, "2026-10")
        self.assertEqual(first, {"inserted": 1, "skipped": 0, "errors": []})
        second = self.PAY_IMPORT.import_rows(parsed, "2026-10")
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["skipped"], 1)
        imported = next(
            r
            for r in self.P.list_month("2026-10")
            if r["employee_name"] == "张三"
        )
        self.assertEqual(imported["status"], "draft")
        self.assertEqual(imported["employer_social_insurance_cents"], 0)
        self.assertEqual(imported["total_cost_cents"], 480000)

        manual_id = self.P.create_cost(
            self.emp2,
            "2026-10",
            {
                "gross_salary": "5000",
                "personal_deduction": "500",
                "employer_social_insurance": "1000",
                "employer_housing_fund": "200",
                "employer_other": "50",
            },
        )
        manual = next(
            r
            for r in self.P.list_month("2026-10")
            if r["id"] == manual_id
        )
        self.assertEqual(manual["net_pay_cents"], 450000)
        self.assertEqual(manual["total_cost_cents"], 625000)

    def test_bank_import_template_headers_and_guide(self):
        from openpyxl import load_workbook

        target = Path(self.tmp.name) / "银行流水模板下载"
        saved = self.BANK.write_template(target)
        self.assertEqual(saved.suffix, ".xlsx")
        book = load_workbook(saved, read_only=True)
        self.assertEqual(book.sheetnames, ["银行流水", "填写说明"])
        self.assertEqual(
            [cell.value for cell in next(book["银行流水"].iter_rows())],
            [
                "交易日期",
                "交易时间",
                "申请日期",
                "凭证号",
                "借方金额",
                "贷方金额",
                "余额",
                "对方账号",
                "对方户名",
                "对方行名",
                "交易流水号",
                "传票序号",
                "记录状态",
                "摘要",
                "备注",
            ],
        )
        book.close()
        parsed = self.BANK.parse_file(saved)
        self.assertEqual(parsed["records"], [])


if __name__ == "__main__":
    unittest.main()

