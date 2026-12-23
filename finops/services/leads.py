from __future__ import annotations

import calendar
import datetime as dt

from ..db import row, rows
from ..money import (
    ValidationError,
    parse_date,
    percent_to_rate_bp,
    to_cents_allow_zero,
)
from .base import BaseService
from .contract import ContractService


STAGES = [
    ("new", "新建", 1000),
    ("contacted", "初步接触", 2000),
    ("qualified", "需求确认", 4000),
    ("proposal", "方案报价", 6000),
    ("negotiation", "商务谈判", 8000),
    ("closing", "预计签约", 9000),
    ("won", "赢单待转合同", 10000),
    ("converted", "已转合同", 10000),
    ("lost", "已输单", 0),
    ("invalid", "已失效/无效", 0),
    ("expired", "已过期", 0),
    ("paused", "已暂停", 5000),
]
STAGE_NAME = {code: name for code, name, probability in STAGES}
STAGE_PROBABILITY = {code: probability for code, name, probability in STAGES}
ACTIVE_STAGES = {
    "new",
    "contacted",
    "qualified",
    "proposal",
    "negotiation",
    "closing",
    "won",
}
LOST_REASONS = [
    "价格",
    "产品不满足",
    "客户预算不足",
    "项目延期",
    "客户暂停",
    "竞争对手中标",
    "代理关系变化",
    "无实际需求",
    "其他",
]


