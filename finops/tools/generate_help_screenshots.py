"""使用独立临时演示库生成使用说明截图，不读取正式业务数据。"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QApplication

from finops.db import Database
from finops.services import SystemService
from finops.ui.context import AppContext
from finops.ui.main_window import MainWindow
from finops.ui.theme import QSS


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "ui" / "help_images"


def seed_demo(ctx, admin, tmp_root):
    today = dt.date.today()
    period = today.strftime("%Y-%m")
    customer = ctx.master.save_entity(
        "customer",
        {
            "name": "示例医院甲",
            "tax_no": "DEMO-TAX-001",
            "contact": "张主任",
            "phone": "13800000000",
            "invoice_title": "示例医院甲",
            "invoice_address": "示例市示范路1号",
            "invoice_phone": "010-00000000",
            "bank_name": "示例银行",
            "bank_account": "6222000000000001",
        },
    )
    partner = ctx.master.save_entity(
        "partner",
        {
            "name": "示例代理公司",
            "contact": "李经理",
            "phone": "13900000000",
            "tax_no": "PARTNER-DEMO-01",
            "invoice_title": "示例代理公司",
        },
    )
    issuer = ctx.master.save_entity(
        "invoice_issuer",
        {
            "name": "示例科技有限公司",
            "tax_no": "DEMO-ISSUER-001",
            "address": "示例市科技路8号",
            "phone": "010-11111111",
            "bank_name": "示例银行",
            "bank_account": "6222000000000099",
        },
    )
    account = ctx.master.save_entity(
        "bank_account",
        {
            "name": "示例公司基本户",
            "account_type": "银行",
            "owner": "示例科技有限公司",
            "account_no": "6222000000000099",
            "opening_balance": "100000",
        },
    )
    emp_a = ctx.master.save_entity(
        "employee",
        {
            "employee_no": "DEMO-E001",
            "name": "示例员工甲",
            "department": "实施部",
            "position": "实施顾问",
            "hire_date": "2024-01-01",
            "phone": "13700000001",
        },
    )
    emp_b = ctx.master.save_entity(
        "employee",
        {
            "employee_no": "DEMO-E002",
            "name": "示例员工乙",
            "department": "实施部",
            "position": "项目经理",
            "hire_date": "2024-03-01",
            "phone": "13700000002",
        },
    )
    main_id = ctx.contract.save_contract(
        {
            "contract_no": "DEMO-S-2026-001",
            "contract_name": "示例主项目合同",
            "contract_type": "销售",
            "customer_id": customer,
            "partner_id": partner,
            "sign_date": today.isoformat(),
            "total_amount": "500000",
            "commission_type": "none",
        }
    )
    ctx.contract.confirm_contract(main_id)
    ctx.contract.save_delivery(
        main_id,
        {
            "delivery_start_date": (
                today - dt.timedelta(days=20)
            ).isoformat(),
            "delivery_end_date": (
                today + dt.timedelta(days=40)
            ).isoformat(),
            "warranty_end_date": (
                today - dt.timedelta(days=10)
            ).isoformat(),
            "status": "已验收",
        },
    )
    ctx.contract.add_personnel(main_id, emp_a, "实施")
    ctx.contract.add_personnel(main_id, emp_b, "项目经理")
    ops_id = ctx.contract.save_contract(
        {
            "contract_no": "DEMO-OPS-2027",
            "contract_name": "2027年度运维合同",
            "contract_type": "运维",
            "customer_id": customer,
            "sign_date": (today - dt.timedelta(days=30)).isoformat(),
            "total_amount": "30000",
            "commission_type": "none",
            "service_start_date": (
                today - dt.timedelta(days=5)
            ).isoformat(),
            "service_end_date": (
                today + dt.timedelta(days=360)
            ).isoformat(),
        }
    )
    ctx.contract.confirm_contract(ops_id)
    ctx.contract.link_warranty_renewal(
        main_id,
        ops_id,
        (today - dt.timedelta(days=5)).isoformat(),
        (today + dt.timedelta(days=360)).isoformat(),
        "演示年度运维续保",
    )
    lead_id = ctx.leads.save_lead(
        {
            "title": "示例医院运营分析线索",
            "customer_id": customer,
            "owner_user_id": admin["id"],
            "source": "老客户",
            "estimated_amount": "180000",
            "expected_sign_date": (
                today + dt.timedelta(days=45)
            ).isoformat(),
            "next_followup_date": (
                today + dt.timedelta(days=3)
            ).isoformat(),
            "priority": "高",
        }
    )
    ctx.leads.save_contact(
        lead_id,
        {
            "name": "张主任",
            "position": "信息科主任",
            "phone": "13800000000",
            "wechat": "demo_zhang",
            "decision_role": "决策人",
            "is_primary": True,
        },
    )
    ctx.payroll.generate_month(period)
    for item in ctx.payroll.list_month(period):
        ctx.payroll.save_cost(
            item["id"],
            {
                "gross_salary": "12000",
                "personal_deduction": "800",
                "employer_social_insurance": "2400",
                "employer_housing_fund": "1200",
            },
        )
    ctx.payroll.confirm_month(period)
    task_id = ctx.maintenance.save_task(
        {
            "contract_id": ops_id,
            "title": "年度巡检服务",
            "task_type": "日常巡检",
            "status": "completed",
            "owner_employee_id": emp_b,
            "planned_start_date": today.isoformat(),
            "planned_end_date": today.isoformat(),
            "completed_date": today.isoformat(),
            "estimated_person_days": "1",
            "description": "检查服务运行状态和基础配置",
            "result": "运行正常",
            "customer_confirmed": True,
        }
    )
    ctx.maintenance.save_workload(
        task_id,
        {
            "employee_id": emp_b,
            "work_date": today.isoformat(),
            "person_days": "1",
            "remark": "现场巡检",
        },
    )
    ctx.maintenance.set_employee_mode(emp_b, period, "maintenance")
    ctx.costing.confirm(period, today.isoformat())
    expense_item = next(
        item
        for item in ctx.revenue.travel_items()
        if item["name"] != "补助"
    )
    trip_id = ctx.revenue.save_trip(
        {
            "employee_id": emp_a,
            "contract_id": main_id,
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "destination": "示例医院甲",
            "subsidy_per_day": "100",
            "remark": "现场实施",
        },
        [
            {
                "item_id": expense_item["id"],
                "expense_date": today.isoformat(),
                "amount": "260",
                "remark": "示例交通费",
            }
        ],
    )
    ctx.revenue.confirm_trip(trip_id)
    invoice_id = ctx.revenue.save_invoice(
        {
            "invoice_kind": "normal",
            "invoice_type": "专票",
            "contract_id": main_id,
            "invoice_date": today.isoformat(),
            "invoice_code": "DEMO-FP-0001",
            "issuer_id": issuer,
            "counterparty_type": "customer",
            "counterparty_id": customer,
            "item_name": "示例软件实施服务费",
            "amount_incl_tax": "100000",
            "tax_rate": "6",
            "delivery_status": "已送达",
            "handler": "示例财务",
        }
    )
    ctx.revenue.confirm_invoice(invoice_id)
    receipt_id = ctx.revenue.save_receipt(
        {
            "receipt_no": "DEMO-RCP-0001",
            "contract_id": main_id,
            "receipt_date": today.isoformat(),
            "amount": "80000",
            "account_id": account,
            "counterparty": "示例医院甲",
            "bank_ref": "DEMO-BANK-REF-01",
            "remark": "演示回款",
        }
    )
    ctx.revenue.confirm_receipt(receipt_id)
    flow_id = ctx.funds.save_bank_flow(
        {
            "account_id": account,
            "txn_date": today.isoformat(),
            "credit_amount": "80000",
            "debit_amount": "",
            "balance": "180000",
            "counterparty_name": "示例医院甲",
            "counterparty_account": "6222000000000001",
            "counterparty_bank": "示例银行",
            "txn_serial": "DEMO-FLOW-0001",
            "summary": "项目回款",
            "remark": "演示流水",
            "txn_time": "10:30:00",
        }
    )
    ctx.funds.confirm_bank_flow(flow_id)


def generate():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="finops_help_seed_") as tmp:
        root = Path(tmp)
        db = Database(root / "guide.db")
        system = SystemService(db)
        system.create_user(
            "demo_admin", "演示管理员", "DemoAdmin123", "admin"
        )
        admin = system.authenticate("demo_admin", "DemoAdmin123")
        ctx = AppContext(
            db, admin, attachment_root=root / "files"
        )
        seed_demo(ctx, admin, root)
        win = MainWindow(db, admin, attachment_root=root / "files")
        win.resize(1440, 900)
        win.statusBar().setVisible(False)
        win.show()
        targets = [
            ("roles", "01_roles.png"),
            ("calendar", "02_calendar.png"),
            ("customers", "03_customers.png"),
            ("leads", "04_leads.png"),
            ("contracts", "05_contracts.png"),
            ("delivery", "06_delivery.png"),
            ("renewals", "07_renewals.png"),
            ("maintenance_tasks", "08_maintenance_tasks.png"),
            ("maintenance_cost", "09_maintenance_cost.png"),
            ("employee_cost", "08_employee_cost.png"),
            ("travel", "09_travel_expense.png"),
            ("invoices", "10_invoices.png"),
            ("receipts", "11_receipts.png"),
            ("bank_flows", "12_bank_flows.png"),
            ("reports", "13_reports.png"),
            ("backup", "14_backup.png"),
        ]
        for key, filename in targets:
            win.navigate(key)
            app.processEvents()
            win.grab().save(str(OUTPUT_DIR / filename))
        win.close()
    print("generated %d help screenshots in %s" % (len(targets), OUTPUT_DIR))


if __name__ == "__main__":
    generate()
