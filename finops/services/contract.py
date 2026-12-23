from __future__ import annotations

import datetime as dt
from decimal import Decimal, ROUND_HALF_UP

from ..db import row, rows
from ..money import (
    ValidationError,
    add_years,
    parse_date,
    percent_to_rate_bp,
    q2,
    to_cents,
    to_cents_allow_zero,
    validate_period,
)
from .base import BaseService


CONTRACT_STATUSES = {
    "draft": "草稿",
    "confirmed": "已确认",
    "active": "履行中",
    "completed": "已完成",
    "terminated": "已终止",
}


class ContractService(BaseService):
    def list_contracts(self, search="", status=""):
        self.require_permission("business.view")
        sql = """
        SELECT c.*, cu.name AS customer_name, COALESCE(p.name,'—') AS partner_name,
          COALESCE((SELECT SUM(CASE WHEN i.invoice_kind='red' THEN -i.amount_incl_tax_cents
                                     ELSE i.amount_incl_tax_cents END)
                    FROM invoice i WHERE i.contract_id=c.id AND i.status='confirmed'),0) AS invoiced_cents,
          COALESCE((SELECT SUM(r.amount_cents) FROM payment_receipt r
                    WHERE r.contract_id=c.id AND r.status='confirmed'),0) AS received_cents,
          COALESCE((SELECT SUM(re.amount_excl_tax_cents) FROM revenue_recognition re
                    WHERE re.contract_id=c.id AND re.status='confirmed'),0) AS recognized_cents,
          COALESCE((SELECT SUM(te.amount_cents) FROM travel_trip tt
                    JOIN travel_expense te ON te.trip_id=tt.id
                    WHERE tt.contract_id=c.id AND tt.status='confirmed'),0) AS travel_cents,
          (SELECT COUNT(*) FROM attachment_link al
                    WHERE al.entity_type='contract' AND al.entity_id=c.id) AS attachment_count,
          (SELECT pd.delivery_start_date FROM project_delivery pd WHERE pd.contract_id=c.id) AS delivery_start_date,
          (SELECT pd.delivery_end_date FROM project_delivery pd WHERE pd.contract_id=c.id) AS delivery_end_date,
          (SELECT COUNT(*) FROM project_personnel pp WHERE pp.contract_id=c.id) AS personnel_count
        FROM contract c
        JOIN customer cu ON cu.id=c.customer_id
        LEFT JOIN partner p ON p.id=c.partner_id
        """
        clauses, params = [], []
        if search:
            q = "%" + str(search).strip() + "%"
            clauses.append(
                "(c.contract_no LIKE ? OR COALESCE(c.contract_name,'') LIKE ? "
                "OR COALESCE(c.contract_content,'') LIKE ? "
                "OR COALESCE(c.contract_type,'') LIKE ? "
                "OR cu.name LIKE ? OR COALESCE(p.name,'') LIKE ?)"
            )
            params += [q, q, q, q, q, q]
        if status:
            clauses.append("c.status=?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY c.id DESC"
        result = self.list_rows(sql, tuple(params))
        plans_by_contract = {}
        for p in self.list_rows(
            "SELECT contract_id,seq,ratio_bp FROM payment_plan "
            "ORDER BY contract_id,seq"
        ):
            plans_by_contract.setdefault(p["contract_id"], []).append(p)
        for r in result:
            r["status_name"] = CONTRACT_STATUSES.get(r["status"], r["status"])
            r["commission_rate"] = (
                Decimal(int(r["commission_rate_bp"] or 0)) / Decimal(100)
            )
            total_cents = int(r["total_amount_cents"] or 0)
            received_cents = int(r["received_cents"] or 0)
            if total_cents > 0:
                r["receipt_ratio"] = Decimal(received_cents) / Decimal(total_cents)
                r["receipt_status"] = (
                    "已全部回款"
                    if received_cents >= total_cents
                    else "未全部回款"
                )
            else:
                r["receipt_ratio"] = None
                r["receipt_status"] = "无需回款"
            plans = plans_by_contract.get(r["id"], [])
            if plans and all(p["ratio_bp"] is not None for p in plans):
                r["payment_ratio"] = " : ".join(
                    ("%g%%" % (int(p["ratio_bp"]) / 100.0))
                    for p in plans
                )
            elif plans:
                r["payment_ratio"] = "部分自定义"
            else:
                r["payment_ratio"] = "未设置"
        return result

    def get_contract(self, contract_id):
        self.require_permission("business.view")
        r = self.one_row(
            "SELECT c.*,cu.name AS customer_name,p.name AS partner_name "
            "FROM contract c JOIN customer cu ON cu.id=c.customer_id "
            "LEFT JOIN partner p ON p.id=c.partner_id WHERE c.id=?",
            (int(contract_id),),
        )
        if r:
            r["status_name"] = CONTRACT_STATUSES.get(r["status"], r["status"])
        return r

    def _commission(self, total_cents, commission_type, rate_bp, amount_cents):
        if commission_type == "none":
            return 0, 0
        if commission_type == "rate":
            rate_bp = int(rate_bp or 0)
            if rate_bp < 0 or rate_bp > 10000:
                raise ValidationError("提成比例应在 0%～100%")
            amount = int(
                (Decimal(total_cents) * Decimal(rate_bp) / Decimal(10000))
                .quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            )
            return rate_bp, amount
        if commission_type == "amount":
            amount = int(amount_cents or 0)
            if amount < 0:
                raise ValidationError("提成金额不能为负数")
            return 0, amount
        raise ValidationError("提成方式无效")

    def save_contract(self, data, contract_id=None):
        self.require_editor()
        no = str(data.get("contract_no") or "").strip()
        if not no:
            raise ValidationError("合同编号不能为空")
        name = str(data.get("contract_name") or "").strip()
        if not name:
            raise ValidationError("合同名称不能为空")
        customer_id = data.get("customer_id")
        if not customer_id:
            raise ValidationError("请选择客户")
        partner_id = data.get("partner_id") or None
        total = to_cents(data.get("total_amount"), "合同总额")
        if total < 0:
            raise ValidationError("合同总额不能为负数")
        ctype = str(data.get("commission_type") or "none")
        rate_bp = percent_to_rate_bp(data.get("commission_rate"), "提成比例")
        comm_input = to_cents_allow_zero(data.get("commission_amount"), "提成金额")
        rate_bp, commission = self._commission(total, ctype, rate_bp, comm_input)
        if commission > total:
            raise ValidationError("提成金额不能超过合同总额")
        sign_date = parse_date(data.get("sign_date"), "签订日期")
        contract_type = (
            str(data.get("contract_type") or "").strip() or None
        )
        service_start = parse_date(
            data.get("service_start_date"), "服务开始日"
        )
        service_end = parse_date(
            data.get("service_end_date"), "服务结束日"
        )
        if service_start and service_end and service_end < service_start:
            raise ValidationError("服务结束日不能早于服务开始日")
        values = {
            "contract_no": no,
            "contract_name": name,
            "sign_date": sign_date,
            "customer_id": int(customer_id),
            "partner_id": int(partner_id) if partner_id else None,
            "contract_type": contract_type,
            "contract_content": str(data.get("contract_content") or "").strip() or None,
            "service_start_date": (
                service_start if contract_type == "运维" else None
            ),
            "service_end_date": (
                service_end if contract_type == "运维" else None
            ),
            "total_amount_cents": total,
            "commission_type": ctype,
            "commission_rate_bp": rate_bp,
            "commission_amount_cents": commission,
            "net_amount_cents": total - commission,
            "owner_user_id": int(data.get("owner_user_id") or self.user_id or 0) or None,
            "remark": str(data.get("remark") or "").strip() or None,
        }
        with self.db.transaction() as conn:
            for fk, table in (
                ("customer_id", "customer"),
                ("partner_id", "partner"),
            ):
                val = values[fk]
                if val and not row(conn, "SELECT 1 AS x FROM %s WHERE id=?" % table, (val,)):
                    raise ValidationError("关联%s不存在" % ("客户" if fk == "customer_id" else "代理公司"))
            if contract_id:
                old = row(conn, "SELECT * FROM contract WHERE id=?", (int(contract_id),))
                if not old:
                    raise ValidationError("合同不存在")
                if old["status"] != "draft":
                    raise ValidationError("已确认合同不能直接修改，请使用合同变更")
                sets = ",".join("%s=?" % k for k in values)
                conn.execute(
                    "UPDATE contract SET %s,updated_by=?,updated_at=datetime('now','localtime') WHERE id=?" % sets,
                    tuple(values.values()) + (self.user_id, int(contract_id)),
                )
                if contract_type == "运维":
                    conn.execute(
                        "UPDATE contract_warranty_renewal SET period_start=?,"
                        "period_end=?,new_end_date=? "
                        "WHERE renewal_contract_id=? AND decision='续保' "
                        "AND status='active'",
                        (
                            service_start,
                            service_end,
                            service_end,
                            int(contract_id),
                        ),
                    )
                cid, action = int(contract_id), "update"
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO contract(%s,status,created_by,updated_by) "
                        "VALUES (%s,'draft',?,?)"
                        % (",".join(values), ",".join("?" for _ in values)),
                        tuple(values.values()) + (self.user_id, self.user_id),
                    )
                except Exception as exc:
                    raise ValidationError("合同编号已存在或数据无效：%s" % exc)
                cid, action = cur.lastrowid, "create"
                if contract_type != "运维":
                    conn.execute(
                        "INSERT INTO project_delivery(contract_id,status,updated_by) VALUES (?,?,?)",
                        (cid, "未开始", self.user_id),
                    )
            self.audit(conn, action, "contract", cid, "保存合同 %s" % no)
        return cid

    def confirm_contract(self, contract_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM contract WHERE id=?", (int(contract_id),))
            if not old:
                raise ValidationError("合同不存在")
            if old["status"] != "draft":
                raise ValidationError("只有草稿合同可以确认")
            if not row(conn, "SELECT 1 AS x FROM project_delivery WHERE contract_id=?", (old["id"],)):
                conn.execute(
                    "INSERT INTO project_delivery(contract_id,status,updated_by) VALUES (?,?,?)",
                    (old["id"], "未开始", self.user_id),
                )
            conn.execute(
                "UPDATE contract SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime'),updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, self.user_id, old["id"]),
            )
            self.audit(conn, "confirm", "contract", old["id"], "确认合同 %s" % old["contract_no"])

    def set_contract_status(self, contract_id, status):
        self.require_finance()
        if status not in CONTRACT_STATUSES:
            raise ValidationError("合同状态无效")
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM contract WHERE id=?", (int(contract_id),))
            if not old:
                raise ValidationError("合同不存在")
            if old["status"] == "draft":
                raise ValidationError("草稿合同请先确认")
            conn.execute(
                "UPDATE contract SET status=?,updated_by=?,updated_at=datetime('now','localtime') WHERE id=?",
                (status, self.user_id, old["id"]),
            )
            self.audit(conn, "status", "contract", old["id"], "合同状态：%s → %s" % (old["status"], status))

    # 合同变更
    def list_changes(self, contract_id=None, search="", status=""):
        self.require_permission("business.view")
        sql = """
        SELECT ch.*,c.contract_no,c.contract_name,c.contract_type,
               COALESCE(u.display_name,'—') AS confirmed_by_name
        FROM contract_change ch JOIN contract c ON c.id=ch.contract_id
        LEFT JOIN app_user u ON u.id=ch.confirmed_by
        """
        clauses, params = [], []
        if contract_id:
            clauses.append("ch.contract_id=?")
            params.append(int(contract_id))
        if str(search or "").strip():
            q = "%" + str(search).strip() + "%"
            clauses.append(
                "(c.contract_no LIKE ? OR COALESCE(c.contract_name,'') LIKE ? "
                "OR ch.change_no LIKE ? OR ch.change_type LIKE ? OR ch.reason LIKE ?)"
            )
            params += [q, q, q, q, q]
        if str(status or "").strip():
            clauses.append("ch.status=?")
            params.append(str(status).strip())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY ch.id DESC"
        return self.list_rows(sql, tuple(params))

    def save_change(self, data, change_id=None):
        self.require_editor()
        contract_id = int(data.get("contract_id") or 0)
        no = str(data.get("change_no") or "").strip()
        if not contract_id or not no:
            raise ValidationError("合同和变更编号不能为空")
        amount_delta = to_cents_allow_zero(data.get("amount_delta"), "合同金额增减额")
        reason = str(data.get("reason") or "").strip()
        if not reason:
            raise ValidationError("变更原因不能为空")
        values = (
            contract_id,
            no,
            str(data.get("change_type") or "金额变更"),
            parse_date(data.get("effective_date"), "生效日期"),
            amount_delta,
            reason,
        )
        with self.db.transaction() as conn:
            if change_id:
                old = row(conn, "SELECT * FROM contract_change WHERE id=?", (int(change_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿变更可修改")
                conn.execute(
                    "UPDATE contract_change SET contract_id=?,change_no=?,change_type=?,"
                    "effective_date=?,amount_delta_cents=?,reason=? WHERE id=?",
                    values + (int(change_id),),
                )
                eid, action = int(change_id), "update"
            else:
                old = row(conn, "SELECT status FROM contract WHERE id=?", (contract_id,))
                if not old or old["status"] == "draft":
                    raise ValidationError("合同确认后才能登记变更")
                try:
                    cur = conn.execute(
                        "INSERT INTO contract_change(contract_id,change_no,change_type,"
                        "effective_date,amount_delta_cents,reason,created_by) VALUES (?,?,?,?,?,?,?)",
                        values + (self.user_id,),
                    )
                except Exception as exc:
                    raise ValidationError("变更编号已存在：%s" % exc)
                eid, action = cur.lastrowid, "create"
            self.audit(conn, action, "contract_change", eid, "合同变更 %s" % no)
        return eid

    def confirm_change(self, change_id):
        self.require_finance()
        with self.db.transaction() as conn:
            ch = row(conn, "SELECT * FROM contract_change WHERE id=?", (int(change_id),))
            if not ch or ch["status"] != "draft":
                raise ValidationError("只有草稿变更可确认")
            contract = row(conn, "SELECT * FROM contract WHERE id=?", (ch["contract_id"],))
            new_total = contract["total_amount_cents"] + ch["amount_delta_cents"]
            if new_total < 0:
                raise ValidationError("变更后合同金额不能为负数")
            ctype = contract["commission_type"]
            if ctype == "rate":
                commission = int(
                    (Decimal(new_total) * Decimal(contract["commission_rate_bp"]) / Decimal(10000))
                    .quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                )
            else:
                commission = contract["commission_amount_cents"]
            if commission > new_total:
                raise ValidationError("变更后提成不能超过合同金额")
            conn.execute(
                "UPDATE contract SET total_amount_cents=?,commission_amount_cents=?,"
                "net_amount_cents=?,updated_by=?,updated_at=datetime('now','localtime') WHERE id=?",
                (new_total, commission, new_total - commission, self.user_id, contract["id"]),
            )
            conn.execute(
                "UPDATE contract_change SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, ch["id"]),
            )
            self.audit(
                conn,
                "confirm",
                "contract_change",
                ch["id"],
                "确认变更 %s，合同额 %s → %s" % (ch["change_no"], contract["total_amount_cents"], new_total),
            )

    # 项目交付
    def list_deliveries(
        self,
        search="",
        contract_no="",
        contract_name="",
        customer_name="",
        contract_type="",
        status="",
    ):
        self.require_permission("business.view")
        sql = """
        SELECT pd.*,c.contract_no,c.contract_name,c.contract_type,cu.name AS customer_name,
          (SELECT COUNT(*) FROM project_personnel pp WHERE pp.contract_id=c.id) AS personnel_count
        FROM project_delivery pd JOIN contract c ON c.id=pd.contract_id
        JOIN customer cu ON cu.id=c.customer_id
        """
        clauses, params = ["COALESCE(c.contract_type,'')<>'运维'"], []
        if str(search or "").strip():
            q = "%" + str(search).strip() + "%"
            clauses.append(
                "(c.contract_no LIKE ? OR COALESCE(c.contract_name,'') LIKE ? "
                "OR cu.name LIKE ?)"
            )
            params += [q, q, q]
        if str(contract_no or "").strip():
            clauses.append("c.contract_no LIKE ?")
            params.append("%" + str(contract_no).strip() + "%")
        if str(contract_name or "").strip():
            clauses.append("COALESCE(c.contract_name,'') LIKE ?")
            params.append("%" + str(contract_name).strip() + "%")
        if str(customer_name or "").strip():
            clauses.append("cu.name LIKE ?")
            params.append("%" + str(customer_name).strip() + "%")
        if str(contract_type or "").strip():
            clauses.append("COALESCE(c.contract_type,'')=?")
            params.append(str(contract_type).strip())
        if str(status or "").strip():
            clauses.append("pd.status=?")
            params.append(str(status).strip())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY c.id DESC"
        result = self.list_rows(sql, tuple(params))
        links = self.list_rows(
            "SELECT wr.contract_id,wr.renewal_contract_id,"
            "dst.contract_no,dst.contract_name,"
            "dst.status AS next_contract_status,"
            "wr.period_start,wr.period_end "
            "FROM contract_warranty_renewal wr "
            "JOIN contract src ON src.id=wr.contract_id "
            "JOIN contract dst ON dst.id=wr.renewal_contract_id "
            "WHERE wr.decision='续保' AND wr.status='active'",
        )
        no_renew_rows = self.list_rows(
            "SELECT contract_id,remark FROM contract_warranty_renewal "
            "WHERE decision='不续保' AND status='active' ORDER BY id",
        )
        no_renew = {
            int(item["contract_id"]): item for item in no_renew_rows
        }
        links_by_main = {}
        for link in links:
            source_id = int(link["contract_id"])
            links_by_main.setdefault(source_id, []).append(link)
        today = dt.date.today().isoformat()
        warning_end = (
            dt.date.today() + dt.timedelta(days=30)
        ).isoformat()
        for item in result:
            contract_id = int(item["contract_id"])
            raw_decision = (
                "不续保"
                if contract_id in no_renew
                else (item.get("renewal_status") or "待确认")
            )
            if raw_decision == "无需续保":
                item["renewal_decision_text"] = "无需续保"
            elif raw_decision == "不续保":
                item["renewal_decision_text"] = "明确不续保"
            else:
                item["renewal_decision_text"] = "未决定"
            tail = None
            pending = None
            for link in sorted(
                links_by_main.get(contract_id, []),
                key=lambda item: (
                    item.get("period_end") or "",
                    item.get("period_start") or "",
                    int(item["renewal_contract_id"]),
                ),
            ):
                status = link.get("next_contract_status")
                if status == "terminated":
                    continue
                start = link.get("period_start") or ""
                end = link.get("period_end") or ""
                if (
                    status in ("confirmed", "active", "completed")
                    and start
                    and start <= today
                ):
                    tail = link
                elif status in ("draft", "confirmed", "active"):
                    pending = link
            if tail:
                item["current_maintenance_contract_no"] = tail[
                    "contract_no"
                ]
                item["current_maintenance_contract_name"] = tail[
                    "contract_name"
                ]
                item["current_maintenance_period_start"] = tail.get(
                    "period_start"
                )
                item["current_maintenance_period_end"] = tail.get(
                    "period_end"
                )
            if pending:
                item["pending_maintenance_contract_no"] = pending[
                    "contract_no"
                ]
                item["pending_maintenance_contract_name"] = pending[
                    "contract_name"
                ]
                item["pending_maintenance_status"] = pending.get(
                    "next_contract_status"
                )
                item["pending_maintenance_period_start"] = pending.get(
                    "period_start"
                )
                item["pending_maintenance_period_end"] = pending.get(
                    "period_end"
                )
            progress = None
            if raw_decision == "无需续保":
                progress = "无需续保"
            elif pending:
                if pending.get("next_contract_status") == "draft":
                    progress = "续保合同待确认"
                else:
                    progress = "续保合同待生效"
            elif tail:
                tail_status = tail.get("next_contract_status")
                tail_end = tail.get("period_end") or ""
                if tail_status == "terminated":
                    progress = "已到期未续保"
                elif tail_end and tail_end < today:
                    progress = "已到期未续保"
                elif tail_end and tail_end <= warning_end:
                    progress = "待续保"
                else:
                    progress = "已续保"
            if progress is None:
                if raw_decision == "不续保":
                    progress = "明确不续保"
                else:
                    service_end = item.get("warranty_end_date")
                    if (
                        not service_end
                        and item.get("contract_type") == "运维"
                    ):
                        service_end = item.get("delivery_end_date")
                    if not service_end:
                        progress = (
                            "质保信息待完善"
                            if item.get("status")
                            in ("已验收", "质保中", "已完结")
                            or float(item.get("warranty_years") or 0)
                            > 0
                            else "待续保"
                        )
                    elif service_end < today:
                        progress = "已到期未续保"
                    else:
                        progress = "待续保"
            item["renewal_progress"] = progress
        return result

    def get_delivery(self, contract_id):
        self.require_permission("business.view")
        return self.one_row(
            "SELECT pd.*,c.contract_no,cu.name AS customer_name FROM project_delivery pd "
            "JOIN contract c ON c.id=pd.contract_id JOIN customer cu ON cu.id=c.customer_id "
            "WHERE pd.contract_id=?",
            (int(contract_id),),
        )

    def save_delivery(self, contract_id, data):
        self.require_editor()
        contract = self.get_contract(contract_id)
        if not contract:
            raise ValidationError("合同不存在")
        start = parse_date(data.get("delivery_start_date"), "交付开始日期")
        end = parse_date(data.get("delivery_end_date"), "交付结束日期")
        if start and end and end < start:
            raise ValidationError("交付结束日期不能早于开始日期")
        entry = parse_date(data.get("entry_date"), "入场日期")
        exit_ = parse_date(data.get("exit_date"), "退场日期")
        acceptance = parse_date(data.get("acceptance_date"), "验收日期")
        warranty = data.get("warranty_years")
        warranty = Decimal(str(warranty)) if warranty not in (None, "") else None
        if warranty is not None and warranty < 0:
            raise ValidationError("质保年限不能为负数")
        warranty_end = parse_date(data.get("warranty_end_date"), "质保到期日")
        if not warranty_end and acceptance and warranty:
            warranty_end = add_years(acceptance, warranty)
        status = str(data.get("status") or "未开始")
        allowed = ("未开始", "对接中", "实施中", "已验收", "质保中", "已完结", "已终止")
        if status not in allowed:
            raise ValidationError("项目状态无效")
        existing = self.get_delivery(contract_id)
        renewal_default = (
            existing.get("renewal_status")
            if existing and existing.get("renewal_status")
            else "待确认"
        )
        renewal_status = str(
            data.get("renewal_status") or renewal_default
        )
        if renewal_status not in ("待确认", "不续保", "无需续保"):
            raise ValidationError("续保状态无效")
        renewal_remark = (
            str(data.get("renewal_remark") or "").strip() or None
        )
        if renewal_status == "不续保" and not renewal_remark:
            raise ValidationError("明确不续保必须填写续保决策说明")
        vals = (
            start,
            end,
            entry,
            exit_,
            acceptance,
            float(warranty) if warranty is not None else None,
            warranty_end,
            status,
            str(data.get("remark") or "").strip() or None,
            renewal_status,
            renewal_remark,
            self.user_id,
        )
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE project_delivery SET delivery_start_date=?,delivery_end_date=?,"
                "entry_date=?,exit_date=?,acceptance_date=?,warranty_years=?,"
                "warranty_end_date=?,status=?,remark=?,renewal_status=?,"
                "renewal_remark=?,updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE contract_id=?",
                vals + (int(contract_id),),
            )
            if not cur.rowcount:
                conn.execute(
                    "INSERT INTO project_delivery(contract_id,delivery_start_date,"
                    "delivery_end_date,entry_date,exit_date,acceptance_date,warranty_years,"
                    "warranty_end_date,status,remark,renewal_status,renewal_remark,"
                    "updated_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (int(contract_id),) + vals,
                )
            self.audit(conn, "update", "project_delivery", int(contract_id), "更新项目交付信息")

    def list_warranty_renewals(self, contract_id):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT * FROM contract_warranty_renewal "
            "WHERE contract_id=? ORDER BY processed_at DESC,id DESC",
            (int(contract_id),),
        )

    @staticmethod
    def _warranty_previous_end(conn, contract_id):
        delivery = row(
            conn,
            "SELECT pd.warranty_end_date,pd.delivery_end_date,"
            "c.contract_type FROM project_delivery pd "
            "JOIN contract c ON c.id=pd.contract_id "
            "WHERE pd.contract_id=?",
            (int(contract_id),),
        )
        if delivery:
            service_end = delivery.get("warranty_end_date")
            if (
                not service_end
                and delivery.get("contract_type") == "运维"
            ):
                service_end = delivery.get("delivery_end_date")
            if service_end:
                return service_end
        incoming = row(
            conn,
            "SELECT period_end FROM contract_warranty_renewal "
            "WHERE renewal_contract_id=? AND decision='续保' "
            "AND status='active' ORDER BY id DESC LIMIT 1",
            (int(contract_id),),
        )
        return incoming.get("period_end") if incoming else None

    def link_warranty_renewal(
        self,
        contract_id,
        renewal_contract_id,
        period_start,
        period_end,
        remark="",
    ):
        self.require_editor()
        contract_id = int(contract_id)
        renewal_contract_id = int(renewal_contract_id or 0)
        if not renewal_contract_id:
            raise ValidationError("请选择新签运维合同")
        if renewal_contract_id == contract_id:
            raise ValidationError("续保合同不能关联自身")
        start = parse_date(
            period_start, "续保服务开始日", required=True
        )
        end = parse_date(period_end, "续保服务结束日", required=True)
        if end < start:
            raise ValidationError("续保服务结束日不能早于开始日")
        if end < dt.date.today().isoformat():
            raise ValidationError("续保服务结束日不能早于今天")
        with self.db.transaction() as conn:
            source = row(
                conn, "SELECT * FROM contract WHERE id=?", (contract_id,)
            )
            if not source:
                raise ValidationError("原合同不存在")
            if source.get("contract_type") == "运维":
                raise ValidationError(
                    "年度运维合同必须关联到主合同，不能在运维合同下继续关联"
                )
            renewal = row(
                conn,
                "SELECT * FROM contract WHERE id=?",
                (renewal_contract_id,),
            )
            if not renewal:
                raise ValidationError("续保合同不存在")
            if renewal.get("contract_type") != "运维":
                raise ValidationError("续保合同类型必须为运维")
            if renewal.get("status") not in (
                "draft",
                "confirmed",
                "active",
            ):
                raise ValidationError("续保合同状态无效")
            previous = self._warranty_previous_end(conn, contract_id)
            if previous and start <= previous:
                raise ValidationError(
                    "续保服务开始日必须晚于上一份合同到期日 %s"
                    % previous
                )
            latest = row(
                conn,
                "SELECT MAX(wr.period_end) AS latest_end "
                "FROM contract_warranty_renewal wr "
                "JOIN contract ops ON ops.id=wr.renewal_contract_id "
                "WHERE wr.contract_id=? AND wr.decision='续保' "
                "AND wr.status='active' AND ops.status<>'terminated'",
                (contract_id,),
            )
            if (
                latest
                and latest.get("latest_end")
                and start <= latest["latest_end"]
            ):
                raise ValidationError(
                    "续保服务开始日必须晚于当前运维合同结束日 %s"
                    % latest["latest_end"]
                )
            overlap = row(
                conn,
                "SELECT r.contract_no FROM contract_warranty_renewal wr "
                "JOIN contract r ON r.id=wr.renewal_contract_id "
                "WHERE wr.contract_id=? AND wr.decision='续保' "
                "AND wr.status='active' AND r.status<>'terminated' "
                "AND wr.period_start<=? AND wr.period_end>=? "
                "ORDER BY wr.id DESC LIMIT 1",
                (contract_id, end, start),
            )
            if overlap:
                raise ValidationError(
                    "服务期与已关联的运维合同 %s 重叠"
                    % overlap["contract_no"]
                )
            occupied = row(
                conn,
                "SELECT source.contract_no FROM contract_warranty_renewal wr "
                "JOIN contract source ON source.id=wr.contract_id "
                "WHERE wr.renewal_contract_id=? AND wr.decision='续保' "
                "AND wr.status='active' ORDER BY wr.id DESC LIMIT 1",
                (renewal_contract_id,),
            )
            if occupied:
                raise ValidationError(
                    "续保合同 %s 已关联到合同 %s；每份运维合同只能续保一份上一合同"
                    % (renewal["contract_no"], occupied["contract_no"])
                )
            conn.execute(
                "UPDATE contract_warranty_renewal SET status='revoked' "
                "WHERE contract_id=? AND decision='不续保' "
                "AND status='active'",
                (contract_id,),
            )
            remark = str(remark or "").strip() or None
            cur = conn.execute(
                "INSERT INTO contract_warranty_renewal("
                "contract_id,previous_end_date,new_end_date,decision,"
                "processed_by,remark,renewal_contract_id,period_start,"
                "period_end,status) VALUES (?,?,?,?,?,?,?,?,?,'active')",
                (
                    contract_id,
                    previous,
                    end,
                    "续保",
                    self.user_id,
                    remark,
                    renewal_contract_id,
                    start,
                    end,
                ),
            )
            conn.execute(
                "UPDATE contract SET service_start_date=?,service_end_date=?,"
                "updated_by=?,updated_at=datetime('now','localtime') "
                "WHERE id=?",
                (
                    start,
                    end,
                    self.user_id,
                    renewal_contract_id,
                ),
            )
            conn.execute(
                "UPDATE project_delivery SET renewal_status='待确认',"
                "renewal_remark=?,updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE contract_id=?",
                (
                    "关联续保合同 %s" % renewal["contract_no"],
                    self.user_id,
                    contract_id,
                ),
            )
            self.audit(
                conn,
                "renew_link",
                "contract_warranty",
                contract_id,
                "关联续保合同 %s（%s → %s）"
                % (renewal["contract_no"], start, end),
            )
        return int(cur.lastrowid)

    def renewal_candidates(self, source_contract_id):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT c.*,cu.name AS customer_name,"
            "(SELECT pd.delivery_start_date FROM project_delivery pd "
            "WHERE pd.contract_id=c.id) AS delivery_start_date,"
            "(SELECT pd.delivery_end_date FROM project_delivery pd "
            "WHERE pd.contract_id=c.id) AS delivery_end_date,"
            "(SELECT pd.warranty_end_date FROM project_delivery pd "
            "WHERE pd.contract_id=c.id) AS warranty_end_date "
            "FROM contract c JOIN customer cu ON cu.id=c.customer_id "
            "WHERE c.id<>? AND c.contract_type='运维' "
            "AND c.status IN ('draft','confirmed','active') "
            "AND c.id NOT IN ("
            "SELECT renewal_contract_id FROM contract_warranty_renewal "
            "WHERE decision='续保' AND status='active' "
            "AND renewal_contract_id IS NOT NULL"
            ") ORDER BY c.id DESC",
            (int(source_contract_id),),
        )

    def list_renewal_contracts(self, search=""):
        self.require_permission("business.view")
        sql = (
            "SELECT wr.id AS link_id,wr.contract_id AS main_contract_id,"
            "wr.renewal_contract_id AS maintenance_contract_id,"
            "wr.period_start,wr.period_end,wr.remark,wr.processed_at,"
            "main.contract_no AS main_contract_no,"
            "main.contract_name AS main_contract_name,"
            "ops.contract_no AS maintenance_contract_no,"
            "ops.contract_name AS maintenance_contract_name,"
            "ops.status AS maintenance_status,"
            "ops.service_start_date,ops.service_end_date,"
            "cu.name AS customer_name "
            "FROM contract_warranty_renewal wr "
            "JOIN contract main ON main.id=wr.contract_id "
            "JOIN contract ops ON ops.id=wr.renewal_contract_id "
            "JOIN customer cu ON cu.id=main.customer_id "
            "WHERE wr.decision='续保' AND wr.status='active'"
        )
        params = []
        if str(search or "").strip():
            q = "%" + str(search).strip() + "%"
            sql += (
                " AND (main.contract_no LIKE ? "
                "OR COALESCE(main.contract_name,'') LIKE ? "
                "OR ops.contract_no LIKE ? "
                "OR COALESCE(ops.contract_name,'') LIKE ? "
                "OR cu.name LIKE ?)"
            )
            params += [q, q, q, q, q]
        sql += " ORDER BY main.id DESC,wr.period_start DESC,wr.id DESC"
        result = self.list_rows(sql, tuple(params))
        today = dt.date.today().isoformat()
        names = {
            "draft": "草稿",
            "confirmed": "已确认",
            "active": "履行中",
            "completed": "已完成",
            "terminated": "已终止",
        }
        for item in result:
            status = item.get("maintenance_status")
            start = item.get("period_start") or ""
            end = item.get("period_end") or ""
            item["maintenance_status_name"] = names.get(status, status)
            if status == "terminated":
                item["service_state"] = "已终止"
            elif status == "draft":
                item["service_state"] = "续签待确认"
            elif start and start > today:
                item["service_state"] = "待生效"
            elif end and end < today:
                item["service_state"] = "已到期"
            else:
                item["service_state"] = "当前服务中"
        return result

    def update_renewal_period(
        self, link_id, period_start, period_end, remark=""
    ):
        self.require_editor()
        start = parse_date(
            period_start, "服务开始日", required=True
        )
        end = parse_date(period_end, "服务结束日", required=True)
        if end < start:
            raise ValidationError("服务结束日不能早于服务开始日")
        with self.db.transaction() as conn:
            link = row(
                conn,
                "SELECT * FROM contract_warranty_renewal WHERE id=? "
                "AND decision='续保' AND status='active'",
                (int(link_id),),
            )
            if not link:
                raise ValidationError("续保关联不存在或已取消")
            overlap = row(
                conn,
                "SELECT ops.contract_no FROM contract_warranty_renewal wr "
                "JOIN contract ops ON ops.id=wr.renewal_contract_id "
                "WHERE wr.contract_id=? AND wr.id<>? "
                "AND wr.decision='续保' AND wr.status='active' "
                "AND ops.status<>'terminated' "
                "AND wr.period_start<=? AND wr.period_end>=? LIMIT 1",
                (
                    int(link["contract_id"]),
                    int(link_id),
                    end,
                    start,
                ),
            )
            if overlap:
                raise ValidationError(
                    "服务期与运维合同 %s 重叠"
                    % overlap["contract_no"]
                )
            conn.execute(
                "UPDATE contract_warranty_renewal SET period_start=?,"
                "period_end=?,new_end_date=?,remark=? WHERE id=?",
                (
                    start,
                    end,
                    end,
                    str(remark or "").strip() or None,
                    int(link_id),
                ),
            )
            conn.execute(
                "UPDATE contract SET service_start_date=?,service_end_date=?,"
                "updated_by=?,updated_at=datetime('now','localtime') "
                "WHERE id=?",
                (
                    start,
                    end,
                    self.user_id,
                    int(link["renewal_contract_id"]),
                ),
            )
            self.audit(
                conn,
                "update",
                "contract_warranty",
                int(link["contract_id"]),
                "调整关联运维合同服务期：%s → %s" % (start, end),
            )

    def revoke_warranty_renewal(
        self, contract_id, renewal_contract_id=None
    ):
        self.require_editor()
        with self.db.transaction() as conn:
            sql = (
                "UPDATE contract_warranty_renewal SET status='revoked' "
                "WHERE contract_id=? AND decision='续保' "
                "AND status='active'"
            )
            params = [int(contract_id)]
            if renewal_contract_id:
                sql += " AND renewal_contract_id=?"
                params.append(int(renewal_contract_id))
            cur = conn.execute(sql, tuple(params))
            if not cur.rowcount:
                raise ValidationError("当前合同没有可取消的续保关联")
            remaining = row(
                conn,
                "SELECT r.contract_no FROM contract_warranty_renewal wr "
                "JOIN contract r ON r.id=wr.renewal_contract_id "
                "WHERE wr.contract_id=? AND wr.decision='续保' "
                "AND wr.status='active' ORDER BY wr.period_end DESC "
                "LIMIT 1",
                (int(contract_id),),
            )
            conn.execute(
                "UPDATE project_delivery SET renewal_status='待确认',"
                "renewal_remark=?,updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE contract_id=?",
                (
                    (
                        "关联续保合同 %s" % remaining["contract_no"]
                        if remaining
                        else "已取消续保关联"
                    ),
                    self.user_id,
                    int(contract_id),
                ),
            )
            self.audit(
                conn,
                "renew_revoke",
                "contract_warranty",
                int(contract_id),
                "取消续保合同关联",
            )

    def mark_warranty_not_renewed(self, contract_id, reason):
        self.require_editor()
        reason = str(reason or "").strip()
        if not reason:
            raise ValidationError("不续保必须填写原因")
        with self.db.transaction() as conn:
            previous = self._warranty_previous_end(conn, contract_id)
            conn.execute(
                "UPDATE contract_warranty_renewal SET status='revoked' "
                "WHERE contract_id=? AND decision='续保' "
                "AND status='active'",
                (int(contract_id),),
            )
            conn.execute(
                "INSERT INTO contract_warranty_renewal("
                "contract_id,previous_end_date,new_end_date,decision,"
                "processed_by,remark) VALUES (?,?,NULL,?,?,?)",
                (
                    int(contract_id),
                    previous,
                    "不续保",
                    self.user_id,
                    reason,
                ),
            )
            conn.execute(
                "UPDATE project_delivery SET renewal_status='不续保',"
                "renewal_remark=?,updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE contract_id=?",
                (reason, self.user_id, int(contract_id)),
            )
            self.audit(
                conn,
                "not_renew",
                "contract_warranty",
                int(contract_id),
                "标记不续保：%s" % reason,
            )

    # 项目人员
    def list_personnel(self, contract_id=None, search="", contract_type=""):
        self.require_permission("business.view")
        sql = """
        SELECT pp.*,e.name AS employee_name,e.department,c.contract_no,
               c.contract_name,c.contract_type,
               c.net_amount_cents
        FROM project_personnel pp JOIN employee e ON e.id=pp.employee_id
        JOIN contract c ON c.id=pp.contract_id
        """
        clauses, params = [], []
        if contract_id:
            clauses.append("pp.contract_id=?")
            params.append(int(contract_id))
        if search:
            q = "%" + search + "%"
            clauses.append(
                "(c.contract_no LIKE ? OR COALESCE(c.contract_name,'') LIKE ?)"
            )
            params += [q, q]
        if str(contract_type or "").strip():
            clauses.append("COALESCE(c.contract_type,'')=?")
            params.append(str(contract_type).strip())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY c.id DESC,e.name"
        return self.list_rows(sql, tuple(params))

    def add_personnel(self, contract_id, employee_id, role, remark=""):
        self.require_editor()
        if not contract_id or not employee_id:
            raise ValidationError("项目和员工不能为空")
        role = str(role or "").strip()
        if not role:
            raise ValidationError("项目角色不能为空")
        with self.db.transaction() as conn:
            contract = row(conn, "SELECT * FROM contract WHERE id=?", (int(contract_id),))
            employee = row(conn, "SELECT * FROM employee WHERE id=?", (int(employee_id),))
            if not contract or not employee:
                raise ValidationError("合同或员工不存在")
            if contract["status"] == "draft":
                raise ValidationError("合同确认后才能挂接项目人员")
            if not employee["is_active"]:
                raise ValidationError("已停用员工不能新增到项目")
            try:
                cur = conn.execute(
                    "INSERT INTO project_personnel(contract_id,employee_id,role,remark,created_by) "
                    "VALUES (?,?,?,?,?)",
                    (int(contract_id), int(employee_id), role, remark or None, self.user_id),
                )
            except Exception as exc:
                raise ValidationError("该员工已挂接到此项目：%s" % exc)
            pid = cur.lastrowid
            self.audit(conn, "create", "project_personnel", pid, "项目挂接员工 %s" % employee["name"])
        return pid

    def remove_personnel(self, personnel_id):
        self.require_editor()
        with self.db.transaction() as conn:
            old = row(
                conn,
                "SELECT pp.*,e.name AS employee_name,c.contract_no "
                "FROM project_personnel pp JOIN employee e ON e.id=pp.employee_id "
                "JOIN contract c ON c.id=pp.contract_id WHERE pp.id=?",
                (int(personnel_id),),
            )
            if not old:
                raise ValidationError("项目人员不存在")
            conn.execute("DELETE FROM project_personnel WHERE id=?", (int(personnel_id),))
            self.audit(
                conn,
                "delete",
                "project_personnel",
                int(personnel_id),
                "项目 %s 移除人员 %s" % (old["contract_no"], old["employee_name"]),
            )


class PayrollService(BaseService):
    """系统内月度人员成本维护，不使用 Excel 导入。"""

    def _active_employee_sql(self, period):
        month_end = period + "-31"
        return (
            "e.is_active=1 AND (e.hire_date IS NULL OR e.hire_date<=?) "
            "AND (e.leave_date IS NULL OR e.leave_date>=?)",
            (month_end, period + "-01"),
        )

    def active_employees(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        where, params = self._active_employee_sql(period)
        return self.list_rows(
            "SELECT e.* FROM employee e WHERE " + where + " ORDER BY e.department,e.name",
            params,
        )

    def list_month(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        where, params = self._active_employee_sql(period)
        return self.list_rows(
            "SELECT emc.*,e.name AS employee_name,e.employee_no,e.department "
            "FROM employee_month_cost emc JOIN employee e ON e.id=emc.employee_id "
            "WHERE emc.period=? ORDER BY e.department,e.name",
            (period,),
        )

    def missing_employees(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        where, params = self._active_employee_sql(period)
        return self.list_rows(
            "SELECT e.id,e.name,e.department FROM employee e WHERE "
            + where
            + " AND NOT EXISTS (SELECT 1 FROM employee_month_cost m "
            "WHERE m.employee_id=e.id AND m.period=?) ORDER BY e.name",
            params + (period,),
        )

    def generate_month(self, period, copy_previous=False):
        period = validate_period(period)
        self.require_editor()
        employees = self.active_employees(period)
        prev = None
        if copy_previous:
            year, month = map(int, period.split("-"))
            if month == 1:
                year, month = year - 1, 12
            else:
                month -= 1
            prev = "%04d-%02d" % (year, month)
        created = 0
        with self.db.transaction() as conn:
            for emp in employees:
                if row(
                    conn,
                    "SELECT 1 AS x FROM employee_month_cost WHERE employee_id=? AND period=?",
                    (emp["id"], period),
                ):
                    continue
                vals = (0, 0, 0, 0, 0, 0)
                if prev:
                    old = row(
                        conn,
                        "SELECT gross_salary_cents,employer_social_insurance_cents,"
                        "employer_housing_fund_cents,employer_other_cents,"
                        "personal_deduction_cents,net_pay_cents "
                        "FROM employee_month_cost WHERE employee_id=? AND period=?",
                        (emp["id"], prev),
                    )
                    if old:
                        vals = tuple(
                            old[k]
                            for k in (
                                "gross_salary_cents",
                                "employer_social_insurance_cents",
                                "employer_housing_fund_cents",
                                "employer_other_cents",
                                "personal_deduction_cents",
                                "net_pay_cents",
                            )
                        )
                total = vals[0] + vals[1] + vals[2] + vals[3]
                conn.execute(
                    "INSERT INTO employee_month_cost(employee_id,period,"
                    "gross_salary_cents,employer_social_insurance_cents,"
                    "employer_housing_fund_cents,employer_other_cents,"
                    "personal_deduction_cents,net_pay_cents,total_cost_cents,"
                    "status,created_by,updated_by) VALUES (?,?,?,?,?,?,?,?,?, 'draft',?,?)",
                    (emp["id"], period) + vals + (total, self.user_id, self.user_id),
                )
                created += 1
            self.audit(conn, "generate", "employee_month_cost", None, "生成 %s 人员成本草稿 %d 条" % (period, created))
        return created

    def create_cost(self, employee_id, period, data):
        self.require_editor()
        period = validate_period(period)
        gross = to_cents_allow_zero(data.get("gross_salary"), "应发工资")
        social = to_cents_allow_zero(data.get("employer_social_insurance"), "单位社保")
        housing = to_cents_allow_zero(data.get("employer_housing_fund"), "单位公积金")
        other = to_cents_allow_zero(data.get("employer_other"), "其他单位承担费用")
        personal_deduction = to_cents_allow_zero(
            data.get("personal_deduction"), "个人扣缴"
        )
        if min(gross, social, housing, other, personal_deduction) < 0:
            raise ValidationError("人员成本项目不能为负数")
        if personal_deduction > gross:
            raise ValidationError("个人扣缴不能超过应发工资")
        net_pay = gross - personal_deduction
        with self.db.transaction() as conn:
            employee = row(
                conn,
                "SELECT * FROM employee WHERE id=?",
                (int(employee_id),),
            )
            if not employee:
                raise ValidationError("员工不存在")
            if not employee["is_active"]:
                raise ValidationError("已停用员工不能新增月度人员成本")
            if row(
                conn,
                "SELECT 1 AS x FROM employee_month_cost "
                "WHERE employee_id=? AND period=?",
                (int(employee_id), period),
            ):
                raise ValidationError("该员工在本期间已有人员成本记录")
            cur = conn.execute(
                "INSERT INTO employee_month_cost("
                "employee_id,period,gross_salary_cents,"
                "employer_social_insurance_cents,employer_housing_fund_cents,"
                "employer_other_cents,personal_deduction_cents,net_pay_cents,"
                "total_cost_cents,status,remark,created_by,updated_by"
                ") VALUES (?,?,?,?,?,?,?,?,?,'draft',?,?,?)",
                (
                    int(employee_id),
                    period,
                    gross,
                    social,
                    housing,
                    other,
                    personal_deduction,
                    net_pay,
                    gross + social + housing + other,
                    str(data.get("remark") or "").strip() or None,
                    self.user_id,
                    self.user_id,
                ),
            )
            cost_id = cur.lastrowid
            self.audit(
                conn,
                "create",
                "employee_month_cost",
                cost_id,
                "新增 %s %s 月度人员成本" % (period, employee["name"]),
            )
        return int(cost_id)

    def save_cost(self, cost_id, data):
        self.require_editor()
        gross = to_cents_allow_zero(data.get("gross_salary"), "应发工资")
        social = to_cents_allow_zero(data.get("employer_social_insurance"), "单位社保")
        housing = to_cents_allow_zero(data.get("employer_housing_fund"), "单位公积金")
        other = to_cents_allow_zero(data.get("employer_other"), "其他单位承担费用")
        personal_deduction = to_cents_allow_zero(
            data.get("personal_deduction"), "个人扣缴"
        )
        if min(gross, social, housing, other, personal_deduction) < 0:
            raise ValidationError("人员成本项目不能为负数")
        if personal_deduction > gross:
            raise ValidationError("个人扣缴不能超过应发工资")
        net_pay = gross - personal_deduction
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM employee_month_cost WHERE id=?", (int(cost_id),))
            if not old:
                raise ValidationError("人员成本记录不存在")
            if old["status"] == "confirmed":
                raise ValidationError("已确认人员成本不能修改，请在开放期间做调整")
            conn.execute(
                "UPDATE employee_month_cost SET gross_salary_cents=?,"
                "employer_social_insurance_cents=?,employer_housing_fund_cents=?,"
                "employer_other_cents=?,personal_deduction_cents=?,net_pay_cents=?,"
                "total_cost_cents=?,remark=?,updated_by=?,"
                "updated_at=datetime('now','localtime') WHERE id=?",
                (
                    gross,
                    social,
                    housing,
                    other,
                    personal_deduction,
                    net_pay,
                    gross + social + housing + other,
                    str(data.get("remark") or "").strip() or None,
                    self.user_id,
                    int(cost_id),
                ),
            )
            self.audit(conn, "update", "employee_month_cost", int(cost_id), "修改月度人员成本")

    def confirm_cost(self, cost_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM employee_month_cost WHERE id=?", (int(cost_id),))
            if not old:
                raise ValidationError("人员成本记录不存在")
            if old["status"] == "confirmed":
                return
            conn.execute(
                "UPDATE employee_month_cost SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(cost_id)),
            )
            self.audit(conn, "confirm", "employee_month_cost", int(cost_id), "确认月度人员成本")

    def confirm_month(self, period):
        self.require_finance()
        missing = self.missing_employees(period)
        if missing:
            raise ValidationError("仍有 %d 名员工未生成人员成本" % len(missing))
        with self.db.transaction() as conn:
            ids = [
                r["id"]
                for r in conn.execute(
                    "SELECT id FROM employee_month_cost WHERE period=? AND status='draft'",
                    (period,),
                )
            ]
            conn.execute(
                "UPDATE employee_month_cost SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE period=? AND status='draft'",
                (self.user_id, period),
            )
            self.audit(conn, "confirm_month", "employee_month_cost", None, "确认 %s 人员成本 %d 条" % (period, len(ids)))
        return len(ids)