class LeadService(BaseService):
    def _can_manage_all(self):
        return self.can("lead.manage")

    def _can_only_own(self):
        return (
            (self.can("lead.edit") or self.can("lead.followup"))
            and not self._can_manage_all()
        )

    def _access(self, conn, lead_id, write=False):
        lead = row(conn, "SELECT * FROM sales_lead WHERE id=?", (int(lead_id),))
        if not lead:
            raise ValidationError("线索不存在")
        if (
            self._can_only_own()
            and lead["owner_user_id"] != self.user_id
        ):
            raise ValidationError("当前账号只能处理本人负责的线索")
        return lead

    @staticmethod
    def _followup_state(lead, today=None):
        if lead["stage"] in ("converted", "lost", "invalid", "expired"):
            return "已结束"
        today = today or dt.date.today()
        if not lead.get("next_followup_date"):
            return "无计划"
        due = dt.date.fromisoformat(lead["next_followup_date"])
        if due < today:
            return "已逾期"
        if due == today:
            return "今日跟进"
        if (due - today).days <= 7:
            return "即将到期"
        return "待跟进"

    def list_leads(
        self,
        search="",
        stage="",
        priority="",
        followup_state="",
    ):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        sql = """
        SELECT l.*,
          COALESCE(c.name,l.customer_name_draft,'未建档客户') AS customer_display,
          COALESCE((
            SELECT lc.name FROM lead_contact lc
            WHERE lc.lead_id=l.id
            ORDER BY lc.is_primary DESC,lc.id
            LIMIT 1
          ),'') AS contact_name,
          COALESCE(p.name,'') AS partner_name,
          COALESCE(pl.name,'') AS business_line_name,
          COALESCE(u.display_name,'—') AS owner_name,
          (SELECT GROUP_CONCAT(contract_no,' / ')
           FROM contract WHERE lead_id=l.id) AS contract_nos
        FROM sales_lead l
        LEFT JOIN customer c ON c.id=l.customer_id
        LEFT JOIN partner p ON p.id=l.partner_id
        LEFT JOIN product_line pl ON pl.id=l.business_line_id
        LEFT JOIN app_user u ON u.id=l.owner_user_id
        """
        clauses, params = [], []
        if self._can_only_own():
            clauses.append("l.owner_user_id=?")
            params.append(self.user_id)
        if search:
            q = "%" + str(search).strip() + "%"
            clauses.append(
                "(l.lead_no LIKE ? OR l.title LIKE ? "
                "OR COALESCE(c.name,l.customer_name_draft,'') LIKE ? "
                "OR EXISTS(SELECT 1 FROM lead_contact lc WHERE lc.lead_id=l.id "
                "AND (lc.name LIKE ? OR COALESCE(lc.phone,'') LIKE ?)))"
            )
            params += [q, q, q, q, q]
        if stage:
            clauses.append("l.stage=?")
            params.append(stage)
        if priority:
            clauses.append("l.priority=?")
            params.append(priority)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY l.updated_at DESC,l.id DESC"
        result = self.list_rows(sql, tuple(params))
        for lead in result:
            lead["stage_name"] = STAGE_NAME.get(lead["stage"], lead["stage"])
            lead["followup_state"] = self._followup_state(lead)
        if followup_state:
            result = [
                item
                for item in result
                if item["followup_state"] == followup_state
            ]
        return result

    def get_lead(self, lead_id):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        with self.db.read() as conn:
            lead = self._access(conn, lead_id)
            accepted_quote = row(
                conn,
                "SELECT * FROM lead_quote WHERE lead_id=? AND status='accepted' "
                "ORDER BY accepted_at DESC,id DESC LIMIT 1",
                (int(lead_id),),
            )
            data = row(
                conn,
                "SELECT l.*,COALESCE(c.name,l.customer_name_draft,'未建档客户') "
                "AS customer_display,COALESCE(p.name,'') AS partner_name,"
                "COALESCE(pl.name,'') AS business_line_name,"
                "COALESCE(u.display_name,'—') AS owner_name "
                "FROM sales_lead l LEFT JOIN customer c ON c.id=l.customer_id "
                "LEFT JOIN partner p ON p.id=l.partner_id "
                "LEFT JOIN product_line pl ON pl.id=l.business_line_id "
                "LEFT JOIN app_user u ON u.id=l.owner_user_id WHERE l.id=?",
                (int(lead_id),),
            )
            data["stage_name"] = STAGE_NAME.get(data["stage"], data["stage"])
            data["followup_state"] = self._followup_state(data)
            data["contracts"] = rows(
                conn,
                "SELECT id,contract_no,contract_name,status,total_amount_cents "
                "FROM contract WHERE lead_id=?",
                (int(lead_id),),
            )
            return data

    def _next_lead_no(self, conn, date_text):
        day = date_text.replace("-", "")
        prefix = "XS-%s-" % day
        last = row(
            conn,
            "SELECT lead_no FROM sales_lead WHERE lead_no LIKE ? "
            "ORDER BY lead_no DESC LIMIT 1",
            (prefix + "%",),
        )
        number = int(last["lead_no"].rsplit("-", 1)[1]) + 1 if last else 1
        return prefix + ("%03d" % number)

    def save_lead(self, data, lead_id=None):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError("线索名称不能为空")
        customer_id = (
            int(data["customer_id"]) if data.get("customer_id") else None
        )
        draft_name = str(data.get("customer_name_draft") or "").strip() or None
        if not customer_id and not draft_name:
            raise ValidationError("请选择客户或填写未建档客户名称")
        amount = to_cents_allow_zero(
            data.get("estimated_amount"), "预计合同金额"
        )
        if amount < 0:
            raise ValidationError("预计合同金额不能为负数")
        expected = parse_date(data.get("expected_sign_date"), "预计签约日期")
        next_date = parse_date(data.get("next_followup_date"), "下次跟进日期")
        priority = str(data.get("priority") or "中")
        if priority not in ("高", "中", "低"):
            raise ValidationError("优先级无效")
        owner_id = (
            int(data["owner_user_id"])
            if data.get("owner_user_id")
            else self.user_id
        )
        values = {
            "title": title,
            "customer_id": customer_id,
            "customer_name_draft": draft_name,
            "partner_id": int(data["partner_id"])
            if data.get("partner_id")
            else None,
            "business_line_id": int(data["business_line_id"])
            if data.get("business_line_id")
            else None,
            "source": str(data.get("source") or "").strip() or None,
            "owner_user_id": owner_id,
            "region": str(data.get("region") or "").strip() or None,
            "department": str(data.get("department") or "").strip() or None,
            "need_description": str(data.get("need_description") or "").strip()
            or None,
            "estimated_amount_cents": amount,
            "expected_sign_date": expected,
            "next_followup_date": next_date,
            "priority": priority,
            "remark": str(data.get("remark") or "").strip() or None,
        }
        with self.db.transaction() as conn:
            if lead_id:
                old = self._access(conn, lead_id)
                if not self._can_manage_all():
                    values["owner_user_id"] = old["owner_user_id"]
                sets = ",".join("%s=?" % key for key in values)
                conn.execute(
                    "UPDATE sales_lead SET %s,updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?" % sets,
                    tuple(values.values()) + (self.user_id, int(lead_id)),
                )
                eid, action = int(lead_id), "update"
            else:
                now = dt.date.today().isoformat()
                values["lead_no"] = self._next_lead_no(conn, now)
                fields = list(values)
                cur = conn.execute(
                    "INSERT INTO sales_lead(%s,stage,probability_bp,"
                    "created_by,updated_by) VALUES (%s,'new',1000,?,?)"
                    % (
                        ",".join(fields),
                        ",".join("?" for _ in fields),
                    ),
                    tuple(values.values()) + (self.user_id, self.user_id),
                )
                eid, action = cur.lastrowid, "create"
                conn.execute(
                    "INSERT INTO lead_stage_history(lead_id,to_stage,reason,changed_by) "
                    "VALUES (?, 'new', '创建线索', ?)",
                    (eid, self.user_id),
                )
            self.audit(conn, action, "sales_lead", eid, "保存线索 %s" % title)
        return int(eid)

    def change_stage(
        self,
        lead_id,
        new_stage,
        reason="",
        lost_reason_category="",
        lost_reason="",
    ):
        self.require_permission("lead.followup", "当前账号没有线索跟进权限")
        if new_stage not in STAGE_NAME or new_stage == "converted":
            raise ValidationError("目标阶段无效；已转合同只能通过转合同操作")
        with self.db.transaction() as conn:
            lead = self._access(conn, lead_id)
            if lead["stage"] == "converted":
                raise ValidationError("已转合同线索不能修改阶段")
            if new_stage == "lost":
                if lost_reason_category not in LOST_REASONS or not lost_reason.strip():
                    raise ValidationError("输单必须填写输单原因分类和原因")
            if new_stage in ("invalid", "expired") and not reason.strip():
                raise ValidationError("失效或过期必须填写原因")
            if new_stage == "invalid":
                lost_reason_category = "线索失效/无效"
            elif new_stage == "expired":
                lost_reason_category = "线索过期"
            probability = STAGE_PROBABILITY[new_stage]
            won_at = (
                "datetime('now','localtime')"
                if new_stage == "won"
                else None
            )
            conn.execute(
                "UPDATE sales_lead SET stage=?,probability_bp=?,"
                "lost_reason_category=?,lost_reason=?,"
                "won_at=CASE WHEN ?='won' THEN datetime('now','localtime') "
                "WHEN ? IN ('new','contacted','qualified','proposal','negotiation','closing') "
                "THEN NULL ELSE won_at END,updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE id=?",
                (
                    new_stage,
                    probability,
                    lost_reason_category
                    if new_stage in ("lost", "invalid", "expired")
                    else None,
                    (
                        lost_reason.strip()
                        if new_stage == "lost"
                        else reason.strip()
                    )
                    if new_stage in ("lost", "invalid", "expired")
                    else None,
                    new_stage,
                    new_stage,
                    self.user_id,
                    int(lead_id),
                ),
            )
            conn.execute(
                "INSERT INTO lead_stage_history(lead_id,from_stage,to_stage,"
                "reason,changed_by) VALUES (?,?,?,?,?)",
                (int(lead_id), lead["stage"], new_stage, reason or None, self.user_id),
            )
            self.audit(
                conn,
                "stage",
                "sales_lead",
                int(lead_id),
                "线索阶段：%s → %s" % (lead["stage"], new_stage),
            )

    # 联系人
    def list_contacts(self, lead_id):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        with self.db.read() as conn:
            self._access(conn, lead_id)
            return rows(
                conn,
                "SELECT * FROM lead_contact WHERE lead_id=? "
                "ORDER BY is_primary DESC,id",
                (int(lead_id),),
            )

    def save_contact(self, lead_id, data, contact_id=None):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("联系人姓名不能为空")
        is_primary = 1 if data.get("is_primary") else 0
        values = (
            name,
            str(data.get("position") or "").strip() or None,
            str(data.get("phone") or "").strip() or None,
            str(data.get("wechat") or "").strip() or None,
            str(data.get("email") or "").strip() or None,
            str(data.get("decision_role") or "").strip() or None,
            is_primary,
            str(data.get("remark") or "").strip() or None,
        )
        with self.db.transaction() as conn:
            self._access(conn, lead_id)
            if is_primary:
                conn.execute(
                    "UPDATE lead_contact SET is_primary=0 WHERE lead_id=?",
                    (int(lead_id),),
                )
            if contact_id:
                conn.execute(
                    "UPDATE lead_contact SET name=?,position=?,phone=?,wechat=?,"
                    "email=?,decision_role=?,is_primary=?,remark=? "
                    "WHERE id=? AND lead_id=?",
                    values + (int(contact_id), int(lead_id)),
                )
                cid = int(contact_id)
            else:
                cur = conn.execute(
                    "INSERT INTO lead_contact(lead_id,name,position,phone,wechat,"
                    "email,decision_role,is_primary,remark,created_by) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (int(lead_id),) + values + (self.user_id,),
                )
                cid = cur.lastrowid
            self.audit(conn, "save", "lead_contact", cid, "保存联系人 %s" % name)
        return int(cid)

    def delete_contact(self, contact_id):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        with self.db.transaction() as conn:
            contact = row(
                conn, "SELECT * FROM lead_contact WHERE id=?", (int(contact_id),)
            )
            if not contact:
                raise ValidationError("联系人不存在")
            self._access(conn, contact["lead_id"])
            conn.execute("DELETE FROM lead_contact WHERE id=?", (int(contact_id),))
            self.audit(conn, "delete", "lead_contact", int(contact_id), "删除线索联系人")

    # 跟进
    def list_followups(self, lead_id):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        with self.db.read() as conn:
            self._access(conn, lead_id)
            return rows(
                conn,
                "SELECT f.*,COALESCE(u.display_name,'—') AS owner_name "
                "FROM lead_followup f LEFT JOIN app_user u ON u.id=f.owner_user_id "
                "WHERE f.lead_id=? ORDER BY f.occurred_at DESC,f.id DESC",
                (int(lead_id),),
            )

    def add_followup(self, lead_id, data):
        self.require_permission("lead.followup", "当前账号没有线索跟进权限")
        occurred = str(data.get("occurred_at") or "").strip()
        if not occurred:
            occurred = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        try:
            dt.datetime.strptime(occurred[:16], "%Y-%m-%d %H:%M")
        except ValueError:
            raise ValidationError("跟进时间格式应为 YYYY-MM-DD HH:MM")
        method = str(data.get("method") or "").strip()
        content = str(data.get("content") or "").strip()
        if not method or not content:
            raise ValidationError("跟进方式和沟通内容不能为空")
        next_date = parse_date(data.get("next_followup_date"), "下次跟进日期")
        next_action = str(data.get("next_action") or "").strip() or None
        with self.db.transaction() as conn:
            lead = self._access(conn, lead_id)
            cur = conn.execute(
                "INSERT INTO lead_followup(lead_id,occurred_at,method,content,"
                "result,next_action,next_followup_date,owner_user_id,created_by) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    int(lead_id),
                    occurred,
                    method,
                    content,
                    str(data.get("result") or "").strip() or None,
                    next_action,
                    next_date,
                    lead["owner_user_id"],
                    self.user_id,
                ),
            )
            followup_id = cur.lastrowid
            if next_date:
                conn.execute(
                    "UPDATE sales_lead SET next_followup_date=?,updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?",
                    (next_date, self.user_id, int(lead_id)),
                )
                conn.execute(
                    "INSERT INTO lead_task(lead_id,title,due_date,owner_user_id,"
                    "priority,source_followup_id,created_by) VALUES (?,?,?,?,?,?,?)",
                    (
                        int(lead_id),
                        next_action or "跟进 %s" % lead["title"],
                        next_date,
                        lead["owner_user_id"],
                        lead["priority"],
                        followup_id,
                        self.user_id,
                    ),
                )
            self.audit(conn, "create", "lead_followup", followup_id, "新增跟进记录")
        return int(followup_id)

    # 待办
    @staticmethod
    def _task_state(task, today=None):
        if task["status"] == "completed":
            return "已完成"
        if task["status"] == "cancelled":
            return "已取消"
        today = today or dt.date.today()
        due = dt.date.fromisoformat(task["due_date"])
        if due < today:
            return "已逾期"
        if due == today:
            return "今日跟进"
        if (due - today).days <= 7:
            return "即将到期"
        return "待跟进"

    def list_tasks(self, scope="all", lead_id=None):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        sql = """
        SELECT t.*,l.title AS lead_title,l.lead_no,l.stage,
          COALESCE(u.display_name,'—') AS owner_name
        FROM lead_task t JOIN sales_lead l ON l.id=t.lead_id
        LEFT JOIN app_user u ON u.id=t.owner_user_id
        """
        clauses, params = [], []
        if lead_id:
            clauses.append("t.lead_id=?")
            params.append(int(lead_id))
        if self._can_only_own():
            clauses.append("t.owner_user_id=?")
            params.append(self.user_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY CASE t.status WHEN 'pending' THEN 0 ELSE 1 END,t.due_date"
        result = self.list_rows(sql, tuple(params))
        for task in result:
            task["due_state"] = self._task_state(task)
            task["status_name"] = {
                "pending": "待跟进",
                "completed": "已完成",
                "cancelled": "已取消",
            }.get(task["status"], task["status"])
        if scope == "pending":
            result = [t for t in result if t["status"] == "pending"]
        elif scope in ("已逾期", "今日跟进", "即将到期"):
            result = [
                t
                for t in result
                if t["status"] == "pending" and t["due_state"] == scope
            ]
        elif scope == "completed":
            result = [t for t in result if t["status"] == "completed"]
        return result

    def save_task(self, lead_id, data, task_id=None):
        self.require_permission("lead.followup", "当前账号没有线索跟进权限")
        title = str(data.get("title") or "").strip()
        due_date = parse_date(data.get("due_date"), "计划日期", required=True)
        if not title:
            raise ValidationError("待办标题不能为空")
        priority = str(data.get("priority") or "中")
        if priority not in ("高", "中", "低"):
            raise ValidationError("优先级无效")
        with self.db.transaction() as conn:
            lead = self._access(conn, lead_id)
            owner = int(data.get("owner_user_id") or lead["owner_user_id"])
            if task_id:
                old = row(conn, "SELECT * FROM lead_task WHERE id=?", (int(task_id),))
                if not old or old["lead_id"] != int(lead_id):
                    raise ValidationError("待办不存在")
                conn.execute(
                    "UPDATE lead_task SET title=?,due_date=?,owner_user_id=?,"
                    "priority=?,remark=? WHERE id=? AND status='pending'",
                    (
                        title,
                        due_date,
                        owner,
                        priority,
                        str(data.get("remark") or "").strip() or None,
                        int(task_id),
                    ),
                )
                tid = int(task_id)
            else:
                cur = conn.execute(
                    "INSERT INTO lead_task(lead_id,title,due_date,owner_user_id,"
                    "priority,remark,created_by) VALUES (?,?,?,?,?,?,?)",
                    (
                        int(lead_id),
                        title,
                        due_date,
                        owner,
                        priority,
                        str(data.get("remark") or "").strip() or None,
                        self.user_id,
                    ),
                )
                tid = cur.lastrowid
                conn.execute(
                    "UPDATE sales_lead SET next_followup_date=?,updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?",
                    (due_date, self.user_id, int(lead_id)),
                )
            self.audit(conn, "save", "lead_task", tid, "保存跟进待办 %s" % title)
        return int(tid)

    def set_task_status(self, task_id, status):
        self.require_permission("lead.followup", "当前账号没有线索跟进权限")
        if status not in ("completed", "cancelled", "pending"):
            raise ValidationError("待办状态无效")
        with self.db.transaction() as conn:
            task = row(conn, "SELECT * FROM lead_task WHERE id=?", (int(task_id),))
            if not task:
                raise ValidationError("待办不存在")
            self._access(conn, task["lead_id"])
            conn.execute(
                "UPDATE lead_task SET status=?,completed_at=CASE "
                "WHEN ?='completed' THEN datetime('now','localtime') ELSE NULL END "
                "WHERE id=?",
                (status, status, int(task_id)),
            )
            self.audit(conn, status, "lead_task", int(task_id), "更新待办状态")

    # 用户需求版本
    def list_requirements(self, lead_id):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        with self.db.read() as conn:
            self._access(conn, lead_id)
            result = rows(
                conn,
                "SELECT r.*,COALESCE(u.display_name,'—') AS confirmed_by_name "
                "FROM lead_requirement r LEFT JOIN app_user u "
                "ON u.id=r.confirmed_by WHERE r.lead_id=? "
                "ORDER BY r.version_no DESC",
                (int(lead_id),),
            )
        for item in result:
            item["status_name"] = {
                "draft": "草稿",
                "confirmed": "已确认",
                "changed": "已变更",
                "void": "已作废",
            }.get(item["status"], item["status"])
        return result

    def save_requirement(self, lead_id, data, requirement_id=None):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError("需求标题不能为空")
        record_date = parse_date(
            data.get("record_date"), "记录日期", required=True
        )
        budget = to_cents_allow_zero(data.get("budget"), "预算金额")
        if budget < 0:
            raise ValidationError("预算金额不能为负数")
        target_date = parse_date(data.get("target_date"), "期望上线日期")
        status = str(data.get("status") or "draft")
        if status not in ("draft", "confirmed", "changed", "void"):
            raise ValidationError("需求状态无效")
        values = {
            "title": title,
            "record_date": record_date,
            "source_contact": str(data.get("source_contact") or "").strip()
            or None,
            "summary": str(data.get("summary") or "").strip() or None,
            "scope": str(data.get("scope") or "").strip() or None,
            "constraints": str(data.get("constraints") or "").strip() or None,
            "budget_cents": budget,
            "target_date": target_date,
            "status": status,
            "remark": str(data.get("remark") or "").strip() or None,
        }
        with self.db.transaction() as conn:
            self._access(conn, lead_id)
            if requirement_id:
                old = row(
                    conn,
                    "SELECT * FROM lead_requirement WHERE id=? AND lead_id=?",
                    (int(requirement_id), int(lead_id)),
                )
                if not old:
                    raise ValidationError("需求版本不存在")
                if old["status"] in ("confirmed", "changed", "void"):
                    raise ValidationError("已确认或归档的需求不能直接修改，请新建版本")
                sets = ",".join("%s=?" % key for key in values)
                conn.execute(
                    "UPDATE lead_requirement SET %s WHERE id=?" % sets,
                    tuple(values.values()) + (int(requirement_id),),
                )
                rid, action = int(requirement_id), "update"
            else:
                max_r = row(
                    conn,
                    "SELECT COALESCE(MAX(version_no),0) AS v "
                    "FROM lead_requirement WHERE lead_id=?",
                    (int(lead_id),),
                )
                version = int(max_r["v"]) + 1
                fields = ["lead_id", "version_no"] + list(values)
                cur = conn.execute(
                    "INSERT INTO lead_requirement(%s,created_by) VALUES (%s,?)"
                    % (
                        ",".join(fields),
                        ",".join("?" for _ in fields),
                    ),
                    (int(lead_id), version) + tuple(values.values()) + (self.user_id,),
                )
                rid, action = cur.lastrowid, "create"
            self.audit(conn, action, "lead_requirement", rid, "保存需求版本 %s" % title)
        return int(rid)

    def set_requirement_status(self, requirement_id, status):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        if status not in ("confirmed", "changed", "void"):
            raise ValidationError("目标需求状态无效")
        with self.db.transaction() as conn:
            old = row(
                conn,
                "SELECT * FROM lead_requirement WHERE id=?",
                (int(requirement_id),),
            )
            if not old:
                raise ValidationError("需求版本不存在")
            self._access(conn, old["lead_id"])
            conn.execute(
                "UPDATE lead_requirement SET status=?,confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (status, self.user_id, int(requirement_id)),
            )
            self.audit(conn, "status", "lead_requirement", int(requirement_id), "需求状态：%s" % status)

    # 方案报价版本
    def list_quotes(self, lead_id):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        with self.db.read() as conn:
            self._access(conn, lead_id)
            result = rows(
                conn,
                "SELECT q.*,COALESCE(u.display_name,'—') AS creator_name "
                "FROM lead_quote q LEFT JOIN app_user u ON u.id=q.created_by "
                "WHERE q.lead_id=? ORDER BY q.version_no DESC",
                (int(lead_id),),
            )
        for item in result:
            item["status_name"] = {
                "draft": "草稿",
                "submitted": "已提交",
                "accepted": "客户接受",
                "rejected": "客户拒绝",
                "expired": "已过期",
            }.get(item["status"], item["status"])
        return result

    def save_quote(self, lead_id, data, quote_id=None):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError("报价标题不能为空")
        quote_date = parse_date(data.get("quote_date"), "报价日期", required=True)
        valid_until = parse_date(data.get("valid_until"), "有效期")
        if valid_until and valid_until < quote_date:
            raise ValidationError("报价有效期不能早于报价日期")
        amount = to_cents_allow_zero(data.get("total_amount"), "报价金额")
        if amount <= 0:
            raise ValidationError("报价金额必须大于 0")
        rate_bp = percent_to_rate_bp(data.get("tax_rate"), "税率")
        values = {
            "title": title,
            "quote_date": quote_date,
            "valid_until": valid_until,
            "tax_included": 1 if data.get("tax_included") else 0,
            "tax_rate_bp": rate_bp,
            "total_amount_cents": amount,
            "discount_note": str(data.get("discount_note") or "").strip() or None,
            "implementation_period": str(data.get("implementation_period") or "").strip()
            or None,
            "payment_terms": str(data.get("payment_terms") or "").strip() or None,
            "summary": str(data.get("summary") or "").strip() or None,
            "remark": str(data.get("remark") or "").strip() or None,
        }
        with self.db.transaction() as conn:
            lead = self._access(conn, lead_id)
            if quote_id:
                old = row(
                    conn,
                    "SELECT * FROM lead_quote WHERE id=? AND lead_id=?",
                    (int(quote_id), int(lead_id)),
                )
                if not old:
                    raise ValidationError("报价版本不存在")
                if old["status"] != "draft":
                    raise ValidationError("已提交报价不能修改，请新建版本")
                sets = ",".join("%s=?" % key for key in values)
                conn.execute(
                    "UPDATE lead_quote SET %s,updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?" % sets,
                    tuple(values.values()) + (self.user_id, int(quote_id)),
                )
                qid, action = int(quote_id), "update"
            else:
                max_r = row(
                    conn,
                    "SELECT COALESCE(MAX(version_no),0) AS v "
                    "FROM lead_quote WHERE lead_id=?",
                    (int(lead_id),),
                )
                version = int(max_r["v"]) + 1
                quote_no = "%s-BJ%02d" % (lead["lead_no"], version)
                fields = ["lead_id", "version_no", "quote_no"] + list(values)
                cur = conn.execute(
                    "INSERT INTO lead_quote(%s,created_by,updated_by) VALUES (%s,?,?)"
                    % (
                        ",".join(fields),
                        ",".join("?" for _ in fields),
                    ),
                    (
                        int(lead_id),
                        version,
                        quote_no,
                    )
                    + tuple(values.values())
                    + (self.user_id, self.user_id),
                )
                qid, action = cur.lastrowid, "create"
            self.audit(conn, action, "lead_quote", qid, "保存报价版本 %s" % title)
        return int(qid)

    def set_quote_status(self, quote_id, status, reason=""):
        self.require_permission("lead.edit", "当前账号没有线索维护权限")
        if status not in ("submitted", "accepted", "rejected", "expired"):
            raise ValidationError("报价状态无效")
        with self.db.transaction() as conn:
            quote = row(conn, "SELECT * FROM lead_quote WHERE id=?", (int(quote_id),))
            if not quote:
                raise ValidationError("报价版本不存在")
            lead = self._access(conn, quote["lead_id"])
            if status == "submitted":
                if quote["status"] != "draft":
                    raise ValidationError("只有草稿报价可以提交")
                conn.execute(
                    "UPDATE lead_quote SET is_current=0 WHERE lead_id=?",
                    (quote["lead_id"],),
                )
                conn.execute(
                    "UPDATE lead_quote SET status='submitted',is_current=1,"
                    "submitted_at=datetime('now','localtime'),updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?",
                    (self.user_id, int(quote_id)),
                )
                if lead["stage"] in ("new", "contacted", "qualified"):
                    conn.execute(
                        "INSERT INTO lead_stage_history(lead_id,from_stage,to_stage,"
                        "reason,changed_by) VALUES (?,?,'proposal',?,?)",
                        (
                            lead["id"],
                            lead["stage"],
                            "提交报价版本",
                            self.user_id,
                        ),
                    )
                    conn.execute(
                        "UPDATE sales_lead SET stage='proposal',probability_bp=6000,"
                        "estimated_amount_cents=?,updated_by=?,"
                        "updated_at=datetime('now','localtime') WHERE id=?",
                        (
                            quote["total_amount_cents"],
                            self.user_id,
                            lead["id"],
                        ),
                    )
            elif status == "accepted":
                if quote["status"] != "submitted":
                    raise ValidationError("只有已提交报价可以标记客户接受")
                conn.execute(
                    "UPDATE lead_quote SET status='accepted',is_current=1,"
                    "accepted_at=datetime('now','localtime'),updated_by=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?",
                    (self.user_id, int(quote_id)),
                )
                conn.execute(
                    "UPDATE sales_lead SET estimated_amount_cents=?,"
                    "updated_by=?,updated_at=datetime('now','localtime') WHERE id=?",
                    (quote["total_amount_cents"], self.user_id, lead["id"]),
                )
            elif status == "rejected":
                if quote["status"] not in ("submitted", "accepted"):
                    raise ValidationError("当前报价状态不能标记客户拒绝")
                conn.execute(
                    "UPDATE lead_quote SET status='rejected',is_current=0,"
                    "rejected_at=datetime('now','localtime'),rejection_reason=?,"
                    "updated_by=?,updated_at=datetime('now','localtime') WHERE id=?",
                    (reason or "未填写原因", self.user_id, int(quote_id)),
                )
            else:
                if quote["status"] not in ("submitted", "draft"):
                    raise ValidationError("当前报价状态不能标记过期")
                conn.execute(
                    "UPDATE lead_quote SET status='expired',is_current=0,"
                    "updated_by=?,updated_at=datetime('now','localtime') WHERE id=?",
                    (self.user_id, int(quote_id)),
                )
            self.audit(conn, status, "lead_quote", int(quote_id), "报价状态：%s" % status)

    def list_stage_history(self, lead_id):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        with self.db.read() as conn:
            self._access(conn, lead_id)
            result = rows(
                conn,
                "SELECT h.*,COALESCE(u.display_name,'—') AS user_name "
                "FROM lead_stage_history h LEFT JOIN app_user u ON u.id=h.changed_by "
                "WHERE h.lead_id=? ORDER BY h.id DESC",
                (int(lead_id),),
            )
        for item in result:
            item["from_name"] = STAGE_NAME.get(item["from_stage"], "—")
            item["to_name"] = STAGE_NAME.get(item["to_stage"], item["to_stage"])
        return result

    def convert_to_contract(self, lead_id, contract_no=None, total_amount=None):
        self.require_permission("lead.convert", "当前账号没有线索转合同权限")
        with self.db.read() as conn:
            lead = self._access(conn, lead_id)
            accepted_quote = row(
                conn,
                "SELECT * FROM lead_quote WHERE lead_id=? AND status='accepted' "
                "ORDER BY accepted_at DESC,id DESC LIMIT 1",
                (int(lead_id),),
            )
        if lead["stage"] != "won":
            raise ValidationError("线索必须先进入“赢单待转合同”阶段")
        if not lead["customer_id"]:
            raise ValidationError("转合同前必须关联正式客户档案")
        number = str(contract_no or "").strip()
        if not number:
            day = dt.date.today().strftime("%Y%m%d")
            number = "HT-%s-%s" % (day, lead["lead_no"].rsplit("-", 1)[-1])
        amount = (
            to_cents_allow_zero(total_amount, "合同总额")
            if total_amount not in (None, "")
            else int(
                (
                    accepted_quote["total_amount_cents"]
                    if accepted_quote
                    else lead["estimated_amount_cents"]
                )
                or 0
            )
        )
        if amount <= 0:
            raise ValidationError("合同总额必须大于 0")
        contract = ContractService(self.db, self.user)
        contract_id = contract.save_contract(
            {
                "contract_no": number,
                "contract_name": lead["title"],
                "sign_date": None,
                "customer_id": lead["customer_id"],
                "partner_id": lead["partner_id"],
                "contract_type": "销售",
                "contract_content": lead["need_description"] or lead["title"],
                "total_amount": "%.2f" % (amount / 100.0),
                "commission_type": "none",
                "commission_amount": "0",
                "owner_user_id": lead["owner_user_id"],
                "remark": "由线索 %s 转入%s"
                % (
                    lead["lead_no"],
                    "；来源报价 %s；付款条件：%s"
                    % (
                        accepted_quote["quote_no"],
                        accepted_quote["payment_terms"] or "—",
                    )
                    if accepted_quote
                    else "",
                ),
            }
        )
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE contract SET lead_id=? WHERE id=?",
                (int(lead_id), int(contract_id)),
            )
            if accepted_quote:
                conn.execute(
                    "INSERT OR IGNORE INTO attachment_link(attachment_id,"
                    "entity_type,entity_id,category) "
                    "SELECT attachment_id,'contract',?,'来源报价' "
                    "FROM attachment_link WHERE entity_type='lead_quote' "
                    "AND entity_id=?",
                    (int(contract_id), accepted_quote["id"]),
                )
            conn.execute(
                "UPDATE sales_lead SET stage='converted',probability_bp=10000,"
                "converted_at=datetime('now','localtime'),next_followup_date=NULL,"
                "updated_by=?,updated_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(lead_id)),
            )
            conn.execute(
                "INSERT INTO lead_stage_history(lead_id,from_stage,to_stage,"
                "reason,changed_by) VALUES (?,'won','converted',?,?)",
                (int(lead_id), "转为合同草稿 %s" % number, self.user_id),
            )
            self.audit(
                conn,
                "convert",
                "sales_lead",
                int(lead_id),
                "线索转合同草稿 %s" % number,
            )
        return int(contract_id)

    def analysis(self):
        self.require_permission("lead.view", "当前账号没有线索查看权限")
        leads = self.list_leads()
        tasks = self.list_tasks("pending")
        active = [
            lead for lead in leads if lead["stage"] in ACTIVE_STAGES
        ]
        converted = [lead for lead in leads if lead["stage"] == "converted"]
        lost = [lead for lead in leads if lead["stage"] == "lost"]
        opportunity_count = len(
            [
                lead
                for lead in leads
                if lead["stage"]
                in (
                    "qualified",
                    "proposal",
                    "negotiation",
                    "closing",
                    "won",
                    "converted",
                )
            ]
        )
        cycles = []
        for lead in converted:
            if lead.get("converted_at"):
                try:
                    start = dt.date.fromisoformat(lead["created_at"][:10])
                    end = dt.date.fromisoformat(lead["converted_at"][:10])
                    cycles.append((end - start).days)
                except Exception:
                    pass
        stages = []
        for code, name, probability in STAGES:
            items = [lead for lead in leads if lead["stage"] == code]
            amount = sum(int(item["estimated_amount_cents"] or 0) for item in items)
            weighted = sum(
                int(int(item["estimated_amount_cents"] or 0) * (item["probability_bp"] or 0) / 10000)
                for item in items
            )
            stages.append(
                {
                    "stage": name,
                    "count": len(items),
                    "estimated_amount_cents": amount,
                    "weighted_amount_cents": weighted,
                }
            )
        source_map = {}
        for lead in leads:
            source = lead.get("source") or "未填写"
            item = source_map.setdefault(
                source,
                {
                    "source": source,
                    "count": 0,
                    "converted": 0,
                    "estimated_amount_cents": 0,
                },
            )
            item["count"] += 1
            item["converted"] += 1 if lead["stage"] == "converted" else 0
            item["estimated_amount_cents"] += int(
                lead["estimated_amount_cents"] or 0
            )
        return {
            "total_leads": len(leads),
            "active_count": len(active),
            "pipeline_amount_cents": sum(
                int(item["estimated_amount_cents"] or 0) for item in active
            ),
            "weighted_forecast_cents": sum(
                int(int(item["estimated_amount_cents"] or 0) * (item["probability_bp"] or 0) / 10000)
                for item in active
            ),
            "overdue_tasks": sum(1 for task in tasks if task["due_state"] == "已逾期"),
            "converted_count": len(converted),
            "lost_count": len(lost),
            "conversion_rate": len(converted) / opportunity_count
            if opportunity_count
            else 0,
            "average_cycle_days": sum(cycles) / len(cycles) if cycles else 0,
            "stages": stages,
            "sources": list(source_map.values()),
        }

