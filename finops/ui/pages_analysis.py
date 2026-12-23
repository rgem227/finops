from __future__ import annotations

import html

from PySide6.QtGui import QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..money import cents_text
from .widgets import DataTable, KpiCard, PageHeader, button


class ContractContributionPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("合同贡献分析", "累计确认收入 − 已确认人员分摊 − 已确认差旅；没有预计完工成本时不显示最终利润"))
        self.table = DataTable(
            [
                ("contract_no", "合同", "text", 150),
                ("contract_name", "合同名称", "text", 170),
                ("customer_name", "客户", "text", 180),
                ("net_amount_cents", "合同净额", "money", 120),
                ("revenue_cents", "累计确认收入", "money", 130),
                ("labor_cents", "人员成本", "money", 120),
                ("travel_cents", "差旅费用", "money", 110),
                ("cost_cents", "标准成本", "money", 120),
                ("contribution_cents", "累计贡献", "money", 130),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(self.ctx.report.contract_contributions())


class PeriodAnalysisPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("期间经营分析", "确认收入 − 全部月度人员成本 − 差旅 − 公司成本；正式报表以已确认快照为准"))
        grid = QGridLayout()
        keys = [
            ("revenue", "确认收入"),
            ("labor", "人员成本"),
            ("allocated", "已分摊人员"),
            ("idle", "闲置人力"),
            ("travel", "差旅费用"),
            ("company", "公司成本"),
            ("profit", "经营毛利"),
        ]
        self.cards = {}
        for i, (key, title) in enumerate(keys):
            card = KpiCard(title)
            self.cards[key] = card
            grid.addWidget(card, i // 4, i % 4)
        root.addLayout(grid)
        self.table = DataTable(
            [
                ("item", "成本构成", "text", 220),
                ("amount", "金额", "money", 160),
                ("hint", "口径", "text", 0),
            ],
            summary_keys=[],
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        d = self.ctx.report.period_analysis(self.ctx.period())
        mapping = {
            "revenue": d["revenue_cents"],
            "labor": d["labor_total_cents"],
            "allocated": d["labor_allocated_cents"],
            "idle": d["idle_cents"],
            "travel": d["travel_cents"],
            "company": d["company_cost_cents"],
            "profit": d["profit_cents"],
        }
        for key, card in self.cards.items():
            card.set_value(
                cents_text(mapping[key]) + " 元",
                "版本 v%s" % d["version"] if d["version"] else "尚未确认成本快照",
                "good" if key != "profit" or d["profit_cents"] >= 0 else "danger",
            )
        self.table.set_rows(
            [
                {"item": "确认收入", "amount": d["revenue_cents"], "hint": "不含税"},
                {"item": "人员成本", "amount": d["labor_total_cents"], "hint": "应发 + 单位承担费用"},
                {"item": "差旅费用", "amount": d["travel_cents"], "hint": "已确认出差单"},
                {"item": "公司成本费用", "amount": d["company_cost_cents"], "hint": "已确认费用"},
                {"item": "经营毛利", "amount": d["profit_cents"], "hint": "收入 − 全部成本"},
            ]
        )


class LaborUtilizationPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("人力利用率分析", "员工在不同项目间按项目交付期重叠工作日分摊，并计算覆盖率与闲置"))
        self.table = DataTable(
            [
                ("employee_name", "员工", "text", 110),
                ("department", "部门", "text", 150),
                ("monthly_cost_cents", "月度成本", "money", 120),
                ("total_project_days", "项目工作日", "int", 95),
                ("workdays", "当月工作日", "int", 90),
                ("coverage", "覆盖率", "percent", 85),
                ("idle_cost_cents", "闲置成本", "money", 120),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(self.ctx.costing.list_results(self.ctx.period()))


class InvoiceReceiptAnalysisPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("开票回款分析", "合同累计开票、回款及差额；发票核销明细见回款核销"))
        self.table = DataTable(
            [
                ("contract_no", "合同", "text", 150),
                ("customer_name", "客户", "text", 180),
                ("net_amount_cents", "合同净额", "money", 120),
                ("invoiced_cents", "已开票", "money", 120),
                ("received_cents", "已回款", "money", 120),
                ("uninvoiced_cents", "待开票", "money", 120),
                ("unreceived_cents", "未回款", "money", 120),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        rows = self.ctx.contract.list_contracts()
        for r in rows:
            r["uninvoiced_cents"] = r["net_amount_cents"] - r["invoiced_cents"]
            r["unreceived_cents"] = r["net_amount_cents"] - r["received_cents"]
        self.table.set_rows(rows)


class CostAnalysisPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("成本费用分析", "人员成本、差旅费用和公司成本费用分开分析"))
        self.label = QLabel("")
        self.label.setObjectName("muted")
        root.addWidget(self.label)
        self.table = DataTable(
            [
                ("expense_date", "日期", "text", 100),
                ("cost_group", "成本类别", "text", 120),
                ("cost_type", "费用类型", "text", 150),
                ("detail", "明细", "text", 320),
                ("amount_cents", "金额", "money", 120),
                ("contract_name", "合同名称", "text", 180),
                ("status_name", "状态", "text", 80),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        d = self.ctx.report.period_analysis(self.ctx.period())
        self.label.setText(
            "本期人员成本 %s 元；差旅费用 %s 元%s；公司成本费用 %s 元"
            % (
                cents_text(d["labor_total_cents"]),
                cents_text(d["travel_cents"]),
                "（暂无已确认差旅费用）" if not d["travel_cents"] else "",
                cents_text(d["company_cost_cents"]),
            )
        )
        period = self.ctx.period()
        rows = []
        for cost in self.ctx.payroll.list_month(period):
            if cost["status"] != "confirmed":
                continue
            rows.append(
                {
                    "expense_date": period,
                    "cost_group": "人员成本",
                    "cost_type": "月度人员成本",
                    "detail": (
                        "%s：应发 %s，个人扣缴 %s，实发 %s；单位承担合计 %s"
                        % (
                            cost["employee_name"],
                            cents_text(cost["gross_salary_cents"]),
                            cents_text(cost["personal_deduction_cents"]),
                            cents_text(cost["net_pay_cents"]),
                            cents_text(cost["total_cost_cents"]),
                        )
                    ),
                    "amount_cents": cost["total_cost_cents"],
                    "contract_name": "跨项目/待按项目分摊",
                    "status_name": "已确认",
                }
            )
        for trip in self.ctx.revenue.list_trips(
            period=period, status="confirmed"
        ):
            for expense in self.ctx.revenue.trip_expenses(trip["id"]):
                rows.append(
                    {
                        "expense_date": expense["expense_date"],
                        "cost_group": "差旅费用",
                        "cost_type": expense["item_name"],
                        "detail": "%s：%s～%s，%s"
                        % (
                            trip["employee_name"],
                            trip["start_date"],
                            trip["end_date"],
                            trip.get("destination") or "未填写目的地",
                        ),
                        "amount_cents": expense["amount_cents"],
                        "contract_name": trip.get("contract_name") or "未归属合同",
                        "status_name": "已确认",
                    }
                )
        for expense in self.ctx.revenue.list_cost_expenses(period):
            if expense["status"] != "confirmed":
                continue
            detail = expense["detail"]
            if expense.get("supplier"):
                detail += "；" + expense["supplier"]
            rows.append(
                {
                    "expense_date": expense["expense_date"],
                    "cost_group": "公司成本费用",
                    "cost_type": expense["type_name"],
                    "detail": detail,
                    "amount_cents": expense["amount_cents"],
                    "contract_name": expense.get("contract_name") or "公司级",
                    "status_name": "已确认",
                }
            )
        self.table.set_rows(rows)


class FundsAnalysisPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.addWidget(PageHeader("资金收支分析", "按账户查看已确认流水累计变动与余额"))
        self.table = DataTable(
            [
                ("name", "账户", "text", 180),
                ("opening_balance_cents", "期初余额", "money", 130),
                ("movement_cents", "累计流水变动", "money", 140),
                ("balance_cents", "当前余额", "money", 130),
            ]
        )
        root.addWidget(self.table, 1)

    def refresh(self, *args):
        self.table.set_rows(self.ctx.funds.overview(self.ctx.period())["accounts"])


class ReportCenterPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.current_report = None
        self.table = None
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        header = PageHeader(
            "报表中心",
            "正式报表显示会计月份、数据状态和成本版本，可导出 Excel、打印和比较版本",
        )
        self.export_button = header.add_action(button("导出 Excel", True))
        print_button = header.add_action(button("打印"))
        compare_button = header.add_action(button("版本对比"))
        self.export_button.clicked.connect(self._export)
        print_button.clicked.connect(self._print)
        compare_button.clicked.connect(self._compare)
        root.addWidget(header)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("报表"))
        self.report_combo = QComboBox()
        for key, title in self.ctx.reports.CATALOG:
            self.report_combo.addItem(title, key)
        self.report_combo.currentIndexChanged.connect(self._load)
        controls.addWidget(self.report_combo, 1)
        root.addLayout(controls)
        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        root.addWidget(self.status_label)
        self.table_box = QVBoxLayout()
        root.addLayout(self.table_box, 1)
        self.export_button.setEnabled(
            self.ctx.permissions.can("data.export")
        )

    def refresh(self, *args):
        self._load()

    def _load(self, *args):
        report_key = self.report_combo.currentData()
        if not report_key:
            return
        try:
            report = self.ctx.reports.build_report(
                report_key, self.ctx.period()
            )
            self.current_report = report
            status = {"open": "未确认试算", "trial": "已确认快照", "closed": "已关账"}.get(
                report["status"], report["status"]
            )
            self.status_label.setText(
                "会计月份 %s　数据状态 %s　成本版本 %s　共 %d 条"
                % (
                    report["period"],
                    status,
                    report["version"] or "—",
                    len(report["rows"]),
                )
            )
            if self.table is not None:
                self.table_box.removeWidget(self.table)
                self.table.deleteLater()
            self.table = DataTable(
                report["columns"],
                summary_keys=report.get("summary_keys"),
            )
            self.table.set_rows(report["rows"])
            self.table_box.addWidget(self.table)
        except Exception as exc:
            show_error(self, exc)

    def _export(self):
        if not self.current_report:
            return
        default_name = "%s_%s.xlsx" % (
            self.current_report["title"],
            self.current_report["period"],
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "导出报表", default_name, "Excel 工作簿 (*.xlsx)"
        )
        if not path:
            return
        try:
            saved = self.ctx.reports.export_excel(
                self.current_report["key"],
                self.ctx.period(),
                path,
            )
            QMessageBox.information(
                self, "导出完成", "报表已导出到：\n%s" % saved
            )
        except Exception as exc:
            show_error(self, exc)

    def _print(self):
        if not self.current_report:
            return
        report = self.current_report
        head = "".join(
            "<th>%s</th>" % html.escape(str(col[1]))
            for col in report["columns"]
        )
        body_rows = []
        for data in report["rows"]:
            cells = []
            for col in report["columns"]:
                key, _, kind = col[:3]
                value = data.get(key)
                if kind == "money":
                    text = cents_text(value)
                elif kind == "percent":
                    try:
                        text = "%.1f%%" % (float(value or 0) * 100)
                    except Exception:
                        text = ""
                else:
                    text = "" if value is None else str(value)
                cells.append("<td>%s</td>" % html.escape(text))
            body_rows.append("<tr>%s</tr>" % "".join(cells))
        status = {"open": "未确认试算", "trial": "已确认快照", "closed": "已关账"}.get(
            report["status"], report["status"]
        )
        content = """
        <h1>%s</h1><p>会计月份：%s　数据状态：%s　成本版本：%s</p>
        <table border="1" cellspacing="0" cellpadding="4">
        <thead><tr>%s</tr></thead><tbody>%s</tbody></table>
        """ % (
            html.escape(report["title"]),
            report["period"],
            status,
            report["version"] or "—",
            head,
            "".join(body_rows),
        )
        printer = QPrinter(QPrinter.HighResolution)
        dialog = QPrintDialog(printer, self)
        if dialog.exec() != QPrintDialog.Accepted:
            return
        document = QTextDocument()
        document.setHtml(content)
        document.print_(printer)

    def _compare(self):
        try:
            result = self.ctx.reports.compare_cost_versions(
                self.ctx.period()
            )
            if not result["rows"]:
                QMessageBox.information(
                    self,
                    "版本对比",
                    "当前期间只找到一个成本版本或尚未确认成本快照，无法比较。",
                )
                return
            latest, previous = result["versions"]
            text = "v%s → v%s\n\n" % (previous, latest)
            for row in result["rows"]:
                text += "%s：%s → %s，差异 %s\n" % (
                    row["item"],
                    cents_text(row["previous_cents"]),
                    cents_text(row["current_cents"]),
                    cents_text(row["difference_cents"]),
                )
            QMessageBox.information(self, "成本版本对比", text)
        except Exception as exc:
            show_error(self, exc)

