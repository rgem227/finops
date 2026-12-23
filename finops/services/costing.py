from __future__ import annotations

import calendar
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP

from ..db import row, rows
from ..money import ValidationError, parse_date, validate_period
from .base import BaseService


def _period_bounds(period):
    y, m = map(int, period.split("-"))
    last = calendar.monthrange(y, m)[1]
    return dt.date(y, m, 1), dt.date(y, m, last)


def _is_workday(day, overrides):
    if day.isoformat() in overrides:
        return bool(overrides[day.isoformat()])
    return day.weekday() < 5


class CostingService(BaseService):
    """按项目交付期和项目挂接人员计算月度人员成本。"""

    def _workdays(self, start, end, overrides=None, conn=None):
        if not start or not end or end < start:
            return 0
        if overrides is None:
            overrides = {
                r["cal_date"]: r["is_workday"]
                for r in conn.execute("SELECT cal_date,is_workday FROM workday_calendar")
            }
        count, cur = 0, start
        while cur <= end:
            if _is_workday(cur, overrides):
                count += 1
            cur += dt.timedelta(days=1)
        return count

    def period_status(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        r = self.one_row("SELECT * FROM accounting_period WHERE period=?", (period,))
        return r or {"period": period, "status": "open", "calculation_version": None}

    def trial(self, period, as_of=None):
        self.require_permission("business.view")
        period = validate_period(period)
        pstart, pend = _period_bounds(period)
        as_of_s = parse_date(as_of, "截止日期") or dt.date.today().isoformat()
        as_of_d = dt.date.fromisoformat(as_of_s)
        if as_of_d < pstart:
            raise ValidationError("截止日期不能早于期间开始日")

        with self.db.read() as conn:
            calendar_overrides = {
                r["cal_date"]: r["is_workday"]
                for r in conn.execute("SELECT cal_date,is_workday FROM workday_calendar")
            }
            month_workdays = self._workdays(
                pstart, pend, overrides=calendar_overrides
            )
            costs = rows(
                conn,
                "SELECT m.*,e.name AS employee_name,e.employee_no,e.department,e.is_active "
                "FROM employee_month_cost m JOIN employee e ON e.id=m.employee_id "
                "WHERE m.period=? ORDER BY e.department,e.name",
                (period,),
            )
            active = rows(
                conn,
                "SELECT e.* FROM employee e WHERE e.is_active=1 "
                "AND (e.hire_date IS NULL OR e.hire_date<=?) "
                "AND (e.leave_date IS NULL OR e.leave_date>=?)",
                (pend.isoformat(), pstart.isoformat()),
            )
            existing_ids = {r["employee_id"] for r in costs}
            missing = [e for e in active if e["id"] not in existing_ids]
            assignments = rows(
                conn,
                "SELECT pp.contract_id,pp.employee_id,pp.role,c.contract_no,c.contract_name,"
                "pd.delivery_start_date,pd.delivery_end_date "
                "FROM project_personnel pp JOIN contract c ON c.id=pp.contract_id "
                "LEFT JOIN project_delivery pd ON pd.contract_id=pp.contract_id "
                "ORDER BY pp.employee_id,pp.contract_id",
            )
            by_emp = {}
            for a in assignments:
                by_emp.setdefault(a["employee_id"], []).append(a)
            cost_modes = {
                int(item["employee_id"]): item["mode"]
                for item in conn.execute(
                    "SELECT employee_id,mode FROM employee_cost_mode "
                    "WHERE period=?",
                    (period,),
                )
            }
            maintenance_rows = rows(
                conn,
                "SELECT mw.employee_id,mt.contract_id,c.contract_no,"
                "c.contract_name,SUM(mw.person_days) AS person_days "
                "FROM maintenance_task_workload mw "
                "JOIN maintenance_task mt ON mt.id=mw.task_id "
                "JOIN contract c ON c.id=mt.contract_id "
                "WHERE mt.status='completed' "
                "AND substr(mw.work_date,1,7)=? "
                "AND mw.work_date<=? "
                "GROUP BY mw.employee_id,mt.contract_id "
                "ORDER BY mw.employee_id,mt.contract_id",
                (period, min(pend, as_of_d).isoformat()),
            )
            maintenance_by_emp = {}
            for item in maintenance_rows:
                maintenance_by_emp.setdefault(
                    int(item["employee_id"]), []
                ).append(item)
            travel = rows(
                conn,
                "SELECT tt.contract_id,SUM(te.amount_cents) AS travel_cents "
                "FROM travel_trip tt JOIN travel_expense te ON te.trip_id=tt.id "
                "JOIN contract c ON c.id=tt.contract_id "
                "WHERE tt.status='confirmed' AND te.expense_date BETWEEN ? AND ? "
                "GROUP BY tt.contract_id",
                (pstart.isoformat(), pend.isoformat()),
            )
            unassigned_travel = rows(
                conn,
                "SELECT tt.id,tt.contract_id,tt.start_date,tt.end_date,"
                "COALESCE(SUM(te.amount_cents),0) AS amount_cents "
                "FROM travel_trip tt LEFT JOIN travel_expense te ON te.trip_id=tt.id "
                "WHERE tt.status='confirmed' AND tt.contract_id IS NULL "
                "AND COALESCE(te.expense_date,tt.start_date) BETWEEN ? AND ? "
                "GROUP BY tt.id",
                (pstart.isoformat(), pend.isoformat()),
            )

        issues = []
        for emp in missing:
            issues.append(
                {
                    "level": "error",
                    "code": "missing_cost",
                    "employee_id": emp["id"],
                    "message": "员工 %s 缺少 %s 月度人员成本" % (emp["name"], period),
                }
            )
        for r in unassigned_travel:
            issues.append(
                {
                    "level": "error",
                    "code": "unassigned_travel",
                    "trip_id": r["id"],
                    "message": "已确认出差单 #%s 未归属合同" % r["id"],
                }
            )

        labor_rows = []
        allocation_rows = []
        idle_cents = 0
        for cost in costs:
            monthly = int(cost["total_cost_cents"] or 0)
            components = sum(
                int(cost.get(k) or 0)
                for k in (
                    "gross_salary_cents",
                    "employer_social_insurance_cents",
                    "employer_housing_fund_cents",
                    "employer_other_cents",
                )
            )
            if components != monthly or monthly < 0:
                issues.append(
                    {
                        "level": "error",
                        "code": "cost_mismatch",
                        "employee_id": cost["employee_id"],
                        "message": "员工 %s 的月度成本合计与组成不一致" % cost["employee_name"],
                    }
                )
            if cost["status"] != "confirmed":
                issues.append(
                    {
                        "level": "error",
                        "code": "unconfirmed_cost",
                        "employee_id": cost["employee_id"],
                        "message": "员工 %s 的人员成本尚未确认" % cost["employee_name"],
                    }
                )

            employee_id = int(cost["employee_id"])
            ops_rows = maintenance_by_emp.get(employee_id, [])
            has_project = bool(by_emp.get(employee_id))
            mode = cost_modes.get(employee_id)
            if mode is None:
                if ops_rows and has_project:
                    issues.append(
                        {
                            "level": "error",
                            "code": "allocation_mode_conflict",
                            "employee_id": employee_id,
                            "message": "员工 %s 同时存在交付项目和运维任务，请选择本月按交付期或按运维人日分摊"
                            % cost["employee_name"],
                        }
                    )
                    mode = "delivery"
                elif ops_rows:
                    mode = "maintenance"
                else:
                    mode = "delivery"
            project_days = []
            if mode == "maintenance":
                for op in ops_rows:
                    days = Decimal(str(op["person_days"] or 0))
                    if days > 0:
                        project_days.append(
                            {
                                "contract_id": op["contract_id"],
                                "contract_no": op["contract_no"],
                                "contract_name": op["contract_name"],
                                "role": "运维任务人日",
                                "days": days,
                                "delivery_end_open": False,
                            }
                        )
                total_days = sum(
                    (x["days"] for x in project_days), Decimal(0)
                )
                if total_days > Decimal(month_workdays):
                    issues.append(
                        {
                            "level": "error",
                            "code": "maintenance_over_allocated",
                            "employee_id": employee_id,
                            "message": "员工 %s 运维人日 %.2f 超过当月工作日 %d"
                            % (
                                cost["employee_name"],
                                float(total_days),
                                month_workdays,
                            ),
                        }
                    )
            else:
                for a in by_emp.get(employee_id, []):
                    start_s = a["delivery_start_date"]
                    if not start_s:
                        issues.append(
                            {
                                "level": "error",
                                "code": "missing_delivery_start",
                                "contract_id": a["contract_id"],
                                "employee_id": employee_id,
                                "message": "项目 %s 未填写交付开始日，不能归集 %s"
                                % (a["contract_no"], cost["employee_name"]),
                            }
                        )
                        continue
                    dstart = dt.date.fromisoformat(start_s)
                    dend = (
                        dt.date.fromisoformat(a["delivery_end_date"])
                        if a["delivery_end_date"]
                        else pstart
                    )
                    effective_end = min(
                        dend if a["delivery_end_date"] else as_of_d,
                        pend,
                        as_of_d,
                    )
                    effective_start = max(dstart, pstart)
                    days = (
                        self._workdays(
                            effective_start,
                            effective_end,
                            overrides=calendar_overrides,
                        )
                        if effective_start <= effective_end
                        else 0
                    )
                    if days > 0:
                        project_days.append(
                            {
                                "contract_id": a["contract_id"],
                                "contract_no": a["contract_no"],
                                "contract_name": a["contract_name"],
                                "role": a["role"],
                                "days": Decimal(days),
                                "delivery_end_open": not bool(
                                    a["delivery_end_date"]
                                ),
                            }
                        )
                total_days = sum(
                    (x["days"] for x in project_days), Decimal(0)
                )
            coverage = (
                Decimal(1)
                if month_workdays == 0
                else min(
                    Decimal(1),
                    Decimal(total_days) / Decimal(month_workdays),
                )
            )
            if total_days == 0:
                issues.append(
                    {
                        "level": "info",
                        "code": "idle",
                        "employee_id": cost["employee_id"],
                        "message": (
                            "员工 %s 本月未登记有效运维任务人日，全部计为闲置"
                            if mode == "maintenance"
                            else "员工 %s 本月未分配项目，全部计为闲置"
                        )
                        % cost["employee_name"],
                    }
                )
            allocs = []
            if total_days:
                running = 0
                for idx, p in enumerate(project_days):
                    if idx == len(project_days) - 1 and coverage >= 1:
                        cents = monthly * coverage.quantize(Decimal("1")) - 0
                        # 用比例计算后由最后一行吸收尾差，保证合计守恒
                        expected_total = int(
                            (Decimal(monthly) * coverage).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        )
                        cents = expected_total - running
                    else:
                        raw = (
                            Decimal(monthly)
                            * Decimal(p["days"])
                            / Decimal(total_days)
                            * coverage
                        )
                        cents = int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                    running += cents
                    alloc = dict(p)
                    alloc.update(
                        {
                            "period": period,
                            "employee_id": cost["employee_id"],
                            "employee_name": cost["employee_name"],
                            "department": cost.get("department"),
                            "engaged_days": float(p["days"]),
                            "total_engaged_days": float(total_days),
                            "period_workdays": month_workdays,
                            "coverage": coverage,
                            "employee_month_cost_cents": monthly,
                            "allocated_cost_cents": cents,
                            "allocation_mode": mode,
                        }
                    )
                    allocs.append(alloc)
                allocated_total = sum(a["allocated_cost_cents"] for a in allocs)
                # 即使覆盖率不为 1，也用尾差保证分摊合计等于月成本 × 覆盖率。
                expected_total = int(
                    (Decimal(monthly) * coverage).quantize(
                        Decimal("1"), rounding=ROUND_HALF_UP
                    )
                )
                if allocs and allocated_total != expected_total:
                    allocs[-1]["allocated_cost_cents"] += expected_total - allocated_total
                allocated_total = sum(a["allocated_cost_cents"] for a in allocs)
            else:
                allocated_total = 0
            idle = monthly - allocated_total
            idle_cents += idle
            labor_rows.append(
                {
                    "period": period,
                    "employee_id": cost["employee_id"],
                    "employee_name": cost["employee_name"],
                    "employee_no": cost.get("employee_no"),
                    "department": cost.get("department"),
                    "monthly_cost_cents": monthly,
                    "total_project_days": float(total_days),
                    "workdays": month_workdays,
                    "coverage": coverage,
                    "allocated_cents": allocated_total,
                    "idle_cost_cents": idle,
                    "cost_status": cost["status"],
                    "allocation_mode": mode,
                }
            )
            allocation_rows.extend(allocs)

        contract_map = {}
        for a in allocation_rows:
            c = contract_map.setdefault(a["contract_id"], {"labor_cents": 0, "travel_cents": 0})
            c["labor_cents"] += a["allocated_cost_cents"]
        for t in travel:
            c = contract_map.setdefault(t["contract_id"], {"labor_cents": 0, "travel_cents": 0})
            c["travel_cents"] += int(t["travel_cents"] or 0)
        for cid in contract_map:
            contract_map[cid]["total_cost_cents"] = (
                contract_map[cid]["labor_cents"] + contract_map[cid]["travel_cents"]
            )

        errors = [i for i in issues if i["level"] == "error"]
        return {
            "period": period,
            "as_of": as_of_s,
            "month_workdays": month_workdays,
            "labor_rows": labor_rows,
            "allocations": allocation_rows,
            "contract_totals": contract_map,
            "idle_cents": idle_cents,
            "issues": issues,
            "can_confirm": not errors,
        }

    def confirm(self, period, as_of=None):
        self.require_finance()
        period = validate_period(period)
        version_label = self.one_row(
            "SELECT value FROM system_setting WHERE key='costing.version'"
        )
        version_label = version_label["value"] if version_label else "v1"
        status = self.period_status(period)
        if status["status"] == "closed":
            raise ValidationError("该期间已关账，如需调整请先由管理员重开")
        trial = self.trial(period, as_of)
        if not trial["can_confirm"]:
            raise ValidationError("成本试算仍有 %d 项错误，不能确认" % sum(1 for i in trial["issues"] if i["level"] == "error"))
        with self.db.transaction() as conn:
            max_r = row(
                conn,
                "SELECT COALESCE(MAX(calculation_version),0) AS v "
                "FROM period_labor_result WHERE period=?",
                (period,),
            )
            version = int(max_r["v"]) + 1
            for r in trial["labor_rows"]:
                conn.execute(
                    "INSERT INTO period_labor_result(period,employee_id,monthly_cost_cents,"
                    "total_project_days,workdays,coverage,idle_cost_cents,"
                    "calculation_version,allocation_mode,confirmed_by,confirmed_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))",
                    (
                        period,
                        r["employee_id"],
                        r["monthly_cost_cents"],
                        r["total_project_days"],
                        r["workdays"],
                        float(r["coverage"]),
                        r["idle_cost_cents"],
                        version,
                        r.get("allocation_mode") or "delivery",
                        self.user_id,
                    ),
                )
            for a in trial["allocations"]:
                conn.execute(
                    "INSERT INTO period_cost_allocation(period,contract_id,employee_id,"
                    "engaged_days,total_engaged_days,period_workdays,coverage,"
                    "employee_month_cost_cents,allocated_cost_cents,"
                    "calculation_version,allocation_mode,confirmed_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))",
                    (
                        period,
                        a["contract_id"],
                        a["employee_id"],
                        a["engaged_days"],
                        a["total_engaged_days"],
                        a["period_workdays"],
                        float(a["coverage"]),
                        a["employee_month_cost_cents"],
                        a["allocated_cost_cents"],
                        version,
                        a.get("allocation_mode") or "delivery",
                    ),
                )
            conn.execute(
                "INSERT INTO accounting_period(period,status,calculation_version) "
                "VALUES (?, 'trial', ?) ON CONFLICT(period) DO UPDATE SET "
                "status='trial',calculation_version=excluded.calculation_version",
                (period, version),
            )
            self.audit(
                conn,
                "confirm",
                "costing",
                None,
                "确认 %s 成本快照 v%d（口径 %s）：人员成本 %s，闲置 %s"
                % (
                    period,
                    version,
                    version_label,
                    sum(
                        r["monthly_cost_cents"]
                        for r in trial["labor_rows"]
                    ),
                    trial["idle_cents"],
                ),
            )
        return version

    def close_period(self, period):
        self.require_permission("period.close", "当前账号没有期间关账权限")
        period = validate_period(period)
        status = self.period_status(period)
        if status["status"] == "closed":
            raise ValidationError("该期间已经关账")
        version = status.get("calculation_version")
        if not version:
            raise ValidationError("请先确认成本结果，再关账")
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE accounting_period SET status='closed',closed_by=?,"
                "closed_at=datetime('now','localtime') WHERE period=?",
                (self.user_id, period),
            )
            self.audit(conn, "close", "accounting_period", None, "关账 %s v%s" % (period, version))

    def reopen_period(self, period, reason):
        self.require_admin()
        period = validate_period(period)
        if not str(reason or "").strip():
            raise ValidationError("重开期间必须填写原因")
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM accounting_period WHERE period=?", (period,))
            if not old or old["status"] != "closed":
                raise ValidationError("只有已关账期间可以重开")
            conn.execute(
                "UPDATE accounting_period SET status='trial',reopened_by=?,"
                "reopened_at=datetime('now','localtime'),remark=? WHERE period=?",
                (self.user_id, reason, period),
            )
            self.audit(conn, "reopen", "accounting_period", None, "重开 %s：%s" % (period, reason))

    def list_results(self, period, version=None):
        self.require_permission("business.view")
        period = validate_period(period)
        sql = (
            "SELECT r.*,e.name AS employee_name,e.department "
            "FROM period_labor_result r JOIN employee e ON e.id=r.employee_id "
            "WHERE r.period=?"
        )
        params = [period]
        if version:
            sql += " AND r.calculation_version=?"
            params.append(int(version))
        sql += " ORDER BY r.calculation_version DESC,e.department,e.name"
        return self.list_rows(sql, tuple(params))

    def list_allocations(self, period, version=None):
        self.require_permission("business.view")
        period = validate_period(period)
        sql = (
            "SELECT a.*,c.contract_no,c.contract_name,e.name AS employee_name "
            "FROM period_cost_allocation a JOIN contract c ON c.id=a.contract_id "
            "JOIN employee e ON e.id=a.employee_id WHERE a.period=?"
        )
        params = [period]
        if version:
            sql += " AND a.calculation_version=?"
            params.append(int(version))
        sql += " ORDER BY a.calculation_version DESC,c.contract_no,e.name"
        return self.list_rows(sql, tuple(params))

    def list_periods(self):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT p.*,COALESCE(u.display_name,'—') AS closed_by_name "
            "FROM accounting_period p LEFT JOIN app_user u ON u.id=p.closed_by "
            "ORDER BY p.period DESC"
        )

