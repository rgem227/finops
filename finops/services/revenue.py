from __future__ import annotations

import calendar
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP

from ..db import row, rows
from ..money import (
    ValidationError,
    parse_date,
    percent_to_rate_bp,
    to_cents,
    to_cents_allow_zero,
    validate_period,
)
from .base import BaseService


class RevenueService(BaseService):
    # ------------------------------------------------------------------ 差旅
    def travel_items(self):
        self.require_any_permission(
            ("business.view", "business.edit")
        )
        return self.list_rows(
            "SELECT * FROM travel_expense_item WHERE is_active=1 ORDER BY sort_order,id"
        )

    def list_trips(self, period=None, contract_id=None, status=""):
        self.require_permission("business.view")
        sql = """
        SELECT tt.*,e.name AS employee_name,c.contract_no,c.contract_name,
          COALESCE((SELECT SUM(te.amount_cents) FROM travel_expense te
                    WHERE te.trip_id=tt.id),0) AS total_cents,
          (SELECT COUNT(*) FROM attachment_link al
           WHERE al.entity_type='travel' AND al.entity_id=tt.id) AS attachment_count
        FROM travel_trip tt JOIN employee e ON e.id=tt.employee_id
        LEFT JOIN contract c ON c.id=tt.contract_id
        """
        clauses, params = [], []
        if period:
            y, m = map(int, validate_period(period).split("-"))
            start = dt.date(y, m, 1).isoformat()
            end = dt.date(y, m, calendar.monthrange(y, m)[1]).isoformat()
            clauses.append("tt.start_date<=? AND tt.end_date>=?")
            params += [end, start]
        if contract_id:
            clauses.append("tt.contract_id=?")
            params.append(int(contract_id))
        if status:
            clauses.append("tt.status=?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY tt.start_date DESC,tt.id DESC"
        return self.list_rows(sql, tuple(params))

    def trip_expenses(self, trip_id):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT te.*,i.name AS item_name FROM travel_expense te "
            "JOIN travel_expense_item i ON i.id=te.item_id "
            "WHERE te.trip_id=? ORDER BY te.expense_date,te.id",
            (int(trip_id),),
        )

    def save_trip(self, data, expenses=None, trip_id=None):
        self.require_editor()
        employee_id = data.get("employee_id")
        if not employee_id:
            raise ValidationError("请选择出差员工")
        start = parse_date(data.get("start_date"), "出发日期", required=True)
        end = parse_date(data.get("end_date"), "返回日期", required=True)
        if end < start:
            raise ValidationError("返回日期不能早于出发日期")
        days = (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days + 1
        subsidy = to_cents_allow_zero(data.get("subsidy_per_day"), "每日补助标准")
        if subsidy < 0:
            raise ValidationError("每日补助标准不能为负数")
        contract_id = int(data.get("contract_id")) if data.get("contract_id") else None
        item_map = {r["id"]: r["name"] for r in self.travel_items()}
        subsidy_item = next((i for i, n in item_map.items() if n == "补助"), None)
        cleaned = []
        for idx, ex in enumerate(expenses or [], 1):
            item_id = ex.get("item_id")
            if not item_id or int(item_id) not in item_map:
                raise ValidationError("第 %d 行费用项目无效" % idx)
            item_id = int(item_id)
            if item_id == subsidy_item:
                continue
            ed = parse_date(ex.get("expense_date"), "第 %d 行发生日期" % idx, required=True)
            amt = to_cents(ex.get("amount"), "第 %d 行金额" % idx)
            if amt <= 0:
                raise ValidationError("第 %d 行费用金额必须大于 0" % idx)
            cleaned.append((item_id, ed, amt, str(ex.get("remark") or "").strip() or None))
        subsidy_cents = subsidy * days
        with self.db.transaction() as conn:
            if not row(conn, "SELECT 1 AS x FROM employee WHERE id=?", (int(employee_id),)):
                raise ValidationError("员工不存在")
            if contract_id and not row(conn, "SELECT 1 AS x FROM contract WHERE id=?", (contract_id,)):
                raise ValidationError("合同不存在")
            if trip_id:
                old = row(conn, "SELECT * FROM travel_trip WHERE id=?", (int(trip_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿出差单可以修改")
                conn.execute(
                    "UPDATE travel_trip SET employee_id=?,contract_id=?,start_date=?,"
                    "end_date=?,destination=?,days=?,subsidy_per_day_cents=?,remark=? WHERE id=?",
                    (
                        int(employee_id),
                        contract_id,
                        start,
                        end,
                        str(data.get("destination") or "").strip() or None,
                        days,
                        subsidy,
                        str(data.get("remark") or "").strip() or None,
                        int(trip_id),
                    ),
                )
                conn.execute("DELETE FROM travel_expense WHERE trip_id=?", (int(trip_id),))
                tid, action = int(trip_id), "update"
            else:
                cur = conn.execute(
                    "INSERT INTO travel_trip(employee_id,contract_id,start_date,end_date,"
                    "destination,days,subsidy_per_day_cents,remark,created_by) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        int(employee_id),
                        contract_id,
                        start,
                        end,
                        str(data.get("destination") or "").strip() or None,
                        days,
                        subsidy,
                        str(data.get("remark") or "").strip() or None,
                        self.user_id,
                    ),
                )
                tid, action = cur.lastrowid, "create"
            for item_id, ed, amt, remark in cleaned:
                conn.execute(
                    "INSERT INTO travel_expense(trip_id,item_id,expense_date,amount_cents,remark) "
                    "VALUES (?,?,?,?,?)",
                    (tid, item_id, ed, amt, remark),
                )
            if subsidy and subsidy_item:
                conn.execute(
                    "INSERT INTO travel_expense(trip_id,item_id,expense_date,amount_cents,remark) "
                    "VALUES (?,?,?,?,?)",
                    (tid, subsidy_item, start, subsidy_cents, "按天数×每日补助标准自动生成"),
                )
            self.audit(conn, action, "travel_trip", tid, "保存出差单，共 %d 天" % days)
        return tid

    def confirm_trip(self, trip_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM travel_trip WHERE id=?", (int(trip_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿出差单可以确认")
            if not old["contract_id"]:
                raise ValidationError("确认前必须选择归属合同")
            total = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM travel_expense WHERE trip_id=?",
                (int(trip_id),),
            )["n"]
            if total <= 0:
                raise ValidationError("出差费用合计必须大于 0")
            conn.execute(
                "UPDATE travel_trip SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(trip_id)),
            )
            self.audit(conn, "confirm", "travel_trip", int(trip_id), "确认出差单")

    def delete_trip_draft(self, trip_id):
        self.require_editor()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM travel_trip WHERE id=?", (int(trip_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿出差单可以删除")
            conn.execute("DELETE FROM travel_expense WHERE trip_id=?", (int(trip_id),))
            conn.execute("DELETE FROM travel_trip WHERE id=?", (int(trip_id),))
            self.audit(conn, "delete", "travel_trip", int(trip_id), "删除草稿出差单")

    # ------------------------------------------------------------------ 成本费用
    def list_cost_expenses(self, period=None):
        self.require_permission("business.view")
        sql = """
        SELECT ce.*,ec.name AS category_name,et.name AS type_name,
               c.contract_no,c.contract_name,
               (SELECT COUNT(*) FROM attachment_link al
                WHERE al.entity_type='cost_expense'
                  AND al.entity_id=ce.id) AS attachment_count
        FROM cost_expense ce JOIN expense_category ec ON ec.id=ce.category_id
        JOIN expense_type et ON et.id=ce.type_id LEFT JOIN contract c ON c.id=ce.contract_id
        """
        params = ()
        if period:
            period = validate_period(period)
            sql += " WHERE substr(ce.expense_date,1,7)=?"
            params = (period,)
        sql += " ORDER BY ce.expense_date DESC,ce.id DESC"
        return self.list_rows(sql, params)

    def save_cost_expense(self, data, expense_id=None):
        self.require_editor()
        date = parse_date(data.get("expense_date"), "费用日期", required=True)
        amt = to_cents(data.get("amount"), "金额")
        if amt <= 0:
            raise ValidationError("金额必须大于 0")
        detail = str(data.get("detail") or "").strip()
        if not detail:
            raise ValidationError("费用摘要不能为空")
        vals = (
            date,
            int(data.get("category_id") or 0),
            int(data.get("type_id") or 0),
            detail,
            amt,
            int(data["contract_id"]) if data.get("contract_id") else None,
            str(data.get("supplier") or "").strip() or None,
            str(data.get("department") or "").strip() or None,
            str(data.get("remark") or "").strip() or None,
        )
        with self.db.transaction() as conn:
            type_row = row(conn, "SELECT * FROM expense_type WHERE id=?", (vals[2],))
            if not type_row or type_row["category_id"] != vals[1]:
                raise ValidationError("费用类型不属于所选业务类别")
            if expense_id:
                old = row(conn, "SELECT * FROM cost_expense WHERE id=?", (int(expense_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿费用可修改")
                conn.execute(
                    "UPDATE cost_expense SET expense_date=?,category_id=?,type_id=?,"
                    "detail=?,amount_cents=?,contract_id=?,supplier=?,department=?,remark=? "
                    "WHERE id=?",
                    vals + (int(expense_id),),
                )
                eid, action = int(expense_id), "update"
            else:
                cur = conn.execute(
                    "INSERT INTO cost_expense(expense_date,category_id,type_id,detail,"
                    "amount_cents,contract_id,supplier,department,remark,created_by) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    vals + (self.user_id,),
                )
                eid, action = cur.lastrowid, "create"
            self.audit(conn, action, "cost_expense", eid, "保存成本费用 %s" % detail)
        return eid

    def confirm_cost_expense(self, expense_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM cost_expense WHERE id=?", (int(expense_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿费用可以确认")
            conn.execute(
                "UPDATE cost_expense SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(expense_id)),
            )
            self.audit(conn, "confirm", "cost_expense", int(expense_id), "确认成本费用")

    # ------------------------------------------------------------------ 发票
    def list_invoices(self, search="", status=""):
        self.require_permission("business.view")
        sql = """
        SELECT i.*,c.contract_no,c.contract_name,c.contract_type,
          COALESCE((SELECT SUM(ra.amount_cents) FROM receipt_allocation ra
                    WHERE ra.target_type='invoice' AND ra.target_id=i.id
                      AND ra.status='active'),0) AS allocated_cents,
          (SELECT COUNT(*) FROM attachment_link al
                    WHERE al.entity_type='invoice' AND al.entity_id=i.id) AS attachment_count
        FROM invoice i LEFT JOIN contract c ON c.id=i.contract_id
        """
        clauses, params = [], []
        if search:
            q = "%" + search + "%"
            clauses.append(
                "(COALESCE(i.invoice_code,'') LIKE ? OR i.counterparty LIKE ? "
                "OR COALESCE(i.issuer,'') LIKE ? OR COALESCE(c.contract_no,'') LIKE ? "
                "OR COALESCE(c.contract_name,'') LIKE ?)"
            )
            params += [q, q, q, q, q]
        if status:
            clauses.append("i.status=?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY i.invoice_date DESC,i.id DESC"
        result = self.list_rows(sql, tuple(params))
        for invoice in result:
            amount = int(invoice["amount_incl_tax_cents"] or 0)
            allocated = int(invoice["allocated_cents"] or 0)
            if invoice["status"] != "confirmed" or invoice["invoice_kind"] == "red":
                invoice["payment_status"] = "不适用"
            elif amount > 0 and allocated >= amount:
                invoice["payment_status"] = "已回款"
            elif allocated > 0:
                invoice["payment_status"] = "部分回款"
            else:
                invoice["payment_status"] = "未回款"
        return result

    def get_invoice(self, invoice_id):
        self.require_permission("business.view")
        return self.one_row("SELECT * FROM invoice WHERE id=?", (int(invoice_id),))

    def _invoice_amounts(self, data):
        incl = to_cents(data.get("amount_incl_tax"), "含税金额")
        if incl <= 0:
            raise ValidationError("含税金额必须大于 0")
        rate_bp = percent_to_rate_bp(data.get("tax_rate"), "税率")
        if rate_bp < 0 or rate_bp > 10000:
            raise ValidationError("税率应在 0%～100%")
        if data.get("tax_amount") not in (None, ""):
            tax = to_cents_allow_zero(data.get("tax_amount"), "税额")
        else:
            rate = Decimal(rate_bp) / Decimal(10000)
            tax_dec = (Decimal(incl) - Decimal(incl) / (Decimal(1) + rate)).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
            tax = int(tax_dec)
        if tax < 0 or tax > incl:
            raise ValidationError("税额应在 0 与含税金额之间")
        return incl, rate_bp, tax, incl - tax

    def save_invoice(self, data, invoice_id=None):
        self.require_editor()
        kind = str(data.get("invoice_kind") or "normal")
        if kind not in ("normal", "red"):
            raise ValidationError("票据性质无效")
        invoice_type = str(data.get("invoice_type") or "普票").strip()
        if invoice_type not in ("普票", "专票"):
            raise ValidationError("发票种类只能是普票或专票")
        contract_id = int(data["contract_id"]) if data.get("contract_id") else None
        original_id = int(data["original_invoice_id"]) if data.get("original_invoice_id") else None
        if kind == "normal" and not contract_id:
            raise ValidationError("正常发票必须关联合同")
        if kind == "red" and not original_id and not contract_id:
            raise ValidationError("红字发票必须关联原发票或合同")
        date = parse_date(data.get("invoice_date"), "开票日期", required=True)
        counterparty = str(data.get("counterparty") or "").strip()
        incl, rate_bp, tax, excl = self._invoice_amounts(data)
        code = str(data.get("invoice_code") or "").strip() or None
        issuer_id = int(data["issuer_id"]) if data.get("issuer_id") else None
        counterparty_type = str(data.get("counterparty_type") or "").strip() or None
        counterparty_id = (
            int(data["counterparty_id"]) if data.get("counterparty_id") else None
        )
        if counterparty_type and counterparty_type not in ("customer", "partner"):
            raise ValidationError("开票对象来源必须是客户或代理公司")
        if counterparty_id and not counterparty_type:
            raise ValidationError("缺少开票对象来源")

        issuer_name = str(data.get("issuer") or "").strip() or None
        issuer_tax_no = issuer_address = issuer_phone = None
        issuer_bank_name = issuer_bank_account = None
        if issuer_id:
            issuer_row = self.one_row(
                "SELECT * FROM invoice_issuer WHERE id=?", (issuer_id,)
            )
            if not issuer_row:
                raise ValidationError("开票主体不存在")
            issuer_name = issuer_row["name"]
            issuer_tax_no = issuer_row["tax_no"]
            issuer_address = issuer_row.get("address")
            issuer_phone = issuer_row.get("phone")
            issuer_bank_name = issuer_row.get("bank_name")
            issuer_bank_account = issuer_row.get("bank_account")
        if not issuer_name:
            raise ValidationError("请选择开票主体")

        counterparty_name = counterparty
        counterparty_tax_no = str(data.get("tax_no") or "").strip() or None
        counterparty_address = counterparty_phone = None
        counterparty_bank_name = counterparty_bank_account = None
        if counterparty_id:
            table = counterparty_type
            source = self.one_row(
                "SELECT * FROM %s WHERE id=?" % table, (counterparty_id,)
            )
            if not source:
                raise ValidationError("所选开票对象不存在")
            counterparty_name = (
                source.get("invoice_title") or source.get("name") or ""
            ).strip()
            counterparty_tax_no = source.get("tax_no")
            counterparty_address = source.get("invoice_address")
            counterparty_phone = (
                source.get("invoice_phone") or source.get("phone")
            )
            counterparty_bank_name = source.get("bank_name")
            counterparty_bank_account = source.get("bank_account")
        elif not counterparty_name:
            raise ValidationError("请选择开票对象")

        values = {
            "contract_id": contract_id,
            "original_invoice_id": original_id,
            "invoice_kind": kind,
            "invoice_type": invoice_type,
            "issuer_id": issuer_id,
            "issuer": issuer_name,
            "issuer_tax_no": issuer_tax_no,
            "issuer_address": issuer_address,
            "issuer_phone": issuer_phone,
            "issuer_bank_name": issuer_bank_name,
            "issuer_bank_account": issuer_bank_account,
            "counterparty_type": counterparty_type,
            "counterparty_id": counterparty_id,
            "counterparty": counterparty_name,
            "tax_no": counterparty_tax_no,
            "counterparty_address": counterparty_address,
            "counterparty_phone": counterparty_phone,
            "counterparty_bank_name": counterparty_bank_name,
            "counterparty_bank_account": counterparty_bank_account,
            "invoice_code": code,
            "invoice_date": date,
            "item_name": str(data.get("item_name") or "").strip() or None,
            "amount_incl_tax_cents": incl,
            "tax_rate_bp": rate_bp,
            "tax_amount_cents": tax,
            "amount_excl_tax_cents": excl,
            "delivery_status": str(data.get("delivery_status") or "未送达"),
            "handler": str(data.get("handler") or "").strip() or None,
            "remark": str(data.get("remark") or "").strip() or None,
        }
        with self.db.transaction() as conn:
            if contract_id and not row(conn, "SELECT 1 AS x FROM contract WHERE id=?", (contract_id,)):
                raise ValidationError("关联合同不存在")
            if original_id:
                orig = row(conn, "SELECT * FROM invoice WHERE id=?", (original_id,))
                if not orig or orig["status"] != "confirmed":
                    raise ValidationError("原发票不存在或尚未确认")
                if kind == "red" and incl > orig["amount_incl_tax_cents"]:
                    raise ValidationError("红字发票金额不能大于原发票金额")
            if invoice_id:
                old = row(conn, "SELECT * FROM invoice WHERE id=?", (int(invoice_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿发票可以修改")
                assignments = ",".join("%s=:%s" % (k, k) for k in values)
                params = dict(values)
                params["invoice_id"] = int(invoice_id)
                conn.execute(
                    "UPDATE invoice SET %s WHERE id=:invoice_id" % assignments,
                    params,
                )
                iid, action = int(invoice_id), "update"
            else:
                try:
                    insert_values = dict(values)
                    insert_values["created_by"] = self.user_id
                    fields = list(insert_values)
                    cur = conn.execute(
                        "INSERT INTO invoice(%s) VALUES (%s)"
                        % (
                            ",".join(fields),
                            ",".join(":" + f for f in fields),
                        ),
                        insert_values,
                    )
                except Exception as exc:
                    raise ValidationError("发票号重复或发票数据无效：%s" % exc)
                iid, action = cur.lastrowid, "create"
            self.audit(conn, action, "invoice", iid, "保存发票 %s" % (code or iid))
        return iid

    def confirm_invoice(self, invoice_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM invoice WHERE id=?", (int(invoice_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿发票可以确认")
            if old["invoice_kind"] == "normal" and not old["contract_id"]:
                raise ValidationError("正常发票必须关联合同")
            conn.execute(
                "UPDATE invoice SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(invoice_id)),
            )
            self.audit(conn, "confirm", "invoice", int(invoice_id), "确认发票")

    def void_invoice(self, invoice_id, reason="作废"):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM invoice WHERE id=?", (int(invoice_id),))
            if not old or old["status"] != "confirmed":
                raise ValidationError("只有已确认发票可以作废")
            if row(conn, "SELECT 1 AS x FROM receipt_allocation WHERE target_type='invoice' AND target_id=? AND status='active'", (int(invoice_id),)):
                raise ValidationError("发票已有回款核销，不能直接作废")
            conn.execute(
                "UPDATE invoice SET status='void',remark=COALESCE(remark||'；','')||? WHERE id=?",
                ("作废原因：" + reason, int(invoice_id)),
            )
            self.audit(conn, "void", "invoice", int(invoice_id), "作废发票：%s" % reason)

    # ------------------------------------------------------------------ 付款计划与回款
    def list_plans(self, contract_id=None):
        self.require_permission("business.view")
        sql = """
        SELECT pp.*,c.contract_no,c.contract_name,c.contract_type,
          COALESCE((SELECT SUM(ra.amount_cents) FROM receipt_allocation ra
                    WHERE ra.target_type='plan' AND ra.target_id=pp.id
                      AND ra.status='active'),0) AS allocated_cents
        FROM payment_plan pp JOIN contract c ON c.id=pp.contract_id
        """
        params = ()
        if contract_id:
            sql += " WHERE pp.contract_id=?"
            params = (int(contract_id),)
        sql += " ORDER BY c.id DESC,pp.seq"
        return self.list_rows(sql, params)

    def allocation_targets(self, contract_id):
        self.require_permission("business.view")
        contract = self.one_row(
            "SELECT * FROM contract WHERE id=?", (int(contract_id),)
        )
        if not contract or contract["status"] == "draft":
            raise ValidationError("合同不存在或尚未确认")
        contract_used = self.one_row(
            "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation "
            "WHERE target_type='contract' AND target_id=? AND status='active'",
            (int(contract_id),),
        )["n"]
        plans = self.list_rows(
            "SELECT pp.id,pp.seq,pp.name,pp.planned_amount_cents,pp.planned_date,"
            "COALESCE((SELECT SUM(ra.amount_cents) FROM receipt_allocation ra "
            "WHERE ra.target_type='plan' AND ra.target_id=pp.id "
            "AND ra.status='active'),0) AS allocated_cents "
            "FROM payment_plan pp WHERE pp.contract_id=? ORDER BY pp.seq",
            (int(contract_id),),
        )
        invoices = self.list_rows(
            "SELECT i.id,i.invoice_code,i.invoice_date,i.amount_incl_tax_cents,"
            "COALESCE((SELECT SUM(ra.amount_cents) FROM receipt_allocation ra "
            "WHERE ra.target_type='invoice' AND ra.target_id=i.id "
            "AND ra.status='active'),0) AS allocated_cents "
            "FROM invoice i WHERE i.contract_id=? AND i.status='confirmed' "
            "AND i.invoice_kind='normal' ORDER BY i.invoice_date,i.id",
            (int(contract_id),),
        )
        return {
            "contract_remaining_cents": max(
                0,
                int(contract["total_amount_cents"] or 0) - int(contract_used or 0),
            ),
            "plans": [
                dict(p, remaining_cents=max(0, p["planned_amount_cents"] - p["allocated_cents"]))
                for p in plans
                if p["planned_amount_cents"] - p["allocated_cents"] > 0
            ],
            "invoices": [
                dict(
                    i,
                    remaining_cents=max(
                        0, i["amount_incl_tax_cents"] - i["allocated_cents"]
                    ),
                )
                for i in invoices
                if i["amount_incl_tax_cents"] - i["allocated_cents"] > 0
            ],
        }

    def save_plan(self, data, plan_id=None):
        self.require_editor()
        contract_id = int(data.get("contract_id") or 0)
        if not contract_id:
            raise ValidationError("请选择合同")
        seq = int(data.get("seq") or 0)
        if seq <= 0:
            raise ValidationError("期次必须为正整数")
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("节点名称不能为空")
        ratio_text = str(data.get("ratio") or "").strip().replace("%", "")
        ratio_bp = None
        if ratio_text:
            ratio_bp = percent_to_rate_bp(ratio_text, "付款比例")
            if ratio_bp <= 0 or ratio_bp > 10000:
                raise ValidationError("付款比例应大于 0% 且不超过 100%")
        amount_text = str(data.get("planned_amount") or "").strip()
        if amount_text:
            amount = to_cents(amount_text, "计划金额")
        elif ratio_bp is not None:
            contract = self.one_row(
                "SELECT total_amount_cents FROM contract WHERE id=?",
                (contract_id,),
            )
            if not contract:
                raise ValidationError("合同不存在")
            amount = (
                int(contract["total_amount_cents"]) * ratio_bp + 5000
            ) // 10000
        else:
            raise ValidationError("请填写付款比例或计划金额")
        if amount < 0:
            raise ValidationError("计划金额不能为负数")
        vals = (
            contract_id,
            seq,
            name,
            ratio_bp,
            amount,
            parse_date(data.get("planned_date"), "计划日期"),
            str(data.get("remark") or "").strip() or None,
        )
        with self.db.transaction() as conn:
            if not row(conn, "SELECT 1 AS x FROM contract WHERE id=?", (contract_id,)):
                raise ValidationError("合同不存在")
            if plan_id:
                old = row(conn, "SELECT * FROM payment_plan WHERE id=?", (int(plan_id),))
                if not old:
                    raise ValidationError("付款计划不存在")
                conn.execute(
                    "UPDATE payment_plan SET contract_id=?,seq=?,name=?,ratio_bp=?,planned_amount_cents=?,"
                    "planned_date=?,remark=? WHERE id=?",
                    vals + (int(plan_id),),
                )
                pid, action = int(plan_id), "update"
            else:
                cur = conn.execute(
                    "INSERT INTO payment_plan(contract_id,seq,name,ratio_bp,planned_amount_cents,"
                    "planned_date,remark,created_by) VALUES (?,?,?,?,?,?,?,?)",
                    vals + (self.user_id,),
                )
                pid, action = cur.lastrowid, "create"
            self.audit(conn, action, "payment_plan", pid, "保存付款计划 %s" % name)
        return pid

    def delete_plan(self, plan_id):
        self.require_editor()
        with self.db.transaction() as conn:
            if row(conn, "SELECT 1 AS x FROM receipt_allocation WHERE target_type='plan' AND target_id=? AND status='active'", (int(plan_id),)):
                raise ValidationError("付款计划已有回款核销，不能删除")
            conn.execute("DELETE FROM payment_plan WHERE id=?", (int(plan_id),))
            self.audit(conn, "delete", "payment_plan", int(plan_id), "删除付款计划")

    def list_receipts(self, search=""):
        self.require_permission("business.view")
        sql = """
        SELECT pr.*,c.contract_no,c.contract_name,ba.name AS account_name,
          COALESCE((SELECT SUM(ra.amount_cents) FROM receipt_allocation ra
                    WHERE ra.receipt_id=pr.id AND ra.status='active'),0) AS allocated_cents,
          COALESCE((SELECT SUM(rf.amount_cents) FROM refund rf
                    WHERE rf.receipt_id=pr.id AND rf.status='confirmed'),0) AS refunded_cents,
          (SELECT COUNT(*) FROM attachment_link al
           WHERE al.entity_type='receipt'
             AND al.entity_id=pr.id) AS attachment_count
        FROM payment_receipt pr LEFT JOIN contract c ON c.id=pr.contract_id
        LEFT JOIN bank_account ba ON ba.id=pr.account_id
        """
        params = ()
        if search:
            q = "%" + search + "%"
            sql += (
                " WHERE pr.receipt_no LIKE ? OR COALESCE(pr.counterparty,'') LIKE ? "
                "OR COALESCE(c.contract_no,'') LIKE ? "
                "OR COALESCE(c.contract_name,'') LIKE ?"
            )
            params = (q, q, q, q)
        sql += " ORDER BY pr.receipt_date DESC,pr.id DESC"
        return self.list_rows(sql, params)

    def save_receipt(self, data, receipt_id=None):
        self.require_editor()
        no = str(data.get("receipt_no") or "").strip()
        if not no:
            raise ValidationError("回款单号不能为空")
        date = parse_date(data.get("receipt_date"), "到账日期", required=True)
        amt = to_cents(data.get("amount"), "回款金额")
        if amt <= 0:
            raise ValidationError("回款金额必须大于 0")
        vals = (
            no,
            int(data["contract_id"]) if data.get("contract_id") else None,
            date,
            amt,
            int(data["account_id"]) if data.get("account_id") else None,
            str(data.get("counterparty") or "").strip() or None,
            str(data.get("bank_ref") or "").strip() or None,
            str(data.get("remark") or "").strip() or None,
        )
        with self.db.transaction() as conn:
            if receipt_id:
                old = row(conn, "SELECT * FROM payment_receipt WHERE id=?", (int(receipt_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿回款可以修改")
                conn.execute(
                    "UPDATE payment_receipt SET receipt_no=?,contract_id=?,receipt_date=?,"
                    "amount_cents=?,account_id=?,counterparty=?,bank_ref=?,remark=? WHERE id=?",
                    vals + (int(receipt_id),),
                )
                rid, action = int(receipt_id), "update"
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO payment_receipt(receipt_no,contract_id,receipt_date,"
                        "amount_cents,account_id,counterparty,bank_ref,remark,created_by) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        vals + (self.user_id,),
                    )
                except Exception as exc:
                    raise ValidationError("回款单号重复：%s" % exc)
                rid, action = cur.lastrowid, "create"
            self.audit(conn, action, "payment_receipt", rid, "保存回款 %s" % no)
        return rid

    def confirm_receipt(self, receipt_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM payment_receipt WHERE id=?", (int(receipt_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿回款可以确认")
            conn.execute(
                "UPDATE payment_receipt SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(receipt_id)),
            )
            self.audit(conn, "confirm", "payment_receipt", int(receipt_id), "确认回款")

    def _available_receipt(self, conn, receipt_id):
        r = row(conn, "SELECT * FROM payment_receipt WHERE id=?", (int(receipt_id),))
        if not r or r["status"] != "confirmed":
            raise ValidationError("回款不存在或尚未确认")
        allocated = row(
            conn,
            "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation "
            "WHERE receipt_id=? AND status='active'",
            (r["id"],),
        )["n"]
        refunded = row(
            conn,
            "SELECT COALESCE(SUM(amount_cents),0) AS n FROM refund "
            "WHERE receipt_id=? AND status='confirmed'",
            (r["id"],),
        )["n"]
        return r, r["amount_cents"] - allocated - refunded

    def allocate_receipt(self, receipt_id, contract_id, target_type, target_id, amount):
        self.require_finance()
        if target_type not in ("invoice", "plan", "contract"):
            raise ValidationError("核销对象类型无效")
        amt = to_cents(amount, "核销金额")
        if amt <= 0:
            raise ValidationError("核销金额必须大于 0")
        with self.db.transaction() as conn:
            receipt, available = self._available_receipt(conn, receipt_id)
            if amt > available:
                raise ValidationError("核销金额超过回款可核销余额")
            cid = int(contract_id)
            if target_type == "invoice":
                target = row(conn, "SELECT * FROM invoice WHERE id=?", (int(target_id),))
                if not target or target["status"] != "confirmed" or target["invoice_kind"] == "red":
                    raise ValidationError("只能核销已确认的正常发票")
                if target["contract_id"] != cid:
                    raise ValidationError("发票与核销合同不一致")
                used = row(conn, "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation WHERE target_type='invoice' AND target_id=? AND status='active'", (target["id"],))["n"]
                cap = target["amount_incl_tax_cents"] - used
            elif target_type == "plan":
                target = row(conn, "SELECT * FROM payment_plan WHERE id=?", (int(target_id),))
                if not target or target["contract_id"] != cid:
                    raise ValidationError("付款计划不存在或不属于该合同")
                used = row(conn, "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation WHERE target_type='plan' AND target_id=? AND status='active'", (target["id"],))["n"]
                cap = target["planned_amount_cents"] - used
            else:
                contract = row(conn, "SELECT * FROM contract WHERE id=?", (cid,))
                if not contract or contract["status"] == "draft":
                    raise ValidationError("合同不存在或尚未确认")
                used = row(conn, "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation WHERE target_type='contract' AND target_id=? AND status='active'", (cid,))["n"]
                cap = contract["total_amount_cents"] - used
            if amt > cap:
                raise ValidationError("核销金额超过该对象未收余额")
            cur = conn.execute(
                "INSERT INTO receipt_allocation(receipt_id,contract_id,target_type,target_id,"
                "amount_cents,created_by) VALUES (?,?,?,?,?,?)",
                (int(receipt_id), cid, target_type, int(target_id), amt, self.user_id),
            )
            if not receipt["contract_id"]:
                conn.execute("UPDATE payment_receipt SET contract_id=? WHERE id=?", (cid, receipt["id"]))
            elif receipt["contract_id"] and receipt["contract_id"] != cid and target_type != "contract":
                raise ValidationError("回款已归属其他合同")
            self.audit(conn, "allocate", "receipt_allocation", cur.lastrowid, "回款核销 %d 分" % amt)
        return cur.lastrowid

    def reverse_allocation(self, allocation_id, remark=""):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM receipt_allocation WHERE id=?", (int(allocation_id),))
            if not old or old["status"] != "active":
                raise ValidationError("核销记录不存在或已撤销")
            conn.execute(
                "UPDATE receipt_allocation SET status='reversed',reversed_by=?,"
                "reversed_at=datetime('now','localtime'),remark=? WHERE id=?",
                (self.user_id, remark or None, int(allocation_id)),
            )
            self.audit(conn, "reverse", "receipt_allocation", int(allocation_id), "撤销回款核销")

    def list_allocations(self, receipt_id=None):
        self.require_permission("business.view")
        sql = """
        SELECT ra.*,pr.receipt_no,c.contract_no,c.contract_name,
          CASE ra.target_type
            WHEN 'invoice' THEN COALESCE((
              SELECT COALESCE(i.invoice_code,'无票号')||' · '||i.invoice_date
              FROM invoice i WHERE i.id=ra.target_id
            ),'发票 #'||ra.target_id)
            WHEN 'plan' THEN COALESCE((
              SELECT '第'||pp.seq||'期 · '||pp.name
              FROM payment_plan pp WHERE pp.id=ra.target_id
            ),'计划 #'||ra.target_id)
            ELSE c.contract_no||' · '||COALESCE(c.contract_name,'')
          END AS target_name
        FROM receipt_allocation ra JOIN payment_receipt pr ON pr.id=ra.receipt_id
        JOIN contract c ON c.id=ra.contract_id
        """
        params = ()
        if receipt_id:
            sql += " WHERE ra.receipt_id=?"
            params = (int(receipt_id),)
        sql += " ORDER BY ra.id DESC"
        return self.list_rows(sql, params)

    # ------------------------------------------------------------------ 退款
    def list_refunds(self):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT rf.*,pr.receipt_no,ba.name AS account_name,"
            "(SELECT COUNT(*) FROM attachment_link al "
            "WHERE al.entity_type='refund' AND al.entity_id=rf.id) "
            "AS attachment_count "
            "FROM refund rf JOIN payment_receipt pr ON pr.id=rf.receipt_id "
            "LEFT JOIN bank_account ba ON ba.id=rf.account_id ORDER BY rf.id DESC"
        )

    def save_refund(self, data, refund_id=None):
        self.require_editor()
        no = str(data.get("refund_no") or "").strip()
        if not no:
            raise ValidationError("退款单号不能为空")
        receipt_id = int(data.get("receipt_id") or 0)
        date = parse_date(data.get("refund_date"), "退款日期", required=True)
        amount = to_cents(data.get("amount"), "退款金额")
        if amount <= 0:
            raise ValidationError("退款金额必须大于 0")
        reason = str(data.get("reason") or "").strip()
        if not reason:
            raise ValidationError("退款原因不能为空")
        vals = (
            no,
            receipt_id,
            date,
            amount,
            int(data["account_id"]) if data.get("account_id") else None,
            reason,
        )
        with self.db.transaction() as conn:
            receipt = row(conn, "SELECT * FROM payment_receipt WHERE id=?", (receipt_id,))
            if not receipt or receipt["status"] != "confirmed":
                raise ValidationError("原回款不存在或尚未确认")
            allocated = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation "
                "WHERE receipt_id=? AND status='active'",
                (receipt_id,),
            )["n"]
            other_refunds = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM refund "
                "WHERE receipt_id=? AND status IN ('draft','confirmed') "
                "AND (? IS NULL OR id<>?)",
                (receipt_id, int(refund_id) if refund_id else None, int(refund_id) if refund_id else None),
            )["n"]
            if amount + allocated + other_refunds > receipt["amount_cents"]:
                raise ValidationError("退款金额超过原回款未核销余额")
            if refund_id:
                old = row(conn, "SELECT * FROM refund WHERE id=?", (int(refund_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿退款可以修改")
                conn.execute(
                    "UPDATE refund SET refund_no=?,receipt_id=?,refund_date=?,"
                    "amount_cents=?,account_id=?,reason=? WHERE id=?",
                    vals + (int(refund_id),),
                )
                rid, action = int(refund_id), "update"
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO refund(refund_no,receipt_id,refund_date,"
                        "amount_cents,account_id,reason,created_by) VALUES (?,?,?,?,?,?,?)",
                        vals + (self.user_id,),
                    )
                except Exception as exc:
                    raise ValidationError("退款单号重复：%s" % exc)
                rid, action = cur.lastrowid, "create"
            self.audit(conn, action, "refund", rid, "保存退款 %s" % no)
        return rid

    def confirm_refund(self, refund_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM refund WHERE id=?", (int(refund_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿退款可以确认")
            allocated = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM receipt_allocation "
                "WHERE receipt_id=? AND status='active'",
                (old["receipt_id"],),
            )["n"]
            receipt = row(conn, "SELECT * FROM payment_receipt WHERE id=?", (old["receipt_id"],))
            other_refunds = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n FROM refund "
                "WHERE receipt_id=? AND status='confirmed' AND id<>?",
                (old["receipt_id"], old["id"]),
            )["n"]
            if old["amount_cents"] + allocated + other_refunds > receipt["amount_cents"]:
                raise ValidationError("退款与原回款核销金额合计超过回款金额")
            conn.execute(
                "UPDATE refund SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(refund_id)),
            )
            self.audit(conn, "confirm", "refund", int(refund_id), "确认退款")

    # ------------------------------------------------------------------ 收入确认
    def list_revenue(self, period=None):
        self.require_permission("business.view")
        sql = """
        SELECT rr.*,c.contract_no,c.net_amount_cents
        FROM revenue_recognition rr JOIN contract c ON c.id=rr.contract_id
        """
        params = ()
        if period:
            sql += " WHERE rr.period=?"
            params = (validate_period(period),)
        sql += " ORDER BY rr.period DESC,c.contract_no"
        return self.list_rows(sql, params)

    def save_revenue(self, data, revenue_id=None):
        self.require_editor()
        contract_id = int(data.get("contract_id") or 0)
        period = validate_period(data.get("period"))
        amount = to_cents(data.get("amount_excl_tax"), "不含税收入")
        if not contract_id:
            raise ValidationError("请选择合同")
        if amount < 0:
            raise ValidationError("确认收入不能为负数")
        basis = str(data.get("basis") or "").strip()
        if not basis:
            raise ValidationError("收入确认依据不能为空")
        with self.db.transaction() as conn:
            if revenue_id:
                old = row(conn, "SELECT * FROM revenue_recognition WHERE id=?", (int(revenue_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿收入确认可修改")
                conn.execute(
                    "UPDATE revenue_recognition SET contract_id=?,period=?,"
                    "amount_excl_tax_cents=?,basis=?,remark=? WHERE id=?",
                    (contract_id, period, amount, basis, str(data.get("remark") or "").strip() or None, int(revenue_id)),
                )
                rid, action = int(revenue_id), "update"
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO revenue_recognition(contract_id,period,"
                        "amount_excl_tax_cents,basis,remark,created_by) VALUES (?,?,?,?,?,?)",
                        (contract_id, period, amount, basis, str(data.get("remark") or "").strip() or None, self.user_id),
                    )
                except Exception as exc:
                    raise ValidationError("该合同在该月份已登记收入确认：%s" % exc)
                rid, action = cur.lastrowid, "create"
            self.audit(conn, action, "revenue_recognition", rid, "保存收入确认")
        return rid

    def confirm_revenue(self, revenue_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM revenue_recognition WHERE id=?", (int(revenue_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿收入确认可确认")
            period = row(conn, "SELECT status FROM accounting_period WHERE period=?", (old["period"],))
            if period and period["status"] == "closed":
                raise ValidationError("收入期间已关账")
            conn.execute(
                "UPDATE revenue_recognition SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(revenue_id)),
            )
            self.audit(conn, "confirm", "revenue_recognition", int(revenue_id), "确认收入")

