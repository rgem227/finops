from __future__ import annotations

import datetime as dt

from ..db import row, rows
from ..money import validate_period
from .base import BaseService


class ReportingService(BaseService):
    def _latest_version(self, conn, period):
        r = row(
            conn,
            "SELECT MAX(calculation_version) AS v FROM period_labor_result WHERE period=?",
            (period,),
        )
        return int(r["v"]) if r and r["v"] else None

    def period_analysis(self, period, version=None):
        self.require_permission("report.view")
        period = validate_period(period)
        with self.db.read() as conn:
            version = int(version) if version else self._latest_version(conn, period)
            revenue = row(
                conn,
                "SELECT COALESCE(SUM(amount_excl_tax_cents),0) AS revenue_cents "
                "FROM revenue_recognition WHERE period=? AND status='confirmed'",
                (period,),
            )["revenue_cents"]
            travel = row(
                conn,
                "SELECT COALESCE(SUM(te.amount_cents),0) AS travel_cents "
                "FROM travel_trip tt JOIN travel_expense te ON te.trip_id=tt.id "
                "WHERE tt.status='confirmed' AND substr(te.expense_date,1,7)=?",
                (period,),
            )["travel_cents"]
            company = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS company_cost_cents "
                "FROM cost_expense WHERE status='confirmed' AND substr(expense_date,1,7)=?",
                (period,),
            )["company_cost_cents"]
            labor = {
                "monthly_cost_cents": 0,
                "allocated_cost_cents": 0,
                "idle_cost_cents": 0,
            }
            if version:
                labor = row(
                    conn,
                    "SELECT COALESCE(SUM(monthly_cost_cents),0) AS monthly_cost_cents,"
                    "COALESCE(SUM(monthly_cost_cents-idle_cost_cents),0) AS allocated_cost_cents,"
                    "COALESCE(SUM(idle_cost_cents),0) AS idle_cost_cents "
                    "FROM period_labor_result WHERE period=? AND calculation_version=?",
                    (period, version),
                )
            profit = (
                revenue
                - labor["monthly_cost_cents"]
                - travel
                - company
            )
            p = row(conn, "SELECT * FROM accounting_period WHERE period=?", (period,))
        return {
            "period": period,
            "version": version,
            "status": p["status"] if p else "draft",
            "revenue_cents": revenue,
            "labor_total_cents": labor["monthly_cost_cents"],
            "labor_allocated_cents": labor["allocated_cost_cents"],
            "idle_cents": labor["idle_cost_cents"],
            "travel_cents": travel,
            "company_cost_cents": company,
            "profit_cents": profit,
        }

    def contract_contributions(self, search=""):
        self.require_permission("report.view")
        sql = """
        SELECT c.id,c.contract_no,c.contract_name,cu.name AS customer_name,c.status,
               c.net_amount_cents,
               COALESCE((SELECT SUM(rr.amount_excl_tax_cents)
                         FROM revenue_recognition rr
                         WHERE rr.contract_id=c.id AND rr.status='confirmed'),0) AS revenue_cents,
               COALESCE((SELECT SUM(a.allocated_cost_cents)
                         FROM period_cost_allocation a
                         JOIN (SELECT period,MAX(calculation_version) AS v
                               FROM period_cost_allocation GROUP BY period) lv
                           ON lv.period=a.period AND lv.v=a.calculation_version
                         WHERE a.contract_id=c.id),0) AS labor_cents,
               COALESCE((SELECT SUM(te.amount_cents)
                         FROM travel_trip tt JOIN travel_expense te ON te.trip_id=tt.id
                         WHERE tt.contract_id=c.id AND tt.status='confirmed'),0) AS travel_cents
        FROM contract c JOIN customer cu ON cu.id=c.customer_id
        WHERE c.status<>'draft'
        """
        params = ()
        if search:
            sql += " AND (c.contract_no LIKE ? OR cu.name LIKE ?)"
            params = ("%" + search + "%", "%" + search + "%")
        sql += " ORDER BY c.id DESC"
        result = self.list_rows(sql, params)
        for r in result:
            r["cost_cents"] = r["labor_cents"] + r["travel_cents"]
            r["contribution_cents"] = r["revenue_cents"] - r["cost_cents"]
        return result

    def _contract_risks(self, conn, settings):
        today = dt.date.today()
        contracts = rows(
            conn,
            "SELECT c.id,c.contract_no,c.contract_name,c.total_amount_cents,"
            "c.status,cu.name AS customer_name "
            "FROM contract c JOIN customer cu ON cu.id=c.customer_id "
            "WHERE c.status IN ('confirmed','active','completed')",
        )
        eligible = {int(item["id"]): item for item in contracts}
        receipts = rows(
            conn,
            "SELECT pr.id,pr.contract_id,pr.amount_cents,"
            "COALESCE((SELECT SUM(rf.amount_cents) FROM refund rf "
            "WHERE rf.receipt_id=pr.id AND rf.status='confirmed'),0) "
            "AS refunded_cents "
            "FROM payment_receipt pr WHERE pr.status='confirmed'",
        )
        allocations = rows(
            conn,
            "SELECT receipt_id,contract_id,SUM(amount_cents) AS amount_cents "
            "FROM receipt_allocation WHERE status='active' "
            "GROUP BY receipt_id,contract_id",
        )
        allocations_by_receipt = {}
        for item in allocations:
            allocations_by_receipt.setdefault(
                int(item["receipt_id"]), []
            ).append(item)
        received_by_contract = {contract_id: 0 for contract_id in eligible}
        for receipt in receipts:
            contract_id = receipt.get("contract_id")
            if contract_id is not None:
                contract_id = int(contract_id)
                if contract_id in received_by_contract:
                    received_by_contract[contract_id] += max(
                        0,
                        int(receipt["amount_cents"] or 0)
                        - int(receipt["refunded_cents"] or 0),
                    )
                continue
            for allocation in allocations_by_receipt.get(
                int(receipt["id"]), []
            ):
                target_contract = int(allocation["contract_id"])
                if target_contract in received_by_contract:
                    received_by_contract[target_contract] += int(
                        allocation["amount_cents"] or 0
                    )

        status_names = {
            "confirmed": "已确认",
            "active": "履行中",
            "completed": "已完成",
        }
        outstanding_rows = []
        for contract_id, contract in eligible.items():
            total = int(contract["total_amount_cents"] or 0)
            net_received = int(
                received_by_contract.get(contract_id, 0)
            )
            outstanding = max(0, total - net_received)
            if outstanding <= 0:
                continue
            outstanding_rows.append(
                {
                    "id": contract_id,
                    "contract_no": contract["contract_no"],
                    "contract_name": contract["contract_name"],
                    "customer_name": contract["customer_name"],
                    "total_amount_cents": total,
                    "net_received_cents": net_received,
                    "outstanding_cents": outstanding,
                    "receipt_ratio": (
                        float(net_received) / float(total)
                        if total > 0
                        else 0.0
                    ),
                    "collection_state": (
                        "未回款" if net_received <= 0 else "部分回款"
                    ),
                    "status_name": status_names.get(
                        contract["status"], contract["status"]
                    ),
                }
            )
        outstanding_rows.sort(
            key=lambda item: (
                -item["outstanding_cents"],
                item["contract_no"],
            )
        )

        warranty_days = int(
            settings.get("warning.warranty_days", "30") or 30
        )
        contract_rows = rows(
            conn,
            "SELECT c.id,c.contract_no,c.contract_name,c.contract_type,"
            "c.status AS contract_status,cu.name AS customer_name,"
            "COALESCE(u.display_name,'—') AS owner_name,pd.id AS delivery_id,"
            "pd.status,pd.warranty_years,pd.warranty_end_date,"
            "pd.delivery_start_date,pd.delivery_end_date,"
            "pd.renewal_status,pd.renewal_remark,"
            "c.service_start_date,c.service_end_date "
            "FROM contract c JOIN customer cu ON cu.id=c.customer_id "
            "LEFT JOIN app_user u ON u.id=c.owner_user_id "
            "LEFT JOIN project_delivery pd ON pd.contract_id=c.id",
        )
        contracts_by_id = {
            int(item["id"]): item for item in contract_rows
        }
        links = rows(
            conn,
            "SELECT wr.*,r.contract_no AS renewal_contract_no,"
            "r.contract_name AS renewal_contract_name,"
            "r.status AS renewal_contract_status,"
            "r.service_start_date,r.service_end_date "
            "FROM contract_warranty_renewal wr "
            "JOIN contract r ON r.id=wr.renewal_contract_id "
            "WHERE wr.decision='续保' AND wr.status='active' "
            "AND wr.renewal_contract_id IS NOT NULL "
            "ORDER BY wr.id",
        )
        links_by_main = {}
        for link in links:
            links_by_main.setdefault(
                int(link["contract_id"]), []
            ).append(link)
        no_renew_rows = rows(
            conn,
            "SELECT * FROM contract_warranty_renewal "
            "WHERE decision='不续保' AND status='active' "
            "ORDER BY id",
        )
        no_renew = {
            int(item["contract_id"]): item for item in no_renew_rows
        }
        expiring, expired, incomplete = [], [], []
        for contract_id, item in contracts_by_id.items():
            if (
                item.get("contract_type") == "运维"
                or item.get("contract_status")
                in ("draft", "terminated")
            ):
                continue
            row_item = dict(item)
            main_links = links_by_main.get(contract_id, [])
            current = None
            pending = None
            for link in sorted(
                main_links,
                key=lambda value: (
                    value.get("service_end_date")
                    or value.get("period_end")
                    or "",
                    value.get("period_start") or "",
                    int(value["renewal_contract_id"]),
                ),
            ):
                status = link.get("renewal_contract_status")
                if status == "terminated":
                    continue
                start = (
                    link.get("service_start_date")
                    or link.get("period_start")
                    or ""
                )
                end = (
                    link.get("service_end_date")
                    or link.get("period_end")
                    or ""
                )
                if (
                    status in ("confirmed", "active", "completed")
                    and start
                    and start <= today.isoformat()
                ):
                    current = {
                        **link,
                        "_start": start,
                        "_end": end,
                    }
                elif status in ("draft", "confirmed", "active"):
                    pending = {
                        **link,
                        "_start": start,
                        "_end": end,
                    }
            decision = (
                "不续保"
                if contract_id in no_renew
                else (row_item.get("renewal_status") or "待确认")
            )
            if contract_id in no_renew:
                row_item["renewal_remark"] = no_renew[contract_id].get(
                    "remark"
                )
            if decision == "无需续保":
                continue
            if current:
                row_item["current_service_contract_no"] = current[
                    "renewal_contract_no"
                ]
                row_item["current_service_contract_name"] = current[
                    "renewal_contract_name"
                ]
                row_item["current_service_period_start"] = current["_start"]
                row_item["current_service_period_end"] = current["_end"]
                warranty_end = current["_end"]
            else:
                warranty_end = row_item.get("warranty_end_date")
            pending_status = None
            if pending:
                row_item["pending_renewal_contract_id"] = pending[
                    "renewal_contract_id"
                ]
                row_item["renewal_contract_name"] = (
                    "%s · %s"
                    % (
                        pending["renewal_contract_no"],
                        pending["renewal_contract_name"],
                    )
                )
                pending_status = (
                    "续保合同待确认"
                    if pending.get("renewal_contract_status") == "draft"
                    else "续保合同待生效"
                )
                if not warranty_end:
                    warranty_end = pending["_start"]
            if not warranty_end:
                if (
                    row_item.get("delivery_id")
                    and (
                        row_item.get("status")
                        in ("已验收", "质保中", "已完结")
                        or float(row_item.get("warranty_years") or 0)
                        > 0
                    )
                    and not current
                    and not pending
                ):
                    incomplete.append(row_item)
                continue
            try:
                end_date = dt.date.fromisoformat(warranty_end)
            except ValueError:
                incomplete.append(row_item)
                continue
            delta = (end_date - today).days
            if pending_status:
                display_status = pending_status
            elif decision == "不续保":
                display_status = "明确不续保"
            elif delta < 0:
                display_status = "已到期未续保"
            else:
                display_status = "待续保"
            row_item["renewal_status"] = display_status
            row_item["has_pending_renewal"] = bool(pending)
            row_item["service_end_date"] = warranty_end
            row_item["days_left"] = delta
            row_item["days_overdue"] = max(0, -delta)
            if delta < 0:
                if pending or decision in ("待确认", "不续保"):
                    expired.append(row_item)
            elif delta <= warranty_days and (
                pending or decision == "待确认"
            ):
                expiring.append(row_item)
        expiring.sort(
            key=lambda item: (
                item["service_end_date"],
                item["contract_no"],
            )
        )
        expired.sort(
            key=lambda item: (
                -int(item["days_overdue"]),
                item["contract_no"],
            )
        )
        incomplete.sort(key=lambda item: item["contract_no"])
        return {
            "reference_date": today.isoformat(),
            "warranty_days": warranty_days,
            "outstanding": {
                "amount_cents": sum(
                    item["outstanding_cents"]
                    for item in outstanding_rows
                ),
                "count": len(outstanding_rows),
                "rows": outstanding_rows,
            },
            "warranty_expiring": {
                "count": len(expiring),
                "rows": expiring,
            },
            "warranty_expired": {
                "count": len(expired),
                "untreated_count": sum(
                    1
                    for item in expired
                    if item["renewal_status"] == "已到期未续保"
                    and not item.get("has_pending_renewal")
                ),
                "rows": expired,
            },
            "warranty_incomplete": {
                "count": len(incomplete),
                "rows": incomplete,
            },
        }

    def dashboard(self, period):
        self.require_permission("report.view")
        period = validate_period(period)
        analysis = self.period_analysis(period)
        with self.db.read() as conn:
            receipts = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM payment_receipt "
                "WHERE status='confirmed' AND substr(receipt_date,1,7)=?",
                (period,),
            )["n"]
            invoice_open = row(
                conn,
                "SELECT COALESCE(SUM(CASE WHEN invoice_kind='red' "
                "THEN -amount_incl_tax_cents ELSE amount_incl_tax_cents END),0) AS n "
                "FROM invoice WHERE status='confirmed'",
            )["n"]
            allocated = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation "
                "WHERE status='active'",
            )["n"]
            todos = {
                "draft_invoice": row(conn, "SELECT COUNT(*) AS n FROM invoice WHERE status='draft'")["n"],
                "draft_receipt": row(conn, "SELECT COUNT(*) AS n FROM payment_receipt WHERE status='draft'")["n"],
                "draft_trip": row(conn, "SELECT COUNT(*) AS n FROM travel_trip WHERE status='draft'")["n"],
                "draft_flow": row(conn, "SELECT COUNT(*) AS n FROM bank_flow WHERE status='draft'")["n"],
                "draft_ledger": row(conn, "SELECT COUNT(*) AS n FROM ledger_entry WHERE status='draft'")["n"],
                "draft_employee_cost": row(conn, "SELECT COUNT(*) AS n FROM employee_month_cost WHERE period=? AND status='draft'", (period,))["n"],
                "draft_contract": row(conn, "SELECT COUNT(*) AS n FROM contract WHERE status='draft'")["n"],
                "overdue_lead_task": row(
                    conn,
                    "SELECT COUNT(*) AS n FROM lead_task "
                    "WHERE status='pending' AND due_date<?",
                    (dt.date.today().isoformat(),),
                )["n"],
                "unmatched_flow": row(
                    conn,
                    "SELECT COUNT(*) AS n FROM bank_flow bf WHERE bf.status='confirmed' "
                    "AND bf.id NOT IN (SELECT bank_flow_id FROM reconciliation_link WHERE status='active')",
                )["n"],
            }
            settings = {
                item["key"]: item["value"]
                for item in conn.execute(
                    "SELECT key,value FROM system_setting "
                    "WHERE key IN ('warning.coverage','warning.margin',"
                    "'warning.warranty_days')"
                )
            }
            coverage_row = row(
                conn,
                "SELECT COUNT(*) AS total,"
                "COALESCE(SUM(CASE WHEN r.coverage<? THEN 1 ELSE 0 END),0) AS low "
                "FROM period_labor_result r "
                "WHERE r.period=? AND r.calculation_version="
                "(SELECT MAX(calculation_version) FROM period_labor_result "
                "WHERE period=?)",
                (
                    float(settings.get("warning.coverage", "0.6")),
                    period,
                    period,
                ),
            )
            risks = self._contract_risks(conn, settings)
            todos["warranty_expired"] = risks["warranty_expired"][
                "count"
            ]
            todos["warranty_due"] = risks["warranty_expiring"]["count"]
        low_coverage = float(settings.get("warning.coverage", "0.6"))
        low_margin = float(settings.get("warning.margin", "0.15"))
        warnings = []
        if int(coverage_row["low"] or 0):
            warnings.append(
                "%d 名员工覆盖率低于 %.0f%%"
                % (coverage_row["low"], low_coverage * 100)
            )
        revenue_cents = int(analysis["revenue_cents"] or 0)
        profit_cents = int(analysis["profit_cents"] or 0)
        profit_margin = (
            float(profit_cents) / float(revenue_cents)
            if revenue_cents
            else None
        )
        if profit_margin is not None and profit_margin < low_margin:
            warnings.append(
                "本期毛利率 %.1f%%，低于预警线 %.0f%%"
                % (profit_margin * 100, low_margin * 100)
            )
        analysis.update(
            {
                "receipts_cents": receipts,
                "invoice_total_cents": invoice_open,
                "allocated_cents": allocated,
                "invoice_unallocated_cents": invoice_open - allocated,
                "todos": todos,
                "profit_margin": profit_margin,
                "low_coverage_count": int(coverage_row["low"] or 0),
                "warnings": warnings,
                "risks": risks,
            }
        )
        return analysis

    def dashboard_trends(self, period, months=6):
        self.require_permission("report.view")
        period = validate_period(period)
        end = dt.date(int(period[:4]), int(period[5:7]), 1)
        result = []
        for offset in range(int(months) - 1, -1, -1):
            year = end.year
            month = end.month - offset
            while month <= 0:
                month += 12
                year -= 1
            key = "%04d-%02d" % (year, month)
            item = self.period_analysis(key)
            with self.db.read() as conn:
                receipts = row(
                    conn,
                    "SELECT COALESCE(SUM(amount_cents),0) AS n "
                    "FROM payment_receipt WHERE status='confirmed' "
                    "AND substr(receipt_date,1,7)=?",
                    (key,),
                )["n"]
            item["receipts_cents"] = receipts
            result.append(item)
        return result

