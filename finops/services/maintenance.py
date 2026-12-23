from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation

from ..db import row
from ..money import ValidationError, parse_date, validate_period
from .base import BaseService


TASK_TYPES = (
    "日常巡检",
    "故障处理",
    "电话支持",
    "现场支持",
    "需求变更",
    "部署升级",
    "培训",
    "驻场服务",
    "其他",
)
TASK_STATUSES = ("待处理", "处理中", "待客户确认", "已完成", "已取消")
TASK_STATUS_NAMES = {
    "pending": "待处理",
    "working": "处理中",
    "accepting": "待客户确认",
    "completed": "已完成",
    "cancelled": "已取消",
}


class MaintenanceService(BaseService):
    @staticmethod
    def _next_task_no(conn):
        prefix = "YW-%s-" % dt.date.today().strftime("%Y%m%d")
        numbers = []
        for item in conn.execute(
            "SELECT task_no FROM maintenance_task WHERE task_no LIKE ?",
            (prefix + "%",),
        ):
            suffix = str(item["task_no"])[len(prefix):]
            if suffix.isdigit():
                numbers.append(int(suffix))
        return "%s%03d" % (prefix, (max(numbers) if numbers else 0) + 1)

    def _task(self, conn, task_id):
        item = row(
            conn,
            "SELECT mt.*,c.contract_no,c.contract_name,c.contract_type "
            "FROM maintenance_task mt JOIN contract c ON c.id=mt.contract_id "
            "WHERE mt.id=?",
            (int(task_id),),
        )
        if not item:
            raise ValidationError("运维任务不存在")
        if item.get("contract_type") != "运维":
            raise ValidationError("只有运维合同可以维护运维任务")
        return item

    def list_tasks(self, contract_id=None, status="", search=""):
        self.require_permission("business.view")
        sql = (
            "SELECT mt.*,c.contract_no,c.contract_name,"
            "COALESCE(e.name,'—') AS owner_employee_name,"
            "COALESCE((SELECT SUM(mw.person_days) "
            "FROM maintenance_task_workload mw "
            "WHERE mw.task_id=mt.id),0) AS actual_person_days "
            "FROM maintenance_task mt JOIN contract c ON c.id=mt.contract_id "
            "LEFT JOIN employee e ON e.id=mt.owner_employee_id "
            "WHERE c.contract_type='运维'"
        )
        params = []
        if contract_id:
            sql += " AND mt.contract_id=?"
            params.append(int(contract_id))
        if status:
            sql += " AND mt.status=?"
            params.append(status)
        if str(search or "").strip():
            q = "%" + str(search).strip() + "%"
            sql += (
                " AND (mt.task_no LIKE ? OR mt.title LIKE ? "
                "OR c.contract_no LIKE ? OR COALESCE(c.contract_name,'') LIKE ? "
                "OR COALESCE(mt.description,'') LIKE ?)"
            )
            params += [q, q, q, q, q]
        sql += " ORDER BY mt.id DESC"
        result = self.list_rows(sql, tuple(params))
        for item in result:
            item["status_name"] = TASK_STATUS_NAMES.get(
                item["status"], item["status"]
            )
            item["person_days_gap"] = (
                Decimal(str(item.get("actual_person_days") or 0))
                - Decimal(str(item.get("estimated_person_days") or 0))
            )
        return result

    def save_task(self, data, task_id=None):
        self.require_editor()
        contract_id = int(data.get("contract_id") or 0)
        contract = self.one_row(
            "SELECT * FROM contract WHERE id=?", (contract_id,)
        )
        if not contract:
            raise ValidationError("运维合同不存在")
        if contract.get("contract_type") != "运维":
            raise ValidationError("只有运维合同可以新增运维任务")
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError("任务名称不能为空")
        task_type = str(data.get("task_type") or "其他")
        if task_type not in TASK_TYPES:
            raise ValidationError("任务类型无效")
        status = str(data.get("status") or "pending")
        if status not in TASK_STATUS_NAMES:
            raise ValidationError("任务状态无效")
        owner_id = (
            int(data.get("owner_employee_id"))
            if data.get("owner_employee_id")
            else None
        )
        if owner_id and not self.one_row(
            "SELECT 1 AS x FROM employee WHERE id=?", (owner_id,)
        ):
            raise ValidationError("负责人不存在")
        planned_start = parse_date(
            data.get("planned_start_date"), "计划开始日"
        )
        planned_end = parse_date(
            data.get("planned_end_date"), "计划结束日"
        )
        if planned_start and planned_end and planned_end < planned_start:
            raise ValidationError("计划结束日不能早于计划开始日")
        completed = parse_date(data.get("completed_date"), "实际完成日")
        if status == "completed" and not completed:
            completed = planned_end
        if status == "completed" and not completed:
            raise ValidationError("已完成任务必须填写实际完成日")
        try:
            estimated = Decimal(
                str(data.get("estimated_person_days") or "0")
            )
        except InvalidOperation:
            raise ValidationError("预计人日格式无效")
        if estimated < 0:
            raise ValidationError("预计人日不能为负数")
        values = (
            contract_id,
            title,
            task_type,
            status,
            str(data.get("priority") or "中"),
            owner_id,
            planned_start,
            planned_end,
            completed,
            float(estimated),
            str(data.get("description") or "").strip() or None,
            str(data.get("result") or "").strip() or None,
            1 if data.get("customer_confirmed") else 0,
            str(data.get("remark") or "").strip() or None,
            self.user_id,
        )
        with self.db.transaction() as conn:
            if task_id:
                old = self._task(conn, task_id)
                task_no = old["task_no"]
                conn.execute(
                    "UPDATE maintenance_task SET contract_id=?,"
                    "title=?,task_type=?,status=?,priority=?,"
                    "owner_employee_id=?,planned_start_date=?,"
                    "planned_end_date=?,completed_date=?,"
                    "estimated_person_days=?,description=?,result=?,"
                    "customer_confirmed=?,remark=?,updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?",
                    (contract_id,) + values[1:] + (int(task_id),),
                )
                tid = int(task_id)
                action = "update"
            else:
                task_no = self._next_task_no(conn)
                cur = conn.execute(
                    "INSERT INTO maintenance_task(contract_id,task_no,title,"
                    "task_type,status,priority,owner_employee_id,"
                    "planned_start_date,planned_end_date,completed_date,"
                    "estimated_person_days,description,result,"
                    "customer_confirmed,remark,created_by,updated_by) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (contract_id, task_no) + values[1:14]
                    + (self.user_id, self.user_id),
                )
                tid = cur.lastrowid
                action = "create"
            self.audit(
                conn,
                action,
                "maintenance_task",
                tid,
                "保存运维任务 %s %s" % (task_no, title),
            )
        return int(tid)

    def delete_task(self, task_id):
        self.require_editor()
        with self.db.transaction() as conn:
            item = self._task(conn, task_id)
            if item["status"] not in ("pending", "cancelled"):
                raise ValidationError("只有待处理或已取消任务可以删除")
            if row(
                conn,
                "SELECT 1 AS x FROM maintenance_task_workload WHERE task_id=?",
                (int(task_id),),
            ):
                raise ValidationError("任务已登记人日，不能直接删除")
            conn.execute(
                "DELETE FROM maintenance_task WHERE id=?", (int(task_id),)
            )
            self.audit(
                conn,
                "delete",
                "maintenance_task",
                int(task_id),
                "删除运维任务 %s" % item["task_no"],
            )

    def list_workloads(self, task_id):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT mw.*,e.name AS employee_name,e.department,"
            "mt.task_no,mt.title,mt.contract_id,c.contract_no "
            "FROM maintenance_task_workload mw "
            "JOIN maintenance_task mt ON mt.id=mw.task_id "
            "JOIN employee e ON e.id=mw.employee_id "
            "JOIN contract c ON c.id=mt.contract_id "
            "WHERE mw.task_id=? ORDER BY mw.work_date,mw.id",
            (int(task_id),),
        )

    def _ensure_period_open_for_date(self, conn, work_date):
        period = work_date[:7]
        status = row(
            conn,
            "SELECT status FROM accounting_period WHERE period=?",
            (period,),
        )
        if status and status["status"] == "closed":
            raise ValidationError("工作日期所属期间已关账，不能修改人日")

    def save_workload(self, task_id, data, workload_id=None):
        self.require_editor()
        employee_id = int(data.get("employee_id") or 0)
        if not employee_id:
            raise ValidationError("请选择参与员工")
        work_date = parse_date(
            data.get("work_date"), "工作日期", required=True
        )
        try:
            person_days = Decimal(
                str(data.get("person_days") or "0")
            )
        except InvalidOperation:
            raise ValidationError("人日格式无效")
        if person_days <= 0 or person_days > 1:
            raise ValidationError("单条任务人日应大于0且不超过1人日")
        with self.db.transaction() as conn:
            task = self._task(conn, task_id)
            if task["status"] == "cancelled":
                raise ValidationError("已取消任务不能登记人日")
            self._ensure_period_open_for_date(conn, work_date)
            if not row(
                conn,
                "SELECT 1 AS x FROM employee WHERE id=?",
                (employee_id,),
            ):
                raise ValidationError("员工不存在")
            sql = (
                "SELECT COALESCE(SUM(person_days),0) AS n "
                "FROM maintenance_task_workload "
                "WHERE employee_id=? AND work_date=?"
            )
            params = [employee_id, work_date]
            if workload_id:
                sql += " AND id<>?"
                params.append(int(workload_id))
            used = Decimal(str(row(conn, sql, tuple(params))["n"] or 0))
            if used + person_days > Decimal("1"):
                raise ValidationError(
                    "同一员工同一天所有任务合计人日不能超过1"
                )
            vals = (
                int(task_id),
                employee_id,
                work_date,
                float(person_days),
                str(data.get("remark") or "").strip() or None,
                self.user_id,
            )
            if workload_id:
                old = row(
                    conn,
                    "SELECT * FROM maintenance_task_workload WHERE id=? "
                    "AND task_id=?",
                    (int(workload_id), int(task_id)),
                )
                if not old:
                    raise ValidationError("人日记录不存在")
                conn.execute(
                    "UPDATE maintenance_task_workload SET task_id=?,"
                    "employee_id=?,work_date=?,person_days=?,remark=?,"
                    "created_by=? WHERE id=?",
                    vals + (int(workload_id),),
                )
                wid = int(workload_id)
                action = "update"
            else:
                cur = conn.execute(
                    "INSERT INTO maintenance_task_workload(task_id,"
                    "employee_id,work_date,person_days,remark,created_by) "
                    "VALUES (?,?,?,?,?,?)",
                    vals,
                )
                wid = cur.lastrowid
                action = "create"
            self.audit(
                conn,
                action,
                "maintenance_workload",
                wid,
                "登记运维人日：%s %s 人日"
                % (work_date, person_days),
            )
        return int(wid)

    def delete_workload(self, workload_id):
        self.require_editor()
        with self.db.transaction() as conn:
            item = row(
                conn,
                "SELECT * FROM maintenance_task_workload WHERE id=?",
                (int(workload_id),),
            )
            if not item:
                raise ValidationError("人日记录不存在")
            self._ensure_period_open_for_date(conn, item["work_date"])
            conn.execute(
                "DELETE FROM maintenance_task_workload WHERE id=?",
                (int(workload_id),),
            )
            self.audit(
                conn,
                "delete",
                "maintenance_workload",
                int(workload_id),
                "删除运维人日 %s" % item["work_date"],
            )

    def employee_modes(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        return {
            int(item["employee_id"]): item["mode"]
            for item in self.list_rows(
                "SELECT employee_id,mode FROM employee_cost_mode "
                "WHERE period=?",
                (period,),
            )
        }

    def set_employee_mode(self, employee_id, period, mode):
        self.require_finance()
        period = validate_period(period)
        if mode not in ("delivery", "maintenance"):
            raise ValidationError("成本分摊方式无效")
        if not self.one_row(
            "SELECT 1 AS x FROM employee WHERE id=?", (int(employee_id),)
        ):
            raise ValidationError("员工不存在")
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO employee_cost_mode(employee_id,period,mode,"
                "updated_by,updated_at) VALUES (?,?,?,?,"
                "datetime('now','localtime')) "
                "ON CONFLICT(employee_id,period) DO UPDATE SET "
                "mode=excluded.mode,updated_by=excluded.updated_by,"
                "updated_at=excluded.updated_at",
                (int(employee_id), period, mode, self.user_id),
            )
            self.audit(
                conn,
                "update",
                "employee_cost_mode",
                int(employee_id),
                "%s 成本分摊方式：%s"
                % (
                    period,
                    "按交付期" if mode == "delivery" else "按运维任务人日",
                ),
            )

    def allocation_mode_overview(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        y, m = map(int, period.split("-"))
        if m == 12:
            next_month = "%04d-01-01" % (y + 1)
        else:
            next_month = "%04d-%02d-01" % (y, m + 1)
        month_start = period + "-01"
        result = self.list_rows(
            "SELECT e.id AS employee_id,e.employee_no,e.name AS employee_name,"
            "e.department,COALESCE(em.mode,'') AS explicit_mode,"
            "CASE WHEN EXISTS("
            " SELECT 1 FROM project_personnel pp "
            " JOIN project_delivery pd ON pd.contract_id=pp.contract_id "
            " WHERE pp.employee_id=e.id AND pd.delivery_start_date<? "
            " AND COALESCE(pd.delivery_end_date,?)>=?"
            ") THEN 1 ELSE 0 END AS has_project,"
            "COALESCE(("
            " SELECT SUM(mw.person_days) "
            " FROM maintenance_task_workload mw "
            " JOIN maintenance_task mt ON mt.id=mw.task_id "
            " WHERE mw.employee_id=e.id AND mt.status='completed' "
            " AND mw.work_date>=? AND mw.work_date<?"
            "),0) AS maintenance_days "
            "FROM employee_month_cost emc "
            "JOIN employee e ON e.id=emc.employee_id "
            "LEFT JOIN employee_cost_mode em "
            " ON em.employee_id=e.id AND em.period=? "
            "WHERE emc.period=? ORDER BY e.department,e.name",
            (
                next_month,
                month_start,
                month_start,
                month_start,
                next_month,
                period,
                period,
            ),
        )
        for item in result:
            has_project = bool(item["has_project"])
            has_maintenance = float(
                item.get("maintenance_days") or 0
            ) > 0
            mode = item.get("explicit_mode") or ""
            if not mode:
                if has_project and has_maintenance:
                    mode = "conflict"
                elif has_maintenance:
                    mode = "maintenance"
                else:
                    mode = "delivery"
            item["resolved_mode"] = mode
            item["mode_name"] = {
                "delivery": "按交付期",
                "maintenance": "按运维人日",
                "conflict": "待选择",
            }.get(mode, mode)
            item["project_state"] = "有" if has_project else "无"
        return result

    def cost_summary(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        result = self.list_rows(
            "SELECT c.id AS contract_id,c.contract_no,c.contract_name,"
            "cu.name AS customer_name,"
            "COALESCE((SELECT SUM(pa.allocated_cost_cents) "
            "FROM period_cost_allocation pa "
            "WHERE pa.period=? AND pa.contract_id=c.id "
            "AND pa.calculation_version=(SELECT MAX(calculation_version) "
            "FROM period_cost_allocation WHERE period=?) "
            "AND pa.allocation_mode='maintenance'),0) AS labor_cents,"
            "COALESCE((SELECT SUM(te.amount_cents) FROM travel_trip tt "
            "JOIN travel_expense te ON te.trip_id=tt.id "
            "WHERE tt.contract_id=c.id AND tt.status='confirmed' "
            "AND substr(te.expense_date,1,7)=?),0) AS travel_cents,"
            "COALESCE((SELECT SUM(ce.amount_cents) FROM cost_expense ce "
            "WHERE ce.contract_id=c.id AND ce.status='confirmed' "
            "AND substr(ce.expense_date,1,7)=?),0) AS direct_cents,"
            "COALESCE((SELECT SUM(mw.person_days) "
            "FROM maintenance_task_workload mw "
            "JOIN maintenance_task mt ON mt.id=mw.task_id "
            "WHERE mt.contract_id=c.id AND mt.status='completed' "
            "AND substr(mw.work_date,1,7)=?),0) AS person_days "
            "FROM contract c JOIN customer cu ON cu.id=c.customer_id "
            "WHERE c.contract_type='运维' ORDER BY c.id DESC",
            (period, period, period, period, period),
        )
        for item in result:
            item["total_cost_cents"] = (
                int(item["labor_cents"] or 0)
                + int(item["travel_cents"] or 0)
                + int(item["direct_cents"] or 0)
            )
        return result
