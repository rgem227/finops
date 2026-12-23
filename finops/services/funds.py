from __future__ import annotations

import datetime as dt

from ..db import row, rows
from ..money import ValidationError, parse_date, to_cents, to_cents_allow_zero, validate_period
from .base import BaseService


class FundsService(BaseService):
    def list_bank_flows(self, period=None, status=""):
        self.require_permission("business.view")
        sql = """
        SELECT bf.*,ba.name AS account_name,
          COALESCE((SELECT SUM(rl.amount_cents) FROM reconciliation_link rl
                    WHERE rl.bank_flow_id=bf.id AND rl.status='active'),0) AS matched_cents
        FROM bank_flow bf JOIN bank_account ba ON ba.id=bf.account_id
        """
        clauses, params = [], []
        if period:
            clauses.append("substr(bf.txn_date,1,7)=?")
            params.append(validate_period(period))
        if status:
            clauses.append("bf.status=?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY bf.txn_date DESC,bf.id DESC"
        return self.list_rows(sql, tuple(params))

    def save_bank_flow(self, data, flow_id=None):
        self.require_editor()
        account_id = int(data.get("account_id") or 0)
        if not account_id:
            raise ValidationError("请选择银行账户")
        date = parse_date(data.get("txn_date"), "交易日期", required=True)
        debit = to_cents_allow_zero(data.get("debit_amount"), "支出金额")
        credit = to_cents_allow_zero(data.get("credit_amount"), "收入金额")
        if debit < 0 or credit < 0:
            raise ValidationError("流水金额不能为负数")
        if bool(debit) == bool(credit):
            raise ValidationError("一笔流水只能填写收入或支出之一")
        serial = str(data.get("txn_serial") or "").strip() or None
        vals = (
            account_id,
            date,
            debit,
            credit,
            to_cents_allow_zero(data.get("balance"), "余额") if data.get("balance") not in (None, "") else None,
            str(data.get("counterparty_name") or "").strip() or None,
            str(data.get("counterparty_account") or "").strip() or None,
            serial,
            str(data.get("summary") or "").strip() or None,
            str(data.get("txn_time") or "").strip() or None,
            str(data.get("counterparty_bank") or "").strip() or None,
            str(data.get("voucher_no") or "").strip() or None,
            str(data.get("record_status") or "").strip() or None,
            str(data.get("remark") or "").strip() or None,
        )
        with self.db.transaction() as conn:
            if flow_id:
                old = row(conn, "SELECT * FROM bank_flow WHERE id=?", (int(flow_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿流水可以修改")
                conn.execute(
                    "UPDATE bank_flow SET account_id=?,txn_date=?,debit_amount_cents=?,"
                    "credit_amount_cents=?,balance_cents=?,counterparty_name=?,"
                    "counterparty_account=?,txn_serial=?,summary=?,txn_time=?,"
                    "counterparty_bank=?,voucher_no=?,record_status=?,remark=? WHERE id=?",
                    vals + (int(flow_id),),
                )
                fid, action = int(flow_id), "update"
            else:
                try:
                    cur = conn.execute(
                        "INSERT INTO bank_flow(account_id,txn_date,debit_amount_cents,"
                        "credit_amount_cents,balance_cents,counterparty_name,"
                        "counterparty_account,txn_serial,summary,txn_time,"
                        "counterparty_bank,voucher_no,record_status,remark,created_by) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        vals + (self.user_id,),
                    )
                except Exception as exc:
                    raise ValidationError("同一账户的银行流水号不能重复：%s" % exc)
                fid, action = cur.lastrowid, "create"
            self.audit(conn, action, "bank_flow", fid, "保存银行流水")
        return fid

    def confirm_bank_flow(self, flow_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM bank_flow WHERE id=?", (int(flow_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿流水可以确认")
            conn.execute(
                "UPDATE bank_flow SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(flow_id)),
            )
            flow = row(conn, "SELECT * FROM bank_flow WHERE id=?", (int(flow_id),))
            self._ensure_bank_ledger_candidate(conn, flow)
            self.audit(conn, "confirm", "bank_flow", int(flow_id), "确认银行流水")

    def confirm_bank_flows(self, flow_ids):
        self.require_finance()
        ids = sorted({int(i) for i in flow_ids})
        if not ids:
            return 0
        confirmed = 0
        with self.db.transaction() as conn:
            for flow_id in ids:
                flow = row(
                    conn,
                    "SELECT * FROM bank_flow WHERE id=? AND status='draft'",
                    (flow_id,),
                )
                if not flow:
                    continue
                conn.execute(
                    "UPDATE bank_flow SET status='confirmed',confirmed_by=?,"
                    "confirmed_at=datetime('now','localtime') WHERE id=?",
                    (self.user_id, flow_id),
                )
                flow["status"] = "confirmed"
                self._ensure_bank_ledger_candidate(conn, flow)
                confirmed += 1
            if confirmed:
                self.audit(
                    conn,
                    "confirm_batch",
                    "bank_flow",
                    None,
                    "一键确认银行流水 %d 条" % confirmed,
                )
        return confirmed

    def _ensure_bank_ledger_candidate(self, conn, flow):
        direction = "收入" if flow["credit_amount_cents"] > 0 else "支出"
        amount = (
            flow["credit_amount_cents"]
            if direction == "收入"
            else flow["debit_amount_cents"]
        )
        cur = conn.execute(
            "INSERT OR IGNORE INTO ledger_entry("
            "entry_date,voucher_no,summary,direction,amount_cents,account_id,"
            "counterparty,related_type,related_id,status,remark,created_by) "
            "VALUES (?,?,?,?,?,?,?,'bank_flow',?,'draft',?,?)",
            (
                flow["txn_date"],
                flow["voucher_no"],
                flow["summary"] or flow["remark"] or "银行流水",
                direction,
                amount,
                flow["account_id"],
                flow["counterparty_name"],
                flow["id"],
                flow["remark"],
                self.user_id,
            ),
        )
        return bool(cur.rowcount)

    def list_ledger(self, period=None, status="", direction=""):
        self.require_permission("business.view")
        sql = """
        SELECT le.*,ba.name AS account_name,c.contract_no
        FROM ledger_entry le LEFT JOIN bank_account ba ON ba.id=le.account_id
        LEFT JOIN contract c ON c.id=le.contract_id
        """
        clauses, params = [], []
        if period:
            clauses.append("substr(le.entry_date,1,7)=?")
            params.append(validate_period(period))
        if status:
            clauses.append("le.status=?")
            params.append(status)
        if str(direction or "").strip():
            clauses.append("le.direction=?")
            params.append(str(direction).strip())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY le.entry_date DESC,le.id DESC"
        return self.list_rows(sql, tuple(params))

    def save_ledger(self, data, ledger_id=None):
        self.require_editor()
        date = parse_date(data.get("entry_date"), "发生日期", required=True)
        summary = str(data.get("summary") or "").strip()
        if not summary:
            raise ValidationError("摘要不能为空")
        direction = str(data.get("direction") or "")
        if direction not in ("收入", "支出"):
            raise ValidationError("收支方向无效")
        amount = to_cents(data.get("amount"), "金额")
        if amount <= 0:
            raise ValidationError("金额必须大于 0")
        vals = (
            date,
            str(data.get("voucher_no") or "").strip() or None,
            summary,
            direction,
            amount,
            int(data["account_id"]) if data.get("account_id") else None,
            str(data.get("counterparty") or "").strip() or None,
            int(data["contract_id"]) if data.get("contract_id") else None,
            str(data.get("remark") or "").strip() or None,
        )
        with self.db.transaction() as conn:
            if ledger_id:
                old = row(conn, "SELECT * FROM ledger_entry WHERE id=?", (int(ledger_id),))
                if not old or old["status"] != "draft":
                    raise ValidationError("只有草稿收支明细可修改")
                conn.execute(
                    "UPDATE ledger_entry SET entry_date=?,voucher_no=?,summary=?,direction=?,"
                    "amount_cents=?,account_id=?,counterparty=?,contract_id=?,remark=? WHERE id=?",
                    vals + (int(ledger_id),),
                )
                lid, action = int(ledger_id), "update"
            else:
                cur = conn.execute(
                    "INSERT INTO ledger_entry(entry_date,voucher_no,summary,direction,"
                    "amount_cents,account_id,counterparty,contract_id,remark,created_by) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    vals + (self.user_id,),
                )
                lid, action = cur.lastrowid, "create"
            self.audit(conn, action, "ledger_entry", lid, "保存收支明细 %s" % summary)
        return lid

    def confirm_ledger(self, ledger_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM ledger_entry WHERE id=?", (int(ledger_id),))
            if not old or old["status"] != "draft":
                raise ValidationError("只有草稿收支明细可确认")
            conn.execute(
                "UPDATE ledger_entry SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') WHERE id=?",
                (self.user_id, int(ledger_id)),
            )
            self.audit(conn, "confirm", "ledger_entry", int(ledger_id), "确认收支明细")

    def confirm_ledgers(self, ledger_ids):
        self.require_finance()
        ids = sorted({int(i) for i in ledger_ids})
        if not ids:
            return 0
        marks = ",".join("?" for _ in ids)
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE ledger_entry SET status='confirmed',confirmed_by=?,"
                "confirmed_at=datetime('now','localtime') "
                "WHERE status='draft' AND id IN (%s)" % marks,
                (self.user_id,) + tuple(ids),
            )
            count = cur.rowcount
            if count:
                self.audit(
                    conn,
                    "confirm_batch",
                    "ledger_entry",
                    None,
                    "一键确认收支明细 %d 条" % count,
                )
        return count

    def list_links(self):
        self.require_permission("business.view")
        return self.list_rows(
            "SELECT rl.*,bf.txn_date,bf.summary AS bank_summary,"
            "ba.name AS account_name,"
            "CASE rl.target_type "
            "WHEN 'receipt' THEN COALESCE((SELECT pr.receipt_no||' · '||"
            "COALESCE(pr.counterparty,'') FROM payment_receipt pr "
            "WHERE pr.id=rl.target_id),'回款 #'||rl.target_id) "
            "WHEN 'refund' THEN COALESCE((SELECT rf.refund_no||' · '||rf.reason "
            "FROM refund rf WHERE rf.id=rl.target_id),'退款 #'||rl.target_id) "
            "ELSE COALESCE((SELECT le.direction||' · '||le.summary "
            "FROM ledger_entry le WHERE le.id=rl.target_id),'收支 #'||rl.target_id) "
            "END AS target_name "
            "FROM reconciliation_link rl JOIN bank_flow bf ON bf.id=rl.bank_flow_id "
            "LEFT JOIN bank_account ba ON ba.id=bf.account_id "
            "ORDER BY rl.id DESC"
        )

    @staticmethod
    def _name_match(left, right):
        a = "".join(str(left or "").split())
        b = "".join(str(right or "").split())
        if not a or not b:
            return False
        if a == b or a in b or b in a:
            return True
        shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
        if len(shorter) >= 4:
            return any(
                shorter[i:i + 4] in longer
                for i in range(0, len(shorter) - 3)
            )
        return False

    def match_candidates(self):
        self.require_permission("business.view")
        candidates = []
        with self.db.read() as conn:
            flows = rows(
                conn,
                "SELECT bf.*,ba.name AS account_name "
                "FROM bank_flow bf JOIN bank_account ba ON ba.id=bf.account_id "
                "WHERE bf.status='confirmed' ORDER BY bf.txn_date DESC,bf.id DESC",
            )
            for flow in flows:
                total = flow["credit_amount_cents"] + flow["debit_amount_cents"]
                used = row(
                    conn,
                    "SELECT COALESCE(SUM(amount_cents),0) AS n "
                    "FROM reconciliation_link WHERE bank_flow_id=? "
                    "AND status='active'",
                    (flow["id"],),
                )["n"]
                available = total - used
                if available <= 0:
                    continue
                direction = "收入" if flow["credit_amount_cents"] > 0 else "支出"

                # 自动生成的收支明细优先作为候选。
                linked = {
                    r["target_id"]
                    for r in conn.execute(
                        "SELECT target_id FROM reconciliation_link "
                        "WHERE bank_flow_id=? AND target_type='ledger' "
                        "AND status='active'",
                        (flow["id"],),
                    )
                }
                for ledger in conn.execute(
                    "SELECT * FROM ledger_entry WHERE related_type='bank_flow' "
                    "AND related_id=? AND status IN ('draft','confirmed') "
                    "ORDER BY id",
                    (flow["id"],),
                ):
                    if ledger["id"] in linked:
                        continue
                    target_remaining = ledger["amount_cents"] - row(
                        conn,
                        "SELECT COALESCE(SUM(amount_cents),0) AS n "
                        "FROM reconciliation_link WHERE target_type='ledger' "
                        "AND target_id=? AND status='active'",
                        (ledger["id"],),
                    )["n"]
                    if target_remaining <= 0:
                        continue
                    candidates.append(
                        {
                            "bank_flow_id": flow["id"],
                            "txn_date": flow["txn_date"],
                            "account_name": flow["account_name"],
                            "bank_summary": flow["summary"],
                            "bank_remark": flow["remark"],
                            "counterparty_name": flow["counterparty_name"],
                            "direction": direction,
                            "flow_amount_cents": available,
                            "target_type": "ledger",
                            "target_id": ledger["id"],
                            "target_type_name": "自动收支明细",
                            "target_name": "%s · %s"
                            % (ledger["direction"], ledger["summary"]),
                            "suggested_amount_cents": min(
                                available, target_remaining
                            ),
                            "score": 100,
                            "confidence": "高",
                            "reason": "由当前银行流水自动生成的收支明细，人工确认后完成匹配",
                        }
                    )

                target_specs = []
                if direction == "收入":
                    target_specs.append(
                        (
                            "receipt",
                            "回款",
                            "SELECT pr.*,pr.receipt_no AS target_no,pr.receipt_date AS target_date,"
                            "pr.counterparty AS target_counterparty,pr.counterparty AS target_detail,"
                            "'receipt' AS other_type FROM payment_receipt pr "
                            "WHERE pr.status='confirmed'",
                        )
                    )
                else:
                    target_specs.append(
                        (
                            "refund",
                            "退款",
                            "SELECT rf.*,rf.refund_no AS target_no,rf.refund_date AS target_date,"
                            "'' AS target_counterparty,rf.reason AS target_detail,"
                            "'refund' AS other_type FROM refund rf "
                            "WHERE rf.status='confirmed'",
                        )
                    )
                target_specs.append(
                    (
                        "ledger",
                        "收支明细",
                        "SELECT le.*,COALESCE(le.voucher_no,'') AS target_no,"
                        "le.entry_date AS target_date,le.counterparty AS target_counterparty,"
                        "le.summary AS target_detail,'ledger' AS other_type "
                        "FROM ledger_entry le WHERE le.status='confirmed' "
                        "AND NOT (le.related_type='bank_flow' AND le.related_id=%d)"
                        % int(flow["id"]),
                    )
                )
                for target_type, type_name, sql in target_specs:
                    for target in conn.execute(sql):
                        target_amt = (
                            target["amount_cents"]
                            if "amount_cents" in target.keys()
                            else 0
                        )
                        target_used = row(
                            conn,
                            "SELECT COALESCE(SUM(amount_cents),0) AS n "
                            "FROM reconciliation_link WHERE target_type=? "
                            "AND target_id=? AND status='active'",
                            (target_type, target["id"]),
                        )["n"]
                        target_remaining = target_amt - target_used
                        if target_remaining <= 0:
                            continue
                        score = 0
                        reasons = []
                        if target_amt == total:
                            score += 55
                            reasons.append("金额一致")
                        else:
                            continue
                        try:
                            days = abs(
                                (
                                    dt.date.fromisoformat(flow["txn_date"])
                                    - dt.date.fromisoformat(target["target_date"])
                                ).days
                            )
                        except Exception:
                            days = 999
                        if days == 0:
                            score += 25
                            reasons.append("日期一致")
                        elif days <= 7:
                            score += 20
                            reasons.append("日期相差 %d 天" % days)
                        elif days <= 31:
                            score += 12
                            reasons.append("日期相差 %d 天" % days)
                        elif days <= 90:
                            score += 5
                            reasons.append("日期相差 %d 天" % days)
                        name_match = self._name_match(
                            flow["counterparty_name"],
                            target["target_counterparty"],
                        )
                        if name_match:
                            score += 25
                            reasons.append("对方名称相符")
                        if score < 65:
                            continue
                        candidates.append(
                            {
                                "bank_flow_id": flow["id"],
                                "txn_date": flow["txn_date"],
                                "account_name": flow["account_name"],
                                "bank_summary": flow["summary"],
                                "bank_remark": flow["remark"],
                                "counterparty_name": flow["counterparty_name"],
                                "direction": direction,
                                "flow_amount_cents": available,
                                "target_type": target_type,
                                "target_id": target["id"],
                                "target_type_name": type_name,
                                "target_name": "%s · %s · %s"
                                % (
                                    target["target_no"] or "#%s" % target["id"],
                                    target["target_date"] or "",
                                    target["target_detail"] or "",
                                ),
                                "suggested_amount_cents": min(
                                    available, target_remaining
                                ),
                                "score": score,
                                "confidence": "高" if score >= 90 else "中",
                                "reason": "；".join(reasons),
                            }
                        )
        candidates.sort(
            key=lambda c: (c["score"], c["txn_date"]), reverse=True
        )
        return candidates

    def link_bank(self, bank_flow_id, target_type, target_id, amount, remark=""):
        self.require_finance()
        if target_type not in ("receipt", "ledger", "refund"):
            raise ValidationError("匹配对象类型无效")
        amt = to_cents(amount, "匹配金额")
        if amt <= 0:
            raise ValidationError("匹配金额必须大于 0")
        with self.db.transaction() as conn:
            flow = row(conn, "SELECT * FROM bank_flow WHERE id=?", (int(bank_flow_id),))
            if not flow or flow["status"] != "confirmed":
                raise ValidationError("银行流水不存在或尚未确认")
            used = row(conn, "SELECT COALESCE(SUM(amount_cents),0) AS n FROM reconciliation_link WHERE bank_flow_id=? AND status='active'", (flow["id"],))["n"]
            available = flow["debit_amount_cents"] + flow["credit_amount_cents"] - used
            if amt > available:
                raise ValidationError("匹配金额超过银行流水可匹配余额")
            table = {"receipt": "payment_receipt", "ledger": "ledger_entry", "refund": "refund"}[target_type]
            target = row(conn, "SELECT * FROM %s WHERE id=?" % table, (int(target_id),))
            auto_ledger = bool(
                target
                and target_type == "ledger"
                and target["status"] == "draft"
                and target["related_type"] == "bank_flow"
                and target["related_id"] == flow["id"]
            )
            if not target or (target["status"] != "confirmed" and not auto_ledger):
                raise ValidationError("业务对象不存在或尚未确认")
            amount_field = {
                "receipt": "amount_cents",
                "ledger": "amount_cents",
                "refund": "amount_cents",
            }[target_type]
            target_amount = int(target[amount_field] or 0)
            target_used = row(
                conn,
                "SELECT COALESCE(SUM(amount_cents),0) AS n "
                "FROM reconciliation_link WHERE target_type=? "
                "AND target_id=? AND status='active'",
                (target_type, int(target_id)),
            )["n"]
            if amt > target_amount - target_used:
                raise ValidationError("匹配金额超过业务对象的未匹配余额")
            cur = conn.execute(
                "INSERT INTO reconciliation_link(bank_flow_id,target_type,target_id,"
                "amount_cents,created_by,remark) VALUES (?,?,?,?,?,?)",
                (flow["id"], target_type, int(target_id), amt, self.user_id, remark or None),
            )
            if auto_ledger:
                conn.execute(
                    "UPDATE ledger_entry SET status='confirmed',confirmed_by=?,"
                    "confirmed_at=datetime('now','localtime') WHERE id=?",
                    (self.user_id, int(target_id)),
                )
            self.audit(conn, "reconcile", "reconciliation_link", cur.lastrowid, "人工确认流水匹配")
        return cur.lastrowid

    def unlink(self, link_id):
        self.require_finance()
        with self.db.transaction() as conn:
            old = row(conn, "SELECT * FROM reconciliation_link WHERE id=?", (int(link_id),))
            if not old or old["status"] != "active":
                raise ValidationError("匹配记录不存在或已撤销")
            conn.execute(
                "UPDATE reconciliation_link SET status='reversed' WHERE id=?",
                (int(link_id),),
            )
            self.audit(conn, "unlink", "reconciliation_link", int(link_id), "撤销流水匹配")

    def confirm_high_confidence_candidates(self):
        self.require_finance()
        confirmed = skipped = 0
        for candidate in self.match_candidates():
            if candidate.get("confidence") != "高":
                continue
            try:
                self.link_bank(
                    candidate["bank_flow_id"],
                    candidate["target_type"],
                    candidate["target_id"],
                    "%.2f"
                    % (candidate["suggested_amount_cents"] / 100.0),
                    candidate["reason"],
                )
                confirmed += 1
            except ValidationError:
                skipped += 1
        return {"confirmed": confirmed, "skipped": skipped}

    def overview(self, period):
        self.require_permission("business.view")
        period = validate_period(period)
        accounts = self.list_rows(
            "SELECT ba.id,ba.name,ba.opening_balance_cents,"
            "COALESCE((SELECT SUM(bf.credit_amount_cents-bf.debit_amount_cents) "
            "FROM bank_flow bf WHERE bf.account_id=ba.id AND bf.status='confirmed'),0) AS movement_cents "
            "FROM bank_account ba WHERE ba.is_active=1 ORDER BY ba.id"
        )
        for a in accounts:
            a["balance_cents"] = a["opening_balance_cents"] + a["movement_cents"]
        current = self.one_row(
            "SELECT COALESCE(SUM(CASE WHEN direction='收入' THEN amount_cents ELSE 0 END),0) AS income_cents,"
            "COALESCE(SUM(CASE WHEN direction='支出' THEN amount_cents ELSE 0 END),0) AS expense_cents "
            "FROM ledger_entry WHERE status='confirmed' AND substr(entry_date,1,7)=?",
            (period,),
        )
        unmatched = self.one_row(
            "SELECT COUNT(*) AS n,COALESCE(SUM(bf.credit_amount_cents+bf.debit_amount_cents-"
            "COALESCE((SELECT SUM(rl.amount_cents) FROM reconciliation_link rl "
            "WHERE rl.bank_flow_id=bf.id AND rl.status='active'),0)),0) AS amount_cents "
            "FROM bank_flow bf WHERE bf.status='confirmed' AND bf.id NOT IN "
            "(SELECT bank_flow_id FROM reconciliation_link WHERE status='active')"
        )
        return {"accounts": accounts, "ledger": current, "unmatched": unmatched}

