from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from ..money import ValidationError, cents_text, validate_period
from .base import BaseService


def _c(key, title, kind="text", width=120):
    return (key, title, kind, width)


class ReportService(BaseService):
    CATALOG = [
        ("contract_contribution", "合同贡献分析"),
        ("period_analysis", "期间经营分析"),
        ("labor_utilization", "人力利用率分析"),
        ("invoice_receipt", "开票回款分析"),
        ("cost_analysis", "成本费用分析"),
        ("funds_analysis", "资金收支分析"),
        ("monthly_payroll", "月度人员成本"),
        ("bank_flows", "银行流水"),
    ]

    def report_status(self, period):
        from .costing import CostingService

        return CostingService(self.db, self.user).period_status(period)

    def build_report(self, report_key, period):
        self.require_permission("report.view", "当前账号没有查看报表权限")
        period = validate_period(period)
        from .contract import ContractService, PayrollService
        from .funds import FundsService
        from .reporting import ReportingService
        from .revenue import RevenueService
        from .costing import CostingService

        reporting = ReportingService(self.db, self.user)
        status = self.report_status(period)
        result = {
            "key": report_key,
            "title": dict(self.CATALOG).get(report_key),
            "period": period,
            "status": status["status"],
            "version": status.get("calculation_version"),
            "summary_keys": None,
            "columns": [],
            "rows": [],
        }
        if report_key == "contract_contribution":
            result["columns"] = [
                _c("contract_no", "合同编号", width=140),
                _c("contract_name", "合同名称", width=170),
                _c("customer_name", "客户", width=170),
                _c("net_amount_cents", "合同净额", "money", 120),
                _c("revenue_cents", "累计确认收入", "money", 130),
                _c("labor_cents", "人员成本", "money", 120),
                _c("travel_cents", "差旅费用", "money", 110),
                _c("cost_cents", "标准成本", "money", 120),
                _c("contribution_cents", "累计贡献", "money", 130),
            ]
            result["rows"] = reporting.contract_contributions()
        elif report_key == "period_analysis":
            d = reporting.period_analysis(period)
            result["summary_keys"] = []
            result["columns"] = [
                _c("item", "经营项目", width=220),
                _c("amount_cents", "金额", "money", 160),
                _c("hint", "口径", width=420),
            ]
            result["rows"] = [
                {"item": "确认收入", "amount_cents": d["revenue_cents"], "hint": "本期已确认不含税收入"},
                {"item": "月度人员成本", "amount_cents": d["labor_total_cents"], "hint": "应发工资 + 单位承担费用"},
                {"item": "其中：已分摊", "amount_cents": d["labor_allocated_cents"], "hint": "已分摊到项目"},
                {"item": "其中：闲置人力", "amount_cents": d["idle_cents"], "hint": "未分摊到项目"},
                {"item": "差旅费用", "amount_cents": d["travel_cents"], "hint": "已确认差旅"},
                {"item": "公司成本费用", "amount_cents": d["company_cost_cents"], "hint": "已确认公司成本"},
                {"item": "期间经营毛利", "amount_cents": d["profit_cents"], "hint": "确认收入 − 全部成本"},
            ]
        elif report_key == "labor_utilization":
            result["columns"] = [
                _c("employee_name", "员工", width=110),
                _c("department", "部门", width=140),
                _c("calculation_version", "版本", "int", 65),
                _c("monthly_cost_cents", "月度成本", "money", 120),
                _c("total_project_days", "项目工作日", "int", 95),
                _c("workdays", "月度工作日", "int", 95),
                _c("coverage", "覆盖率", "percent", 85),
                _c("idle_cost_cents", "闲置成本", "money", 120),
            ]
            result["rows"] = CostingService(
                self.db, self.user
            ).list_results(period)
        elif report_key == "invoice_receipt":
            rows = ContractService(self.db, self.user).list_contracts()
            for row in rows:
                row["uninvoiced_cents"] = (
                    row["total_amount_cents"] - row["invoiced_cents"]
                )
                row["unreceived_cents"] = (
                    row["total_amount_cents"] - row["received_cents"]
                )
            result["columns"] = [
                _c("contract_no", "合同编号", width=140),
                _c("contract_name", "合同名称", width=170),
                _c("customer_name", "客户", width=170),
                _c("total_amount_cents", "合同总额", "money", 120),
                _c("invoiced_cents", "已开票", "money", 120),
                _c("received_cents", "已回款", "money", 120),
                _c("uninvoiced_cents", "待开票", "money", 120),
                _c("unreceived_cents", "待回款", "money", 120),
            ]
            result["rows"] = rows
        elif report_key == "cost_analysis":
            rows = []
            payroll = PayrollService(self.db, self.user)
            revenue = RevenueService(self.db, self.user)
            for cost in payroll.list_month(period):
                if cost["status"] == "confirmed":
                    rows.append(
                        {
                            "cost_type": "人员成本",
                            "detail": "%s · 应发 %s · 个人扣缴 %s · 实发 %s"
                            % (
                                cost["employee_name"],
                                cents_text(cost["gross_salary_cents"]),
                                cents_text(cost["personal_deduction_cents"]),
                                cents_text(cost["net_pay_cents"]),
                            ),
                            "amount_cents": cost["total_cost_cents"],
                            "contract_name": "跨项目/待分摊",
                            "status_name": "已确认",
                        }
                    )
            for trip in revenue.list_trips(period=period, status="confirmed"):
                for expense in revenue.trip_expenses(trip["id"]):
                    rows.append(
                        {
                            "cost_type": "差旅费用",
                            "detail": "%s · %s · %s"
                            % (
                                trip["employee_name"],
                                expense["item_name"],
                                trip.get("destination") or "",
                            ),
                            "amount_cents": expense["amount_cents"],
                            "contract_name": trip.get("contract_name")
                            or "未归属合同",
                            "status_name": "已确认",
                        }
                    )
            for expense in revenue.list_cost_expenses(period):
                if expense["status"] == "confirmed":
                    rows.append(
                        {
                            "cost_type": expense["type_name"],
                            "detail": expense["detail"],
                            "amount_cents": expense["amount_cents"],
                            "contract_name": expense.get("contract_name")
                            or "公司级",
                            "status_name": "已确认",
                        }
                    )
            result["columns"] = [
                _c("cost_type", "成本类别", width=150),
                _c("detail", "明细", width=360),
                _c("amount_cents", "金额", "money", 130),
                _c("contract_name", "合同", width=180),
                _c("status_name", "状态", width=90),
            ]
            result["rows"] = rows
        elif report_key == "funds_analysis":
            overview = FundsService(self.db, self.user).overview(period)
            result["columns"] = [
                _c("name", "银行账户", width=220),
                _c("opening_balance_cents", "期初余额", "money", 130),
                _c("movement_cents", "累计流水变动", "money", 140),
                _c("balance_cents", "当前余额", "money", 130),
            ]
            result["rows"] = overview["accounts"]
        elif report_key == "monthly_payroll":
            result["columns"] = [
                _c("employee_no", "工号", width=80),
                _c("employee_name", "员工", width=110),
                _c("department", "部门", width=140),
                _c("gross_salary_cents", "应发工资", "money", 120),
                _c("personal_deduction_cents", "个人扣缴", "money", 110),
                _c("net_pay_cents", "实发工资", "money", 120),
                _c("employer_social_insurance_cents", "单位社保", "money", 120),
                _c("employer_housing_fund_cents", "单位公积金", "money", 120),
                _c("employer_other_cents", "其他单位承担", "money", 120),
                _c("total_cost_cents", "月度人员成本", "money", 130),
                _c("status_name", "状态", width=85),
            ]
            rows = PayrollService(self.db, self.user).list_month(period)
            for row in rows:
                row["status_name"] = (
                    "已确认" if row["status"] == "confirmed" else "草稿"
                )
            result["rows"] = rows
        elif report_key == "bank_flows":
            rows = FundsService(self.db, self.user).list_bank_flows(
                period=period
            )
            result["columns"] = [
                _c("txn_date", "交易日期", width=100),
                _c("txn_time", "时间", width=80),
                _c("account_name", "账户", width=220),
                _c("summary", "摘要", width=220),
                _c("remark", "备注", width=220),
                _c("counterparty_name", "对方户名", width=180),
                _c("debit_amount_cents", "支出", "money", 120),
                _c("credit_amount_cents", "收入", "money", 120),
                _c("status", "状态", width=90),
            ]
            result["rows"] = rows
        else:
            raise ValidationError("未知报表：%s" % report_key)
        return result

    def export_excel(self, report_key, period, target_path):
        self.require_permission("data.export", "当前账号没有数据导出权限")
        report = self.build_report(report_key, period)
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        path = Path(target_path)
        if path.suffix.lower() != ".xlsx":
            path = path.with_suffix(".xlsx")
        path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        sheet = book.active
        title = re.sub(r"[:\\/?*\[\]]", "_", report["title"])[:31]
        sheet.title = title or "报表"
        columns = report["columns"]
        last_col = len(columns)
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
        sheet.cell(1, 1, report["title"]).font = Font(size=16, bold=True)
        sheet.cell(1, 1).alignment = Alignment(horizontal="center")
        status_name = {"open": "未确认", "trial": "已确认快照", "closed": "已关账"}.get(
            report["status"], report["status"]
        )
        sheet.cell(2, 1, "会计月份：%s" % period)
        sheet.cell(2, 2, "数据状态：%s" % status_name)
        sheet.cell(2, 3, "成本版本：%s" % (report["version"] or "—"))
        sheet.cell(2, 4, "导出时间：%s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        for idx, col in enumerate(columns, 1):
            cell = sheet.cell(4, idx, col[1])
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="1F5FBF")
            cell.alignment = Alignment(horizontal="center")
            sheet.column_dimensions[get_column_letter(idx)].width = max(10, int(col[3]) / 8.0)
        for r_idx, data in enumerate(report["rows"], 5):
            for c_idx, col in enumerate(columns, 1):
                key, _, kind = col[:3]
                value = data.get(key)
                if kind == "money":
                    value = int(value or 0) / 100.0
                    cell = sheet.cell(r_idx, c_idx, value)
                    cell.number_format = "#,##0.00"
                elif kind == "percent":
                    try:
                        value = float(value)
                    except (TypeError, ValueError):
                        value = None
                    cell = sheet.cell(r_idx, c_idx, value)
                    cell.number_format = "0.0%"
                elif kind in ("int", "attachment"):
                    cell = sheet.cell(r_idx, c_idx, int(value or 0))
                else:
                    cell = sheet.cell(r_idx, c_idx, value)
        sheet.freeze_panes = "A5"
        sheet.auto_filter.ref = "A4:%s%d" % (
            get_column_letter(last_col),
            max(4, len(report["rows"]) + 4),
        )
        book.save(str(path))
        with self.db.transaction() as conn:
            self.audit(
                conn,
                "export",
                "report",
                None,
                "导出报表「%s」 %s → %s" % (report["title"], period, path.name),
            )
        return path

    def compare_cost_versions(self, period):
        self.require_permission("report.view", "当前账号没有查看报表权限")
        period = validate_period(period)
        from .reporting import ReportingService

        with self.db.read() as conn:
            versions = [
                r["calculation_version"]
                for r in conn.execute(
                    "SELECT DISTINCT calculation_version FROM period_labor_result "
                    "WHERE period=? ORDER BY calculation_version DESC",
                    (period,),
                )
            ]
        if len(versions) < 2:
            return {"versions": versions, "rows": []}
        reporting = ReportingService(self.db, self.user)
        newest = reporting.period_analysis(period, versions[0])
        previous = reporting.period_analysis(period, versions[1])
        measures = [
            ("revenue_cents", "确认收入"),
            ("labor_total_cents", "人员成本"),
            ("idle_cents", "闲置人力"),
            ("travel_cents", "差旅费用"),
            ("company_cost_cents", "公司成本费用"),
            ("profit_cents", "经营毛利"),
        ]
        rows = []
        for key, label in measures:
            rows.append(
                {
                    "item": label,
                    "previous_cents": previous[key],
                    "current_cents": newest[key],
                    "difference_cents": newest[key] - previous[key],
                }
            )
        return {"versions": versions[:2], "rows": rows}

